.PHONY: help install-dev hooks lock fmt lint test build docs docs-check docs-serve check md-lint \
	lint-ci tool-image \
	py-fmt py-lint py-lines py-imports py-typecheck py-test py-check \
	e2e-setup e2e try-examples export-examples package package-check image image-check image-scan deps-scan \
	js-install js-fmt js-lint js-test js-build js-check dev py-dev edit-build site-dev

# ── Windows ───────────────────────────────────────────────────────────────────
# The recipes are POSIX shell (find, awk, sed, &&). GNU make picks a POSIX shell
# on Windows only when sh.exe is on PATH, as inside Git Bash; from PowerShell or
# cmd it falls back to cmd.exe and the recipes break. So, as in wactorz, point
# SHELL at Git for Windows' bash when it is where the installer puts it (the `*`
# stands for the space in "Program Files": $(wildcard) splits on spaces). Not
# found there, make is left to find sh.exe on PATH, as it does in Git Bash.
ifeq ($(OS),Windows_NT)
  ifneq ($(wildcard C:/Program*Files/Git/bin/bash.exe),)
    GIT_ROOT := C:/Program Files/Git
  else ifneq ($(wildcard C:/Program*Files*(x86)/Git/bin/bash.exe),)
    GIT_ROOT := C:/Program Files (x86)/Git
  endif
  ifneq ($(GIT_ROOT),)
    SHELL := $(GIT_ROOT)/bin/bash.exe
    .SHELLFLAGS := -c
    # A recipe line with no shell syntax is run without SHELL, against the
    # Windows PATH: put Git's tools (find, awk, sed) there too.
    export PATH := $(GIT_ROOT)/usr/bin;$(GIT_ROOT)/bin;$(PATH)
  endif
  # A Windows venv keeps its programs in Scripts/, not bin/.
  VENV_BIN ?= .venv/Scripts
else
  VENV_BIN ?= .venv/bin
endif

