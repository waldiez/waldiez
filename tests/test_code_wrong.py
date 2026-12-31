# SPDX-License-Identifier: Apache-2.0
"""Exported code when something is not as it should be: a model's call, a tool, what is typed."""

import io
import json
import sys
from collections.abc import Generator
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from ag2 import Agent
from ag2.config import OpenAICompletionsConfig
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from tests.ag2_scripted import scripted
from tests.conftest import put
from tests.flow_code import CODE, Code, Told, imported
from tests.provider import Provider, serving
from tests.test_ag2 import doc, turns
from tests.test_code import ONE_TURN, run_py, with_count, written
from tests.test_langgraph_code import CREATE
from waldiez.export import ExportError, ag2_graphs, export, routes
from waldiez.export._workflow.ag2 import speaking as ag2
from waldiez.export._workflow.langgraph import speaking as langgraph
from waldiez.export._workflow.langgraph.tools import tool
from waldiez.export._workflow.terminal import NoInputError, Terminal, main
from waldiez.export.agents import FLOW_NAMES

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.engine.engines import EngineName
    from waldiez.flow.model import JsonObject


@pytest.fixture(name="code", params=CODE)
def _code(request: pytest.FixtureRequest) -> Code:
    return Code(cast("EngineName", request.param))


@pytest.fixture(name="provider")
def _provider() -> Generator[Provider]:
    yield from serving()


def call(arguments: str) -> "JsonObject":
    """A reply calling the tool `count` with ``arguments``, as they are."""
    function: JsonValue = {"name": "count", "arguments": arguments}
    return {"content": None, "tool_calls": [{"id": "c1", "type": "function", "function": function}]}


def told(asked: "JsonObject") -> str:
    """What the model was told of its last call."""
    last = cast("list[JsonObject]", asked["messages"])[-1]
    assert last["role"] == "tool"
    return str(last["content"])


@pytest.mark.parametrize("arguments", ['{"text": "two', "[1]"])
def test_a_call_whose_arguments_do_not_read_is_the_models_to_mend(
    code: Code, arguments: str, tmp_path: Path, provider: Provider
) -> None:
    if code.engine == "langgraph" and arguments == "[1]":
        pytest.skip("LangChain's own client refuses the reply")
    raw, files = with_count()
    folder = export(
        raw, tmp_path / "out", origin=written(tmp_path, files), engine=code.engine
    ).folder
    provider.replies = [call(arguments), call('{"text": "two bees"}'), {"content": "two words"}]
    ran = run_py(folder, provider, "bees", engine=code.engine)
    assert (ran.returncode, ran.stderr) == (0, "")
    assert "two words" in ran.stdout
    assert "text" in told(provider.asked[1])  # the argument that is missing
    assert json.loads(told(provider.asked[2])) == {"words": 2}


def count(text: str) -> dict[str, int]:
    """Count the words."""
    return {"words": len(text.split())}


async def test_an_ag2_agents_call_is_mended_in_its_turn(tmp_path: Path, provider: Provider) -> None:
    raw = doc(ONE_TURN)
    folder = export(raw, tmp_path / "out", engine="ag2").folder
    provider.replies = [call('{"text"'), call("[1]"), call('{"text": "a b"}'), {"content": "two"}]
    config = OpenAICompletionsConfig(model="m", api_key="k", base_url=provider.url)
    heard = Told()
    with imported(folder, {"": scripted(raw, {}).llms["writer"]}) as flow:
        people = cast("dict[str, object]", flow.conversations["c"].participants)
        people["writer"] = ag2.Speaker(Agent("Mine", "Count.", config=config, tools=[count]))
        _ = await flow.run({"text": "bees"}, heard.listen)
    assert [text for _, text in turns(heard.events)] == ["two"]
    assert "Traceback" not in told(provider.asked[1])
    assert json.loads(told(provider.asked[3])) == {"words": 2}


async def test_a_langgraph_agents_call_is_mended_in_its_turn(provider: Provider) -> None:
    provider.replies = [call('{"text"'), call('{"text": "a b"}'), {"content": "two"}]
    chat = ChatOpenAI(model="m", api_key=SecretStr("k"), base_url=provider.url)
    agent = CREATE(chat, [tool(count)], system_prompt="Count.", middleware=[langgraph.InTurn()])
    taken = await langgraph.Speaker(agent).speak([{"role": "user", "content": "x"}], {})
    assert (taken.value, taken.tools) == ("two", ("count",))
    assert json.loads(told(provider.asked[2])) == {"words": 2}


def test_a_tool_that_raises_is_said_in_a_line(
    code: Code, tmp_path: Path, provider: Provider
) -> None:
    closed = 'def count(text: str) -> int:\n    raise RuntimeError("the shop is closed")\n'
    raw, files = with_count(text=closed)
    folder = export(
        raw, tmp_path / "out", origin=written(tmp_path, files), engine=code.engine
    ).folder
    provider.replies = [call('{"text": "x"}'), {"content": "sorry"}]
    assert run_py(folder, provider, "bees", engine=code.engine).returncode == 0
    assert told(provider.asked[1]) == "RuntimeError: the shop is closed"


