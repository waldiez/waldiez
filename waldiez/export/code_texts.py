# SPDX-License-Identifier: Apache-2.0
"""What a folder of code says in words: its README, and its ``run.py``."""

import json
from collections.abc import Mapping
from dataclasses import dataclass

from waldiez.engine.engines import EngineName
from waldiez.flow import Flow
from waldiez.flow.model import McpTool

from .agents import Function, agent_names
from .code import literal, source
from .copied import WORKFLOW
from .texts import (
    FLOW_FILE,
    RUN_SCRIPT,
    THEIRS_TOO,
    Folder,
    actors,
    in_docstring,
    input_argument,
    sample_input,
)


@dataclass(frozen=True)
class About:
    """What a README says of the code besides the flow."""

    engine: EngineName
    #: How its agent is started on wactorz; "" for code that has none.
    start: str
    uses_waldiez: bool


@dataclass(frozen=True)
class _Words:
    """How one framework's code is told of."""

    framework: str
    agents: str
    flow: str
    #: What a plain agent is there, how one is asked, and what its reply says.
    plain: str
    ask: str
    reply: str
    #: How one is given other words for a prompt with braces in it.
    prompt: str


WORDS: Mapping[EngineName, _Words] = {
    "ag2": _Words(
        "[AG2](https://docs.ag2.ai)",
        "AG2 agents, with their models and tools",
        "who speaks, and the conversations, each routed by an AG2 `TransitionGraph`",
        "plain `ag2.Agent` objects, so they work with all of\nAG2, with or without the flow",
        '{}.ask("Hello!")',
        "reply.body",
        '`{}.ask(..., prompt=["..."])`',
    ),
    "wactorz": _Words(
        "[wactorz](https://docs.waldiez.io/wactorz/)",
        "the agents, with their models (wactorz's) and tools",
        "who speaks, and the conversations, each with a function that says who speaks next",
        "plain objects, which work with or without the flow",
        '{}.ask("Hello!")',
        "reply.text",
        '`{}.ask(..., prompt="...")`',
    ),
    "langgraph": _Words(
        "[LangGraph](https://docs.langchain.com/oss/python/langgraph/overview)",
        "LangChain agents, with their models and tools",
        "who speaks, and the conversations, each a LangGraph `StateGraph` routed by a function"
        "\n  that says who speaks next",
        "what LangChain's `create_agent`\nmakes, so they work with all of LangChain and LangGraph,"
        " with or without the flow",
        '{}.ainvoke({{"messages": [{{"role": "user", "content": "Hello!"}}]}})',
        'reply["messages"][-1].text',
        "another `system_prompt`",
    ),
}


def run_text(flow: Flow, engine: EngineName) -> str:
    """``run.py``: the flow run once, with the folder's ``.env``."""
    on_wactorz = engine == "wactorz"
    providers = dict.fromkeys(
        "" if found is None or found[1].provider == "system" else found[1].provider
        for found in (flow.model_for(ref) for _, ref in flow.model_refs())
    )
    keys = ", ".join(literal(provider) for provider in providers)
    checked = (
        f"    from workflow.keys import require\n\n    require({keys})\n" if keys != "" else ""
    )
    imports = "import os\n" if on_wactorz else ""
    flow_s = "    from flow import FLOW\n"
    if not on_wactorz and providers != {}:  # its models are made as it is imported
        imports = "import sys\n"
        flow_s = (
            "    from workflow.models import ModelError\n\n"
            "    try:\n        from flow import FLOW\n"
            "    except ModelError as problem:\n        sys.exit(str(problem))\n"
        )
    only_this = (
        '    _ = os.environ.setdefault("WACTORZ_ENV_FILE", "")  # no .env but this one\n'
        if on_wactorz
        else ""
    )
    return f'''"""Run {in_docstring(flow.name)} once, here.

    python {RUN_SCRIPT} {input_argument(flow, docstring=True)}

The input is text, or a JSON object. A person in the flow answers at the terminal. The
models and keys are read from the .env beside this file (see .env.example).
"""

{imports}from pathlib import Path

from dotenv import load_dotenv

if __name__ == "__main__":
    _ = load_dotenv(Path(__file__).resolve().with_name(".env"))
{only_this}    # Only now: the environment is read as these are imported.
{checked}{flow_s}    from workflow.terminal import main

    main(FLOW)
'''


def server_text(flow: Flow) -> str:
    """``langgraph.json``: the flow's graph, for LangGraph's server."""
    served = {
        "dependencies": ["."],
        "graphs": {flow.agent.name: "./flow.py:GRAPH"},
        "env": ".env",
    }
    return json.dumps(served, indent=2) + "\n"


def code_readme(
    folder: Folder, functions: Mapping[str, Function], copied: list[str], about: About
) -> str:
    """``README.md``: what the folder is, how to run it, use its agents, and change it."""
    flow = folder.flow
    words = WORDS[about.engine]
    # What the agent is said to do, else what the flow is: never the title again.
    said = [d for d in (flow.agent.description, flow.description) if d is not None and d != ""]
    needs = (
        "The tools' code imports waldiez, so `requirements.txt` asks for it; nothing else does."
        if about.uses_waldiez
        else "It does not need waldiez."
    )
    here = actors(flow) == []
    files = [f"- `agents.py`: {words.agents}.", f"- `flow.py`: {words.flow}."]
    files.append(f"- `{WORKFLOW}/`: what the flow needs beyond the framework's own.")
    if here:
        files.append(f"- `{RUN_SCRIPT}`: one run, at the terminal.")
    if about.start != "":
        files.append("- `agent.py`: the flow as an agent of wactorz, to deploy.")
    if about.engine == "langgraph":
        files.append("- `langgraph.json`: the flow as a graph, for LangGraph's server.")
    files += [f"- `{name}`: its tools' own code." for name in copied]
    files.append(f"- `{FLOW_FILE}`: the flow it was made from.")
    sections = [
        f"# {flow.name}",
        *said[:1],
        f"""The waldiez flow `{folder.source}` as {words.framework} code, exported by waldiez
{folder.version}: run it as it is, or build on it. {needs}""",
        "\n".join(files),
        _run_it(flow),
        f"## Use its agents\n\n{_agents_used(flow, functions, words)}",
        *([_from_code(flow)] if here else []),
        *([] if about.start == "" else [_on_wactorz(about.start)]),
        *([_as_a_graph(flow)] if about.engine == "langgraph" else []),
        _change_it(about.engine),
    ]
    return "\n\n".join(sections) + "\n"


