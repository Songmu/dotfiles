setup:
	git submodule update --init --checkout
	./create_link.sh
	$(MAKE) bootstrap
	ZPLUG_LOADFILE="$${ZPLUG_LOADFILE:-$$HOME/.zsh/plugins.zsh}" zsh -c 'source "$$HOME/.zplug/init.zsh"; zplug install'

maint:
	brew upgrade
	git submodule update --init --checkout
	$(MAKE) bootstrap
	ZPLUG_LOADFILE="$${ZPLUG_LOADFILE:-$$HOME/.zsh/plugins.zsh}" zsh -c 'source "$$HOME/.zplug/init.zsh"; zplug update'

.PHONY: bootstrap
bootstrap:
	brew list --versions mise >/dev/null || brew install mise
	prefix=$$(brew --prefix mise) && "$$prefix/bin/mise" bootstrap --only repos,dotfiles
