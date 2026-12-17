# SPDX-License-Identifier: Apache-2.0
"""What a folder of code says in words: its README, and its ``run.py``."""

from collections.abc import Mapping
from dataclasses import dataclass

from waldiez.engine.engines import EngineName
from waldiez.flow import Flow

from .agents import Function, agent_names
from .copied import WORKFLOW
from .texts import FLOW_FILE, RUN_SCRIPT, Folder, actors, in_docstring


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
    #: What a plain agent is there, what its reply says, and another prompt for it.
    plain: str
    reply: str
    prompt: str


WORDS: Mapping[EngineName, _Words] = {
    "ag2": _Words(
        "[AG2](https://docs.ag2.ai)",
        "AG2 agents, with their models and tools",
        "who speaks, and the conversations, each routed by an AG2 `TransitionGraph`",
        "plain `ag2.Agent` objects, so they work with all of\nAG2, with or without the flow",
        "body",
        '["..."]',
    ),
    "wactorz": _Words(
        "[wactorz](https://docs.waldiez.io/wactorz/)",
        "the agents, with their models (wactorz's) and tools",
        "who speaks, and the conversations, each with a function that says who speaks next",
        "plain objects, which work with or without the flow",
        "text",
        '"..."',
    ),
}


def run_text(flow: Flow, engine: EngineName) -> str:
    """``run.py``: the flow run once, with the folder's ``.env``."""
    on_wactorz = engine == "wactorz"
    imports = "import os\nimport warnings\n" if on_wactorz else ""
    only_this = (
        '    _ = os.environ.setdefault("WACTORZ_ENV_FILE", "")  # no .env but this one\n'
        "    # What asyncssh, which wactorz imports, says of newer cryptography releases.\n"
        '    warnings.filterwarnings("ignore", module=r"asyncssh\\.", append=True)\n'
        if on_wactorz
        else ""
    )
    return f'''"""Run {in_docstring(flow.name)} once, here.

    python {RUN_SCRIPT} "the input"

The input is text, or a JSON object. A person in the flow answers at the terminal. The
models and keys are read from the .env beside this file (see .env.example).
"""

{imports}from pathlib import Path

from dotenv import load_dotenv

if __name__ == "__main__":
    _ = load_dotenv(Path(__file__).resolve().with_name(".env"))
{only_this}    # Only now: the environment is read as these are imported.
    from flow import FLOW
    from workflow.terminal import main

    main(FLOW)
'''


def code_readme(
    folder: Folder, functions: Mapping[str, Function], copied: list[str], about: About
) -> str:
    """``README.md``: what the folder is, how to run it, use its agents, and change it."""
    flow = folder.flow
    words = WORDS[about.engine]
    says = flow.name if flow.agent.description is None else flow.agent.description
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
    files += [f"- `{name}`: its tools' own code." for name in copied]
    files.append(f"- `{FLOW_FILE}`: the flow it was made from.")
    sections = [
        f"# {flow.name}",
        says,
        f"""The waldiez flow `{folder.source}` as {words.framework} code, exported by waldiez
{folder.version}: run it as it is, or build on it. {needs}""",
        "\n".join(files),
        _run_it(flow),
        f"## Use its agents\n\n{_agents_used(flow, functions, words)}",
        *([_FROM_CODE] if here else []),
        *([] if about.start == "" else [_on_wactorz(about.start)]),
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
            f"It asks wactorz agents ({names}), so it runs only on wactorz, below."
        )
    return (
        f'## Run it\n\n```sh\n{install}\npython {RUN_SCRIPT} "the input"\n```\n\n'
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

reply = await {names[0]}.ask("Hello!")
print(reply.{words.reply})
```

The flow fills in what a prompt has in braces, such as `{{last.text}}`. On its own an agent is told
it as written: give it other words with `{names[0]}.ask(..., prompt={words.prompt})`."""


_FROM_CODE = """## Run the flow from your own code

```python
from flow import FLOW

done = await FLOW.run({"text": "the input"})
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

A run ends with the process. For runs that go on after a restart, that can be stepped and that
the dashboard draws, export the flow as an agent that waldiez runs:
`waldiez export {FLOW_FILE} --agent`."""


def _change_it(engine: EngineName) -> str:
    return f"""## Change it

The code is yours to change: give an agent another prompt, model or tool in `agents.py`, or
put an agent of your own in the flow as a `Speaker` in `flow.py`. To change the flow
instead, edit `{FLOW_FILE}` (with `waldiez edit .`) and export it again here, which writes
over these files:

```sh
waldiez export {FLOW_FILE} -o . --engine {engine} --force
```"""


__all__ = ["About", "code_readme", "run_text"]
