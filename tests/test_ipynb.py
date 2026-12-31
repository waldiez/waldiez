# SPDX-License-Identifier: Apache-2.0
"""A flow's notebook (`waldiez.ipynb`): it runs the flow beside it, on the schema's example."""

import json
from pathlib import Path

from tests.conftest import drop, put, read
from tests.test_agent import REVIEW
from waldiez.flow import load
from waldiez.flow.model import JsonObject
from waldiez.ipynb import INSTALL, example_input, notebook_of, notebook_text


def sources(notebook: JsonObject) -> list[str]:
    cells = notebook["cells"]
    assert isinstance(cells, list)
    return [
        "".join(str(line) for line in cell["source"])
        for cell in cells
        if isinstance(cell, dict) and isinstance(cell["source"], list)
    ]


def flow_of(doc: JsonObject, tmp_path: Path) -> Path:
    path = tmp_path / "flow.waldiez"
    _ = path.write_text(json.dumps(doc), "utf-8")
    return path


def test_the_notebook_starts_the_flow_on_its_example_and_awaits_it(tmp_path: Path) -> None:
    doc = read(REVIEW)
    put(doc, "agent.input_schema.examples", [{"text": "A draft", "id": "d1", "ok": True}])
    flow = load(flow_of(doc, tmp_path)).flow
    about, starting, _note, outcome = sources(notebook_of(flow, "review.waldiez"))
    assert about.startswith(f"# {flow.name}\n\n{flow.description}\n\n")
    assert INSTALL in about
    assert starting == (
        "import waldiez\n\n"
        "running = waldiez.start(\"review.waldiez\", {'text': 'A draft', 'id': 'd1', 'ok': True})"
    )
    assert outcome == "outcome = await running\noutcome.output"


def test_text_given_as_an_example_is_passed_as_text(tmp_path: Path) -> None:
    doc = read(REVIEW)
    drop(doc, "agent.input_schema")
    put(doc, "agent.input_schema", {"type": "string", "examples": ["Ünïcode draft"]})
    flow = load(flow_of(doc, tmp_path)).flow
    assert example_input(flow) == "Ünïcode draft"
    starting = sources(notebook_of(flow, "f.waldiez"))[1]
    assert starting.endswith('waldiez.start("f.waldiez", "Ünïcode draft")')
    assert "Ünïcode draft" in notebook_text(flow, "f.waldiez")  # kept as written


def test_a_flow_that_asks_wactorz_agents_is_run_by_the_command(tmp_path: Path) -> None:
    doc = read(REVIEW)
    asker: JsonObject = {"kind": "agent", "name": "Critic", "actor": "style-critic"}
    put(doc, "participants.critic", asker)
    put(doc, "agent.input_schema.examples", [{"text": "It's a draft"}])
    flow = load(flow_of(doc, tmp_path)).flow
    about, running = sources(notebook_of(flow, "review.waldiez"))
    assert about.startswith(f"# {flow.name}\n\n{flow.description}\n\n")
    assert "(`style-critic`)" in about
    assert running == (
        'import shlex\n\nflow = "review.waldiez"\n'
        'given = "{\\"text\\": \\"It\'s a draft\\"}"\n'
        "!waldiez run --wactorz {shlex.quote(flow)} -i {shlex.quote(given)}"
    )
    put(doc, "agent.input_schema", {"type": "string", "examples": ["A draft"]})
    flow = load(flow_of(doc, tmp_path)).flow
    assert '\ngiven = "A draft"\n' in sources(notebook_of(flow, "r.waldiez"))[1]
    drop(doc, "agent.input_schema")
    flow = load(flow_of(doc, tmp_path)).flow
    assert sources(notebook_of(flow, "r.waldiez"))[1].endswith("--wactorz {shlex.quote(flow)}")


def test_a_flow_that_asks_an_agent_and_a_person_is_run_in_a_terminal(tmp_path: Path) -> None:
    doc = read(REVIEW)
    put(doc, "participants.critic", {"kind": "agent", "name": "Critic", "actor": "style-critic"})
    put(doc, "participants.boss", {"kind": "human", "name": "Boss"})
    put(doc, "agent.input_schema", {"type": "string", "examples": ["It's a draft"]})
    (about,) = sources(notebook_of(load(flow_of(doc, tmp_path)).flow, "my flow.waldiez"))
    given = "'It'\"'\"'s a draft'"
    assert about.endswith(f"```sh\nwaldiez run --wactorz 'my flow.waldiez' -i {given}\n```")
    drop(doc, "agent.input_schema")
    (about,) = sources(notebook_of(load(flow_of(doc, tmp_path)).flow, "f.waldiez"))
    assert about.endswith("waldiez run --wactorz f.waldiez\n```")


def test_with_no_example_the_flow_is_started_on_nothing(tmp_path: Path) -> None:
    doc = read(REVIEW)
    drop(doc, "description")
    flow = load(flow_of(doc, tmp_path)).flow
    assert example_input(flow) is None
    about, starting, *_ = sources(notebook_of(flow, "r.waldiez"))
    assert about.startswith(f"# {flow.name}\n\nNeeds")
    assert starting.endswith('waldiez.start("r.waldiez")')
    put(doc, "agent.input_schema.examples", [])
    assert example_input(load(flow_of(doc, tmp_path)).flow) is None
    drop(doc, "agent.input_schema")
    assert example_input(load(flow_of(doc, tmp_path)).flow) is None


def test_the_same_flow_gives_the_same_notebook_as_jupyter_writes_it() -> None:
    flow = load(REVIEW).flow
    text = notebook_text(flow, "review.waldiez")
    assert text == notebook_text(flow, "review.waldiez")
    assert text.endswith("}\n")
    notebook = notebook_of(flow, "review.waldiez")
    assert json.loads(text) == notebook
    assert (notebook["nbformat"], notebook["nbformat_minor"]) == (4, 5)
    cells = notebook["cells"]
    assert isinstance(cells, list)
    ids = [cell["id"] for cell in cells if isinstance(cell, dict)]
    assert ids == ["about", "start", "outcome-note", "outcome"]
