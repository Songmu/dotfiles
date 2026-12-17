MISE = "$$(brew --prefix mise)/bin/mise"

# Converge this machine to the declared state. Safe to run repeatedly.
.PHONY: bootstrap
bootstrap:
	brew bundle install --no-upgrade --file=Brewfile
	$(MISE) bootstrap

# Upgrade unpinned packages and tools, then converge again.
.PHONY: upgrade
upgrade:
	brew upgrade
	$(MISE) upgrade
	$(MAKE) bootstrap
