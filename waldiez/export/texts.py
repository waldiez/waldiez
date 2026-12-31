# SPDX-License-Identifier: Apache-2.0
"""What an exported folder's files say: the agent's module, requirements, variables, README.

Each is text made from what `waldiez.export.folder` worked out; nothing here
reads or writes a file.
"""

import json
import shlex
from collections.abc import Mapping
from dataclasses import dataclass

from waldiez.flow import Flow
from waldiez.flow.model import AgentParticipant, JsonObject, ModuleTool
from waldiez.flow.needs import SHARED_KEY, SYSTEM_PROVIDER, Need

from .bind import requirement

#: The wactorz extra that brings a provider's SDK; a provider not here needs none.
PROVIDER_EXTRAS: Mapping[str, str] = {
    "anthropic": "anthropic",
    "openai": "openai",
    "nim": "openai",
    "gemini": "google",
}


#: The flow, kept readable in the folder: what ``run.py`` runs, and what to change.
FLOW_FILE = "flow.waldiez"
#: The script that runs the flow once, here, with no wactorz.
RUN_SCRIPT = "run.py"


@dataclass(frozen=True)
class Folder:
    """What the files of one exported folder are made from."""

    flow: Flow
    #: The flow's JSON text, as the module holds it.
    text: str
    #: The module's name (the file is ``<module>.py``).
    module: str
    #: The file the flow was exported from, by name.
    source: str
    #: The waldiez version exporting it (the folder pins it, `requirement`).
    version: str
    #: Whether a run can call the system's model (the one wactorz runs with).
    system_model: bool
    #: What the flow needs set, models first (`waldiez.env_needs`).
    needs: list[Need]

    @property
    def run_command(self) -> str:
        """How the folder's agent is started, from inside the folder."""
        llm = " --llm <provider>" if self.system_model else ""
        return f"PYTHONPATH=. WACTORZ_AGENTS={self.module}:Agent wactorz --minimal{llm}"


def flow_literal(text: str) -> str:
    """``text``, JSON, as a Python triple-quoted string that reads back as the same JSON.

    Backslashes are doubled, so every JSON escape reaches the JSON reader as
    written. Three quotes in a row cannot occur: in JSON text a quote is a
    string's edge or follows a backslash, and two strings are never adjacent.
    """
    return '"""\n' + text.replace("\\", "\\\\") + '\n"""'


def module_text(folder: Folder) -> str:
    """The agent's module: the flow, and the agent class wactorz registers."""
    flow = folder.flow
    return f'''"""The waldiez flow agent {flow.agent.name}, exported by waldiez {folder.version}.

Made from {FLOW_FILE}, beside it: change the flow there and export it again,
rather than editing this file (see README.md). Started from this folder:

    {folder.run_command}
"""

from pathlib import Path

import waldiez

#: The flow, as exported.
FLOW = {flow_literal(folder.text)}


class Agent(waldiez.build(FLOW, folder=Path(__file__).resolve().parent)):
    """The flow agent wactorz registers, defined here so it moves with this folder."""
'''


def run_text(folder: Folder) -> str:
    """``run.py``: the flow run once, in this process, with the folder's ``.env``."""
    return f'''"""Run {in_docstring(folder.flow.name)} once, here: no wactorz, no broker.

    python {RUN_SCRIPT} {input_argument(folder.flow, docstring=True)}

The input is text, or a JSON object; without it, what the flow needs is asked
for. A person in the flow answers at the terminal. The models and keys are read
from the .env beside this file (see .env.example). Every option of
`waldiez run` may follow, `--llm fake` for a run with no model or key among them.
"""

from pathlib import Path

from waldiez.command import run_exported

if __name__ == "__main__":
    run_exported(Path(__file__).resolve().parent / "{FLOW_FILE}")
'''


#: What a README says of the wactorz agents a flow asks: its command starts none of them.
THEIRS_TOO = """They must run on that wactorz too: add each to `WACTORZ_AGENTS` there, as
`module:name`, with the folder it is in to `PYTHONPATH`."""


def actors(flow: Flow) -> list[str]:
    """The wactorz actors ``flow``'s `agent` participants ask, each once."""
    parts = flow.participants.values()
    return list(dict.fromkeys(p.actor for p in parts if isinstance(p, AgentParticipant)))


def provider_extras(flow: Flow) -> list[str]:
    """The wactorz extras ``flow``'s models need installed, sorted, each once."""
    return sorted(
        {PROVIDER_EXTRAS[m.provider] for m in flow.models.values() if m.provider in PROVIDER_EXTRAS}
    )


def requirements(folder: Folder) -> str:
    """``requirements.txt``: waldiez at this version, provider extras, the flow's packages."""
    flow = folder.flow
    lines = ["# What the exported flow needs installed (made by waldiez export)."]
    lines.append(requirement(flow))
    lines += [f"wactorz[{extra}]" for extra in provider_extras(flow)]
    if folder.system_model:
        named = ", ".join(f"{p}: wactorz[{e}]" for p, e in PROVIDER_EXTRAS.items())
        lines.append(f"# and the extra of the provider wactorz runs with, if it has one ({named})")
    return "\n".join([*lines, *packages(flow)]) + "\n"


def packages(flow: Flow) -> list[str]:
    """The packages ``flow`` asks for itself and for its module tools, each once."""
    found: list[str] = [] if flow.agent.requires is None else list(flow.agent.requires.packages)
    for tool in flow.tools.values():
        if isinstance(tool, ModuleTool):
            found += tool.requires
    return list(dict.fromkeys(found))


