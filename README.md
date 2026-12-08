# waldiez

Design multi-agent flows and run them on [wactorz](https://github.com/waldiez/wactorz).

Work in progress (0.8, branch `revive`).

| Where | What |
| --- | --- |
| `waldiez/` | The Python package: the flow format (`flow`), the engine (`engine`), the flow as a wactorz agent (`agent`), and the dashboard tab's route (`ext`). |
| `frontend/` | The canvas: `@waldiez/react`, the static page, and the dashboard tab. See its [README](frontend/README.md). |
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