def _run_it(flow: Flow) -> str:
    asked = actors(flow)
    install = "pip install -r requirements.txt\ncp .env.example .env    # then fill it in"
    if asked != []:
        names = ", ".join(f"`{name}`" for name in asked)
        return (
            f"## Set it up\n\n```sh\n{install}\n```\n\n"
            f"It asks wactorz agents ({names}), so it runs only on wactorz, below.\n{THEIRS_TOO}"
        )
    return (
        f"## Run it\n\n```sh\n{install}\npython {RUN_SCRIPT} {input_argument(flow)}\n```\n\n"
        "A person in the flow answers at the terminal. It exits 1 when the run fails."
    )


def _agents_used(flow: Flow, functions: Mapping[str, Function], words: _Words) -> str:
    """How an agent of ``agents.py`` is used with no flow."""
    names = [*agent_names(flow, functions).values()]
    if names == []:
        return "The flow has none: no model speaks in it."
    listed = ", ".join(f"`{name}`" for name in names)
    return f"""Those in `agents.py` are {words.plain}: {listed}.

```python
from dotenv import load_dotenv

load_dotenv()  # first: the models read the environment

from agents import {names[0]}

reply = await {words.ask.format(names[0])}
print({words.reply})
```

The flow fills in what a prompt has in braces, such as `{{last.text}}`. On its own an agent is told
it as written: give it other words with {words.prompt.format(names[0])}."""


def _from_code(flow: Flow) -> str:
    done = "done = await FLOW.run("
    return f"""## Run the flow from your own code

```python
from flow import FLOW

{done}{source(sample_input(flow), taken=len(done) + 1)})
done["output"]
```

`FLOW.run` also takes `listen`, an async function told each event of the run, and `ask`, one that
answers a person's question; without it they are asked at the terminal."""


def _on_wactorz(start: str) -> str:
    return f"""## Run it on wactorz

As an agent, reached by its topics, its schedule or from the dashboard:

```sh
{start}
```

wactorz also needs its MQTT broker (`MQTT_HOST`, `MQTT_PORT`): see wactorz's deployment guide,
<https://docs.waldiez.io/wactorz/guide/deployment.html>. It reads this folder's `.env` when
`WACTORZ_ENV_FILE=.env` is set too.

wactorz imports it as `agent`, the name it has in every such folder: another flow exported so
needs a wactorz of its own, or both `--agent`, below, whose modules are named for their agents.

A run ends with the process. For runs that go on after a restart, that can be stepped and that
the dashboard draws, export the flow as an agent that waldiez runs:
`waldiez export {FLOW_FILE} --agent`."""


def _as_a_graph(flow: Flow) -> str:
    state = "state = await graph.ainvoke("
    given = source({"input": sample_input(flow)}, taken=len(state) + len(", run)"))
    return f"""## Use it as a graph

`GRAPH`, in `flow.py`, is the flow as a compiled LangGraph graph: a node of a graph of your
own, or what `langgraph dev` serves here (`pip install "langgraph-cli[inmem]"`). It opens
LangSmith Studio, a web page that draws and runs it, for which you need a LangSmith account;
with `LANGSMITH_TRACING=false` in `.env`, no traces of its runs are sent to LangSmith.

A person in the flow is asked with `interrupt()`, so the run stops there until it is answered:

```python
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from flow import FLOW

graph = FLOW.graph(checkpointer=InMemorySaver())
run = {{"configurable": {{"thread_id": "1"}}}}
{state}{given}, run)
while "__interrupt__" in state:
    asked = state["__interrupt__"][0].value  # the question, its context, its options if any
    state = await graph.ainvoke(Command(resume=input(asked["question"])), run)
state["output"]
```

What happens is told on its `custom` stream. A `timeout_s` does not run out while it is stopped.{
        _GRAPHS_SERVERS if any(isinstance(t, McpTool) for t in flow.tools.values()) else ""
    }"""


#: What a graph does with MCP servers that a run does not, for a flow that has one.
_GRAPHS_SERVERS = """
Its MCP servers are connected to for each call, as it may go on in another process: one started by
a command keeps nothing between calls. In `FLOW.run` each is connected to once."""


#: What an agent of one's own needs to do all that the flow's do.
_YOURS: Mapping[EngineName, str] = {
    "langgraph": """ Give it
`middleware=[InTurn()]`, as those in `agents.py` have, if its prompt has braces to fill in, or
it hands off, ends a conversation or picks who speaks."""
}


def _change_it(engine: EngineName) -> str:
    return f"""## Change it

The code is yours to change: give an agent another prompt, model or tool in `agents.py`, or
put an agent of your own in the flow as a `Speaker` in `flow.py`.{_YOURS.get(engine, "")}

To change the flow instead, edit `{FLOW_FILE}` (with `waldiez edit .`) and export it again
here, which writes over these files:

```sh
waldiez export {FLOW_FILE} -o . --engine {engine} --force
```"""


__all__ = ["About", "code_readme", "run_text", "server_text"]
