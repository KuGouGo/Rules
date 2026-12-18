SHELL := /usr/bin/env bash
REQUIRE_SHELLCHECK ?= 0
REQUIRE_PYTHON_LINT ?= 0

SHELL_SCRIPTS := $(shell find scripts -type f -name '*.sh' | sort)
PYTHON_TOOLS := $(shell find scripts -type f -name '*.py' | sort)

.PHONY: help check-runtime dev-tools lint lint-shell lint-python lint-python-static lint-config lint-rules test test-python validate build-custom-rules build-custom-rules-text clean

help:
	@echo "Available targets:"
	@echo "  make check-runtime     Verify the supported Bash and Python runtimes"
	@echo "  make dev-tools         Install pinned ruff and mypy into .venv"
	@echo "  make lint              Run shell, Python, and custom rule lint checks"
	@echo "  make test              Run all repository test scripts (includes the Python suite)"
	@echo "  make test-python       Run only the Python unit test suite"
	@echo "  make validate          Run lint and tests"
	@echo "  make build-custom-rules      Build custom rules and binary artifacts (Linux and macOS)"
	@echo "  make build-custom-rules-text Build custom text artifacts without downloading binary compilers"
	@echo "  make clean             Remove generated artifacts and temporary files"

check-runtime:
	@./scripts/commands/check-runtime.sh

dev-tools:
	python3 -m venv .venv
	.venv/bin/python -m pip install -q --upgrade 'pip>=25.1'
	.venv/bin/python -m pip install -q --group dev

lint: check-runtime lint-shell lint-python lint-python-static lint-config lint-rules

lint-shell:
	@for f in $(SHELL_SCRIPTS); do bash -n "$$f" || exit 1; done
	@failed=0; \
	for script in scripts/commands/*.sh scripts/tests/*.sh; do \
		if [ ! -x "$$script" ]; then \
			echo "script is not executable (run chmod +x): $$script" >&2; \
			failed=1; \
		fi; \
	done; \
	exit $$failed
	@if command -v shellcheck >/dev/null 2>&1; then \
		shellcheck $(SHELL_SCRIPTS); \
	elif [ "$(REQUIRE_SHELLCHECK)" = "1" ]; then \
		echo "shellcheck not found"; \
		exit 1; \
	else \
		echo "shellcheck not found, skipping local shell lint"; \
	fi

lint-python:
	python3 -m py_compile $(PYTHON_TOOLS)
	python3 scripts/tools/lint-python-compat.py

lint-python-static:
	@ruff="$$(command -v .venv/bin/ruff || command -v ruff || true)"; \
	mypy="$$(command -v .venv/bin/mypy || command -v mypy || true)"; \
	if [ -z "$$ruff" ] || [ -z "$$mypy" ]; then \
		if [ "$(REQUIRE_PYTHON_LINT)" = "1" ]; then echo "ruff/mypy not found (run make dev-tools)" >&2; exit 1; fi; \
		echo "ruff/mypy not found, skipping static Python lint (run make dev-tools)"; exit 0; \
	fi; \
	"$$ruff" check && "$$mypy"

lint-config:
	python3 scripts/tools/lint-config.py

lint-rules:
	./scripts/commands/lint-custom-rules.sh

test: check-runtime
	./scripts/tests/run.sh

test-python:
	python3 -m unittest discover -s scripts/tests/python -t scripts/tests/python

validate: lint test

build-custom-rules:
	./scripts/commands/build-custom-rules.sh

build-custom-rules-text:
	RULES_BUILD_CUSTOM_TEXT_ONLY=1 ./scripts/commands/build-custom-rules.sh

clean:
	./scripts/commands/clean.sh
