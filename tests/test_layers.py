# SPDX-License-Identifier: Apache-2.0
"""The layers as Python loads them: the format and the engine come without wactorz.

`lint-imports` checks which module imports which; this checks what importing
one runs, which includes every parent package's ``__init__``.
"""

import subprocess
import sys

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
