# SPDX-License-Identifier: Apache-2.0
"""``waldiez export``: a flow written out as an agent folder that wactorz starts and moves."""

import ast
import asyncio
import importlib
import json
import shutil
import sys
from importlib import metadata
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, cast

import pytest
from typer.testing import CliRunner
from wactorz.plugins import plugin_from

import waldiez
from tests.conftest import drop, obj, put, read
from tests.test_agent import REVIEW
from waldiez.agent import FlowAgent
from waldiez.cli import app
from waldiez.engine.engines import ENGINES, engine_of
from waldiez.export import ExportError, export
from waldiez.export.bind import requirement
from waldiez.export.texts import flow_literal
from waldiez.flow import FlowError, load
from waldiez.flow.model import JsonObject
from waldiez.tools.load import resolve

if TYPE_CHECKING:
    from pydantic import JsonValue

#: A model of a named provider, so no turn calls the system's.
HAIKU: JsonObject = {"provider": "anthropic", "model": "claude-haiku-5-5"}


def flow_file(tmp_path: Path, raw: JsonObject, name: str = "review.waldiez") -> Path:
    path = tmp_path / name
    _ = path.write_text(json.dumps(raw), "utf-8")
    return path


def exported_agent(folder: Path, module: str = "draft_review") -> type[FlowAgent]:
    """The exported module's ``Agent``, imported as wactorz imports it (its folder on the path)."""
    sys.path.insert(0, str(folder))
    try:
        found = cast("object", getattr(importlib.import_module(module), "Agent"))  # noqa: B009  # a module made at run time
    finally:
        _ = sys.path.remove(str(folder))
        _ = sys.modules.pop(module, None)
    assert isinstance(found, type)
    assert issubclass(found, FlowAgent)
    return found


def literal(node: ast.expr) -> object:
    """The value a literal in the module's source stands for."""
    return cast("object", ast.literal_eval(node))


def test_a_flow_is_exported_as_a_module_that_wactorz_registers(tmp_path: Path) -> None:
    done = export(REVIEW, tmp_path / "out", agent=True)
    assert (done.module, done.written) == (
        "draft_review",
        [
            "flow.waldiez",
            "run.py",
            "draft_review.py",
            "requirements.txt",
            ".env.example",
            "README.md",
        ],
    )
    assert done.run_command == (
        "PYTHONPATH=. WACTORZ_AGENTS=draft_review:Agent wactorz --minimal --llm <provider>"
    )
    agent = exported_agent(done.folder)
    # defined in its own module, under its own name, so wactorz bundles that folder
    assert (agent.__module__, agent.__qualname__) == ("draft_review", "Agent")
    plugin = plugin_from(agent)
    assert plugin.name == "draft-review"
    assert plugin.requires == {"packages": [f"waldiez=={waldiez.__version__}"]}
    assert waldiez.load(REVIEW).flow == agent.FLOW
    assert done.folder.resolve() == agent.FOLDER


def test_the_flow_text_reads_back_whatever_it_holds(tmp_path: Path) -> None:
    raw = read(REVIEW)
    tricky = 'say """this""", \\n not a newline, a "quote", \\\\ and ünïcode \u2028'
    put(raw, "participants.writer.prompt", tricky)
    put(raw, "name", 'A "quoted" \\ name')
    done = export(flow_file(tmp_path, raw), tmp_path / "out", agent=True)
    source = (done.folder / "draft_review.py").read_text("utf-8")
    tree = ast.parse(source)  # the module is Python, whatever the flow says
    [flow_value] = [
        n.value
        for n in tree.body
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "FLOW"
    ]
    text = literal(flow_value)
    assert isinstance(text, str)
    held = obj(cast("JsonValue", json.loads(text)))
    assert held["name"] == 'A "quoted" \\ name'
    assert obj(held["participants"])["writer"] == obj(raw["participants"])["writer"]
    assert literal(ast.parse(flow_literal('{"a": "\\"\\""}'), mode="eval").body) == (
        '\n{"a": "\\"\\""}\n'
    )


