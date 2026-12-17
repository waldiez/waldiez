# Changelog

What changes for people who use Waldiez. The Python package and `@waldiez/react` share one
version: npm writes `0.8.0a0` as `0.8.0-alpha.0`. Releases up to 0.7.1 are in
[0.7's changelog](https://github.com/waldiez/waldiez/blob/v0.7.1/CHANGELOG.md).

## 0.8.0a0 (not released yet)

Waldiez 0.8 is written anew. Flows now run on [wactorz](https://github.com/waldiez/wactorz)
instead of AG2, from the file itself, with no Python generated first.

### Coming from 0.7

**Flows made with 0.7 do not open in 0.8**, and nothing converts them. Opening one says so and
changes nothing in it. Keep 0.7 for the flows you have, and rebuild in 0.8 those you want to take
further; the [examples](examples/README.md) include many of 0.7's, rebuilt.

To stay on 0.7, ask for it by name. It keeps working as it did:

```sh
pip install "waldiez<0.8"
npm install @waldiez/react@0.7
```

| In 0.7 | In 0.8 |
| --- | --- |
| `waldiez run --file flow.waldiez` | `waldiez run flow.waldiez` |
| `waldiez convert` to `.py` | `waldiez export --engine ag2` |
| `waldiez convert` to `.ipynb` | `waldiez.start("flow.waldiez")` in a notebook of yours |
| `waldiez check` | `waldiez validate` |
| Waldiez Studio, `waldiez[studio]` | `waldiez edit` |
| `waldiez[jupyter]` and the VS Code extension | not ported yet: they need 0.7 |
| `WaldiezRunner`, `WaldiezExporter` | `waldiez.start`, and `waldiez export` |
| the `Waldiez` component and its stylesheet | `Editor` and `FlowView`, which style themselves |
| Python 3.10 | Python 3.11 or newer |

Code execution by an agent and the RAG agent have no counterpart in 0.8. A tool of your own can do
either: the [currency chart](examples/currency-chart/) runs code a model wrote, in a container.

### What is there

- **`waldiez edit`**: the editor for a folder of flows, which also runs them, live or step by step.
- **`waldiez run`**: a flow in the terminal, with a person's questions asked there. `--llm fake`
  needs no model or key.
- **AG2, again, as an engine**: `waldiez run --engine ag2` (or `"engine": "ag2"` in the flow) runs
  a conversation on AG2's own workflow, with `pip install "waldiez[ag2]"`, here or on wactorz:
  [On AG2](docs/running.md#on-ag2).
- **LangGraph as an engine**: `--engine langgraph` (or `"engine": "langgraph"`) runs each
  conversation as a LangGraph `StateGraph`, with `pip install "waldiez[langgraph]"`; its runs are
  stepped and resumed as on the native engine:
  [On LangGraph](docs/running.md#on-langgraph).
- **`waldiez export`**: a flow as Python code that runs without waldiez, its agents and routing
  there to change, on wactorz, AG2 (`--engine ag2`) or LangGraph (`--engine langgraph`):
  [As code](docs/running.md#as-code-export).
- **Notebooks**: `waldiez.start` draws a run in the cell as it goes.
- **wactorz**: a flow exported with `--agent` is an agent that takes its input from a topic,
  a schedule or another agent. The dashboard gets a tab that draws its flows and their runs.
- **The file**: plain JSON with a published [schema](waldiez/flow/schema), checked before
  anything runs. `waldiez validate` says what is wrong, and where.
- **Tools**: Python functions, MCP servers, and those registered by a package.
- **A container image** to build, for docker and podman: [In a container](docs/containers.md).
