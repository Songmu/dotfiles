#!/bin/sh
# Link dotfiles into $HOME without requiring mise. `make bootstrap` manages
# the same links afterwards through the [dotfiles] section of mise.toml.
set -eu
cd "$(dirname "$0")"
repo=$PWD

link() {
    src="$repo/$1"
    dest="$HOME/$1"
    if [ -L "$dest" ] && [ "$(readlink "$dest")" = "$src" ]; then
        return
    fi
    if [ -e "$dest" ] || [ -L "$dest" ]; then
        echo "skip: $dest already exists" >&2
        return
    fi
    mkdir -p "$(dirname "$dest")"
    ln -s "$src" "$dest"
}

for dotfile in .?*; do
    case $dotfile in
    ..|.git|.github|.agents|.gitmodules|.gitignore|.config|.vim) ;;
    *) link "$dotfile" ;;
    esac
done

# Link files one by one so that these directories in $HOME can also hold
# files that are not managed here.
git ls-files .config .vim | while read -r file; do
    link "$file"
done
