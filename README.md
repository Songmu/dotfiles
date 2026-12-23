# dotfiles

## Initial setup

The dotfiles are public, so cloning and bootstrapping their public dependencies
does not require GitHub authentication. Install the Xcode Command Line Tools if
Git and Make are not already available:

```sh
xcode-select --install
```

Install [Homebrew](https://brew.sh/), follow its instructions to make `brew`
available in the current shell, and install `ghq`. Before the first clone, set
`GHQ_ROOT` to the root you intend to use. The repository's
[`.gitconfig`](.gitconfig) is not linked yet. Replace the example path below
with your own, or omit the export if `ghq root` already returns the right path.
If you choose a root different from the one in `.gitconfig`, keep `GHQ_ROOT`
set across shell sessions so `ghq` can still find the checkout after setup.

Install [Nix](https://nixos.org/download/) and make sure `nix --version` works
in the current shell. Only the Vim and Zsh plugin sources use Nix.

```sh
brew install ghq
export GHQ_ROOT=~/path/to/repos
ghq get https://github.com/Songmu/dotfiles.git
cd "$(ghq root)/github.com/Songmu/dotfiles"
make
```

`make` (the `bootstrap` target) brings the machine to the state declared in this
repository and is safe to run repeatedly. It installs missing packages from
[Brewfile](Brewfile), including mise, with `brew bundle install --no-upgrade`,
then runs `mise bootstrap`. mise applies the dotfile links, installs tools from
the linked [global mise config](.config/mise/config.toml), then installs the
Vim and Zsh plugin configurations under `~/.local/share/dotfiles-plugins` (see
[Vim and Zsh plugins](#vim-and-zsh-plugins)). mise reports conflicts rather
than silently replacing existing files or directories.

Git operations against this public repository and its public dependencies use
HTTPS. Set up GitHub authentication separately if you need to push. Before
committing, also configure the SSH signing key expected by `.gitconfig`.

### Migrating from the zplug and vim-plug setup

Older checkouts managed Zsh plugins with a zplug submodule, Vim plugins with
vim-plug, and links with `create_link.sh`. After pulling, remove the leftovers
from the repository root, then run `make`. If mise refuses to overwrite an
existing file, merge any local settings into the repository and rerun with
`mise dot apply --force`.

```sh
git config --remove-section submodule..zplug
rm -rf .zplug .git/modules/.zplug ~/.zplug ~/.vim/plugged
find ~ -maxdepth 1 -type l ! -exec test -e {} \; -print  # review, then delete stale links
```

## Vim and Zsh plugins

[`flake.nix`](flake.nix) declares each plugin as a non-flake input that tracks
an upstream branch, and [`flake.lock`](flake.lock) pins the exact commits.
Nix fetches the sources into the read-only Nix store; nothing clones plugins at
runtime.

- `vimConfig` lists the Vim plugins in `vimPlugins`. `.vimrc` adds them to
  `runtimepath` in that order, with their `after` directories near the end, and
  loads help generated under `~/.local/share/dotfiles-plugins/vim-help`.
- `zshConfig` adds completion directories to `fpath`, runs `compinit`, then
  sources the Zsh plugins, with zsh-syntax-highlighting last.

The commands below need flakes. If they are not enabled in your Nix
configuration, add `--extra-experimental-features 'nix-command flakes'`.

### Add a plugin

1. Add an input to `flake.nix`, naming the branch to track:

   ```nix
   foo = { url = "github:owner/foo.vim/master"; flake = false; };
   ```

2. Reference it:
   - Vim: add `"foo"` to `vimPlugins`. Put plugin settings in `.vimrc`.
   - Zsh: in `zshConfig`, add a completion directory to `fpath` before
     `compinit`, or add `source '${inputs.foo}/foo.plugin.zsh'` after it.
3. Run `nix flake lock` to pin only the new input, review the upstream code at
   the locked commit, then run `make`.
4. Commit `flake.nix` and `flake.lock` together. Dependabot then proposes
   updates for the new input.

To remove a plugin, delete its input and references, run `nix flake lock` to
drop it from the lockfile, and run `make`. Its generated help directory under
`vim-help` is no longer loaded and can be deleted.

## Maintenance

Run `make` at any time to reapply the declared state; it does not upgrade
anything that is already installed. To upgrade packages and tools, run:

```sh
make upgrade
```

This runs `brew upgrade` and `mise upgrade`, then `make` again. `brew upgrade`
upgrades installed Homebrew packages, not just packages declared by this
repository. Global mise tools use `latest`; pin a version in a project's
`mise.toml` when it needs to match CI or be reproducible.

Dependabot proposes weekly updates for Nix flake inputs and GitHub Actions,
after a one-day cooldown. Copilot code review skips lockfiles, so for Nix
updates the [dependabot-review](.github/workflows/dependabot-review.md) agentic
workflow reviews the upstream changes, their release notes, and their
compatibility with this repository using the
[dependency-update-review](.agents/skills/dependency-update-review/SKILL.md)
Agent Skill. It posts a pull request review that starts with a risk level:
🟢 low risk, 🔵 needs a closer look, 🟡 changes recommended, or 🔴 high risk.
It requests changes for 🟡 and 🔴. The workflow does not run for GitHub Actions
updates; ask a coding agent to use the skill when one needs a closer look.
After merging Nix updates, pull and run `make` to apply the new commits. To
update a plugin manually, run `nix flake update <input>` and review the
upstream changes before committing the lockfile, for example by asking a coding
agent to use the skill.

`dependabot-review` is a [gh-aw](https://github.github.com/gh-aw/) workflow.
After editing its Markdown source, run `gh aw compile --actions-lock` and commit
the generated files; it also updates `actions.lock`. Dependabot does not update
the actions pinned in the compiled `.lock.yml`; run `gh aw upgrade` instead.
The workflow installs the skill from the base branch at run time, so editing
`SKILL.md` does not require recompiling.

`make` registers the current plugin configurations as Nix garbage-collection
roots, so `nix-collect-garbage` only removes sources from older revisions.

## Migrate an existing setup

These steps migrate a machine that used vim-plug, the zplug submodule, and
Renovate-managed pins. Back up local state first: custom entries in
`~/.zplug/packages.zsh`, and ignored files such as `.vim/.netrwhist` if `~/.vim`
still links to the checkout.

1. Install Nix as in [Initial setup](#initial-setup).
2. Pull the latest changes and remove the old zplug submodule from the checkout:

   ```sh
   git pull
   rm -rf .zplug .git/modules/.zplug
   git config --remove-section submodule..zplug
   ```

3. Run `make`, then open a new terminal and Vim to check that the plugins load.
   Shells started before the migration export `ZPLUG_*` variables and an old
   `FPATH`, which child shells inherit.
4. Remove obsolete files and links, leaving unrelated ones untouched:
   - `~/.zplug`, a link to the removed submodule.
   - `~/.zsh`, a link to the removed `.zsh` directory in the checkout.
   - `~/.vim/autoload/plug.vim` and `~/.vim/colors/molokai.vim`, if they link to
     old clones under `~/.local/share`. An old Molokai would shadow the Nix
     version.
   - `~/.vim/plugged`, `~/.local/share/vim-plug`, and `~/.local/share/molokai`.
5. Re-add any custom zplug plugins as described in [Add a plugin](#add-a-plugin).
   Keep other local shell settings in `~/.zshrc.local`, which runs before the
   plugins load.

If `~/.vim` was a link to the checkout, restore the backed-up state once it is a
real directory. mise only links Git-tracked files under `.vim` and `.config`;
use `mise dot status` to inspect links. `mise dot apply --prune` only removes
obsolete links that mise has recorded.

## Repository setup for dependency reviews

`dependabot-review` authenticates to Copilot with the workflow's
`copilot-requests: write` permission and needs no secret.

Ensure the repository's dependency graph is enabled for the dependency-review
workflow. Dependabot's Nix support covers version updates, not security
updates, and GitHub's dependency graph does not scan `flake.lock`.
A passing dependency-review check is not a substitute for inspecting the
upstream changes to Nix inputs. Disable Renovate for this repository if it is
still enabled externally.
