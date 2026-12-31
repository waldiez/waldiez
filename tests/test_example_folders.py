# SPDX-License-Identifier: Apache-2.0
"""The examples (`examples/`): each loads with nothing to say, exports, runs, has its notebook."""

import asyncio
import runpy
import sys
from pathlib import Path
from typing import Never

import aiohttp
import pytest

import waldiez
from scripts import notebooks
from tests.conftest import obj
from tests.scripted import Scripted
from waldiez.engine import Engine, Reply
from waldiez.engine.engines import EngineName
from waldiez.engine.native import Question
from waldiez.export import export
from waldiez.flow import load
from waldiez.flow.model import AgentParticipant, JsonObject
from waldiez.ipynb import example_input
from waldiez.local import LocalRunError

FLOWS = sorted(notebooks.EXAMPLES.glob("*/*.waldiez"))
#: Where a run cannot go on with no network, and so how it ends: the fake answers every model.
CANNOT_GO_ON = {
    "currency-chart": "there are no exchange rates",
    "morning-paper": "there is no news to write from",
    "react-search": "Search: ",  # a step of the flow, which fails with no network (or key)
}

#: What each participant of a flow that goes round says, for the work never to be done.
NEVER_DONE: dict[str, dict[str, JsonObject | str]] = {
    "currency-chart": {
        "rates": {"problem": "", "csv": "day,USD"},
        "coder": {"code": "draw()", "say": "Another try."},
        "reader": "run",
        "sandbox": {"problem": "it does not run", "chart": ""},
    },
    "purchases": {
        "catalogue": "paper, 5 euros",
        "clerk": {"items": [], "say": "An order."},
        "till": {"problem": "", "lines": "a monitor", "total": 900, "costly": True},
        "manager": "change",
        "changes": "a smaller one",
    },
    "react-search": {
        "reasoner": {"thought": "look again", "query": "olympics", "answer": ""},
        "search": "nothing new",
    },
    "research-ideas": {
        "researcher": "the papers",
        "inventor": "an idea",
        "reviewer": "VERDICT: DONE",
    },
}


def test_every_example_is_in_a_folder_of_its_own_with_a_readme() -> None:
    # What Python keeps of a tools.py stays behind when git takes an example away.
    folders = [
        path
        for path in notebooks.EXAMPLES.iterdir()
        if path.is_dir() and {kept.name for kept in path.iterdir()} - {"__pycache__"} != set()
    ]
    assert sorted(folders) == sorted(flow.parent for flow in FLOWS)
    for folder in folders:
        assert len(list(folder.glob("*.waldiez"))) == 1, folder
        assert (folder / "README.md").is_file(), folder
    index = (notebooks.EXAMPLES / "README.md").read_text("utf-8")
    for folder in folders:
        assert f"]({folder.name}/)" in index, f"{folder.name} is not in examples/README.md"
    docs = notebooks.EXAMPLES.parent / "docs"
    page = (docs / "examples.md").read_text("utf-8")
    nav = (docs / "nav.toml").read_text("utf-8")
    for folder in folders:
        readme = f"../examples/{folder.name}/README.md"
        assert f"]({readme})" in page, f"{folder.name} is not in docs/examples.md"
        assert f'source = "{readme}"' in nav, f"{folder.name} has no page (docs/nav.toml)"


@pytest.mark.parametrize("engine", ["wactorz", "langgraph"])
def test_every_example_says_what_its_tools_need_installed(
    engine: EngineName, tmp_path: Path
) -> None:
    for path in FLOWS:
        agent = path.stem == "gardener"  # it asks wactorz agents
        done = export(path, tmp_path / path.stem, engine=engine, agent=agent)
        assert [w for w in done.warnings if "does not ask for" in w] == [], path.stem


def test_every_example_shows_its_flow_drawn_light_and_dark() -> None:
    for folder in sorted(flow.parent for flow in FLOWS):
        readme = (folder / "README.md").read_text("utf-8")
        assert "](canvas-light.webp)" in readme, folder.name
        for scheme in ("light", "dark"):  # docs/screenshots.py takes both
            assert (folder / f"canvas-{scheme}.webp").is_file(), folder.name


@pytest.mark.parametrize("flow", FLOWS, ids=[flow.parent.name for flow in FLOWS])
def test_an_example_loads_with_nothing_to_say_and_exports(flow: Path, tmp_path: Path) -> None:
    loaded = load(flow)
    assert loaded.warnings == []
    assert loaded.flow.id == flow.stem
    assert example_input(loaded.flow) is not None, "give input_schema an example"
    written = export(flow, tmp_path / "out")
    assert written.folder.is_dir()


@pytest.mark.parametrize("flow", FLOWS, ids=[flow.parent.name for flow in FLOWS])
async def test_an_example_runs_to_its_end(flow: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    async def offline(*_args: object, **_kwargs: object) -> Never:
        await asyncio.sleep(0)
        raise aiohttp.ClientConnectionError

    # A tool that is a step of the flow is called for real: it finds no network here.
    monkeypatch.setattr(aiohttp.ClientSession, "_request", offline)

    def person(question: Question) -> str:
        asked.append(question.text)
        return question.options[0] if question.options != () else "bye"

    loaded = load(flow).flow
    given = example_input(loaded)
    if any(isinstance(part, AgentParticipant) for part in loaded.participants.values()):
        with pytest.raises(LocalRunError, match="--wactorz"):
            _ = await waldiez.run(flow, given, llm="fake", show=False)
        return
    outcome = await waldiez.run(flow, given, llm="fake", show=False, ask=person)
    ended = CANNOT_GO_ON.get(flow.parent.name)
    if ended is None:
        assert outcome.failure is None
    else:
        assert outcome.failure is not None
        assert outcome.failure.reason.startswith(ended)


@pytest.mark.parametrize("name", NEVER_DONE)
async def test_an_example_that_runs_out_of_turns_has_failed(name: str) -> None:
    flow = load(notebooks.EXAMPLES / name / f"{name}.waldiez").flow
    script = {
        pid: [Reply(text=said) if isinstance(said, str) else Reply(text="{}", value=said)]
        for pid, said in NEVER_DONE[name].items()
    }
    runtime = Scripted(script)
    outcome = await Engine(flow, runtime).run(obj(example_input(flow)))
    assert outcome.failure is not None
    assert outcome.failure.reason == "max_turns"
    assert len(runtime.requests) == flow.conversations[flow.agent.entry].turn_cap


def test_the_notebooks_are_current() -> None:
    assert notebooks.stale(notebooks.EXAMPLES) == [], "run: python -m scripts.notebooks"


def test_writing_the_notebooks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    example = tmp_path / "one"
    example.mkdir()
    flow = example / "review.waldiez"
    _ = flow.write_text(FLOWS[0].read_text("utf-8"), "utf-8")
    monkeypatch.setattr(notebooks, "EXAMPLES", tmp_path)
    assert notebooks.main(["--check"]) == 1  # missing
    assert notebooks.main([]) == 0
    assert notebooks.main(["--check"]) == 0
    _ = flow.with_suffix(".ipynb").write_text("{}", "utf-8")
    assert notebooks.stale(tmp_path) == [flow.with_suffix(".ipynb")]


def test_the_notebooks_are_checked_as_a_module(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["scripts.notebooks", "--check"])
    # Run afresh, as `python -m` would: not the copy this test file imported.
    monkeypatch.delitem(sys.modules, "scripts.notebooks")
    with pytest.raises(SystemExit) as ended:
        _ = runpy.run_module("scripts.notebooks", run_name="__main__")
    assert ended.value.code == 0
