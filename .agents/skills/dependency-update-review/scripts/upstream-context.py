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


INVISIBLE = {
    "\u200b": "ZERO WIDTH SPACE", "\u200c": "ZERO WIDTH NON-JOINER", "\u200d": "ZERO WIDTH JOINER",
    "\u2060": "WORD JOINER", "\ufeff": "ZERO WIDTH NO-BREAK SPACE",
    "\u202a": "LEFT-TO-RIGHT EMBEDDING", "\u202b": "RIGHT-TO-LEFT EMBEDDING", "\u202c": "POP DIRECTIONAL FORMATTING",
    "\u202d": "LEFT-TO-RIGHT OVERRIDE", "\u202e": "RIGHT-TO-LEFT OVERRIDE", "\u2066": "LEFT-TO-RIGHT ISOLATE",
    "\u2067": "RIGHT-TO-LEFT ISOLATE", "\u2068": "FIRST STRONG ISOLATE", "\u2069": "POP DIRECTIONAL ISOLATE",
}
LONG_LINE = 500
ENCODED_BLOB = re.compile(r"[A-Za-z0-9+/_-]{200,}={0,2}")
INSTALL_SCRIPTS = ("preinstall", "install", "postinstall", "prepare", "prepublish")
FULL_SHA = re.compile(r"[0-9a-f]{40}")


def containing_refs(repo, rev):
    """Branches and tags of the upstream repository that contain rev, up to a few of each."""
    if not rev:
        return None
    found = {}
    for kind, prefix in (("branches", "refs/heads"), ("tags", "refs/tags")):
        out = git(repo, "for-each-ref", "--contains", rev, "--count=5", "--format=%(refname:lstrip=2)", prefix, check=False).stdout
        found[kind] = out.split()
    found["any"] = bool(found["branches"] or found["tags"])
    return found


def opaque_changes(repo, old_rev, new_rev):
    """Changes that are hard to review by reading the diff, including generated files."""
    result = {"binary_files": [], "invisible_characters": [], "long_lines": [], "encoded_blobs": []}
    for line in git(repo, "diff", "--numstat", old_rev, new_rev).stdout.splitlines():
        added, deleted, path = line.split("\t", 2)
        if added == "-" and deleted == "-":
            result["binary_files"].append(path)
    diff = git(repo, "diff", "--no-ext-diff", "--no-textconv", "-U0", old_rev, new_rev).stdout
    path = None
    stats = {}
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
            continue
        if not path or not line.startswith("+"):
            continue
        added = line[1:]
        st = stats.setdefault(path, {"invisible": {}, "long": 0, "max": 0, "encoded": 0})
        for ch, name in INVISIBLE.items():
            if ch in added and not (ch == "\ufeff" and added.startswith(ch)):
                st["invisible"][name] = st["invisible"].get(name, 0) + added.count(ch)
        if len(added) > LONG_LINE:
            st["long"] += 1
            st["max"] = max(st["max"], len(added))
        st["encoded"] += sum(1 for b in ENCODED_BLOB.findall(added)
                             if re.search(r"[a-z]", b) and re.search(r"[A-Z]", b) and re.search(r"[0-9]", b))
    for path, st in sorted(stats.items()):
        if st["invisible"]:
            result["invisible_characters"].append({"file": path, "characters": st["invisible"]})
        if st["long"]:
            result["long_lines"].append({"file": path, "lines": st["long"], "max_length": st["max"]})
        if st["encoded"]:
            result["encoded_blobs"].append({"file": path, "count": st["encoded"]})
    return result


def show(repo, rev, path):
    if not rev:
        return None
    p = git(repo, "show", f"{rev}:{path}", check=False)
    return p.stdout if p.returncode == 0 else None


def mutable_reference(value):
    """Whether an action or image reference can change without the pin changing."""
    if value.startswith("./") or value == "Dockerfile" or value.endswith("/Dockerfile"):
        return False
    if value.startswith("docker://"):
        return "@sha256:" not in value
    ref = value.rpartition("@")[2] if "@" in value else None
    return not (ref and FULL_SHA.fullmatch(ref))


def action_metadata(text):
    """Runtime and transitive references in an action.yml, parsed without a YAML library."""
    if text is None:
        return None
    meta = {"using": None, "image": None, "uses": []}
    for line in text.splitlines():
        m = re.match(r"^\s*(?:-\s+)?(using|image|uses):\s*['\"]?([^'\"#\s]+)", line)
        if not m:
            continue
        key, value = m.groups()
        if key == "uses":
            meta["uses"].append({"uses": value, "mutable": mutable_reference(value)})
        elif meta[key] is None:
            meta[key] = value
    if meta["image"]:
        meta["image_mutable"] = mutable_reference(meta["image"])
    return meta


