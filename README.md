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
the linked [global mise config](.config/mise/config.toml), then uses
[`flake.lock`](flake.lock) to install the Vim and Zsh plugin configurations
under `~/.local/share/dotfiles-plugins`. These links keep the plugin sources
alive across Nix garbage collection. Vim adds the plugins to `runtimepath`
directly, and zplug loads the Zsh plugins, both from local, read-only Nix store
directories instead of cloning them.
mise reports conflicts rather than silently replacing existing files or directories.

Git operations against this public repository and its public dependencies use
HTTPS. Set up GitHub authentication separately if you need to push. Before
committing, also configure the SSH signing key expected by `.gitconfig`.

## Migrate an existing setup

Install Nix, pull the latest changes, and run `make`. If
`~/.vim/colors/molokai.vim` or `~/.vim/autoload/plug.vim` is a symlink to an
old clone under `~/.local/share`, remove it; Vim no longer uses vim-plug, and
the old Molokai would shadow the Nix version. Leave unrelated files and
symlinks untouched.

Back up any custom entries in `~/.zplug/packages.zsh` before removing the old
zplug installation. For each additional remote plugin, add a non-flake input
and a corresponding `zplug` declaration with `from:local` in `zshConfig` in
[`flake.nix`](flake.nix), then run `nix flake lock` (with flakes enabled) and
`make`. Add existing local plugin directories directly to `zshConfig`. Keep
other local shell settings in `~/.zshrc.local`, which runs before zplug starts.
The old `.zplug` directory, `~/.vim/plugged`, and the old vim-plug and Molokai
clones under `~/.local/share` can be removed after backing up any local state.

If upgrading from a setup that still links `~/.vim` to the checkout, back up
ignored state such as `.vim/.netrwhist` first, then restore it once `~/.vim` is
a real directory. mise only links Git-tracked files under `.vim` and `.config`;
use `mise dot status` to inspect links. `mise dot apply --prune` only removes
obsolete links that mise has recorded. Inspect other obsolete links manually.

## Routine updates

Run `make` at any time to reapply the declared state; it does not upgrade
anything that is already installed. To upgrade packages and tools, run:

```sh
make upgrade
```

This runs `brew upgrade` and `mise upgrade`, then `make` again. `brew upgrade`
upgrades installed Homebrew packages, not just packages declared by this
repository. Global mise tools use `latest`; pin a version in a project's
`mise.toml` when it needs to match CI or be reproducible.

Dependabot proposes weekly Nix flake and GitHub Actions updates. Review
`flake.lock` updates using [REVIEW.md](REVIEW.md); after merging, pull and run
`make` to apply the new commits. For a manual plugin update, run
`nix --extra-experimental-features 'nix-command flakes' flake update <input>`
and review the lockfile diff before applying it.

## Repository setup for dependency reviews

Save `COPILOT_REVIEW_TOKEN` under both **Settings → Secrets and variables →
Dependabot** and **Actions**. Use a fine-grained token from a Copilot-eligible
account with access to this repository and **Pull requests: Read and write**.
Dependabot-triggered runs use the Dependabot secret; maintainer-triggered
updates to Dependabot PRs use the Actions secret.

Ensure the repository's dependency graph is enabled for the dependency-review
workflow. Dependabot's Nix support covers version updates, not security
updates, and GitHub's dependency graph does not scan `flake.lock`.
A passing dependency-review check is not a substitute for inspecting the
upstream changes to Nix inputs. Disable Renovate for this repository if it is
still enabled externally.