PY ?= $(VENV_BIN)/python
# The frontend is a bun workspace in frontend/ (the library, the page, the dashboard tab).
BUN ?= bun --cwd=frontend
# The most lines a module may have, tests too; ESLint's `max-lines` holds the frontend to it.
MAX_LINES ?= 600
# The examples' own tools: code beside a flow, checked as the rest is.
EXAMPLE_TOOLS := $(wildcard examples/*/*.py)
# What ruff reads, as the commit hook does.
PY_LINTED := waldiez tests scripts e2e docs/screenshots.py $(EXAMPLE_TOOLS)
# `make dev`: the folder `waldiez edit` opens (gitignored, seeded with the example flows,
# so a Save never touches the tests'), its port, and the system model's provider if not
# wactorz's LLM_PROVIDER (e.g. LLM=fake, LLM=ollama MODEL=qwen2.5:7b).
DEV_FLOWS ?= .local/flows
DEV_PORT ?= 8765
LLM ?=
MODEL ?=
# `make try-examples`: which (all when empty), and the most it may spend.
EXAMPLES ?=
MOST_USD ?= 5
# `make image`: what builds and runs it, and its name.
CONTAINERS ?= docker
IMAGE ?= waldiez:local
EDIT_PAGE := waldiez/edit/static/index.html

help:
	@echo "install-dev   .venv from uv.lock with the dev extras, and the frontend's packages"
	@echo "dev           waldiez edit on DEV_FLOWS, its page rebuilt on every change (reload to see it)"
	@echo "py-dev        waldiez edit on DEV_FLOWS (:$(DEV_PORT)), its page built once if not yet"
	@echo "site-dev      the static site (frontend/site) with Vite's dev server: open a flow and edit it"
	@echo "hooks         install the git commit hook (prek)"
	@echo "lock          update uv.lock after changing Python dependencies"
	@echo ""
	@echo "fmt           format everything (py-fmt, js-fmt)"
	@echo "lint          lint and type-check everything (py-lint, py-typecheck, js-lint)"
	@echo "test          every test (py-test, js-test)"
	@echo "build         build the frontend: the library, the pages, the tab and the notebook view"
	@echo "docs          the docs site into site/: the guide (docs/), the API reference, the schema"
	@echo "docs-check    build the docs site and keep nothing; fails on any problem"
	@echo "docs-serve    build the docs site and serve it on :8001"
	@echo "md-lint       lint the Markdown (markdownlint-cli2, from the frontend's packages)"
	@echo "check         most of what CI runs: py-check, js-check, md-lint and docs-check"
	@echo "e2e-setup     what e2e needs, once: its extra, and a browser"
	@echo "e2e           what a person does with waldiez, on the real thing (e2e/README.md)"
	@echo "try-examples  every example on a real model, judged: it costs (EXAMPLES=, LLM=, MODEL=, ENGINE=, MOST_USD=)"
	@echo "export-examples  every example as code, into its exported/<engine>/, which git ignores (EXAMPLES=, ENGINE=)"
	@echo "package       what a release uploads, into dist/; package-check installs and tries it"
	@echo "image         the container image (CONTAINERS=docker|podman, IMAGE=); image-check tries it too, image-scan"
	@echo "              looks it up for known vulnerabilities (trivy)"
	@echo "deps-scan     the lock files (uv.lock, frontend/bun.lock) looked up for known vulnerabilities (trivy)"
	@echo "lint-ci       the workflows (zizmor), the Containerfile (hadolint) and the committed tree's secrets (gitleaks), with docker"
	@echo "tool-image    print a CI tool's pinned image, NAME=zizmor|trivy|hadolint|gitleaks (ci/tools/Dockerfile)"
	@echo ""
	@echo "py-*          the Python side alone: fmt, lint, typecheck, test, check"
	@echo "js-*          the frontend alone: install, fmt, lint, test, build, check"

install-dev: js-install
	uv sync --locked --extra dev --extra all

hooks:
	$(VENV_BIN)/prek install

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
# The docker calls name paths inside the containers (`-w /src`); Git Bash on Windows
# would rewrite them into Windows paths first. This keeps them as written.
lint-ci: export MSYS_NO_PATHCONV := 1
lint-ci: export MSYS2_ARG_CONV_EXCL := *
lint-ci:
	docker run --rm -v "$(CURDIR):/src:ro" -w /src $(if $(GH_TOKEN),-e GH_TOKEN,) \
		$(call tool-image,zizmor) $(if $(GH_TOKEN),,--offline) .
	docker run --rm -i $(call tool-image,hadolint) < Containerfile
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
	$(PY) -m ruff format $(PY_LINTED)
	$(PY) -m ruff check --fix $(PY_LINTED)

py-lint: py-lines py-imports
	$(PY) -m ruff format --check $(PY_LINTED)
	$(PY) -m ruff check $(PY_LINTED)

# A module past MAX_LINES is doing more than one job; split it.
py-lines:
	@find waldiez tests scripts e2e -name '*.py' -exec awk -v max=$(MAX_LINES) \
		'FNR > max { print FILENAME ": more than " max " lines; split it"; bad = 1; nextfile } \
		END { exit bad }' {} +

# The layers in pyproject.toml's [tool.importlinter]: none imports a layer above it.
py-imports:
	$(VENV_BIN)/lint-imports

py-typecheck:
	$(PY) -m basedpyright
	$(VENV_BIN)/pyrefly check

py-test:
	$(PY) -m pytest

py-check: py-lint py-typecheck py-test
	uv lock --check

# ── end to end ────────────────────────────────────────────────────────────────
# Not part of `check`: they take a browser, a broker and a minute.

e2e-setup:
	uv sync --locked --extra dev --extra all --extra e2e
	$(PY) -m playwright install chromium

e2e: js-build
	$(PY) -m pytest -c e2e/pytest.ini --rootdir . e2e/journeys

# What a release uploads, into dist/; `package-check` installs and tries it.
package: js-build
	rm -rf dist
	mkdir -p dist
	uv export --quiet --locked --only-group build --output-file dist/build.txt
	uv build --quiet --build-constraints dist/build.txt --require-hashes --out-dir dist/python
	rm dist/build.txt
	mkdir -p dist/npm
	cd frontend/react && npm pack --silent --pack-destination ../../dist/npm

# Not e2e/conftest.py: the packages' checks take no browser, so no `e2e` extra.
package-check: package
	$(PY) -m pytest -c e2e/pytest.ini --rootdir . --noconftest e2e/package

# With docker or podman (CONTAINERS=podman); `image-check` goes through what people do with it.
image:
	$(CONTAINERS) build -f Containerfile -t $(IMAGE) .

image-check: image
	CONTAINERS=$(CONTAINERS) IMAGE=$(IMAGE) \
		$(PY) -m pytest -c e2e/pytest.ini --rootdir . e2e/image

# Known vulnerabilities in IMAGE, as docker holds it, that an update would fix.
image-scan:
	docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v waldiez-trivy:/root/.cache \
		-v "$(CURDIR)/.trivyignore.yaml:/trivyignore.yaml:ro" \
		$(call tool-image,trivy) image --quiet --scanners vuln --severity CRITICAL,HIGH \
		--ignore-unfixed --ignorefile /trivyignore.yaml --exit-code 1 $(IMAGE)

# Known vulnerabilities in the locked packages, Python's and the frontend's, that an update would
# fix. Dependabot alerts cover only the default branch: this covers the branch it runs on.
deps-scan: export MSYS_NO_PATHCONV := 1
deps-scan: export MSYS2_ARG_CONV_EXCL := *
deps-scan:
	docker run --rm -v waldiez-trivy:/root/.cache -w /src \
		-v "$(CURDIR)/uv.lock:/src/uv.lock:ro" -v "$(CURDIR)/frontend/bun.lock:/src/frontend/bun.lock:ro" \
		-v "$(CURDIR)/.trivyignore.yaml:/trivyignore.yaml:ro" \
		$(call tool-image,trivy) fs --quiet --scanners vuln --severity CRITICAL,HIGH \
		--ignore-unfixed --ignorefile /trivyignore.yaml --exit-code 1 .

# On the settings file's model, or LLM= and MODEL=; EXAMPLES= names some instead of all;
# ENGINE=ag2 runs them on AG2, ENGINE=langgraph on LangGraph.
try-examples:
	$(PY) -m e2e.try_examples $(EXAMPLES) --most-usd $(MOST_USD) \
		$(if $(LLM),--llm $(LLM)) $(if $(MODEL),--model $(MODEL)) $(if $(ENGINE),--engine $(ENGINE))

# Each example as code, for every engine or ENGINE= alone, all of them or those EXAMPLES= names.
# What was there is written over. One that asks wactorz agents is code on wactorz only.
export-examples:
	@for name in $(if $(EXAMPLES),$(EXAMPLES),$(notdir $(patsubst %/,%,$(wildcard examples/*/)))); do \
		for engine in $(if $(ENGINE),$(ENGINE),wactorz ag2 langgraph); do \
			flow=examples/$$name/$$name.waldiez; out=examples/$$name/exported/$$engine; \
			if [ $$engine != wactorz ] && grep -Eqs '"kind": *"agent"' $$flow; then \
				echo "$$name: not for $$engine, it asks wactorz agents"; continue; \
			fi; \
			$(VENV_BIN)/waldiez export $$flow --engine $$engine -o $$out --force >/dev/null || exit 1; \
			echo "$$out"; \
		done; \
	done

