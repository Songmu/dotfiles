#!/usr/bin/env python3
"""Collect upstream context for flake.lock changes between two commits.

Usage: flake-update-context.py OUT_DIR BASE_SHA HEAD_SHA

Reads flake.lock at both commits through the GitHub API, then, for each
changed input, clones the upstream repository without blobs and records the
provenance signals and the exact diff that REVIEW.md asks reviewers to check.
Upstream code is only read, never executed. Writes OUT_DIR/summary.json and,
per changed input, OUT_DIR/<input>/{diff.patch,log.txt}.
"""

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

MAX_DIFF_BYTES = 512 * 1024
MAX_COMPARE_COMMITS = 250
HISTORY_SAMPLE = 20


def run(*args, cwd=None, check=True):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(args)} failed: {p.stderr.strip()}")
    return p


def gh_api(path):
    p = run("gh", "api", "-H", "X-GitHub-Api-Version: 2026-03-10", path, check=False)
    if p.returncode != 0:
        return {"error": p.stderr.strip() or p.stdout.strip()}
    return json.loads(p.stdout)


def git(repo, *args, check=True):
    return run("git", f"--git-dir={repo}", *args, check=check)


def lock_inputs(repository, sha):
    data = gh_api(f"repos/{repository}/contents/flake.lock?ref={sha}")
    if "error" in data:
        raise RuntimeError(f"cannot read flake.lock at {sha}: {data['error']}")
    nodes = json.loads(base64.b64decode(data["content"]))["nodes"]
    inputs = {}
    for name, node_name in nodes["root"]["inputs"].items():
        node = nodes[node_name]
        inputs[name] = {"locked": node.get("locked", {}), "original": node.get("original", {})}
    return inputs


def is_ancestor(repo, older, newer):
    if not older or not newer:
        return None
    return git(repo, "merge-base", "--is-ancestor", older, newer, check=False).returncode == 0


def commit_dates_in_order(repo, rng):
    issues = []
    lines = git(repo, "log", "--format=%H %ct %P", rng).stdout.splitlines()
    for line in lines:
        sha, ct, *parents = line.split()
        for parent in parents:
            pct = git(repo, "show", "-s", "--format=%ct", parent, check=False).stdout.strip()
            if pct and int(ct) < int(pct):
                issues.append({"commit": sha, "parent": parent, "committer_time": int(ct), "parent_committer_time": int(pct)})
    return issues


def seen_before(repo, old_rev, field, value):
    out = git(repo, "log", old_rev, f"--format={field}", check=False).stdout.splitlines()
    return value in set(out)


def verification_history(owner, repo, login, before_sha):
    data = gh_api(f"repos/{owner}/{repo}/commits?sha={before_sha}&author={login}&per_page={HISTORY_SAMPLE}")
    if isinstance(data, dict):
        return {"error": data.get("error", "unexpected response")}
    states = [c["commit"]["verification"]["verified"] for c in data]
    return {"sampled": len(states), "verified": sum(states)}


