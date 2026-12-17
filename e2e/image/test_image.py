# SPDX-License-Identifier: Apache-2.0
"""The container image, as ``docs/containers.md`` says to use it: ``make image-check``."""

import asyncio
import os
import time
import urllib.request
import uuid
from pathlib import Path

import pytest

from e2e.looking import Watched
from e2e.stack import FLOWS, READY_S, answering, copies, free_port, program, settings
from waldiez.engine.engines import ENGINES

CONTAINERS = os.environ.get("CONTAINERS", "docker")
IMAGE = os.environ.get("IMAGE", "waldiez:local")
#: Past this, it was killed for not stopping when it was asked to.
STOPPED_S = 9.0


def running(folder: Path, *options: str) -> list[str]:
    """``docker run`` (or podman's) as whoever runs this, ``folder`` as the flows."""
    me = ["--user", f"{os.getuid()}:{os.getgid()}"]
    if CONTAINERS.endswith("podman"):
        me.append("--userns=keep-id")
    return [CONTAINERS, "run", "--rm", "-i", *me, "-v", f"{folder}:/flows:z", *options, IMAGE]


def environ() -> dict[str, str]:
    """What the container's command gets here; podman keeps its images by these."""
    kept = {k: v for k, v in os.environ.items() if k.startswith(("XDG_", "DBUS_"))}
    return settings() | kept


@pytest.mark.parametrize("engine", ENGINES)
async def test_a_flow_in_the_folder_is_run(engine: str, tmp_path: Path) -> None:
    _ = list(copies(FLOWS / "review.waldiez", into=tmp_path))
    run = ("waldiez", "run", "review.waldiez", "--engine", engine, "--llm", "fake", "-i", "hi")
    command = [*running(tmp_path, "-e", "LLM_FAKE_SCRIPT"), *run]
    async with asyncio.timeout(120), program(*command, env=environ(), cwd=tmp_path) as process:
        out, _ = await process.communicate()
    assert process.returncode == 0, out.decode()
    assert "done: success (approved" in out.decode()


async def test_the_editor_saves_into_the_folder_and_stops_when_asked(
    watched: Watched, tmp_path: Path
) -> None:
    page, port, name = watched.page, free_port(), f"waldiez-{uuid.uuid4().hex[:8]}"
    command = running(tmp_path, "--name", name, "-p", f"127.0.0.1:{port}:8765")
    async with program(*command, env=environ(), cwd=tmp_path) as process:
        assert process.stdout is not None
        async with asyncio.timeout(READY_S):
            line = await process.stdout.readline()
        address = line.decode().split(" at ")[-1].strip()
        _ = await page.goto(address.replace(":8765/", f":{port}/"))
        await page.get_by_placeholder("New flow's name").fill("support desk")
        await page.get_by_role("button", name="New", exact=True).click()
        await page.get_by_role("button", name="Save", exact=True).click()
        await page.get_by_text("Saved support-desk.waldiez").wait_for()
        await page.close()
        began = time.monotonic()
        async with program(CONTAINERS, "stop", name, env=environ(), cwd=tmp_path) as stopping:
            _ = await stopping.communicate()
        _ = await process.wait()
    assert time.monotonic() - began < STOPPED_S
    saved = tmp_path / "support-desk.waldiez"
    assert saved.stat().st_uid == os.getuid()


async def test_wactorz_has_waldiez_s_tab(tmp_path: Path, broker: int) -> None:
    port, name = free_port(), f"waldiez-{uuid.uuid4().hex[:8]}"
    given = {
        "LLM_PROVIDER": "fake",
        "MQTT_HOST": "127.0.0.1",
        "MQTT_PORT": str(broker),
        "WACTORZ_BIND_HOST": "127.0.0.1",
    }
    options = [part for key, value in given.items() for part in ("-e", f"{key}={value}")]
    command = running(tmp_path, "--name", name, "--network", "host", *options)
    log = tmp_path / "wactorz.log"
    listening = ("wactorz", "--port", "0", "--monitor-port", str(port))
    async with program(*command, *listening, env=environ(), cwd=tmp_path, log=log):
        try:
            await answering(port, "wactorz")
            tab = f"http://127.0.0.1:{port}/api/ext/waldiez/panel.js"
            script = await asyncio.to_thread(_read, tab)
            assert b"wz-panel" in script
        finally:
            async with program(CONTAINERS, "stop", name, env=environ(), cwd=tmp_path) as stopping:
                _ = await stopping.communicate()


def _read(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as answer:  # noqa: S310  # its own loopback
        body: bytes = answer.read()
        return body
