# SPDX-License-Identifier: Apache-2.0
"""A flow's tools: functions described to a model and called, and where they come from."""

import asyncio
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import JsonValue

import waldiez
from tests.conftest import HERE, put
from waldiez.flow import FlowError
from waldiez.flow.model import Flow, JsonObject
from waldiez.tools import (
    ENTRY_POINT_GROUP,
    FunctionTool,
    SignatureError,
    ToolError,
    Toolset,
    ToolSpec,
    clashes,
    resolve,
)
from waldiez.tools.load import EntryPoint

# ── a function as a tool ──────────────────────────────────────────────────────


def add(a: int, b: int = 2) -> int:
    """Add two numbers.

    Only the first paragraph describes the tool.
    """
    return a + b


def leaves() -> None:
    """A program's own main, which ends by exiting."""
    sys.exit(3)


async def leaves_async() -> None:
    sys.exit("no such file")


async def shout(text: str) -> str:
    return text.upper()


def test_a_signature_becomes_the_arguments_schema() -> None:
    [spec] = FunctionTool.of(add, "add").specs
    assert spec == {
        "name": "add",
        "description": "Add two numbers.",
        "parameters": {
            "type": "object",
            "properties": {"a": {"type": "integer"}, "b": {"type": "integer", "default": 2}},
            "required": ["a"],
            "additionalProperties": False,
        },
    }


def test_the_flow_describes_a_tool_before_its_docstring_and_its_name_after() -> None:
    assert FunctionTool.of(add, "add", "Sums.").description == "Sums."
    assert FunctionTool.of(shout, "shout").description == "shout"


def test_an_unannotated_argument_takes_anything() -> None:
    def echo(value: object) -> object:
        return value

    echo.__annotations__ = {}  # as if written without them

    [spec] = FunctionTool.of(echo, "echo").specs
    assert spec["parameters"] == {
        "type": "object",
        "properties": {"value": {}},
        "required": ["value"],
        "additionalProperties": False,
    }


class Thing:
    """A type with no JSON Schema."""


def spread(*items: int) -> int:
    return sum(items)


def test_signatures_a_model_cannot_call_are_refused() -> None:
    def options(**opts: int) -> int:
        return len(opts)

    def positional(a: int, /) -> int:
        return a

    def opaque(thing: Thing) -> None:
        _ = thing

    class Unreadable:
        __signature__: object = 1

        def __call__(self) -> None: ...

    cases = [
        (spread, "takes no named arguments"),
        (options, "takes no named arguments"),
        (positional, "positional-only"),
        (opaque, "have no JSON Schema"),
        (Unreadable(), "cannot be read"),
    ]
    for function, why in cases:
        with pytest.raises(SignatureError, match=why):
            _ = FunctionTool.of(function, "tool")


async def test_a_call_checks_its_arguments_and_runs_sync_or_async() -> None:
    assert await FunctionTool.of(add, "add").call("add", {"a": 1}) == add(1)
    assert await FunctionTool.of(shout, "shout").call("shout", {"text": "hi"}) == "HI"

    class Later:
        """A callable whose call is a coroutine, though it is not a coroutine function."""

        async def run(self, n: int) -> list[int]:
            return [n] * 2

        def __call__(self, n: int) -> object:
            return self.run(n)

    assert await FunctionTool.of(Later(), "later").call("later", {"n": 3}) == [3, 3]


async def test_what_goes_wrong_in_a_call_is_a_tool_error_for_the_model() -> None:
    def fails(n: int) -> int:
        msg = f"no {n}"
        raise ValueError(msg)

    def opaque() -> object:
        return Thing()

    cases: list[tuple[FunctionTool, str, JsonObject, str]] = [
        (FunctionTool.of(add, "add"), "sub", {"a": 1}, "there is no tool 'sub' here"),
        (
            FunctionTool.of(add, "add"),
            "add",
            {"b": "x", "c": 1},
            (
                "the arguments do not fit: a: Field required; b: Input should be a valid integer,"
                " unable to parse string as an integer; c: Extra inputs are not permitted"
            ),
        ),
        (FunctionTool.of(fails, "fails"), "fails", {"n": 1}, "ValueError: no 1"),
        (FunctionTool.of(leaves, "leaves"), "leaves", {}, "SystemExit: 3"),
        (FunctionTool.of(leaves_async, "leaves"), "leaves", {}, "SystemExit: no such file"),
        (
            FunctionTool.of(opaque, "opaque"),
            "opaque",
            {},
            "it returned a Thing that is not JSON (as bytes, NaN and Infinity are not)",
        ),
    ]
    for tool, name, args, why in cases:
        with pytest.raises(ToolError) as caught:
            _ = await tool.call(name, args)
        assert str(caught.value) == why


