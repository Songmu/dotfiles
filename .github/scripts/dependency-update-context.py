#!/usr/bin/env python3
"""Collect upstream context for Nix flake input changes between two commits.

Usage: dependency-update-context.py OUT_DIR BASE_SHA HEAD_SHA

Reads flake.lock at both commits through the GitHub API, then runs the
dependency-update-review skill's Go program for each changed input to record
its provenance signals and exact diff. Requires Go. Upstream code is only read,
never executed. Writes OUT_DIR/summary.json and, per changed input,
OUT_DIR/nix/<name>/ with the files that the skill describes, such as
summary.json, diff.patch, and release-notes.md.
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


def main():
    out_dir, base_sha, head_sha = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    repository = os.environ["GITHUB_REPOSITORY"]
    for sha in (base_sha, head_sha):
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            sys.exit(f"invalid commit SHA: {sha}")
    out_dir.mkdir(parents=True, exist_ok=True)

    binary = build_upstream_context()
    changes = nix_changes(binary, repository, base_sha, head_sha, out_dir)
    summary = {"repository": repository, "base_sha": base_sha, "head_sha": head_sha, "changes": changes}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Wrote {out_dir / 'summary.json'} with {len(changes)} changed dependencies.")


if __name__ == "__main__":
    main()
