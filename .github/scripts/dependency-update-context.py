#!/usr/bin/env python3
"""Collect upstream context for dependency lockfile changes between two commits.

Usage: dependency-update-context.py OUT_DIR BASE_SHA HEAD_SHA

Reads flake.lock and .github/workflows/actions.lock at both commits through the
GitHub API, then, for each changed dependency, clones the upstream repository
without blobs and records the provenance signals and the exact diff that
REVIEW.md asks reviewers to check. Upstream code is only read, never executed.
Writes OUT_DIR/summary.json and, per changed dependency,
OUT_DIR/<ecosystem>/<name>/{diff.patch,log.txt}.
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
# Build output and vendored lockfiles are summarized instead of diffed in full.
GENERATED = [
    "dist/**", "**/dist/**", "node_modules/**", "**/*.map",
    "**/package-lock.json", "**/yarn.lock", "**/pnpm-lock.yaml",
]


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


def read_file(repository, path, sha):
    data = gh_api(f"repos/{repository}/contents/{path}?ref={sha}")
    if "error" in data:
        if "Not Found" in data["error"]:
            return None
        raise RuntimeError(f"cannot read {path} at {sha}: {data['error']}")
    return base64.b64decode(data["content"]).decode()


def lock_inputs(repository, sha):
    content = read_file(repository, "flake.lock", sha)
    if content is None:
        return {}
    nodes = json.loads(content)["nodes"]
    inputs = {}
    for name, node_name in nodes["root"]["inputs"].items():
        node = nodes[node_name]
        inputs[name] = {"locked": node.get("locked", {}), "original": node.get("original", {})}
    return inputs


def action_deps(repository, sha):
    """Parse the dependencies section of the machine-generated actions.lock."""
    content = read_file(repository, ".github/workflows/actions.lock", sha)
    deps = {}
    if content is None:
        return deps
    key = None
    in_deps = False
    for line in content.splitlines():
        if line.startswith("dependencies:"):
            in_deps = True
            continue
        if in_deps and re.match(r"\S", line):
            break
        if not in_deps:
            continue
        m = re.match(r"^ {4}'([^']+)':$", line)
        if m:
            key = m.group(1)
            deps[key] = {}
            continue
        m = re.match(r"^ {8}([a-z_]+): '?([^']*)'?$", line)
        if m and key:
            value = m.group(2)
            if m.group(1) == "commit":
                value = value.removeprefix("sha1-")
            deps[key][m.group(1)] = value
    by_repo = {}
    for key, dep in deps.items():
        owner, repo = key.split("@", 1)[0].split("/")[:2]
        dep["uses"] = key
        by_repo.setdefault(f"{owner}/{repo}", []).append(dep)
    return by_repo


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

    excludes = [f":(glob,exclude){g}" for g in GENERATED]
    generated = git(clone, "diff", "--stat=200", old_rev, new_rev, "--",
                    *[f":(glob){g}" for g in GENERATED]).stdout
    if generated:
        info["generated_files_not_diffed"] = generated
    diff = git(clone, "diff", "--no-ext-diff", "--no-textconv", old_rev, new_rev, "--", ".", *excludes).stdout
    out.mkdir(parents=True, exist_ok=True)
    data = diff.encode()
    info["diff_bytes"] = len(data)
    info["diff_truncated"] = len(data) > MAX_DIFF_BYTES
    (out / "diff.patch").write_bytes(data[:MAX_DIFF_BYTES])
    (out / "log.txt").write_text(git(clone, "log", "--stat", "--format=fuller", rng).stdout)
    return info


def nix_changes(repository, base_sha, head_sha, workdir, out_dir):
    base, head = lock_inputs(repository, base_sha), lock_inputs(repository, head_sha)
    changes = []
    for name in sorted(base.keys() | head.keys()):
        b, h = base.get(name), head.get(name)
        if b == h:
            continue
        old_locked = (b or {}).get("locked", {})
        new_locked = (h or {}).get("locked", {})
        change = {
            "ecosystem": "nix",
            "name": name,
            "status": "added" if not b else "removed" if not h else "changed",
            "base": b, "head": h,
            "source_changed": bool(b and h and (
                old_locked.get("owner"), old_locked.get("repo"), b["original"].get("ref"))
                != (new_locked.get("owner"), new_locked.get("repo"), h["original"].get("ref"))),
        }
        locked = new_locked or old_locked
        if locked.get("type") != "github":
            change["note"] = f"unsupported input type {locked.get('type')!r}; review manually"
        elif change["status"] != "removed":
            ref = ((h or b)["original"]).get("ref")
            try:
                change["upstream"] = describe(
                    locked["owner"], locked["repo"], ref,
                    old_locked.get("rev") if not change["source_changed"] else None,
                    new_locked.get("rev"), workdir, out_dir / "nix" / name)
            except Exception as e:  # keep going so other dependencies are still reported
                change["error"] = str(e)
        changes.append(change)
    return changes


def action_changes(repository, base_sha, head_sha, workdir, out_dir):
    base, head = action_deps(repository, base_sha), action_deps(repository, head_sha)
    changes = []
    for name in sorted(base.keys() | head.keys()):
        b = sorted(base.get(name, []), key=lambda d: d["uses"])
        h = sorted(head.get(name, []), key=lambda d: d["uses"])
        if b == h:
            continue
        change = {
            "ecosystem": "github-actions",
            "name": name,
            "status": "added" if not b else "removed" if not h else "changed",
            "base": b, "head": h,
        }
        if len(b) > 1 or len(h) > 1:
            change["note"] = "several versions of this action are locked; review each pin manually"
        if b and h:
            change["source_changed"] = (b[0].get("owner_id"), b[0].get("repo_id")) != (h[0].get("owner_id"), h[0].get("repo_id"))
        if h:
            owner, repo = name.split("/")
            old_rev = b[0].get("commit") if b and not change.get("source_changed") else None
            try:
                change["upstream"] = describe(
                    owner, repo, h[0].get("ref"), old_rev, h[0].get("commit"),
                    workdir, out_dir / "github-actions" / name.replace("/", "__"))
            except Exception as e:  # keep going so other dependencies are still reported
                change["error"] = str(e)
        changes.append(change)
    return changes


def main():
    out_dir, base_sha, head_sha = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    repository = os.environ["GITHUB_REPOSITORY"]
    for sha in (base_sha, head_sha):
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            sys.exit(f"invalid commit SHA: {sha}")
    out_dir.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="dependency-review-clones-"))

    changes = nix_changes(repository, base_sha, head_sha, workdir, out_dir)
    changes += action_changes(repository, base_sha, head_sha, workdir, out_dir)
    summary = {"repository": repository, "base_sha": base_sha, "head_sha": head_sha, "changes": changes}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Wrote {out_dir / 'summary.json'} with {len(changes)} changed dependencies.")


if __name__ == "__main__":
    main()