def test_a_problem_with_no_place_names_the_arguments() -> None:
    from pydantic import TypeAdapter, ValidationError  # noqa: PLC0415  # this test only

    with pytest.raises(ValidationError) as caught:
        _ = TypeAdapter(int).validate_python("x")
    assert str(ToolError.arguments(caught.value)).startswith("the arguments do not fit: arguments:")


# ── where tools come from ─────────────────────────────────────────────────────


@dataclass
class FakeEntryPoint:
    name: str
    target: object

    @property
    def value(self) -> str:
        return f"fake:{self.name}"

    def load(self) -> object:
        if isinstance(self.target, BaseException):
            raise self.target
        return self.target


@dataclass
class Registry:
    """The allowed entry points, counting how often they are asked for."""

    found: list[FakeEntryPoint]
    asked: int = 0

    def __call__(self, group: str) -> list[EntryPoint]:
        assert group == ENTRY_POINT_GROUP
        self.asked += 1
        return list(self.found)


def with_tools(tools: JsonObject, *, writer: list[str] | None = None) -> Flow:
    """The review example with ``tools``, the writer offered ``writer`` of them."""
    raw = waldiez.load(HERE / "flows" / "review.waldiez").flow.to_json()
    put(raw, "tools", tools)
    offered: list[JsonValue] = [*(tools if writer is None else writer)]
    put(raw, "participants.writer.tools", offered)
    return waldiez.load(raw).flow


def problems(caught: pytest.ExceptionInfo[FlowError]) -> list[str]:
    return [str(p) for p in caught.value.problems]


def test_a_registered_tool_comes_from_an_allowed_entry_point() -> None:
    registry = Registry([FakeEntryPoint("math.add", add), FakeEntryPoint("text.shout", shout)])
    flow = with_tools(
        {
            "plus": {"kind": "registered", "name": "math.add"},
            "loud": {"kind": "registered", "name": "text.shout", "description": "Shouts."},
        }
    )
    made = resolve(flow, entry_points=registry)
    assert [spec["name"] for t in made.values() for spec in t.specs] == ["plus", "loud"]
    assert made["loud"].specs[0]["description"] == "Shouts."
    assert registry.asked == 1
    # a flow with no registered tools never looks
    _ = resolve(with_tools({}), entry_points=registry)
    assert registry.asked == 1


def test_a_tool_that_cannot_be_made_is_refused_with_every_other() -> None:
    registry = Registry(
        [
            FakeEntryPoint("broken", ImportError("no module named 'nope'")),
            FakeEntryPoint("constant", 42),
            FakeEntryPoint("spread", spread),
        ]
    )
    flow = with_tools(
        {
            "missing": {"kind": "registered", "name": "not.there"},
            "broken": {"kind": "registered", "name": "broken"},
            "constant": {"kind": "registered", "name": "constant"},
            "spread": {"kind": "registered", "name": "spread"},
            "local": {"kind": "module", "ref": "tools:local"},
        }
    )
    with pytest.raises(FlowError, match="some of this flow's tools cannot be made") as caught:
        _ = resolve(flow, entry_points=registry)
    assert problems(caught) == [
        (
            "/tools/missing/name: no tool 'not.there' is registered: a package registers it in"
            " the entry-point group 'waldiez.tools', and the deployment names that package in"
            " WACTORZ_EXTENSIONS"
        ),
        "/tools/broken: cannot be loaded: ImportError: no module named 'nope'",
        "/tools/constant: int is not a function",
        "/tools/spread: spread cannot be a tool: *items takes no named arguments",
        "/tools/local/ref: a module tool needs the flow's folder to import from",
    ]


def write(folder: Path, files: Mapping[str, str]) -> Path:
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        _ = path.write_text(text, "utf-8")
    return folder


async def test_two_at_once_import_one_after_the_other(tmp_path: Path) -> None:
    log = tmp_path / "log"
    source = (
        "import time\nfrom pathlib import Path\n"
        f"with Path({str(log)!r}).open('a') as log:\n"
        "    print('in', file=log, flush=True)\n    time.sleep(0.05)\n"
        "    print('out', file=log)\n"
        "def ping() -> str:\n    return 'pong'\n"
    )
    folder = write(tmp_path / "flow", {"slow.py": source})
    flow = with_tools({"ping": {"kind": "module", "ref": "slow:ping"}})
    both = [asyncio.to_thread(resolve, flow, folder=folder) for _ in range(2)]
    for made in await asyncio.gather(*both):
        assert await made["ping"].call("ping", {}) == "pong"
    assert log.read_text("utf-8").split() == ["in", "out", "in", "out"]


