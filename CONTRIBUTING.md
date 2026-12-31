# Contributing

Thank you for helping. [Contributing to Waldiez projects](governance/CONTRIBUTING.md) has what
holds for all of them: the code of conduct, the contributor agreement and the sign-off. This
page is about this repository. Report a security problem [by email](SECURITY.md), not in an
issue.

Two things are asked of a contribution, both explained there: sign the
[contributor agreement](governance/CLA.md), once, at the link the `license/cla` check gives on
your first pull request; and sign off each commit, with `git commit -s`.

## Set up

You need [uv](https://docs.astral.sh/uv/), [bun](https://bun.sh), GNU make, and
[Node](https://nodejs.org) 24 or newer, which markdownlint and `npm pack` run on. On Windows,
install Git for Windows too: the recipes run in Git's bash wherever `make` is started
(PowerShell, cmd or Git Bash). WSL2 works as well.

```sh
make install-dev   # the Python environment and the frontend's packages
make hooks         # the checks, on each commit
make build         # the editor's pages, the dashboard tab and the notebook view
make dev           # waldiez edit on .local/flows, rebuilt as you change it
make site-dev      # the static page with Vite's dev server: open a flow and edit it
make docs-serve    # the docs site, on :8001
make help          # every target
```

## Where things are

| Where | What |
| --- | --- |
| `waldiez/` | The Python package: the flow format (`flow`), the engine (`engine`), the flow as a wactorz agent (`agent`) and its `export`, the `waldiez` command (`cli`), the editor's server (`edit`), the notebook view (`widget.py`), and the dashboard tab's routes (`ext`). |
| `frontend/` | `@waldiez/react`, and the pages made with it: the editor's, the static one, the dashboard tab and the notebook view. |
| `examples/` | Flows to start from, each with a README and a notebook. |
| `docs/` | The docs site's pages. |
| `tests/`, `e2e/` | The Python tests with the flows and fixtures both sides read, and the journeys through the real thing. |

## Before a pull request

```sh
make fmt
make check         # lint, types, tests and docs, both sides
```

CI also runs the journeys (`make e2e`), tries the packages (`make package-check`) and the image
(`make image-check`), scans for known vulnerabilities, and tests on Windows, on macOS, on each
Python and on the oldest dependencies the package allows.

The Python tests run in a new order each time, so that none leans on another. The seed is in
the first lines of the output: `pytest --randomly-seed=<seed>` runs that order again.

- The checks are strict: every ruff rule, both type checkers' strictest settings, tests over
  every line and branch, at most 600 lines a module. Fix the code rather than relax a rule.
  Where a rule cannot fit, turn off that one on that line, and say why beside it.
- Each Python layer imports only those below it: the format (`waldiez/flow`), the engine, the
  tools, the agent, then the export, the command and the dashboard tab. `make py-imports`
  checks it. The format and the engine never load wactorz.
- The frontend has its own [layers and rules](frontend/README.md).
- `tests/conformance/` holds how a flow must route. A change to routing adds a case there.
- A change a user can see changes `docs/` too, and says what it changed in the
  [changelog](CHANGELOG.md), under `## [Unreleased]`: Added, Changed, Deprecated, Removed, Fixed
  or Security.
- A change to a view, or to how a run starts, is tried as a person would: `make e2e`
  ([what it needs](e2e/README.md)).

Keep a pull request to one change, and give it a title as
[Conventional Commits](https://www.conventionalcommits.org/) has them:
`fix(edit): keep the folder's order`.

An example is a folder in `examples/`: [how to add one](examples/README.md#add-an-example).
After a change to a flow there, `python -m scripts.notebooks` writes its notebook again, and
its walkthrough's steps (`walkthrough/steps.toml`) change with it: `make e2e` builds each
example in the editor from them and fails on any difference.
`tests/test_example_folders.py` runs each on canned replies, and `make try-examples` on a real
model.

## A release

For maintainers. The Python package and `@waldiez/react` are released together, from one tag.

1. Set the version in `waldiez/_version.py`, and as npm writes it in
   `frontend/react/package.json` (`0.8.0a1` is `0.8.0-alpha.1`), and as Python does in
   `frontend/react/src/version.ts`, which the editor writes into the files it saves. In the
   [changelog](CHANGELOG.md), name `## [Unreleased]` after the version and the day
   (`## [0.8.0a1] - 2027-01-31`), start a new empty `## [Unreleased]` above it, and at the end
   give the version its link and move Unreleased's on:
   `[0.8.0a1]: https://github.com/waldiez/waldiez/compare/v0.8.0a0...v0.8.0a1`,
   `[Unreleased]: https://github.com/waldiez/waldiez/compare/v0.8.0a1...dev`.
   `python -m scripts.release v0.8.0a1` says what is missing, or shows the release's notes.
2. Once that is on GitHub, run the `publish` workflow by hand on it: a rehearsal, which does
   everything but publish.
3. Tag that commit `v0.8.0a1` and push the tag. It must be on `main` or `dev`. npm gets a
   pre-release under `next`, and a fix to an older line under that line's own tag
   (`release-0.8`), so `latest` stays the newest. Known vulnerabilities the scans find do not
   stop a release: they are in its log. If a step fails, run the failed jobs again: what is
   already published is left alone.

Neither registry has a token here. Each trusts `.github/workflows/publish.yaml` by its name, with
the environment `npmi` on npm and `pypi` on PyPI.
