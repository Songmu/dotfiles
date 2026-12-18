---
description: Review Dependabot updates to Nix flake inputs and GitHub Actions by inspecting the upstream changes, as REVIEW.md describes.
on:
  pull_request:
    types: [opened, synchronize, reopened]
    branches: [master]
    paths:
      - flake.lock
      - .github/workflows/actions.lock
  bots: ["dependabot[bot]"]
if: github.event.pull_request.user.login == 'dependabot[bot]'

permissions:
  contents: read
  pull-requests: read
  copilot-requests: write

engine: copilot
timeout-minutes: 20
network: defaults

tools:
  bash: [cat, head, tail, grep, wc, jq, ls, find]

steps:
  - name: Collect upstream context for the dependency updates
    env:
      GH_TOKEN: ${{ github.token }}
      BASE_SHA: ${{ github.event.pull_request.base.sha }}
      HEAD_SHA: ${{ github.event.pull_request.head.sha }}
    run: python3 .github/scripts/dependency-update-context.py /tmp/gh-aw/dependency-review "$BASE_SHA" "$HEAD_SHA"

skills:
  - .agents/skills/dependency-update-review

safe-outputs:
  submit-pull-request-review:
    max: 1
    allowed-events: [COMMENT, REQUEST_CHANGES]
---

# Review Dependabot updates

This pull request from Dependabot updates pinned dependencies: Vim and Zsh plugin sources in `flake.lock`, GitHub Actions in `.github/workflows/actions.lock` and the workflows that use them, or both. Review it with the `dependency-update-review` skill, and follow the "Dependency updates" section of `REVIEW.md` in the workspace.

You have no network access to GitHub, so a setup step has already collected the upstream context into `/tmp/gh-aw/dependency-review`; do not run the skill's script. `summary.json` there has one entry in `changes` per changed dependency with `ecosystem` (`nix` or `github-actions`), `name`, `status`, the `base` and `head` lock entries, `source_changed` (for Nix, the owner, repository, or tracked ref changed; for actions, the locked repository ID changed), and an `error` or `note` field when the data could not be collected. Its `upstream` object is the skill script's `summary.json` for that dependency, and `<ecosystem>/<name>/` is that script's `OUT_DIR` with `diff.patch` and `log.txt`. For actions, `/` in the name is replaced with `__`.

The consuming project is this repository. `flake.nix` shows how each Vim and Zsh plugin is loaded; consider Vim startup and editor events, and Zsh startup, completions, key bindings, and hooks. For actions, check which workflows in `.github/workflows` use them and with what permissions and secrets.

Submit one pull request review whose body is the report the skill describes, written in English. Use `REQUEST_CHANGES` when the overall level is 🔴 or 🟡, and `COMMENT` when it is 🔵 or 🟢.
