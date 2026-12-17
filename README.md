# dotfiles

## Initial setup

The dotfiles are public, so cloning and bootstrapping their public dependencies
does not require GitHub authentication. Install the Xcode Command Line Tools if
Git and Make are not already available:

```sh
xcode-select --install
```

Clone the repository with its zplug submodule, then create the initial links.
This first linking step does not require mise:

```sh
git clone --recurse-submodules https://github.com/Songmu/dotfiles.git ~/dev/src/github.com/Songmu/dotfiles
cd ~/dev/src/github.com/Songmu/dotfiles
./create_link.sh
```

Install Homebrew if it is not already installed, then run setup:

```sh
make setup
```

`make setup` checks out the pinned submodules, creates any missing dotfile links,
installs mise with Homebrew if needed, and runs the mise bootstrap for the pinned
vim-plug and Molokai repositories and managed dotfiles. It then installs the
Zsh plugins declared in `.zsh/plugins.zsh`.

The initial links make the shell configuration available before mise is
installed. `make setup` repeats the link step safely and hands ongoing link
management to mise. Existing paths are not overwritten by `create_link.sh`;
mise reports conflicts rather than silently replacing regular files or
directories.

Git operations against this public repository and its public dependencies use
HTTPS. Set up GitHub authentication separately if you need to push. Before
committing, also configure the SSH signing key expected by `.gitconfig`.

## Migrate an existing setup

Pull the latest repository changes and make sure its submodules are initialized:

```sh
git pull
git submodule update --init --checkout
```

Back up any local Vim state first. Then apply the mise configuration:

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
ignored `.vim` paths, move them into the new Vim directory after bootstrapping:

```sh
if [ -d .vim/plugged ]; then mv .vim/plugged ~/.vim/; fi
if [ -f .vim/.netrwhist ]; then mv .vim/.netrwhist ~/.vim/; fi
```

Alternatively, omit the move and reinstall Vim plugins with `:PlugInstall`.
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
Dependabot proposes updates for the zplug submodule. Review those pull requests
using the upstream-diff guidance in [REVIEW.md](REVIEW.md); after merging an
update, pull the changes and run `make setup` or `make maint` to apply them.
