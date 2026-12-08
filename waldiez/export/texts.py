# SPDX-License-Identifier: Apache-2.0
"""What an exported folder's files say: the agent's module, requirements, variables, README.

Each is text made from what `waldiez.export.folder` worked out; nothing here
reads or writes a file.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass

from waldiez.flow import Flow
from waldiez.flow.model import ModuleTool
from waldiez.flow.needs import SHARED_KEY, SYSTEM_PROVIDER, Need

from .bind import requirement

#: The wactorz extra that brings a provider's SDK; a provider not here needs none.
PROVIDER_EXTRAS: Mapping[str, str] = {
    "anthropic": "anthropic",
    "openai": "openai",
    "nim": "openai",
    "gemini": "google",
}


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

Made from {_in_docstring(folder.source)}: change the flow there and export it
again, rather than editing this file. Started from this folder (see README.md):

    {folder.run_command}
"""

from pathlib import Path

import waldiez

#: The flow, as exported.
FLOW = {flow_literal(folder.text)}


class Agent(waldiez.build(FLOW, folder=Path(__file__).resolve().parent)):
    """The flow agent wactorz registers, defined here so it moves with this folder."""
'''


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
    packages: list[str] = [] if flow.agent.requires is None else list(flow.agent.requires.packages)
    for tool in flow.tools.values():
        if isinstance(tool, ModuleTool):
            packages += tool.requires
    lines += list(dict.fromkeys(packages))
    return "\n".join(lines) + "\n"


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
    for need in folder.needs:
        first, *others = need.variables
        lines += ["", f"# {need.pointer}" + ("" if others == [] else f" (or {', '.join(others)})")]
        lines.append(f"{first}=")
    return "\n".join(lines) + "\n"


def readme(folder: Folder, files: list[str], copied: list[str]) -> str:
    """``README.md``: what the folder is, what is in it, and how to run it."""
    flow = folder.flow
    about = flow.name if flow.agent.description is None else flow.agent.description
    listed = "\n".join(f"- `{name}`" for name in files)
    tools = "" if copied == [] else f"\nCopied with it, for its module tools: {_names(copied)}.\n"
    return f"""# {flow.name}

{about}

The waldiez flow `{folder.source}` as a wactorz agent named `{flow.agent.name}`, exported
by waldiez {folder.version}. The flow is held in `{folder.module}.py`: change the
`.waldiez` file and export it again, rather than editing it here.

{listed}
{tools}
## Run it

```sh
pip install -r requirements.txt
cp .env.example .env    # then fill it in
{folder.run_command}
```

wactorz also needs its MQTT broker (`MQTT_HOST`, `MQTT_PORT`): see wactorz's
deployment guide, <https://docs.waldiez.io/wactorz/guide/deployment.html>.

## On a node

wactorz sends this folder's `.py` files with the agent when it moves to a node,
so the flow goes too, and the node installs what the agent requires: this
waldiez and the flow's `agent.requires.packages`. An agent on a node has no
model, so a flow whose participants call one runs on main.
"""


def _in_docstring(text: str) -> str:
    """``text`` as it can stand in a docstring: no quote or backslash to end or escape it."""
    return text.replace("\\", "/").replace('"', "'")


def _names(names: list[str]) -> str:
    return ", ".join(f"`{n}`" for n in names)


def flow_text(flow: Flow) -> str:
    """The flow's JSON as the module holds it: readable, every character as written."""
    return json.dumps(flow.to_json(), indent=2, ensure_ascii=False)


__all__ = [
    "PROVIDER_EXTRAS",
    "Folder",
    "env_example",
    "flow_literal",
    "flow_text",
    "module_text",
    "provider_extras",
    "readme",
    "requirements",
]
