# Code review

When a pull request changes Vim dependency pins in `.vimrc` or `mise.toml`, read and follow [the Vim dependency review skill](.agents/skills/vim-dependency-review/SKILL.md), even if it is not automatically loaded. Review the upstream changes, not just the changed pin.

When a pull request changes pinned Zsh plugin revisions in `.zsh/plugins.zsh`, verify the repository and tracked branch, then review the upstream diff between the old and new commits. Focus on shell startup code, hooks, external commands, downloads, and access to environment variables or files. Do not execute the updated code. Report any diff that could not be fully reviewed.
