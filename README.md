# waldiez

Design multi-agent flows and run them on [wactorz](https://github.com/waldiez/wactorz).

Work in progress (0.8, branch `revive`).

| Where | What |
| --- | --- |
| `waldiez/` | The Python package: the flow format (`flow`), the engine (`engine`), the flow as a wactorz agent (`agent`) and its `export`, the `waldiez` command (`cli`), the editor's server (`edit`), the notebook view (`widget.py`), and the dashboard tab's routes (`ext`). |
| `frontend/` | The canvas and editor: `@waldiez/react`, and its hosts: the static page, the dashboard tab, the editor's page and the notebook view. See its [README](frontend/README.md). |
| `examples/` | Flows to start from, each with a README and a notebook. |
| `docs/` | The docs site's pages. |
| `tests/` | The Python tests, and the example flows and conformance fixtures both sides read. |

```sh
make install-dev   # the Python environment and the frontend's packages
make check         # what CI runs, both sides
make dev           # waldiez edit on .local/flows, its page rebuilt as you change it
make site-dev      # the static site with Vite's dev server: open a flow and edit it
make docs-serve    # the docs site (docs/, the API reference, the schema) on :8001
make help          # every target
```

On Windows, install GNU make and Git for Windows. The recipes run in Git's bash
wherever `make` is started (PowerShell, cmd or Git Bash). WSL2 works too.