# ── frontend ──────────────────────────────────────────────────────────────────

js-install:
	$(BUN) install --frozen-lockfile

# ── dev ───────────────────────────────────────────────────────────────────────
# `waldiez edit` serves its page from the package as it is shipped, so in dev the page
# is rebuilt into it on every change (the library too) rather than served by Vite's dev
# server: one origin, the token and the run socket as they are for a user. Reload the
# page to see a change; restart for a change to the Python side. Ctrl+C stops both.

dev: edit-build $(DEV_FLOWS)
	@bun --cwd=frontend/edit run build --watch --logLevel warn & watching=$$!; \
	trap 'kill $$watching 2>/dev/null' EXIT INT TERM; \
	$(MAKE) --no-print-directory py-dev

py-dev: $(EDIT_PAGE) $(DEV_FLOWS)
	$(VENV_BIN)/waldiez edit $(DEV_FLOWS) --port $(DEV_PORT) --no-browser \
		$(if $(LLM),--llm $(LLM)) $(if $(MODEL),--model $(MODEL))

# The editor's page alone (`make build` builds it with the rest).
edit-build:
	bun --cwd=frontend/edit run build

$(EDIT_PAGE):
	bun --cwd=frontend/edit run build

$(DEV_FLOWS):
	mkdir -p $@
	cp tests/flows/*.waldiez $@/

# The static site's dev server, without leaving the repository's root: Ctrl+C stops it.
site-dev:
	bun --cwd=frontend/site run dev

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
