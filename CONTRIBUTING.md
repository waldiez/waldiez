# Contributing

Thank you for helping. [Contributing to Waldiez projects](governance/CONTRIBUTING.md) has what
holds for all of them: the code of conduct, the contributor agreement and the sign-off. This
page is about this repository. Report a security problem [by email](SECURITY.md), not in an
issue.

## Set up

You need [uv](https://docs.astral.sh/uv/), [bun](https://bun.sh) and GNU make. On Windows,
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
make check         # what CI runs: lint, types, tests and docs, both sides
```

- The checks are strict: every ruff rule, both type checkers' strictest settings, tests over
  every line and branch, at most 600 lines a module. Fix the code rather than relax a rule.
  Where a rule cannot fit, turn off that one on that line, and say why beside it.
- Each Python layer imports only those below it: the format (`waldiez/flow`), the engine, the
  tools, the agent, then the export, the command and the dashboard tab. `make py-imports`
  checks it. The format and the engine never load wactorz.
- The frontend has its own [layers and rules](frontend/README.md).
- `tests/conformance/` holds how a flow must route. A change to routing adds a case there.
- A change a user can see changes `docs/` too.
- A change to a view, or to how a run starts, is tried as a person would: `make e2e`
  ([what it needs](e2e/README.md)).

Keep a pull request to one change, and give it a title as
[Conventional Commits](https://www.conventionalcommits.org/) has them:
`fix(edit): keep the folder's order`.

An example is a folder in `examples/`, with its flow, a README, a notebook, and its tools if it
has any. `tests/test_example_folders.py` runs each on canned replies, and `make try-examples`
on a real model.
