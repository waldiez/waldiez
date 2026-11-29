.PHONY: help install-dev hooks lock fmt lint test build docs check md-lint \
	py-fmt py-lint py-lines py-imports py-typecheck py-test py-check \
	js-install js-fmt js-lint js-test js-build js-check

PY ?= .venv/bin/python
# The frontend is a bun workspace in frontend/ (the library, the page, the dashboard tab).
BUN ?= bun --cwd=frontend
# The most lines a module may have, tests too; ESLint's `max-lines` holds the frontend to it.
MAX_LINES ?= 600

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
	@echo "md-lint       lint the Markdown (markdownlint-cli2, from the frontend's packages)"
	@echo "check         what CI runs: py-check, js-check and md-lint"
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
lint: py-lint py-typecheck js-lint md-lint
test: py-test js-test
build: js-build
check: py-check js-check md-lint

md-lint:
	frontend/node_modules/.bin/markdownlint-cli2

docs:
	$(BUN) run docs

# ── Python ────────────────────────────────────────────────────────────────────

py-fmt:
	$(PY) -m ruff format waldiez tests
	$(PY) -m ruff check --fix waldiez tests

py-lint: py-lines py-imports
	$(PY) -m ruff format --check waldiez tests
	$(PY) -m ruff check waldiez tests

# A module past MAX_LINES is doing more than one job; split it.
py-lines:
	@find waldiez tests -name '*.py' -exec awk -v max=$(MAX_LINES) \
		'FNR > max { print FILENAME ": more than " max " lines; split it"; bad = 1; nextfile } \
		END { exit bad }' {} +

# The layers in pyproject.toml's [tool.importlinter]: none imports a layer above it.
py-imports:
	.venv/bin/lint-imports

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
