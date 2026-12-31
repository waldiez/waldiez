# Tools

A flow's tools are in its `tools`, each by an id. An `llm` participant is offered the ones
in its `tools`, and calls them as it sees fit; a `function` participant calls one as its
turn. A transition can route on a call (`tool_called`).

```json
"tools": {
  "search": { "kind": "registered", "name": "web.search" },
  "lookup_order": { "kind": "module", "ref": "tools:lookup_order", "description": "Find an order." },
  "kb": { "kind": "mcp", "server": "kb", "include": ["search_articles"] }
}
```

There are three kinds, which differ in where the code comes from, and so in where a flow
using them may run.

## Registered

A tool a Python package offers, by name: an entry point in the group `waldiez.tools`.
The package is installed where the flow runs, and the deployment allows it by naming it
in `WACTORZ_EXTENSIONS`, as wactorz allows agents and extensions. A package that is
installed but not named is never imported.

```toml
# the package's pyproject.toml
[project.entry-points."waldiez.tools"]
"web.search" = "my_tools.search:web_search"
```

## Module

A function in the flow's own folder: `ref` is `module:function`, so `tools:lookup_order` is
`lookup_order` in a `tools.py` beside the `.waldiez` file. It is code that travels with the
flow, so it runs where a person chose to put it (`waldiez run`, a notebook, an exported
agent) and never on a flow runner, which takes flows as data. `requires` lists the
packages it needs, installed with an export, which warns of one that is imported and not
listed.

It imports another file beside it with a dot, `from .helpers import clean`, and an export
takes that file along.

## MCP

The tools of an [MCP](https://modelcontextprotocol.io/) server (with `waldiez[mcp]`
installed), narrowed to `include` when given:

- `server`: one the deployment names in the file `WALDIEZ_MCP_SERVERS` points to (TOML or
  JSON). The same flow then reaches a different server on a laptop and on a hosted
  runner, each holding its own address and keys.
- `url`: one at an address. Export only: a flow runner reaches only the servers the
  deployment names.
- `command`: one the flow starts, as a program in its folder, with the environment
  variables named in `env`. Export only, as module tools are.

A server named in the `WALDIEZ_MCP_SERVERS` file:

```toml
[kb]
description = "The support knowledge base"
url = "https://kb.internal/mcp"
headers = { Authorization = "env:KB_TOKEN" }
```

A server that a participant has a tool of is connected when the flow's agent starts, once
however many of the flow's tools name it, and has two minutes to list its tools. A call that
fails is told to the model as the call's result, rather than ending the run. If the server
went away, the next call connects to it again (a program is started again, and remembers
nothing of before). The call that failed is not sent twice, as it may have done its work.

## Writing one

A registered or module tool is a plain Python function, sync or async. Its signature is
what the model is told it takes, and the first paragraph of its docstring what it does
(unless the flow gives a `description`). Its return value must be JSON.

```python
from waldiez.tools import needs


@needs("TAVILY_API_KEY")
def web_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """Search the web; the top results' titles, links and snippets."""
    ...
```

`needs` names the variables it reads its keys from, so a runner can say what is missing
before a run (a tuple is a choice: any one of them). It only marks the function, which
works the same without waldiez. Arguments are checked against the signature before the
function runs; a sync function runs in a thread of its own. Whatever goes wrong in a call
goes back to the model to read, a result that is not JSON (bytes, `NaN`) included.

Nothing can stop a function in a thread: one still running when its conversation's `timeout_s`
is up is no longer waited for, but goes on. Give what it calls a timeout of its own
(`requests.get(url, timeout=30)`).

A model may call tools in nine replies of a turn; one still calling them in its tenth, with
no answer, fails the turn. The calls of one reply are made one after the other, in its
order, and none after one that hands off or finishes. An MCP server's result is its text,
files' included; an image or another file that is not text is only named to the model.

The names `handoff` and `finish` are the engine's own (see
[Handoffs](flows.md#handoffs)), and a participant cannot be offered one name twice.

## What a runner offers

```sh
waldiez tools
```

lists the registered tools and named servers here, what each needs set and whether it is.
The editor offers the same list when you add a tool, and the dashboard tab shows it.

## Where each kind runs

| Kind | `waldiez run`, notebooks, export | Flow runner (flows sent as data) |
| --- | --- | --- |
| registered | yes, from allowed packages | yes, from allowed packages |
| module | yes | no: code |
| MCP `server` | yes, as the deployment names it | yes, as the deployment names it |
| MCP `url` | yes | no: an address of its choosing |
| MCP `command` | yes | no: starts a program |

`waldiez validate --data` loads a flow as a flow runner would, and says what it refuses.