def describe(owner, repo, ref, old_rev, new_rev, workdir, out):
    info = {}
    meta = gh_api(f"repos/{owner}/{repo}")
    if "error" in meta:
        info["repository"] = {"error": meta["error"]}
    else:
        info["repository"] = {
            "full_name": meta["full_name"],
            "html_url": meta["html_url"],
            "archived": meta["archived"],
            "default_branch": meta["default_branch"],
            "canonical_differs_from_pin": meta["full_name"].lower() != f"{owner}/{repo}".lower(),
        }

    clone = workdir / f"{owner}__{repo}.git"
    if not clone.exists():
        run("git", "clone", "--quiet", "--bare", "--filter=blob:none", f"https://github.com/{owner}/{repo}.git", str(clone))
    for rev in (old_rev, new_rev):
        if rev:
            git(clone, "fetch", "--quiet", "origin", rev, check=False)

    ref_kind = None
    ref_head = None
    if ref:
        heads = git(clone, "ls-remote", "--heads", "origin", ref, check=False).stdout.split()
        tags = git(clone, "ls-remote", "--tags", "origin", f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}", check=False).stdout.split()
        if heads:
            ref_kind, ref_head = "branch", heads[0]
        elif tags:
            ref_kind, ref_head = "tag", tags[-2]
        if ref_head:
            git(clone, "fetch", "--quiet", "origin", ref_head, check=False)
    info["tracked_ref"] = {"name": ref, "kind": ref_kind, "current_commit": ref_head}

    info["ancestry"] = {
        "old_is_ancestor_of_new": is_ancestor(clone, old_rev, new_rev),
        "old_reachable_from_tracked_ref": is_ancestor(clone, old_rev, ref_head),
        "new_reachable_from_tracked_ref": is_ancestor(clone, new_rev, ref_head),
        "new_equals_tracked_ref": bool(new_rev and new_rev == ref_head),
    }

    if not (old_rev and new_rev):
        return info

    fast_forward = info["ancestry"]["old_is_ancestor_of_new"]
    rng = f"{old_rev}..{new_rev}"
    fmt = "%H%x1f%P%x1f%an%x1f%ae%x1f%aI%x1f%cn%x1f%ce%x1f%cI%x1f%s"
    commits = []
    for line in git(clone, "log", f"--format={fmt}", rng).stdout.splitlines():
        sha, parents, an, ae, ad, cn, ce, cd, subject = line.split("\x1f")
        commits.append({
            "sha": sha, "parents": parents.split(), "subject": subject,
            "author": {"name": an, "email": ae, "date": ad, "seen_before_old_rev": seen_before(clone, old_rev, "%ae", ae)},
            "committer": {"name": cn, "email": ce, "date": cd, "seen_before_old_rev": seen_before(clone, old_rev, "%ce", ce)},
        })

    compare = gh_api(f"repos/{owner}/{repo}/compare/{old_rev}...{new_rev}?per_page={MAX_COMPARE_COMMITS}")
    by_sha = {}
    if "error" not in compare:
        for c in compare.get("commits", []):
            by_sha[c["sha"]] = c
    histories = {}
    for c in commits:
        api = by_sha.get(c["sha"])
        if not api:
            c["verification"] = None
            continue
        v = api["commit"]["verification"]
        c["verification"] = {"verified": v["verified"], "reason": v["reason"]}
        login = (api.get("author") or {}).get("login")
        c["author"]["login"] = login
        if login and not v["verified"]:
            if login not in histories:
                histories[login] = verification_history(owner, repo, login, old_rev)
            c["author"]["prior_verification"] = histories[login]

    info["fast_forward"] = fast_forward
    info["commits"] = commits
    info["commit_count"] = len(commits)
    info["compare_url"] = f"https://github.com/{owner}/{repo}/compare/{old_rev}...{new_rev}"
    info["dates_out_of_order"] = commit_dates_in_order(clone, rng)
    info["changed_files"] = git(clone, "diff", "--no-ext-diff", "--no-textconv", "--stat=200", old_rev, new_rev).stdout

    diff = git(clone, "diff", "--no-ext-diff", "--no-textconv", old_rev, new_rev).stdout
    out.mkdir(parents=True, exist_ok=True)
    data = diff.encode()
    info["diff_bytes"] = len(data)
    info["diff_truncated"] = len(data) > MAX_DIFF_BYTES
    (out / "diff.patch").write_bytes(data[:MAX_DIFF_BYTES])
    (out / "log.txt").write_text(git(clone, "log", "--stat", "--format=fuller", rng).stdout)
    return info


def main():
    out_dir, base_sha, head_sha = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    repository = os.environ["GITHUB_REPOSITORY"]
    for sha in (base_sha, head_sha):
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            sys.exit(f"invalid commit SHA: {sha}")
    out_dir.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="flake-review-clones-"))

    base, head = lock_inputs(repository, base_sha), lock_inputs(repository, head_sha)
    changes = []
    for name in sorted(base.keys() | head.keys()):
        b, h = base.get(name), head.get(name)
        if b == h:
            continue
        old_locked = (b or {}).get("locked", {})
        new_locked = (h or {}).get("locked", {})
        change = {
            "input": name,
            "status": "added" if not b else "removed" if not h else "changed",
            "base": b, "head": h,
            "source_changed": bool(b and h and (
                old_locked.get("owner"), old_locked.get("repo"), b["original"].get("ref"))
                != (new_locked.get("owner"), new_locked.get("repo"), h["original"].get("ref"))),
        }
        locked = new_locked or old_locked
        if locked.get("type") != "github":
            change["note"] = f"unsupported input type {locked.get('type')!r}; review manually"
        elif change["status"] == "removed":
            pass
        else:
            ref = ((h or b)["original"]).get("ref")
            try:
                change["upstream"] = describe(
                    locked["owner"], locked["repo"], ref,
                    old_locked.get("rev") if not change["source_changed"] else None,
                    new_locked.get("rev"), workdir, out_dir / name)
            except Exception as e:  # keep going so other inputs are still reported
                change["error"] = str(e)
        changes.append(change)

    summary = {"repository": repository, "base_sha": base_sha, "head_sha": head_sha, "changes": changes}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Wrote {out_dir / 'summary.json'} with {len(changes)} changed input(s).")


if __name__ == "__main__":
    main()
