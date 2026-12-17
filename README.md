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

```sh
brew install ghq
export GHQ_ROOT=~/path/to/repos
ghq get https://github.com/Songmu/dotfiles.git
cd "$(ghq root)/github.com/Songmu/dotfiles"
make setup
```

`make setup` checks out the pinned submodules, creates any missing dotfile links,
and calls `make bootstrap`. Bootstrap installs missing packages from
[Brewfile](Brewfile), including mise, with `brew bundle install --no-upgrade`.
It then applies the pinned vim-plug and Molokai repositories and managed
dotfiles through mise. Setup finishes by installing the Zsh plugins declared
in `.zsh/plugins.zsh`.

To create just the initial links, run `./create_link.sh` from the checkout.
It does not require mise and skips existing paths. For ongoing link management,
mise reports conflicts rather than silently replacing regular files or directories.

Git operations against this public repository and its public dependencies use
HTTPS. Set up GitHub authentication separately if you need to push. Before
committing, also configure the SSH signing key expected by `.gitconfig`.

## Migrate an existing setup

Pull the latest repository changes and make sure its submodules are initialized:

```sh
git pull
git submodule update --init --checkout
```

Back up any local Vim state first. Then apply the Brewfile and mise configuration:

```sh
make bootstrap
```

This changes `~/.vim` from a link to the repository directory into a real
directory containing links to Git-tracked Vim files. `manifest = "git"` means
mise links only files in Git's index, matching `git ls-files`; ignored local
state such as `.vim/plugged` is not linked. The same applies to
`~/.config/ghostty`; other files in `~/.config` are linked individually, so
unmanaged files are left alone. mise also manages the top-level dotfile links
and the pinned vim-plug and Molokai repositories.

If Vim plugins or other local state are currently stored in the repository's
ignored `.vim` paths, copy them after bootstrapping. Only do this once
`~/.vim` is a real directory and the destination paths do not already exist:

```sh
if [ -d .vim/plugged ]; then cp -Rp .vim/plugged ~/.vim/plugged; fi
if [ -f .vim/.netrwhist ]; then cp -p .vim/.netrwhist ~/.vim/.netrwhist; fi
```

Alternatively, reinstall Vim plugins with `:PlugInstall`.
Check the result with:

```sh
mise dot status
```

Links left over from older configurations whose source files have been removed
are not automatically adopted by mise. Inspect and remove obsolete broken links
manually; `mise dot apply --prune` only prunes entries mise has recorded.

## Routine updates

Run the maintenance target to update Homebrew packages, check out the pinned
submodules, reapply mise-managed repositories and dotfiles, and update the
declared Zsh plugins:

```sh
make maint
```

`brew upgrade` upgrades installed Homebrew packages, not just packages declared
by this repository. Dependency revisions are pinned in Git: Renovate proposes
updates for Vim and Zsh plugins and the mise-managed repositories, while
Dependabot proposes updates for the zplug submodule. Both wait for new upstream
revisions to age before proposing them (one day for Renovate, Dependabot's
default three days for the submodule). Review those pull requests using the
upstream-diff and provenance guidance in [REVIEW.md](REVIEW.md); after merging an
update, pull the changes and run `make setup` or `make maint` to apply them.
