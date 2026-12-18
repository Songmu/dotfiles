---
description: Review Dependabot updates to Nix flake inputs and GitHub Actions by inspecting the upstream changes with the dependency-update-review skill.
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
  - name: Set up Go for the dependency-update-review skill
    uses: actions/setup-go@v7.1.0
    with:
      go-version-file: .agents/skills/dependency-update-review/scripts/go.mod
      cache-dependency-path: .agents/skills/dependency-update-review/scripts/go.sum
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

This pull request from Dependabot updates pinned dependencies: Vim and Zsh plugin sources in `flake.lock`, GitHub Actions in `.github/workflows/actions.lock` and the workflows that use them, or both. Review it with the `dependency-update-review` skill. A passing dependency-review check does not cover Nix flake inputs.

- `flake.nix` declares the repository and tracked ref for every Vim and Zsh plugin. In `flake.lock`, each input under `nodes.root.inputs` records `locked.owner`, `locked.repo`, `locked.rev`, and `original.ref`.
- `actions.lock` records the release tag (`ref`), commit, and repository and owner IDs of every GitHub Action that the workflows use. A changed repository or owner ID means the action now comes from another repository.
- The plugins run at Vim startup and on editor events, and at Zsh startup and in completions, key bindings, and hooks. Actions run in the workflows under `.github/workflows` with those workflows' permissions and secrets.

You have no network access to GitHub, so a setup step has already collected the upstream context into `/tmp/gh-aw/dependency-review`; do not run the skill's script. `summary.json` there has one entry in `changes` per changed dependency with `ecosystem` (`nix` or `github-actions`), `name`, `status`, the `base` and `head` lock entries, `source_changed` (for Nix, the owner, repository, or tracked ref changed; for actions, the locked repository ID changed), and an `error` or `note` field when the data could not be collected. Its `upstream` object is the skill script's `summary.json` for that dependency, and `<ecosystem>/<name>/` is that script's `OUT_DIR` with the files the skill describes, such as `diff.patch` and `generated.patch`. For actions, `/` in the name is replaced with `__`.

Submit one pull request review whose body is the report the skill describes, written in English. Use `REQUEST_CHANGES` when the overall level is 🔴 or 🟡, and `COMMENT` when it is 🔵 or 🟢.
