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
    run: python3 .agents/skills/dependency-update-review/scripts/dependency-update-context.py /tmp/gh-aw/dependency-review "$BASE_SHA" "$HEAD_SHA"

skills:
  - .agents/skills/dependency-update-review

safe-outputs:
  submit-pull-request-review:
    max: 1
    allowed-events: [COMMENT, REQUEST_CHANGES]
---

# Review Dependabot updates

This pull request from Dependabot updates pinned dependencies in `flake.lock`, `.github/workflows/actions.lock`, or both. Review it with the `dependency-update-review` skill. A setup step has already collected the upstream context into `/tmp/gh-aw/dependency-review`; use that directory as the skill's `OUT_DIR` and do not try to collect it again.

Submit one pull request review whose body is the report the skill describes. Use `REQUEST_CHANGES` when the overall level is 🔴 or 🟡, and `COMMENT` when it is 🔵 or 🟢.
