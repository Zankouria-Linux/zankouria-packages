SHELL := /bin/bash

.PHONY: test test-coverage validate

test:
	python3 -m unittest discover -s tests/unit -v

test-coverage:
	python3 -m coverage run --source=packages/tools/zankouria-cli/zankourialib -m unittest discover -s tests/unit
	python3 -m coverage report -m

validate:
	@set -euo pipefail; \
	while IFS= read -r pkgbuild; do \
		echo "== $$pkgbuild"; \
		( cd "$$(dirname "$$pkgbuild")" && makepkg --printsrcinfo >/dev/null ); \
	done < <(find packages -name PKGBUILD | sort)