def env_example(folder: Folder) -> str:
    """``.env.example``: every variable the flow needs, with what needs it."""
    lines = [
        "# The variables this flow needs (made by waldiez export): copy to .env, where",
        "# wactorz starts, and fill them in. Set in the environment, they win.",
    ]
    if folder.system_model:
        lines += [
            "",
            "# The system's model: the provider wactorz runs with (--llm), and its key.",
            f"{SYSTEM_PROVIDER}=",
            "LLM_MODEL=",
            f"{SHARED_KEY}=",
        ]
    return "\n".join(lines + need_lines(folder.needs)) + "\n"


def need_lines(needs: list[Need]) -> list[str]:
    """Each variable a flow needs, once, after all that need it.

    Listed twice and filled in once, the empty line would win: a ``.env``'s last one does.
    """
    asking: dict[str, list[str]] = {}
    for need in needs:
        first, *others = need.variables
        what = need.pointer + ("" if others == [] else f" (or {', '.join(others)})")
        asking.setdefault(first, []).append(what)
    lines: list[str] = []
    for variable, asked in asking.items():
        lines += ["", *(f"# {what}" for what in asked), f"{variable}="]
    return lines


def readme(folder: Folder, files: list[str], copied: list[str]) -> str:
    """``README.md``: what the folder is, what is in it, and how to run it."""
    flow = folder.flow
    said = flow.agent.description
    about = "" if said is None or said.strip() == flow.name.strip() else f"{said}\n\n"
    what = {
        FLOW_FILE: "the flow",
        RUN_SCRIPT: "runs it once, here",
        f"{folder.module}.py": "the flow as a wactorz agent",
        "requirements.txt": "what it needs installed",
        ".env.example": "the variables it needs, to copy to `.env`",
        "README.md": "this page",
    }
    listed = "\n".join(f"- `{name}`: {what[name]}" for name in files)
    tools = "" if copied == [] else f"\nCopied with it, for its module tools: {_names(copied)}.\n"
    return f"""# {flow.name}

{about}The waldiez flow `{folder.source}`, exported by waldiez {folder.version}: to run here,
and as a wactorz agent named `{flow.agent.name}`.

{listed}
{tools}
## Set it up

```sh
pip install -r requirements.txt
cp .env.example .env    # then fill it in
```

{_run_here(folder)}
## Run it on wactorz

As an agent of its own, on a topic, a schedule or from the dashboard:

```sh
{folder.run_command}
```

wactorz also needs its MQTT broker (`MQTT_HOST`, `MQTT_PORT`): see wactorz's
deployment guide, <https://docs.waldiez.io/wactorz/guide/deployment.html>. It
reads this folder's `.env` when `WACTORZ_ENV_FILE=.env` is set too.

## Change it

`{FLOW_FILE}` is the flow: open the folder with `waldiez edit .`, or edit the
file, then export it again here, so `{folder.module}.py` holds what it says:

```sh
waldiez export {FLOW_FILE} --agent -o . --module {folder.module} --force
```

## On a node

wactorz sends this folder's `.py` files with the agent when it moves to a node,
so the flow goes too, and the node installs what the agent requires: this
waldiez and the flow's `agent.requires.packages`. An agent on a node has no
model, so a flow whose participants call one runs on main.
"""


def _run_here(folder: Folder) -> str:
    """The README's first way to run the flow: ``run.py``, or why it cannot."""
    asked = actors(folder.flow)
    if asked != []:
        return f"""## Run it

It asks wactorz agents ({_names(asked)}), so it runs only on wactorz, below.
{THEIRS_TOO}
"""
    return f"""## Run it here

```sh
python {RUN_SCRIPT} {input_argument(folder.flow)}
```

One run, in this process, with no wactorz or broker; a person in the flow answers
at the terminal. The options of `waldiez run` may follow (`--llm fake`: no model or key).
"""


#: What the samples run the flow on when its ``input_schema`` gives no example of its own.
SAMPLE_TEXT = "the input"


def sample_input(flow: Flow) -> JsonObject:
    """What a README's samples run ``flow`` on: its ``input_schema``'s first example, else text."""
    schema = flow.agent.input_schema
    examples = None if schema is None else schema.get("examples")
    first = examples[0] if isinstance(examples, list) and examples != [] else None
    return first if isinstance(first, dict) else {"text": SAMPLE_TEXT}


def input_argument(flow: Flow, *, docstring: bool = False) -> str:
    """`sample_input` as the argument of ``run.py``, quoted for the shell.

    For a ``docstring``, its backslashes are doubled, so the docstring reads as it is typed (JSON
    has no three quotes in a row, nor a quote at its end, to close the docstring).
    """
    sample = sample_input(flow)
    if sample == {"text": SAMPLE_TEXT}:
        return f'"{SAMPLE_TEXT}"'
    argument = shlex.quote(json.dumps(sample, ensure_ascii=False))
    return argument.replace("\\", "\\\\") if docstring else argument


def in_docstring(text: str) -> str:
    """``text`` as it can stand in a docstring: nothing that ends it, or Python refuses."""
    shown = "".join(c if c.isprintable() or c == "\n" else " " for c in text)
    return shown.replace("\\", "/").replace('"', "'")


def _names(names: list[str]) -> str:
    return ", ".join(f"`{n}`" for n in names)


def flow_text(flow: Flow) -> str:
    """The flow's JSON as the module holds it: readable, every character as written."""
    return json.dumps(flow.to_json(), indent=2, ensure_ascii=False)


__all__ = [
    "FLOW_FILE",
    "PROVIDER_EXTRAS",
    "RUN_SCRIPT",
    "SAMPLE_TEXT",
    "THEIRS_TOO",
    "Folder",
    "actors",
    "env_example",
    "flow_literal",
    "flow_text",
    "in_docstring",
    "input_argument",
    "module_text",
    "need_lines",
    "packages",
    "provider_extras",
    "readme",
    "requirements",
    "run_text",
    "sample_input",
]
