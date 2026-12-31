# SPDX-License-Identifier: Apache-2.0
"""Fixtures and small helpers for editing flow JSON in tests.

Flows are plain JSON here, edited by dotted paths (``"participants.writer.model"``,
list items by index), so a test reads as the change it makes to a file.
"""

import copy
import json
import os
import time
from pathlib import Path
from typing import ClassVar, cast

import pytest
from pydantic import JsonValue

from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject

HERE = Path(__file__).parent
FLOWS = sorted((HERE / "flows").glob("*.waldiez"))
CONFORMANCE = sorted((HERE / "conformance").glob("*.json"))

#: How long a test waits for something to hold before it fails: what it waits on
#: usually holds at once, so this is only how long a slow machine may take (a CI
#: runner), under pytest-timeout's limit.
PATIENCE = 30.0

#: How long a program a test started may take: under the test's own limit (longer where CI's
#: machines are slow, `PYTEST_TIMEOUT`), so that where it was is said.
PROGRAM_S = float(os.environ.get("PYTEST_TIMEOUT", "60")) - 5
#: What a program a test started was doing, when it ended over `SLOW_S` into the test: told
#: at the end.
SLOW: list[str] = []
#: When the test going began, its fixtures included.
BEGAN: list[float] = [0.0]
SLOW_S = 15.0


def pytest_runtest_logstart() -> None:
    """Time each test from before its fixtures, as its time limit does."""
    BEGAN[0] = time.monotonic()


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """Say which programs were slow, and where they were: a test that passed says nothing."""
    for told in SLOW:
        terminalreporter.section("slow program")
        terminalreporter.write_line(told)


class Published:
    """Put in front of an agent's class: records what it publishes instead of sending it."""

    sent: ClassVar[list[tuple[str, JsonValue]]] = []

    async def publish(self, topic: str, payload: JsonValue, **_kwargs: object) -> None:
        Published.sent.append((topic, payload))


@pytest.fixture(autouse=True)
def fresh_published() -> None:
    """Every test starts with nothing published, whatever ran before it."""
    Published.sent = []


@pytest.fixture(autouse=True)
def state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where agents keep their state in a test: its own folder, never the repo's ``./state``."""
    folder = tmp_path / "state"
    monkeypatch.setenv("WACTORZ_STATE_DIR", str(folder))
    return folder


def read(path: Path) -> JsonObject:
    """A JSON object from a file."""
    return obj(cast("JsonValue", json.loads(path.read_text("utf-8"))))


def obj(value: JsonValue) -> JsonObject:
    """``value``, which a test expects to be a JSON object."""
    assert isinstance(value, dict), value
    return value


def node(doc: JsonValue, path: str) -> JsonValue:
    """The value at a dotted ``path`` inside ``doc``."""
    current = doc
    for part in path.split(".") if path != "" else []:
        current = current[int(part)] if isinstance(current, list) else obj(current)[part]
    return current


def put(doc: JsonValue, path: str, value: JsonValue) -> None:
    """Set the value at a dotted ``path`` inside ``doc``."""
    head, _, last = path.rpartition(".")
    parent = node(doc, head)
    if isinstance(parent, list):
        parent[int(last)] = value
    else:
        obj(parent)[last] = value


def drop(doc: JsonValue, path: str) -> None:
    """Remove the key at a dotted ``path`` inside ``doc``."""
    head, _, last = path.rpartition(".")
    del obj(node(doc, head))[last]


def append(doc: JsonValue, path: str, value: JsonValue) -> None:
    """Append ``value`` to the list at a dotted ``path`` inside ``doc``."""
    items = node(doc, path)
    assert isinstance(items, list), items
    items.append(value)


def not_installed(_name: str) -> None:
    """``importlib.util.find_spec`` where no module is: what an extra not installed looks like."""


def messages(error: FlowError) -> list[str]:
    """The problems of a FlowError, as "pointer: message" lines."""
    return [str(p) for p in error.problems]


@pytest.fixture
def review() -> JsonObject:
    """A fresh copy of the smallest example, for a test to change."""
    return copy.deepcopy(read(HERE / "flows" / "review.waldiez"))


@pytest.fixture
def support() -> JsonObject:
    """A fresh copy of the support example, for a test to change."""
    return copy.deepcopy(read(HERE / "flows" / "support.waldiez"))
