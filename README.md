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
make
```

`make` (the `bootstrap` target) brings the machine to the state declared in this
repository and is safe to run repeatedly. It installs missing packages from
[Brewfile](Brewfile), including mise, with `brew bundle install --no-upgrade`,
then runs `mise bootstrap`. mise applies the pinned vim-plug and Molokai
repositories and the dotfile links, installs tools from the linked
[global mise config](.config/mise/config.toml), then runs the `bootstrap` task in
[`mise.toml`](mise.toml), which checks out the zplug submodule and syncs the Zsh
and Vim plugins to their pinned commits. mise reports conflicts rather than
silently replacing existing regular files or directories.

Git operations against this public repository and its public dependencies use
HTTPS. Set up GitHub authentication separately if you need to push. Before
committing, also configure the SSH signing key expected by `.gitconfig`.

## Migrate an existing setup

Pull the latest repository changes and make sure its submodules are initialized:

```sh
git pull
git submodule update --init --checkout
```

Back up any local Vim state first. If `~/.config/mise/config.toml` is already
a regular file, move it out of the way before running `make` so mise can
link the repository's version. Keep any machine-specific settings in
`~/.config/mise/config.local.toml`.

Then apply the Brewfile and mise configuration:

```sh
make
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

Run `make` at any time to reapply the declared state; it does not upgrade
anything that is already installed. To upgrade packages and tools, run:

```sh
make upgrade
```

This runs `brew upgrade` and `mise upgrade`, then `make` again. `brew upgrade`
upgrades installed Homebrew packages, not just packages declared by this
repository. Global mise tools use `latest`; pin a version in a project's
`mise.toml` when it needs to match CI or be reproducible.

Vim and Zsh dependency revisions are pinned in Git: Renovate proposes
updates for Vim and Zsh plugins and the mise-managed repositories, while
Dependabot proposes updates for the zplug submodule. Both wait for new upstream
revisions to age before proposing them (one day for Renovate, Dependabot's
default three days for the submodule). Review those pull requests using the
upstream-diff and provenance guidance in [REVIEW.md](REVIEW.md); after merging an
update, pull the changes and run `make` to apply them.