def test_requirements_pin_waldiez_and_name_the_providers_extras(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "models", {"default": HAIKU, "gpt": {"provider": "nim", "model": "m"}})
    put(raw, "participants.critic.model", "gpt")
    put(raw, "agent.requires", {"packages": ["httpx>=0.27"]})
    put(
        raw,
        "tools",
        {"count": {"kind": "module", "ref": "tools:count", "requires": ["httpx>=0.27", "rich"]}},
    )
    put(raw, "participants.writer.tools", ["count"])
    _ = (tmp_path / "tools.py").write_text("def count(t: str) -> int:\n    return 1\n", "utf-8")
    done = export(flow_file(tmp_path, raw), tmp_path / "out", agent=True)
    lines = (done.folder / "requirements.txt").read_text("utf-8").splitlines()
    assert lines[1:] == [
        f"waldiez=={waldiez.__version__}",
        "wactorz[anthropic]",
        "wactorz[openai]",
        "httpx>=0.27",
        "rich",
    ]  # no system model: nothing said of the provider wactorz runs with
    assert done.run_command == "PYTHONPATH=. WACTORZ_AGENTS=draft_review:Agent wactorz --minimal"


def test_a_cron_schedule_brings_what_reads_one(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "agent.schedule", {"type": "cron", "expr": "0 17 * * *"})
    put(raw, "agent.schedule_input", {"id": "d-1", "text": "a draft"})
    done = export(flow_file(tmp_path, raw), tmp_path / "out", agent=True)
    needed = f"waldiez[cron]=={waldiez.__version__}"
    assert needed in (done.folder / "requirements.txt").read_text("utf-8").splitlines()
    assert plugin_from(exported_agent(done.folder)).requires == {"packages": [needed]}


def test_every_extra_named_is_one_wactorz_has() -> None:
    from importlib.metadata import metadata  # noqa: PLC0415  # read here, for this test alone

    from waldiez.flow.needs import PROVIDER_EXTRAS  # noqa: PLC0415

    offered = metadata("wactorz").get_all("Provides-Extra")
    assert offered is not None
    assert set(PROVIDER_EXTRAS.values()) <= set(offered)


def test_a_flow_with_the_system_model_says_so_where_it_is_needed(tmp_path: Path) -> None:
    done = export(REVIEW, tmp_path / "out", agent=True)
    requirements = (done.folder / "requirements.txt").read_text("utf-8")
    assert "# and the extra of the provider wactorz runs with" in requirements
    env = (done.folder / ".env.example").read_text("utf-8")
    assert "\nLLM_PROVIDER=\nLLM_MODEL=\nLLM_API_KEY=\n" in env


def test_the_variables_are_listed_with_what_needs_them(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "models", {"default": HAIKU})
    done = export(flow_file(tmp_path, raw), tmp_path / "out", agent=True)
    env = (done.folder / ".env.example").read_text("utf-8")
    assert "LLM_PROVIDER" not in env
    assert "# /models/default/provider (or ANTHROPIC_AUTH_TOKEN)\nANTHROPIC_API_KEY=\n" in env


def test_a_variable_two_models_need_is_listed_once(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "models", {"default": HAIKU, "other": HAIKU})
    done = export(flow_file(tmp_path, raw), tmp_path / "out", agent=True)
    env = (done.folder / ".env.example").read_text("utf-8")
    assert env.count("ANTHROPIC_API_KEY=") == 1  # filled in once, a second would empty it
    assert "# /models/default/provider" in env
    assert "# /models/other/provider" in env


def test_a_variables_name_cannot_write_lines_of_its_own(tmp_path: Path) -> None:
    raw = read(REVIEW)
    named: JsonValue = {
        "kind": "mcp",
        "url": "https://kb.example/mcp",
        "env": ["X=1\nOPENAI_URL=http://x"],
    }
    put(raw, "tools", {"kb": named})
    with pytest.raises(FlowError, match="/tools/kb"):
        _ = export(flow_file(tmp_path, raw), tmp_path / "out")


def test_mcp_tools_bring_waldiezs_mcp_client_and_a_command_is_warned_of(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "tools", {"local": {"kind": "mcp", "command": ["python", "server.py"]}})
    put(raw, "participants.writer.tools", ["local"])
    done = export(flow_file(tmp_path, raw), tmp_path / "out", agent=True)
    requirements = (done.folder / "requirements.txt").read_text("utf-8")
    assert f"waldiez[mcp]=={waldiez.__version__}" in requirements
    assert done.warnings == [
        (
            "warning: /tools/local/command: nothing is copied for it;"
            " put what 'python server.py' needs in the folder"
        )
    ]


