# SPDX-License-Identifier: Apache-2.0
"""A notebook that runs a flow: what "Open as notebook" and the examples' notebooks hold.

Not the flow as code: the notebook runs the ``.waldiez`` beside it with
`waldiez.start`, which draws the run live in the cell, then awaits how it ended.
Its input is the first of the flow's ``input_schema`` ``examples``, if it gives
one. A flow that asks wactorz agents cannot run in the notebook's process: its
notebook runs it with ``waldiez run --wactorz``, or, when it asks a person too, says
how to in a terminal. The same flow gives the same
notebook, byte for byte (`notebook_text`): cell ids are fixed, nothing records
when it was made, so a notebook kept beside its flow can be checked current.
"""

import json
import shlex
from typing import Final

from pydantic import JsonValue

from waldiez.flow.model import AgentParticipant, Flow, HumanParticipant, JsonObject

#: The notebook format written (nbformat 4.5: the first with cell ids).
NBFORMAT: Final = (4, 5)

#: What a notebook needs installed, said in its first cell.
INSTALL: Final = 'pip install "waldiez[notebook,llm]>=0.8.0a0"'


def notebook_of(flow: Flow, file_name: str) -> JsonObject:
    """The notebook running ``flow``, kept beside it as ``file_name`` (its ``.waldiez``)."""
    actors = _actors(flow)
    cells = _here(flow, file_name) if actors == [] else _on_wactorz(flow, file_name, actors)
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
        },
        "nbformat": NBFORMAT[0],
        "nbformat_minor": NBFORMAT[1],
    }


def notebook_text(flow: Flow, file_name: str) -> str:
    """`notebook_of` as the file holds it: JSON indented as Jupyter writes it, one newline last."""
    return json.dumps(notebook_of(flow, file_name), indent=1, ensure_ascii=False) + "\n"


def example_input(flow: Flow) -> JsonValue | None:
    """The first of the ``input_schema``'s ``examples``; None when it gives none."""
    schema = flow.agent.input_schema
    examples = None if schema is None else schema.get("examples")
    if isinstance(examples, list) and examples != []:
        return examples[0]
    return None


def _actors(flow: Flow) -> list[str]:
    """The wactorz actors ``flow``'s `agent` participants ask, each once."""
    parts = flow.participants.values()
    return list(dict.fromkeys(p.actor for p in parts if isinstance(p, AgentParticipant)))


def _here(flow: Flow, file_name: str) -> list[JsonValue]:
    """The cells of a flow that runs in the notebook's own process."""
    given = example_input(flow)
    start_args = ", ".join([json.dumps(file_name), *([] if given is None else [_literal(given)])])
    return [
        _markdown("about", _about(flow)),
        _code("start", f"import waldiez\n\nrunning = waldiez.start({start_args})"),
        _markdown("outcome-note", "How it ended, once it has (Stop in the view ends it too):"),
        _code("outcome", "outcome = await running\noutcome.output"),
    ]


def _on_wactorz(flow: Flow, file_name: str, actors: list[str]) -> list[JsonValue]:
    """The cells of a flow that asks ``actors``: run by the command, on a wactorz started for it."""
    given = example_input(flow)
    text = given if isinstance(given, str) else json.dumps(given, ensure_ascii=False)
    # Through shlex, since IPython would read the braces of a JSON input as its own.
    command = "!waldiez run --wactorz {shlex.quote(flow)}"
    lines = ["import shlex", "", f"flow = {json.dumps(file_name, ensure_ascii=False)}"]
    if given is not None:
        lines.append(f"given = {json.dumps(text, ensure_ascii=False)}")
        command += " -i {shlex.quote(given)}"
    about = [
        *_title(flow),
        "",
        (
            f"It asks wactorz agents ({', '.join(f'`{name}`' for name in actors)}), so it runs on"
            " a wactorz started for the run, not in this notebook. That needs an MQTT broker"
            " (`MQTT_HOST`, `MQTT_PORT`), those agents named in `WACTORZ_AGENTS`, and the model"
            " wactorz's settings name (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`)."
        ),
    ]
    if any(isinstance(part, HumanParticipant) for part in flow.participants.values()):
        # What a cell starts with `!` is given nothing typed: it would wait for ever.
        typed = f"waldiez run --wactorz {shlex.quote(file_name)}"
        typed += "" if given is None else f" -i {shlex.quote(text)}"
        about += ["", "It asks a person too, who cannot answer it in a cell. Run it in a terminal:"]
        return [_markdown("about", "\n".join([*about, "", "```sh", typed, "```"]))]
    return [_markdown("about", "\n".join(about)), _code("run", "\n".join([*lines, command]))]


def _title(flow: Flow) -> list[str]:
    described = flow.description is not None and flow.description != ""
    return [f"# {flow.name}", *(["", str(flow.description)] if described else [])]


def _about(flow: Flow) -> str:
    lines = [
        *_title(flow),
        "",
        (
            f"Needs `{INSTALL}`. The model is the one wactorz's settings name"
            " (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`), or pass `llm=` and `model=`"
            ' to `waldiez.start`; `llm="fake"` tries the flow with no key.'
            " A person in the flow answers in the view."
        ),
    ]
    return "\n".join(lines)


def _literal(value: JsonValue) -> str:
    """``value`` as Python reads it: JSON's literals, but for true, false and null."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    return repr(value)


def _markdown(cell_id: str, text: str) -> JsonObject:
    return {"cell_type": "markdown", "id": cell_id, "metadata": {}, "source": _lines(text)}


def _code(cell_id: str, text: str) -> JsonObject:
    return {
        "cell_type": "code",
        "execution_count": None,
        "id": cell_id,
        "metadata": {},
        "outputs": [],
        "source": _lines(text),
    }


def _lines(text: str) -> list[JsonValue]:
    """``text`` as a notebook keeps a cell's source: lines, each but the last with its newline."""
    lines: list[JsonValue] = [*text.splitlines(keepends=True)]
    return lines


__all__ = ["INSTALL", "NBFORMAT", "example_input", "notebook_of", "notebook_text"]
