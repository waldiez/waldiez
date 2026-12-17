# SPDX-License-Identifier: Apache-2.0
"""The examples (`examples/`): each loads with nothing to say, exports, runs, has its notebook."""

import ast
import asyncio
import re
import runpy
import sys
from pathlib import Path
from typing import Never

import aiohttp
import pytest

import waldiez
from scripts import notebooks
from waldiez.engine.native import Question
from waldiez.export import export
from waldiez.flow import load
from waldiez.flow.model import AgentParticipant, ModuleTool
from waldiez.ipynb import example_input
from waldiez.local import LocalRunError

FLOWS = sorted(notebooks.EXAMPLES.glob("*/*.waldiez"))
#: Where the fake model cannot go on, and so how the run ends: it names no speaker to pick, and
#: replies with no fields. Nor does the morning paper's news come with no network.
CANNOT_GO_ON = {
    "currency-chart": "there are no exchange rates",
    "morning-paper": "there is no news to write from",
    "planning": "the choice picked 'This is a scripted reply",
    "purchases": "Clerk",
    "react-search": "Reasoner",
    "remote-work": "Clerk",
    "specialists": "Router",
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


#: What each framework brings with it, and what an export asks for when a tool imports it.
BROUGHT = {"pydantic", "typing_extensions", "waldiez"}


def _imports(module: Path) -> set[str]:
    """The packages a module imports, but for Python's own."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(module.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name.partition(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None and node.level == 0:
            found.add(node.module.partition(".")[0])
    return found - sys.stdlib_module_names


def test_every_example_says_what_its_tools_need_installed() -> None:
    """An export on wactorz hides what is missing, since wactorz brings more than the others."""
    for path in FLOWS:
        for tid, tool in load(path).flow.tools.items():
            if isinstance(tool, ModuleTool):
                module = path.with_name(f"{tool.ref.partition(':')[0]}.py")
                required = {re.split(r"[^\w-]", each)[0] for each in tool.requires}
                assert _imports(module) - BROUGHT <= required, f"{path.stem}: {tid}"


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
