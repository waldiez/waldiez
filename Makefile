.PHONY: help install-dev hooks lock fmt lint test build docs check \
	py-fmt py-lint py-typecheck py-test py-check \
	js-install js-fmt js-lint js-test js-build js-check

PY ?= .venv/bin/python
# The frontend is a bun workspace in frontend/ (the library, the page, the dashboard tab).
BUN ?= bun --cwd=frontend

help:
	@echo "install-dev   .venv from uv.lock with the dev extras, and the frontend's packages"
	@echo "hooks         install the git commit hook (prek)"
	@echo "lock          update uv.lock after changing Python dependencies"
	@echo ""
	@echo "fmt           format everything (py-fmt, js-fmt)"
	@echo "lint          lint and type-check everything (py-lint, py-typecheck, js-lint)"
	@echo "test          every test (py-test, js-test)"
	@echo "build         build the frontend: the library, the page, and the tab into waldiez/ext"
	@echo "docs          the library's API reference, into frontend/react/docs"
	@echo "check         what CI runs: py-check and js-check"
	@echo ""
	@echo "py-*          the Python side alone: fmt, lint, typecheck, test, check"
	@echo "js-*          the frontend alone: install, fmt, lint, test, build, check"

install-dev: js-install
	uv sync --locked --extra dev

hooks:
	.venv/bin/prek install

lock:
	uv lock

fmt: py-fmt js-fmt
lint: py-lint py-typecheck js-lint
test: py-test js-test
build: js-build
check: py-check js-check

docs:
	$(BUN) run docs

# ── Python ────────────────────────────────────────────────────────────────────

py-fmt:
	$(PY) -m ruff format waldiez tests
	$(PY) -m ruff check --fix waldiez tests

py-lint:
	$(PY) -m ruff format --check waldiez tests
	$(PY) -m ruff check waldiez tests

py-typecheck:
	$(PY) -m basedpyright
	.venv/bin/pyrefly check

py-test:
	$(PY) -m pytest -q

py-check: py-lint py-typecheck py-test
	uv lock --check

# ── frontend ──────────────────────────────────────────────────────────────────

js-install:
	$(BUN) install --frozen-lockfile

js-fmt:
	$(BUN) run fmt

js-lint:
	$(BUN) run lint

js-test:
	$(BUN) run test

js-build:
	$(BUN) run build

js-check:
	$(BUN) run check
