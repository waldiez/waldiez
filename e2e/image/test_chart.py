# SPDX-License-Identifier: Apache-2.0
"""The currency chart's sandbox, in a real container: it draws, and it is held to its limits."""

import json
from pathlib import Path

import pytest

from scripts.notebooks import EXAMPLES
from waldiez.flow import load
from waldiez.tools import resolve

CHART = """
import pandas
rates = pandas.read_csv("rates.csv", index_col="date")
rates.plot().figure.savefig("chart.png")
"""
#: What the sandbox is for: each of these must fail there.
TRIED = """
import os, pathlib, socket
def tried(what):
    try:
        what()
    except OSError:
        return False
    return True
done = {
    "root": os.getuid() == 0,
    "wrote": tried(lambda: pathlib.Path("/usr/x").write_text("x")),
    "network": tried(lambda: socket.create_connection(("1.1.1.1", 53), timeout=3)),
}
raise SystemExit(str(sorted(name for name, could in done.items() if could)))
"""


async def drawn(code: str, folder: Path) -> dict[str, object]:
    """What the example's tool gives for ``code``, once a person has said "run"."""
    path = EXAMPLES / "currency-chart" / "currency-chart.waldiez"
    tools = resolve(load(path).flow, folder=path.parent)
    given = {"code": code, "csv": "date,USD\n2026-09-01,1.1\n2026-09-02,1.2\n", "answer": "run"}
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(folder)  # the chart is kept in the folder the flow was started from
        return json.loads(json.dumps(await tools["draw"].call("draw", {**given})))


async def test_a_program_draws_its_chart(tmp_path: Path) -> None:
    kept = await drawn(CHART, tmp_path)
    assert kept["problem"] == ""
    assert Path(str(kept["chart"])).parent == tmp_path / "charts"


async def test_a_program_can_reach_nothing(tmp_path: Path) -> None:
    kept = await drawn(TRIED, tmp_path)
    assert str(kept["problem"]).strip() == "[]"


async def test_a_program_cannot_fill_this_computer_s_memory(tmp_path: Path) -> None:
    flood = "with open('/proc/1/fd/1', 'w') as out:\n    while True: out.write('x' * 10**6)"
    kept = await drawn(flood, tmp_path)
    assert kept == {"problem": "it sent back too much", "chart": ""}
