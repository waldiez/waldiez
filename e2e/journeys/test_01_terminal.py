# SPDX-License-Identifier: Apache-2.0
"""In a terminal: a flow checked, run, answered, stepped, and exported."""

import json
from pathlib import Path

from e2e.stack import EXAMPLES, FLOWS, settings, waldiez

REVIEW = FLOWS / "review.waldiez"
SUCCESS, FAILURE = 0, 1


async def test_a_flow_is_checked_and_what_is_wrong_is_said_where(tmp_path: Path) -> None:
    said = await waldiez("validate", REVIEW, env=settings(), cwd=tmp_path)
    assert (said.code, "valid" in said.text) == (SUCCESS, True)
    broken = json.loads(REVIEW.read_text("utf-8"))
    broken["participants"]["writer"]["prompt"] = "Improve {last.txt}"
    flow = tmp_path / "broken.waldiez"
    _ = flow.write_text(json.dumps(broken), "utf-8")
    said = await waldiez("validate", flow, env=settings(), cwd=tmp_path)
    assert said.code == FAILURE
    assert "/participants/writer/prompt" in said.text
    assert "{last.text}" in said.text  # what to write instead
    assert "Traceback" not in said.text


async def test_a_flow_is_run_on_text_its_turns_shown(tmp_path: Path) -> None:
    said = await waldiez("run", REVIEW, "--llm", "fake", "-i", "hi", env=settings(), cwd=tmp_path)
    assert said.code == SUCCESS
    for line in ("── writer (review, turn 1)", "Clean draft, done.", "done: success (approved"):
        assert line in said.text


async def test_a_person_answers_until_they_say_bye(tmp_path: Path) -> None:
    flow = EXAMPLES / "order-desk" / "order-desk.waldiez"
    run = ("run", flow, "--llm", "fake", "-i", "Where is my mattress?")
    said = await waldiez(*run, env=settings(), cwd=tmp_path, typed="Order TR13845.\nbye\n")
    assert said.code == SUCCESS
    asked = 2
    assert said.text.count("Your answer: ") == asked


async def test_a_run_is_stepped(tmp_path: Path) -> None:
    run = ("run", REVIEW, "--llm", "fake", "-i", "hi", "--step")
    said = await waldiez(*run, env=settings(), cwd=tmp_path, typed="s\nv\ng\n")
    assert said.code == SUCCESS
    assert "paused at the start of review, turn 0" in said.text
    assert '"history"' in said.text


async def test_no_model_and_no_broker_are_said_plainly(tmp_path: Path) -> None:
    said = await waldiez("run", REVIEW, "-i", "hi", env=settings(LLM_PROVIDER="x"), cwd=tmp_path)
    assert said.code == FAILURE
    assert "Traceback" not in said.text
    there = ("run", REVIEW, "--wactorz", "--llm", "fake", "-i", "hi")
    said = await waldiez(*there, env=settings(1), cwd=tmp_path)  # nothing listens on port 1
    assert said.code == FAILURE
    assert "no MQTT broker answers at 127.0.0.1:1" in said.text
    assert "Traceback" not in said.text


async def test_a_flow_is_run_on_a_wactorz_started_for_it(tmp_path: Path, broker: int) -> None:
    run = ("run", REVIEW, "--wactorz", "--llm", "fake", "-i", "hi")
    said = await waldiez(*run, env=settings(broker), cwd=tmp_path)
    assert said.code == SUCCESS, said.text
    assert "done: success (approved" in said.text
