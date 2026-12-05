.PHONY: help install-dev hooks lock fmt lint test build docs docs-check docs-serve check md-lint \
	lint-ci tool-image \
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
	@echo "docs          the docs site into site/: the guide (docs/), the API reference, the schema"
	@echo "docs-check    build the docs site and keep nothing; fails on any problem"
	@echo "docs-serve    build the docs site and serve it on :8001"
	@echo "md-lint       lint the Markdown (markdownlint-cli2, from the frontend's packages)"
	@echo "check         what CI runs: py-check, js-check, md-lint and docs-check"
	@echo "lint-ci       the workflows (zizmor) and the committed tree's secrets (gitleaks), with docker"
	@echo "tool-image    print a CI tool's pinned image, NAME=zizmor|gitleaks (ci/tools/Dockerfile)"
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
check: py-check js-check md-lint docs-check

md-lint:
	frontend/node_modules/.bin/markdownlint-cli2

# ── CI's own lint ─────────────────────────────────────────────────────────────

# The pinned image of a CI tool, read from its FROM line in ci/tools/Dockerfile.
tool-image = $(shell sed -n 's/^FROM \(.*\) AS $(1)$$/\1/p' ci/tools/Dockerfile)

# Online when GH_TOKEN is set, as in CI: zizmor then also checks that each pinned
# sha belongs to its action and that no pinned release has an advisory. gitleaks
# scans the committed tree, handed over as an archive: a local .env or state
# folder is never read, and the history is left to the commit hook, which scans
# each commit as it is made; this catches one made without the hook.
lint-ci:
	docker run --rm -v "$(CURDIR):/src:ro" -w /src $(if $(GH_TOKEN),-e GH_TOKEN,) \
		$(call tool-image,zizmor) $(if $(GH_TOKEN),,--offline) .
	git archive HEAD | docker run --rm -i --entrypoint sh $(call tool-image,gitleaks) -c \
		'mkdir /tmp/src && tar -x -C /tmp/src && cd /tmp/src && gitleaks dir . --no-banner --redact'

tool-image:
	@echo "$(call tool-image,$(NAME))"

# The site's builder is scripts/docs (`python -m scripts.docs --help`).
docs:
	$(PY) -m scripts.docs

docs-check:
	$(PY) -m scripts.docs --check

docs-serve:
	$(PY) -m scripts.docs --serve

# ── Python ────────────────────────────────────────────────────────────────────

py-fmt:
	$(PY) -m ruff format waldiez tests scripts
	$(PY) -m ruff check --fix waldiez tests scripts

py-lint: py-lines py-imports
	$(PY) -m ruff format --check waldiez tests scripts
	$(PY) -m ruff check waldiez tests scripts

# A module past MAX_LINES is doing more than one job; split it.
py-lines:
	@find waldiez tests scripts -name '*.py' -exec awk -v max=$(MAX_LINES) \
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
