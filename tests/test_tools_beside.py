# SPDX-License-Identifier: Apache-2.0
"""The Python files beside a flow: found, followed through their imports, and missed."""

import json
from pathlib import Path

import pytest

import waldiez
from tests.conftest import put
from waldiez.cli.flows import validation
from waldiez.export import export
from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject
from waldiez.tools import resolve
from waldiez.tools.beside import missing_modules, with_imported


def _written(folder: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (folder / name).parent.mkdir(exist_ok=True)
        _ = (folder / name).write_text(text, "utf-8")


@pytest.fixture(name="counting")
def flow_with_a_tool(review: JsonObject, tmp_path: Path) -> Path:
    """The review flow in a folder, its writer with a tool from ``tools.py``."""
    put(review, "tools", {"count": {"kind": "module", "ref": "tools:count"}})
    put(review, "participants.writer.tools", ["count"])
    flow = tmp_path / "review.waldiez"
    _ = flow.write_text(json.dumps(review), "utf-8")
    return flow


def test_what_a_module_imports_beside_it_is_found_wherever_it_is(tmp_path: Path) -> None:
    files = {
        "tools.py": "import json\nfrom .one import a\nfrom . import two, gone\nfrom os import path",
        "one.py": "from .tools import count\nfrom .package.inner import b",
        "two.py": "def",
        "package/__init__.py": "",
        "package/inner.py": "from .other import c\nfrom ..three import d",
        "package/other.py": "",
        "three.py": "",
        "unused.py": "",
    }
    _written(tmp_path, files)
    found = [p.name for p in with_imported(tmp_path, [tmp_path / "tools.py"])]
    assert found == ["tools.py", "one.py", "two.py", "package", "three.py"]


def test_an_export_takes_what_its_tools_import(counting: Path, tmp_path: Path) -> None:
    helped = "from .helpers import one\n\ndef count(t: str) -> int:\n    return one(t)\n"
    _written(
        tmp_path, {"tools.py": helped, "helpers.py": "def one(t: str) -> int:\n    return 1\n"}
    )
    done = export(counting, tmp_path / "out")
    assert done.written[-2:] == ["tools.py", "helpers.py"]
    assert "count" in resolve(waldiez.load(counting).flow, folder=done.folder)


def test_a_plain_import_of_a_file_beside_is_told_how_to_be_written(
    counting: Path, tmp_path: Path
) -> None:
    _written(tmp_path, {"tools.py": "from helpers import one", "helpers.py": "one = 1"})
    with pytest.raises(FlowError, match=r"'helpers' is beside the flow: import it as \.helpers"):
        _ = resolve(waldiez.load(counting).flow, folder=tmp_path)


def test_a_flow_without_its_tools_file_is_valid_with_a_warning(
    counting: Path, tmp_path: Path
) -> None:
    (problem,) = validation(counting, "export")
    assert (problem.severity, problem.pointer) == ("warning", "/tools/count/ref")
    assert problem.message.startswith("it needs tools.py beside the flow")
    _written(tmp_path, {"tools.py": ""})
    assert validation(counting, "export") == []


def test_only_module_tools_need_a_file(review: JsonObject, tmp_path: Path) -> None:
    put(review, "tools", {"search": {"kind": "registered", "name": "web.search"}})
    put(review, "participants.writer.tools", ["search"])
    assert missing_modules(waldiez.load(review).flow, tmp_path) == []
