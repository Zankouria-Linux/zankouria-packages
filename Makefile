SHELL := /bin/bash

.PHONY: test test-coverage validate validate-pacman

test:
	python3 -m unittest discover -s tests/unit -v

test-coverage:
	python3 -m coverage run --source=packages/tools/zankouria-cli/zankourialib -m unittest discover -s tests/unit
	python3 -m coverage report -m

validate-pacman:
	@set -euo pipefail; \
	for cfg in tests/ci/fixtures/pacman/upstream.conf tests/ci/fixtures/pacman/zankouria.conf; do \
		echo "== pacman.conf policy: $$cfg"; \
		python3 -I .github/workflows/scripts/clean_chroot_contract.py validate-pacman-conf \
			--pacman-conf "$$cfg" \
			--snapshot-dir tests/ci/fixtures/pacman/snapshot \
			--checksums tests/ci/fixtures/pacman/snapshot/checksums.sha256; \
	done

validate: validate-pacman
	@set -euo pipefail; \
	while IFS= read -r pkgbuild; do \
		echo "== $$pkgbuild"; \
		( cd "$$(dirname "$$pkgbuild")" && makepkg --printsrcinfo >/dev/null ); \
	done < <(find packages -name PKGBUILD | sort)