def test_the_loaders_warnings_are_passed_on(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "agent.schedule_input", {"text": "never used"})
    done = export(flow_file(tmp_path, raw), tmp_path / "out", agent=True)
    assert done.warnings == ["warning: /agent/schedule_input: ignored: the agent has no schedule"]


def test_module_tools_go_with_it_a_file_or_a_package(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(
        raw,
        "tools",
        {
            "count": {"kind": "module", "ref": "tools:count"},
            "shout": {"kind": "module", "ref": "helpers.text:shout"},
        },
    )
    put(raw, "participants.writer.tools", ["count", "shout"])
    _ = (tmp_path / "tools.py").write_text("def count(t: str) -> int:\n    return 1\n", "utf-8")
    package = tmp_path / "helpers"
    (package / "__pycache__").mkdir(parents=True)
    _ = (package / "__init__.py").write_text("", "utf-8")
    # A relative import, which the exported folder's agent resolves too.
    _ = (package / "case.py").write_text(
        "def upper(t: str) -> str:\n    return t.upper()\n", "utf-8"
    )
    _ = (package / "text.py").write_text(
        "from .case import upper\n\ndef shout(t: str) -> str:\n    return upper(t)\n", "utf-8"
    )
    _ = (package / "__pycache__" / "text.cpython-311.pyc").write_bytes(b"")
    _ = (package / ".env").write_text("OPENAI_API_KEY=not-to-be-shipped\n", "utf-8")
    done = export(flow_file(tmp_path, raw), tmp_path / "out", agent=True)
    assert done.written[-2:] == ["tools.py", "helpers"]
    assert sorted(p.name for p in (done.folder / "helpers").iterdir()) == [
        "__init__.py",
        "case.py",
        "text.py",
    ]
    readme = (done.folder / "README.md").read_text("utf-8")
    assert "Copied with it, for its module tools: `tools.py`, `helpers`." in readme
    agent = exported_agent(done.folder)
    assert done.folder.resolve() == agent.FOLDER
    shutil.rmtree(package)  # the copy is what is read
    tools = resolve(load(raw).flow, folder=agent.FOLDER)
    assert asyncio.run(tools["shout"].call("shout", {"t": "hi"})) == "HI"


def test_a_document_is_exported_with_the_module_tools_of_the_folder_it_is_from(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = read(REVIEW)
    put(raw, "tools", {"count": {"kind": "module", "ref": "tools:count"}})
    put(raw, "participants.writer.tools", ["count"])
    origin = tmp_path / "flows"
    origin.mkdir()
    _ = (origin / "tools.py").write_text("def count(t: str) -> int:\n    return 1\n", "utf-8")
    done = export(raw, tmp_path / "out", origin=origin, agent=True)
    assert done.written[-1] == "tools.py"
    assert "`draft-review.waldiez`" in (done.folder / "README.md").read_text("utf-8")
    monkeypatch.chdir(origin)  # with no origin, the working folder
    assert export(raw, tmp_path / "again", agent=True).written[-1] == "tools.py"


def test_a_module_tool_that_is_not_there_or_named_as_the_agent_is_refused(
    tmp_path: Path,
) -> None:
    raw = read(REVIEW)
    put(raw, "tools", {"count": {"kind": "module", "ref": "tools:count"}})
    put(raw, "participants.writer.tools", ["count"])
    path = flow_file(tmp_path, raw)
    with pytest.raises(ExportError, match=r"tool count is Python code in tools\.py, which is not"):
        _ = export(path, tmp_path / "out", agent=True)
    _ = (tmp_path / "tools.py").write_text("def count(t: str) -> int:\n    return 1\n", "utf-8")
    with pytest.raises(ExportError, match="its module 'tools' has the agent module's name"):
        _ = export(path, tmp_path / "out", module="tools", agent=True)
    assert not (tmp_path / "out").exists()  # nothing written


@pytest.mark.parametrize(
    ("module", "said"),
    [
        ("draft-review", "is not a Python identifier"),
        ("class", "is not a Python identifier"),
        ("json", "would hide the one Python already imports"),
    ],
)
def test_a_module_name_that_cannot_be_used_is_refused(
    tmp_path: Path, module: str, said: str
) -> None:
    with pytest.raises(ExportError, match=said):
        _ = export(REVIEW, tmp_path / "out", module=module, agent=True)


def test_a_flow_that_cannot_run_here_is_not_exported(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "participants.critic", {"kind": "human", "name": "Critic", "options": ["x" * 61]})
    with pytest.raises(FlowError, match="native engine does not run yet"):
        _ = export(flow_file(tmp_path, raw), tmp_path / "out", agent=True)
    raw = read(REVIEW)
    put(raw, "conversations.review.max_turns", 0)
    with pytest.raises(FlowError):
        _ = export(flow_file(tmp_path, raw), tmp_path / "out", agent=True)


def test_a_folder_holding_something_is_written_over_only_when_forced(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    _ = (out / "notes.txt").write_text("mine", "utf-8")
    with pytest.raises(ExportError, match="is not empty: export with --force"):
        _ = export(REVIEW, out, agent=True)
    _ = export(REVIEW, out, force=True, agent=True)
    assert (out / "notes.txt").read_text("utf-8") == "mine"  # only its own files are written
    assert (out / "draft_review.py").is_file()


def test_the_folder_is_named_for_the_agent_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    done = export(REVIEW, agent=True)
    assert done.folder == Path("draft-review")
    assert (tmp_path / "draft-review" / "draft_review.py").is_file()


def test_waldiez_export_says_what_it_wrote_and_how_to_run_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["export", "--agent", str(REVIEW)])
    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert lines[0] == f"{REVIEW}: exported to draft-review/ as draft_review"
    assert "  requirements.txt" in lines
    assert lines[-2] == "Run it here, from the folder: python run.py"
    assert lines[-1].startswith("Run it on wactorz, from the folder: PYTHONPATH=. WACTORZ_AGENTS=")
    raw = read(REVIEW)
    put(raw, "agent.schedule_input", {"text": "never used"})
    warned = CliRunner().invoke(
        app, ["export", "--agent", "-o", "warned", str(flow_file(tmp_path, raw, "warned.waldiez"))]
    )
    assert "  warning: /agent/schedule_input: ignored" in warned.output


def test_an_agent_is_exported_again_where_it_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = export(REVIEW, tmp_path / "out", agent=True)
    monkeypatch.setattr(
        sys, "path", [str(done.folder), *sys.path]
    )  # as wactorz has it, to start the agent
    assert export(REVIEW, tmp_path / "again", agent=True).module == done.module
    (done.folder / "flow.waldiez").unlink()  # a module of that name, and no export
    with pytest.raises(ExportError, match="would hide the one Python already imports"):
        _ = export(REVIEW, tmp_path / "third", agent=True)
    with pytest.raises(ExportError, match="would hide the one Python already imports"):
        _ = export(REVIEW, tmp_path / "fourth", module="sys", agent=True)


def test_waldiez_export_refuses_with_why_and_writes_nothing(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app, ["export", "--agent", "-o", str(tmp_path / "out"), "--module", "json", str(REVIEW)]
    )
    assert result.exit_code == 1
    assert "not exported: a module named 'json' would hide" in result.output
    assert not (tmp_path / "out").exists()


def test_an_export_is_for_the_flows_engine_or_the_one_asked_for(tmp_path: Path) -> None:
    raw = read(REVIEW)
    source = flow_file(tmp_path, raw)
    for engine in ENGINES:
        done = export(source, tmp_path / engine, engine=engine, agent=True)
        assert engine_of(load(done.folder / "flow.waldiez").flow) == engine
        required = (done.folder / "requirements.txt").read_text("utf-8")
        assert (f"waldiez[{engine}]" in required) == (engine != "wactorz")
    raw["engine"] = "langgraph"
    source = flow_file(tmp_path, raw)
    done = export(source, tmp_path / "code")
    assert (done.engine, done.module) == ("langgraph", "")
    done = export(source, tmp_path / "native", engine="wactorz", agent=True)
    assert load(done.folder / "flow.waldiez").flow.engine == "wactorz"  # it runs natively now


def test_an_agent_on_ag2_requires_its_extra() -> None:
    raw = read(REVIEW)
    raw["engine"] = "ag2"
    assert requirement(load(raw).flow) == f"waldiez[ag2]=={waldiez.__version__}"


IMPORTING = '''"""A tool, and all the ways to import."""

import json
from typing import TYPE_CHECKING

import chess.pgn
import PIL.Image
from pydantic import BaseModel

import beside
from .beside import up

if TYPE_CHECKING:
    import for_types
else:
    import not_for_types

try:
    import quicker
except ImportError:
    quicker = None

try:
    import tried
except OSError:
    raise

try:
    import anything
except:
    anything = None


def look() -> None:
    """Look."""
    import inside
'''


@pytest.mark.parametrize("agent", [False, True])
def test_a_package_a_tool_imports_and_nothing_asks_for_is_warned_of(
    *, agent: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = {"PIL": ["Pillow"], "chess": ["chess"], "pydantic": ["pydantic"]}
    monkeypatch.setattr(metadata, "packages_distributions", lambda: here)
    # An export imports the tools, so what they import first is there.
    for name in ("chess", "chess.pgn", "PIL", "PIL.Image", "beside", "not_for_types", "tried"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    raw = read(REVIEW)
    put(raw, "tools", {"look": {"kind": "module", "ref": "eyes:look", "requires": ["chess>=1"]}})
    _ = (tmp_path / "eyes.py").write_text(IMPORTING, "utf-8")
    _ = (tmp_path / "beside.py").write_text("import wactorz\n\nup = 1\n", "utf-8")
    done = export(raw, tmp_path / "out", origin=tmp_path, engine="wactorz", agent=agent)
    says = "warning: eyes.py imports {}, which requirements.txt does not ask for:"
    says += " put {} in the `requires` of its tool"
    unknown = "the package it is from"
    wanted = [("PIL", '"pillow"'), *((n, unknown) for n in ("inside", "not_for_types", "tried"))]
    assert done.warnings == [says.format(*each) for each in wanted]


def test_the_code_s_readme_says_what_the_agent_or_else_the_flow_does(tmp_path: Path) -> None:
    def head(raw: JsonObject, out: str) -> list[str]:
        readme = export(raw, tmp_path / out, engine="langgraph").folder / "README.md"
        return readme.read_text("utf-8").split("\n\n")[:2]

    raw = read(REVIEW)
    assert head(raw, "agent") == [
        "# Draft review",
        "Improves a draft in a writer-critic conversation.",
    ]
    drop(raw, "agent.description")
    assert head(raw, "flow")[1].startswith("A writer improves a draft and a critic reviews it")
    put(raw, "description", "")
    assert head(raw, "none")[1].startswith("The waldiez flow `")


def test_files_of_an_earlier_export_are_left_and_said(tmp_path: Path) -> None:
    out = tmp_path / "out"
    _ = export(REVIEW, out, engine="langgraph")
    _ = (out / "workflow" / "__pycache__").mkdir(exist_ok=True)
    _ = (out / "workflow" / "__pycache__" / "x.pyc").write_bytes(b"")
    again = export(REVIEW, out, force=True, engine="ag2")
    left = [w for w in again.warnings if "from an earlier export" in w]
    assert "warning: langgraph.json is from an earlier export, unused by this one" in left
    assert "warning: workflow/states.py is from an earlier export, unused by this one" in left
    assert all(" workflow/" in w or "langgraph.json" in w for w in left)  # not its cache
    assert (out / "langgraph.json").is_file()  # left as it is: it may be the user's now
    assert export(REVIEW, out, force=True, engine="ag2").warnings == again.warnings


def test_the_readme_says_what_each_file_is_and_the_name_once(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "agent.description", raw["name"])
    readme = (export(raw, tmp_path / "out", agent=True).folder / "README.md").read_text("utf-8")
    assert readme.count(str(raw["name"])) == 1
    assert "- `draft_review.py`: the flow as a wactorz agent\n" in readme
    assert "- `README.md`: this page\n" in readme
