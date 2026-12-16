setup:
	git submodule init && git submodule update
	./mainte.sh
	./create_link.sh
	$(MAKE) bootstrap

maint:
	brew upgrade
	./mainte.sh
	zplug update

.PHONY: bootstrap
bootstrap:
	brew list --versions mise >/dev/null || brew install mise
	prefix=$$(brew --prefix mise) && "$$prefix/bin/mise" bootstrap --only repos,dotfiles
