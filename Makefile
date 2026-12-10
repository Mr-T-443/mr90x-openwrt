SHELL := /bin/bash
TAG ?= v25.12.6
RELEASE_DIR ?= releases/$(TAG)

.PHONY: run debug release kill download install uninstall test clean audit
run release:
	./scripts/build.sh "$(TAG)"

debug:
	CONFIG_ONLY=1 ./scripts/build.sh "$(TAG)"

download:
	./scripts/check-openwrt-release.sh --tag "$(TAG)"

test:
	./tests/check.sh

audit:
	./scripts/audit.sh "$(RELEASE_DIR)"

clean:
	rm -rf -- .openwrt-build releases

kill install uninstall:
	@echo 'Use GitHub Actions to cancel CI and the router web or CLI sysupgrade interface for firmware management.' >&2
	@exit 2
