setup:
	git submodule init && git submodule update
	./create_link.sh
	$(MAKE) bootstrap

maint:
	brew upgrade
	$(MAKE) bootstrap
	zplug update

.PHONY: bootstrap
bootstrap:
	brew list --versions mise >/dev/null || brew install mise
	prefix=$$(brew --prefix mise) && "$$prefix/bin/mise" bootstrap --only repos,dotfiles
