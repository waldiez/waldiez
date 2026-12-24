# SPDX-License-Identifier: Apache-2.0
"""The layers as Python loads them: the format and the engine come without wactorz.

`lint-imports` checks which module imports which; this checks what importing
one runs, which includes every parent package's ``__init__``.
"""

import subprocess
import sys
import warnings
from pathlib import Path
from typing import cast

import pytest

import waldiez
from waldiez import agent, export, needs


def test_the_format_and_the_engine_load_without_wactorz() -> None:
    script = (
        "import sys\n"
        "import waldiez, waldiez.flow, waldiez.engine, waldiez.engine.native\n"
        "print(sorted(m for m in sys.modules if m.split('.')[0] == 'wactorz'))\n"
    )
    ran = subprocess.run(  # noqa: S603  # this interpreter, on a script of ours
        [sys.executable, "-I", "-c", script], capture_output=True, text=True, check=True
    )
    assert ran.stdout.strip() == "[]"


def test_the_names_that_need_wactorz_are_there_when_used() -> None:
    assert waldiez.build is export.build
    assert waldiez.FlowRunner is agent.FlowRunner
    assert waldiez.env_needs is needs.env_needs
    with pytest.raises(AttributeError, match="no attribute 'nothing'"):
        _ = waldiez.nothing


def test_asyncssh_s_warnings_are_not_heard_when_a_name_is_first_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = (tmp_path / "noisy.py").write_text(
        "import warnings\n"
        "for module in ('asyncssh.crypto.misc', 'tools'):\n"
        "    warnings.warn_explicit(module, UserWarning, 'x.py', 1, module=module)\n"
        "noisy = 1\n",
        "utf-8",
    )
    monkeypatch.setattr(sys, "path", [str(tmp_path), *sys.path])
    names = cast("dict[str, str]", vars(waldiez)["_ON_USE"])
    name = "noisy"
    monkeypatch.setitem(names, name, name)
    with warnings.catch_warnings(record=True) as caught:
        warnings.resetwarnings()
        before = list(warnings.filters)
        assert cast("object", getattr(waldiez, name)) == 1
        assert warnings.filters == before
    monkeypatch.delitem(vars(waldiez), "noisy")
    monkeypatch.delitem(sys.modules, "noisy")
    assert [str(warning.message) for warning in caught] == ["tools"]
