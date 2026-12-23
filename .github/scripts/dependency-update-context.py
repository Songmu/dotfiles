#!/usr/bin/env python3
"""Collect upstream context for dependency lockfile changes between two commits.

Usage: dependency-update-context.py OUT_DIR BASE_SHA HEAD_SHA

Reads flake.lock and .github/workflows/actions.lock at both commits through the
GitHub API, then runs the dependency-update-review skill's Go program for each
changed dependency to record its provenance signals and exact diff. Requires Go.
Upstream code is only read, never executed. Writes OUT_DIR/summary.json and,
per changed dependency, OUT_DIR/<ecosystem>/<name>/ with the files that the
skill describes, such as summary.json, diff.patch, and release-notes.md.
"""

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_SCRIPTS = Path(__file__).resolve().parents[2] / ".agents/skills/dependency-update-review/scripts"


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


def build_upstream_context():
    binary = Path(tempfile.mkdtemp(prefix="upstream-context-")) / "upstream-context"
    run("go", "-C", str(SKILL_SCRIPTS), "build", "-o", str(binary), ".")
    return binary


def describe(binary, owner, repo, ref, old_rev, new_rev, out):
    args = [str(binary), "collect", "--out", str(out.resolve()), f"{owner}/{repo}", old_rev or "-", new_rev]
    if ref:
        args[2:2] = ["--ref", ref]
    run(*args)
    return json.loads((out / "summary.json").read_text())


def nix_changes(binary, repository, base_sha, head_sha, out_dir):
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
                    binary,
                    locked["owner"], locked["repo"], ref,
                    old_locked.get("rev") if not change["source_changed"] else None,
                    new_locked.get("rev"), out_dir / "nix" / name)
            except Exception as e:  # keep going so other dependencies are still reported
                change["error"] = str(e)
        changes.append(change)
    return changes


def action_changes(binary, repository, base_sha, head_sha, out_dir):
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
                    binary,
                    owner, repo, h[0].get("ref"), old_rev, h[0].get("commit"),
                    out_dir / "github-actions" / name.replace("/", "__"))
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

    binary = build_upstream_context()
    changes = nix_changes(binary, repository, base_sha, head_sha, out_dir)
    changes += action_changes(binary, repository, base_sha, head_sha, out_dir)
    summary = {"repository": repository, "base_sha": base_sha, "head_sha": head_sha, "changes": changes}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Wrote {out_dir / 'summary.json'} with {len(changes)} changed dependencies.")


if __name__ == "__main__":
    main()
