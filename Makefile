.PHONY: help install-dev hooks lock lint fmt typecheck test check

PY ?= .venv/bin/python

help:
	@echo "install-dev  .venv from uv.lock, with the dev extras"
	@echo "hooks        install the git commit hook (prek)"
	@echo "lock         update uv.lock after changing dependencies"
	@echo "fmt          format with ruff"
	@echo "lint         ruff format --check + ruff check"
	@echo "typecheck    basedpyright + pyrefly"
	@echo "test         pytest"
	@echo "check        lint + typecheck + test (what CI runs)"

install-dev:
	uv sync --locked --extra dev

hooks:
	.venv/bin/prek install

lock:
	uv lock

fmt:
	$(PY) -m ruff format waldiez tests
	$(PY) -m ruff check --fix waldiez tests

lint:
	$(PY) -m ruff format --check waldiez tests
	$(PY) -m ruff check waldiez tests

typecheck:
	$(PY) -m basedpyright
	.venv/bin/pyrefly check

test:
	$(PY) -m pytest -q

check: lint typecheck test
	uv lock --check
