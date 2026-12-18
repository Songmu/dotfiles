#!/usr/bin/env python3
"""Collect upstream context for one dependency update.

Usage: upstream-context.py [--ref REF] OUT_DIR OWNER/REPO OLD NEW

Compares the GitHub repository OWNER/REPO between the OLD and NEW commits (any
commit-ish, but prefer the pinned SHAs, because names resolve to where they point
now; pass "-" as OLD for a new dependency or a changed source) and, when REF is
given, against the branch or release tag the pin tracks. Clones the
repository without blobs, records provenance signals, and writes
OUT_DIR/summary.json, OUT_DIR/diff.patch, and OUT_DIR/log.txt. Requires git and
an authenticated gh CLI. Upstream code is only read, never executed.
"""

import argparse
import json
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
        heads = git(clone, "ls-remote", "origin", f"refs/heads/{ref}", check=False).stdout.split()
        tags = git(clone, "ls-remote", "origin", f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}", check=False).stdout.split()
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
    info["verification_unavailable"] = sum(c["verification"] is None for c in commits)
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


def resolve(clone, rev):
    if not rev:
        return None
    p = git(clone, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False)
    if p.returncode != 0:
        git(clone, "fetch", "--quiet", "origin", rev, check=False)
        p = git(clone, "rev-parse", "--verify", "--quiet", "FETCH_HEAD^{commit}", check=False)
    if p.returncode != 0:
        raise RuntimeError(f"cannot resolve {rev!r} in the upstream repository")
    return p.stdout.strip()


def main():
    parser = argparse.ArgumentParser(description="Collect upstream context for one dependency update.")
    parser.add_argument("--ref", help="branch or release tag that the pin tracks")
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("repository", help="upstream GitHub repository as OWNER/REPO")
    parser.add_argument("old", help='old commit-ish, or "-" if there is none')
    parser.add_argument("new", help="new commit-ish")
    args = parser.parse_args()
    owner, sep, repo = args.repository.partition("/")
    if not (owner and sep and repo) or "/" in repo:
        sys.exit(f"invalid repository: {args.repository}")

    workdir = Path(tempfile.mkdtemp(prefix="upstream-context-"))
    clone = workdir / f"{owner}__{repo}.git"
    try:
        run("git", "clone", "--quiet", "--bare", "--filter=blob:none", f"https://github.com/{owner}/{repo}.git", str(clone))
        old_rev = resolve(clone, None if args.old == "-" else args.old)
        new_rev = resolve(clone, args.new)
    except RuntimeError as e:
        sys.exit(f"upstream-context: {e}")

    info = {"input": {"repository": args.repository, "ref": args.ref, "old": args.old, "new": args.new},
            "old_rev": old_rev, "new_rev": new_rev,
            "resolved_by_name": [name for name, rev in (("old", args.old), ("new", args.new))
                                 if rev != "-" and not re.fullmatch(r"[0-9a-f]{40}", rev)]}
    info.update(describe(owner, repo, args.ref, old_rev, new_rev, workdir, args.out_dir))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "summary.json").write_text(json.dumps(info, indent=2) + "\n")
    print(f"Wrote {args.out_dir / 'summary.json'}.")


if __name__ == "__main__":
    main()