def install_scripts(text):
    if text is None:
        return None
    try:
        scripts = json.loads(text).get("scripts") or {}
    except (ValueError, AttributeError):
        return {"error": "cannot parse package.json"}
    return {k: v for k, v in scripts.items() if k in INSTALL_SCRIPTS}


def indirect_dependencies(repo, old_rev, new_rev):
    """Action metadata and package install scripts at both commits, for files that exist at the new commit."""
    names = git(repo, "ls-tree", "-r", "--name-only", new_rev).stdout.splitlines()
    result = {"actions": [], "install_scripts": []}
    for name in names:
        base = name.rsplit("/", 1)[-1]
        if base in ("action.yml", "action.yaml") and "node_modules/" not in name:
            old, new = action_metadata(show(repo, old_rev, name)), action_metadata(show(repo, new_rev, name))
            result["actions"].append({"file": name, "old": old, "new": new, "changed": old != new})
        elif base == "package.json" and "node_modules/" not in name:
            old, new = install_scripts(show(repo, old_rev, name)), install_scripts(show(repo, new_rev, name))
            if old or new:
                result["install_scripts"].append({"file": name, "old": old, "new": new, "changed": old != new})
    return result


def release_pipeline_changes(repo, old_rev, new_rev):
    files = git(repo, "diff", "--name-only", old_rev, new_rev).stdout.splitlines()
    return [f for f in files if f.startswith(".github/") or re.search(r"(^|/)(release|publish)[^/]*$", f, re.I)
            or f.rsplit("/", 1)[-1] in ("Makefile", "Dockerfile", "action.yml", "action.yaml") or f.startswith(".goreleaser")]


def freshness(owner, repo, clone, new_rev, ref, ref_kind):
    info = {"new_commit_committed_at": git(clone, "show", "-s", "--format=%cI", new_rev, check=False).stdout.strip() or None}
    if ref and ref_kind == "tag":
        info["tag_created_at"] = git(clone, "for-each-ref", "--format=%(creatordate:iso-strict)", f"refs/tags/{ref}", check=False).stdout.strip() or None
        release = gh_api(f"repos/{owner}/{repo}/releases/tags/{ref}")
        if "error" not in release:
            info["release"] = {"published_at": release.get("published_at"), "author": (release.get("author") or {}).get("login"),
                               "prerelease": release.get("prerelease"), "html_url": release.get("html_url")}
    return info


def advisories(owner, repo, is_action):
    """Published security advisories for the repository and, for actions, the reviewed GitHub advisories."""
    found = []
    data = gh_api(f"repos/{owner}/{repo}/security-advisories?state=published&per_page=100")
    sources = [("repository", data)]
    if is_action:
        sources.append(("github", gh_api(f"advisories?ecosystem=actions&affects={owner}/{repo}&per_page=100")))
    errors = {}
    for source, items in sources:
        if isinstance(items, dict):
            errors[source] = items.get("error", "unexpected response")
            continue
        for a in items:
            vulns = [{k: v.get(k) for k in ("vulnerable_version_range", "patched_versions")} for v in a.get("vulnerabilities") or []]
            found.append({"source": source, "ghsa_id": a.get("ghsa_id"), "severity": a.get("severity"),
                          "summary": a.get("summary"), "published_at": a.get("published_at"),
                          "html_url": a.get("html_url"), "vulnerabilities": vulns})
    unique = list({a["ghsa_id"]: a for a in found}.values())
    return {"items": unique, "errors": errors} if errors else {"items": unique}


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
    info["containing_refs"] = {"old": containing_refs(clone, old_rev), "new": containing_refs(clone, new_rev)}
    if new_rev:
        info["freshness"] = freshness(owner, repo, clone, new_rev, ref, ref_kind)
        is_action = any(show(clone, new_rev, f) is not None for f in ("action.yml", "action.yaml"))
        info["advisories"] = advisories(owner, repo, is_action)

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
    info["opaque_changes"] = opaque_changes(clone, old_rev, new_rev)
    info["indirect_dependencies"] = indirect_dependencies(clone, old_rev, new_rev)
    info["release_pipeline_changes"] = release_pipeline_changes(clone, old_rev, new_rev)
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