async def test_the_whole_context_may_be_kept_in_it(code: Code, tmp_path: Path) -> None:
    kept: JsonObject = {"kind": "text_contains", "text": "v"}
    first: JsonObject = {
        "id": "keep",
        "when": kept,
        "then": {"kind": "participant", "participant": "critic"},
        "set": {"snapshot": "{context}"},
    }
    raw = doc({"transitions": [first], "default": {"kind": "terminate", "reason": "done"}})
    _, events = await code.same_as_native(
        raw, tmp_path / "out", {"writer": ["v1"], "critic": ["ok"]}
    )
    assert events[-1]["outcome"] == "success"


def test_run_py_takes_one_input_and_no_options(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Never:
        name: str = "never"
        input_schema: "JsonObject | None" = None

        async def run(self, given: "JsonObject", listen: object) -> "JsonObject":
            pytest.fail(f"ran on {given}, told to {listen}")

    for words, code in ((["--help"], 0), (["--llm", "fake"], 2), (["refund", "order", "7"], 2)):
        monkeypatch.setattr(sys, "argv", ["run.py", *words])
        with pytest.raises(SystemExit) as ended:
            main(Never())
        assert ended.value.code == code
    said = capsys.readouterr()
    assert "usage: run.py [-h] [input]" in said.out
    assert "unrecognized arguments: order 7" in said.err


async def test_an_input_that_cannot_be_read_is_its_end(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = io.TextIOWrapper(io.BytesIO(b"\xe9\napprove\n"), encoding="utf-8", errors="strict")
    monkeypatch.setattr(sys, "stdin", broken)
    assert await Terminal().line("") == ""
    assert issubclass(NoInputError, EOFError)


def test_the_names_flow_py_has_are_not_a_tools_module() -> None:
    imported = {
        name
        for modules in (routes.WACTORZ, routes.LANGGRAPH, ag2_graphs.MODULES)
        for names in modules.values()
        for name in names
    }
    assert imported <= FLOW_NAMES


def packaged(folder: Path) -> "JsonObject":
    """A flow with a tool in the package `kit` of ``folder``."""
    raw = doc(ONE_TURN)
    put(raw, "tools", {"count": {"kind": "module", "ref": "kit:count"}})
    put(raw, "participants.writer.tools", ["count"])
    _ = written(folder, {"kit/__init__.py": "def count(text: str) -> int:\n    return 1\n"})
    return raw


def test_the_data_in_a_tools_package_is_copied_and_said(tmp_path: Path) -> None:
    raw = packaged(tmp_path)
    done = export(raw, tmp_path / "plain", origin=tmp_path)
    assert [w for w in done.warnings if "not Python" in w] == []
    names = ["data/customers.csv", "key.json"]
    _ = written(tmp_path, {f"kit/{name}": "x" for name in [*names, ".env", "types.pyi"]})
    done = export(raw, tmp_path / "some", origin=tmp_path)
    assert (
        "warning: copied with its tools, and not Python: kit/key.json, kit/data/customers.csv."
        " See what is in them" in done.warnings
    )
    assert (done.folder / "kit" / "data" / "customers.csv").is_file()
    assert not (done.folder / "kit" / ".env").exists()
    _ = written(tmp_path, {f"kit/z{n}.txt": "x" for n in range(5)})
    [said] = [w for w in export(raw, tmp_path / "many", origin=tmp_path).warnings if "and 2" in w]
    assert "z2.txt and 2 more." in said or "z3.txt and 2 more." in said


@pytest.mark.skipif(sys.platform == "win32", reason="a link needs a right of its own there")
def test_a_link_out_of_the_flows_folder_is_not_followed(tmp_path: Path) -> None:
    home, flow = tmp_path / "home", tmp_path / "flow"
    _ = written(home, {"id_rsa": "secret"})
    raw = packaged(flow)
    _ = written(flow, {"shared.txt": "ours"})
    (flow / "kit" / "ours.txt").symlink_to(flow / "shared.txt")
    done = export(raw, tmp_path / "in", origin=flow)
    assert (done.folder / "kit" / "ours.txt").read_text("utf-8") == "ours"
    (flow / "kit" / "link").symlink_to(home)
    with pytest.raises(ExportError, match="kit/link is a link to outside the flow's folder"):
        _ = export(raw, tmp_path / "out", origin=flow)
    assert not (tmp_path / "out").exists()


def test_the_readme_says_that_the_agents_a_flow_asks_must_run_too(tmp_path: Path) -> None:
    raw = doc(ONE_TURN)
    put(raw, "participants.critic", {"kind": "agent", "name": "Shop", "actor": "shop"})
    for agent in (False, True):
        done = export(raw, tmp_path / str(agent), engine="wactorz", agent=agent)
        readme = (done.folder / "README.md").read_text("utf-8")
        assert "They must run on that wactorz too: add each to `WACTORZ_AGENTS`" in readme