async def test_a_module_tool_is_imported_from_the_flow_folder(tmp_path: Path) -> None:
    folder = write(
        tmp_path,
        {
            "tools.py": "def lookup(order: str) -> dict:\n    return {'order': order}\n",
            "pkg/__init__.py": "def ping() -> str:\n    return 'pong'\n",
            "pkg/deep.py": (
                "from .half import half\n\nasync def twice(n: int) -> int:\n"
                "    return half(n) * 4\n"
            ),
            "pkg/half.py": "def half(n: int) -> int:\n    return n // 2\n",
        },
    )
    flow = with_tools(
        {
            "lookup": {"kind": "module", "ref": "tools:lookup"},
            "ping": {"kind": "module", "ref": "pkg:ping"},
            "twice": {"kind": "module", "ref": "pkg.deep:twice"},
        }
    )
    made = resolve(flow, folder=folder)
    assert await made["lookup"].call("lookup", {"order": "A1"}) == {"order": "A1"}
    assert await made["ping"].call("ping", {}) == "pong"
    assert await made["twice"].call("twice", {"n": 4}) == 4 * 2
    assert "tools" not in sys.modules or sys.modules["tools"].__file__ != str(folder / "tools.py")
    # Read afresh by each resolve (a run after an edit runs the edit); a tool made keeps its own.
    _ = write(folder, {"pkg/half.py": "def half(n: int) -> int:\n    return n\n"})
    again = resolve(flow, folder=folder)
    assert await again["twice"].call("twice", {"n": 4}) == 4 * 4
    assert await made["twice"].call("twice", {"n": 4}) == 4 * 2


def test_a_module_that_cannot_be_imported_is_named(tmp_path: Path) -> None:
    folder = write(
        tmp_path,
        {
            "bad.py": "raise RuntimeError('boom')\n",
            "ok.py": "x = 1\n",
            "needs.py": "import not_installed_here\n",
        },
    )
    flow = with_tools(
        {
            "gone": {"kind": "module", "ref": "nowhere:fn"},
            "bad": {"kind": "module", "ref": "bad:fn"},
            "attr": {"kind": "module", "ref": "ok:fn"},
            "deep": {"kind": "module", "ref": "nowhere.deep:fn"},
            "needs": {"kind": "module", "ref": "needs:fn"},
        }
    )
    with pytest.raises(FlowError) as caught:
        _ = resolve(flow, folder=folder)
    found = problems(caught)
    assert (
        found[0] == f"/tools/gone: cannot be loaded: ImportError: no module 'nowhere' in {folder}"
    )
    assert found[3] == (
        f"/tools/deep: cannot be loaded: ImportError: no module 'nowhere.deep' in {folder}"
    )
    assert found[4] == (
        "/tools/needs: cannot be loaded: ModuleNotFoundError: No module named 'not_installed_here'"
    )
    assert found[1] == "/tools/bad: cannot be loaded: RuntimeError: boom"
    assert found[2].startswith("/tools/attr: cannot be loaded: AttributeError:")
    # a module that failed is not kept half-imported: fixed, it loads
    _ = write(folder, {"bad.py": "def fn() -> int:\n    return 1\n"})
    assert list(
        resolve(with_tools({"bad": {"kind": "module", "ref": "bad:fn"}}), folder=folder)
    ) == ["bad"]


# ── names a participant is offered ────────────────────────────────────────────


@dataclass
class Named:
    """A toolset offering these names (as an MCP server's would)."""

    names: tuple[str, ...]

    @property
    def specs(self) -> list[ToolSpec]:
        return [{"name": n, "description": n, "parameters": {}} for n in self.names]

    async def call(self, name: str, arguments: Mapping[str, object]) -> JsonValue:
        return [name, len(arguments)]


def test_a_name_offered_twice_or_kept_by_the_engine_is_refused() -> None:
    flow = with_tools(
        {
            "a": {"kind": "registered", "name": "a"},
            "b": {"kind": "registered", "name": "b"},
            "c": {"kind": "registered", "name": "c"},
        }
    )
    toolsets: dict[str, Toolset] = {
        "a": Named(("search", "handoff")),
        "b": Named(("search", "finish")),
    }
    assert [str(p) for p in clashes(flow, toolsets)] == [
        "/participants/writer/tools/0: 'handoff' is the engine's own tool name",
        "/participants/writer/tools/1: 'search' is offered by 'a' too",
        "/participants/writer/tools/1: 'finish' is the engine's own tool name",
    ]


def test_only_llm_participants_are_offered_tools() -> None:
    support = waldiez.load(HERE / "flows" / "support.waldiez").flow
    assert clashes(support, {"kb": Named(("search",))}) == []


def test_a_tool_named_for_the_engine_refuses_the_flow() -> None:
    flow = with_tools({"finish": {"kind": "registered", "name": "done"}})
    with pytest.raises(FlowError) as caught:
        _ = resolve(flow, entry_points=Registry([FakeEntryPoint("done", add)]))
    assert problems(caught) == [
        "/participants/writer/tools/0: 'finish' is the engine's own tool name"
    ]
