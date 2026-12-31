# Changelog

What changes for people who use Waldiez, kept as
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) says. The Python package and
`@waldiez/react` share one version, written as Python writes it
([PEP 440](https://peps.python.org/pep-0440/)): npm writes `0.8.0a0` as `0.8.0-alpha.0`.
Releases up to 0.7.1 are in
[0.7's changelog](https://github.com/waldiez/waldiez/blob/v0.7.1/CHANGELOG.md).

## [Unreleased]

Waldiez 0.8 is written anew. Flows now run on the engine of
[wactorz](https://github.com/waldiez/wactorz) instead of AG2, from the file itself, with no
Python generated first: in the terminal, in a notebook, or on wactorz as an agent.

### Added

- **`waldiez edit`**: the editor for a folder of flows, which also runs them, live or step by step.
- **Twenty [examples](examples/README.md)**, each with its flow, a notebook, and how to build it
  in the editor step by step, with pictures, checked to build exactly the example. The guide's
  [Learn by building](docs/editor.md#learn-by-building) takes them in order.
- **`waldiez run`**: a flow in the terminal, with a person's questions asked there. `--llm fake`
  needs no model or key.
- **AG2, again, as an engine**: `waldiez run --engine ag2` (or `"engine": "ag2"` in the flow) runs
  the flow on AG2's own workflow, with `pip install "waldiez[ag2]"`, here or on wactorz, taking
  the same route to the same output. It also runs step by step, and on wactorz its runs are
  recorded and resumed after a restart: [On AG2](docs/running.md#on-ag2).
- **LangGraph as an engine**: `--engine langgraph` (or `"engine": "langgraph"`) runs each
  conversation as a LangGraph `StateGraph`, with `pip install "waldiez[langgraph]"`. It also runs
  step by step, and on wactorz its runs are recorded and resumed after a restart, as on the
  native engine: [On LangGraph](docs/running.md#on-langgraph).
- **`waldiez export`**: a flow as Python code that runs without waldiez, its agents and routing
  there to change, on wactorz, AG2 (`--engine ag2`) or LangGraph (`--engine langgraph`):
  [As code](docs/running.md#as-code-export).
- **Notebooks**: `waldiez.start` draws a run in the cell as it goes. `waldiez lab` starts
  JupyterLab with waldiez in it, once `waldiez-jupyter` is released for 0.8.
- **wactorz**: a flow exported with `--agent` is an agent that takes its input from a topic,
  a schedule or another agent. The dashboard gets a tab that draws its flows and their runs.
- **The file**: plain JSON with a published [schema](waldiez/flow/schema), checked before
  anything runs. `waldiez validate` says what is wrong, and where.
- **Tools**: Python functions, MCP servers, and those registered by a package.
- **Keys for one run**: a Python program that runs flows for several owners gives each run its own
  model keys, `waldiez.local.prepare(..., keys={"anthropic": "..."})`: the environment's are never
  used for it.
- **A container image** to build, for docker and podman: [In a container](docs/containers.md).

### Changed

**Flows made with 0.7 do not open in 0.8**, and nothing converts them. Opening one says so and
changes nothing in it. Keep 0.7 for the flows you have, and rebuild in 0.8 those you want to take
further; the [examples](examples/README.md) include many of 0.7's, rebuilt.

To stay on 0.7, ask for it by name. It keeps working as it did:

```sh
pip install "waldiez<0.8"
npm install @waldiez/react@0.7
```

What 0.7 had, and what 0.8 has in its place:

| In 0.7 | In 0.8 |
| --- | --- |
| `waldiez run --file flow.waldiez` | `waldiez run flow.waldiez` |
| `waldiez convert` to `.py` | `waldiez export --engine ag2` |
| `waldiez convert` to `.ipynb` | `waldiez.start("flow.waldiez")` in a notebook of yours |
| `waldiez check` | `waldiez validate` |
| Waldiez Studio, `waldiez[studio]` | `waldiez edit` |
| `WaldiezRunner`, `WaldiezExporter` | `waldiez.start`, and `waldiez export` |
| the `Waldiez` component and its stylesheet | `Editor` and `FlowView`, which style themselves |

### Removed

- **Python 3.10**: 0.8 needs Python 3.11 or newer.
- **`waldiez[jupyter]`, `waldiez[runner]` and the VS Code extension**: not ported yet. They
  need 0.7.
- **The extras `redis`, `websockets`, `mqtt`, `reload` and `ag2_extras`**: 0.8 has none of
  them. Asked for, pip installs waldiez without them, and warns.
- **Code execution by an agent, and the RAG agent**: no counterpart in 0.8. A tool of your own
  can do either: the [currency chart](examples/currency-chart/) runs code a model wrote, in a
  container.

[Unreleased]: https://github.com/waldiez/waldiez/compare/v0.7.1...dev
