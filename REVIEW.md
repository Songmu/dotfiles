# Code review

## Dependency updates

Review updates to `flake.lock` and `.github/workflows/actions.lock` with the
[dependency-update-review](.agents/skills/dependency-update-review/SKILL.md)
skill. A passing dependency-review check does not cover Nix flake inputs.

- `flake.nix` declares the repository and tracked ref for every Vim and Zsh
  plugin, including Molokai. In `flake.lock`, follow `nodes.root.inputs` to
  the updated node and read `locked.owner`, `locked.repo`, `locked.rev`, and
  `original.ref`.
- `actions.lock` records the release tag (`ref`), commit, and repository and
  owner IDs of every GitHub Action that the workflows use. A changed
  repository or owner ID means the action now comes from another repository.
- The plugins run at Vim startup and on editor events, and at Zsh startup and
  in completions, key bindings, and hooks. Actions run in the workflows under
  `.github/workflows` with those workflows' permissions and secrets.
