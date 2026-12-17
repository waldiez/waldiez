# SPDX-License-Identifier: Apache-2.0
"""Every example run as its README says to, on a real model: ``make try-examples``.

Each is ``waldiez run <flow> --json`` with the input its flow gives as an
example. Where it asks a person, a model answers from a brief (`PEOPLE`), typed
at the command's terminal (``person.waldiez``). A run is then judged by a model
against what the example's README says it shows (``judge.waldiez``): a first
reading, so read the transcript of what it doubts. It calls paid models, unless
``--llm`` is one of yours; what it cost is in the report, and no judge or person
is asked past ``--most-usd``.

The report (``e2e/out/examples/report.html``, `e2e.examples_report`) has every example's
last run in full, those not run this time too.
"""

import argparse
import asyncio
import json
import re
import shlex
import sys
import time
from collections.abc import Mapping
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import cast

from dotenv import dotenv_values

from e2e import stack
from e2e.examples_report import REPORT, Asked, Record, flow_hash, picture, promise, write

HERE = Path(__file__).parent
#: Who answers in each example that asks a person, and what they want of it.
PEOPLE = {
    "currency-chart": (
        "You want the chart, and can read Python. If you have asked for no change yet, answer:"
        " change. Asked what, you want a dark background, and labels that do not overlap. Once it"
        " was changed, answer: run"
    ),
    "ask-wikipedia": "Curious. Ask one short follow-up question, and when it is answered say: bye",
    "onboarding": (
        "Jane Doe, from Athens, who has just signed up, and likes astronomy. Once there have"
        " been two exchanges about it, say: bye"
    ),
    "order-desk": (
        "Jane Doe, a customer; your user name is jane. You want to know where your mattress is,"
        " and to return the bed frame, which came damaged. When both are settled, say: bye"
    ),
    "planning": (
        "You asked for the report. The first plan you see, have changed: a section on what heat"
        " pumps cost. Approve the next one."
    ),
    "purchases": (
        "The office manager. The first order you see, have changed: the cheapest monitor in the"
        " catalogue instead. Approve the next one."
    ),
    "remote-work": (
        "An employee in HR; your user name is jane. You want 3 remote days, from Monday 11 to"
        " Wednesday 13 January 2027, to look after a parent. If the email says so, approve it"
        " with: approve"
    ),
    "specialists": (
        "Someone choosing between two jobs, who wants to know which health and pension benefits"
        " to compare. When that is answered, say: bye"
    ),
}
#: What the command's prompts end with.
PROMPT = re.compile(r"(Your answer: |Pick 1 to \d+, or a name: )$")
#: How long a run is given.
RUN_S = 600.0


class NotAskedError(RuntimeError):
    """The person or the judge gave no answer: the money is spent, or their own run failed."""


@dataclass
class Trying:
    """What the examples are run with, and what it has cost so far."""

    options: list[str]
    env: Mapping[str, str]
    most_usd: float
    model: str
    engine: str
    usd: float = 0.0

    async def ask(self, flow: str, given: Mapping[str, object]) -> dict[str, object]:
        """The output of one of the flows here (the person, the judge) on ``given``."""
        if self.usd >= self.most_usd:
            message = f"${self.usd:.2f} spent of ${self.most_usd:g}"
            raise NotAskedError(message)
        arguments = ("run", HERE / flow, "--json", "-i", json.dumps(given), *self.options)
        said = await stack.waldiez(*arguments, env=self.env, cwd=HERE)
        done = _events(said.text)[-1]
        self.usd += cast("float", done.get("total_cost_usd") or 0.0)
        if said.code != 0:
            raise NotAskedError(str(done.get("reason")))
        return cast("dict[str, object]", done["output"])


def _events(text: str) -> list[dict[str, object]]:
    """The events among the lines printed (a person's questions are printed between them)."""
    return [
        cast("dict[str, object]", json.loads(line))
        for line in text.splitlines()
        if line.startswith("{") and '"event"' in line
    ]


def _asks_an_agent(flow: Path) -> bool:
    """Whether the flow asks an agent of wactorz's, so it needs one running: the gardener."""
    return '"kind": "agent"' in flow.read_text("utf-8")


def _given(flow: Path) -> object:
    document = json.loads(flow.read_text("utf-8"))
    return document["agent"]["input_schema"]["examples"][0]


def _transcript(record: Record) -> str:
    """The run as the judge reads it."""
    lines = [f"input: {record.given}"]
    for event in record.events:
        kind = event.get("event")
        if kind == "turn":
            where = f"{event.get('conversation')}, turn {event.get('turn')}"
            lines.append(f"[{where}] {event.get('speaker')}: {event.get('text')}")
        elif kind == "end":
            lines.append(f"[{event.get('conversation')} ended: {event.get('reason')}]")
        elif kind == "done":
            output = json.dumps(event.get("output"), indent=2, ensure_ascii=False)
            lines.append(f"output: {output}")
    return "\n".join(lines)


async def try_one(flow: Path, trying: Trying) -> Record:
    """The example whose flow is ``flow``, run, answered and judged."""
    folder = flow.parent
    given = json.dumps(_given(flow), ensure_ascii=False)
    engine = [] if trying.engine == "wactorz" else ["--engine", trying.engine]
    arguments = ["run", str(flow.relative_to(stack.ROOT)), "-i", given, *trying.options, *engine]
    if _asks_an_agent(flow):
        arguments.append("--wactorz")
    when = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    command = shlex.join(["waldiez", *arguments])
    record = Record(folder.name, trying.model, trying.engine, when, flow_hash(flow), given, command)
    began = time.monotonic()
    async with AsyncExitStack() as opened:
        env = dict(trying.env)
        if _asks_an_agent(flow):
            work = REPORT / "broker"
            work.mkdir(exist_ok=True)
            port = await opened.enter_async_context(stack.broker(work))
            env |= {"MQTT_HOST": "127.0.0.1", "MQTT_PORT": str(port), "MQTT_TLS": ""}
            env |= {"PYTHONPATH": str(folder), "WACTORZ_AGENTS": "greenhouse:greenhouse"}
        program = stack.program(stack.WALDIEZ, *arguments, "--json", env=env, cwd=stack.ROOT)
        process = await opened.enter_async_context(program)
        try:
            async with asyncio.timeout(RUN_S):
                await _followed(process, record, trying)
        except (TimeoutError, NotAskedError) as stopped:
            record.problems.append(f"stopped: {stopped or 'it took too long'}")
    record.seconds = time.monotonic() - began
    _read(record)
    trying.usd += record.usd
    if record.outcome == "success":
        await _judge(record, folder, trying)
    record.save()
    return record


async def _judge(record: Record, folder: Path, trying: Trying) -> None:
    """What the judge makes of the run, against what the example's README promises."""
    given = {"promise": promise(folder), "run": _transcript(record)}
    try:
        said = await trying.ask("judge.waldiez", given)
    except NotAskedError as stopped:
        record.problems.append(f"not judged: {stopped}")
        return
    verdict = cast("dict[str, object]", said["verdict"])
    record.judged = verdict["good"] is True
    record.problems += cast("list[str]", verdict["problems"])
    if not record.judged and record.problems == []:
        record.problems.append("judged not good")


async def _followed(process: asyncio.subprocess.Process, record: Record, trying: Trying) -> None:
    """Keep what the command prints, to its end, its questions answered by its person."""
    assert process.stdout is not None
    assert process.stdin is not None
    answered = 0
    before: list[str] = []
    while (read := await process.stdout.read(65536)) != b"":
        record.printed += read.decode(errors="replace")
        if PROMPT.search(record.printed) is None:
            continue
        asked = _besides_events(record.printed[answered:])
        given = {"brief": PEOPLE[record.name], "before": before or "nothing", "asked": asked}
        answer = str((await trying.ask("person.waldiez", given))["answer"]).replace("\n", " ")
        before.append(f"{asked} -> {answer}")
        record.asked.append(Asked(asked, answer))
        process.stdin.write(f"{answer}\n".encode())
        await process.stdin.drain()
        record.printed += "\n"
        answered = len(record.printed)
    _ = await process.wait()


def _besides_events(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.startswith('{"'))


def _read(record: Record) -> None:
    """Part what the command printed: the run's events, how it ended, and the rest."""
    record.events = _events(record.printed)
    record.printed = _besides_events(record.printed).strip()
    for event in record.events:
        if event.get("event") == "done":
            record.outcome = str(event.get("outcome"))
            record.reason = str(event.get("reason"))
            output = event.get("output")
            record.pictures = [
                picture(Path(each), "png")
                for each in (output.values() if isinstance(output, dict) else ())
                if isinstance(each, str) and each.endswith(".png") and Path(each).is_file()
            ]
            record.usd = cast("float", event.get("total_cost_usd") or 0.0)
            if record.outcome != "success":
                record.problems.append(record.reason)
    if record.outcome == "did not end" and record.problems == []:
        record.problems.append((record.printed or "it said nothing").splitlines()[-1])


async def main() -> int:
    """Run the examples named, or all; 1 when one is not good."""
    parser = argparse.ArgumentParser(prog="e2e.try_examples", description=__doc__)
    flows = {flow.parent.name: flow for flow in stack.EXAMPLES.glob("*/*.waldiez")}
    _ = parser.add_argument("names", nargs="*", metavar="example", help="default: every one")
    _ = parser.add_argument("--llm", help="the provider (default: the settings file's)")
    _ = parser.add_argument("--model", help="its model")
    _ = parser.add_argument("--engine", choices=["wactorz", "ag2", "langgraph"], default="wactorz")
    _ = parser.add_argument("--env-file", type=Path, default=stack.ROOT / ".env")
    _ = parser.add_argument("--most-usd", type=float, default=5.0)
    _ = parser.add_argument("--at-once", type=int, default=3)
    args = parser.parse_args()
    unknown = set(args.names) - set(flows)
    if unknown:
        parser.error(f"no example named {', '.join(sorted(unknown))}")
    kept = {k: v for k, v in dotenv_values(args.env_file).items() if v is not None}
    env = stack.settings() | {k: v for k, v in kept.items() if not k.startswith("MQTT_")}
    options = [] if args.llm is None else ["--llm", args.llm]
    options += [] if args.model is None else ["--model", args.model]
    provider = args.llm or env.get("LLM_PROVIDER", "")
    named = args.model or ("" if args.llm else env.get("LLM_MODEL", ""))
    model = f"{provider} {named}".strip()
    if model == "":
        parser.error(f"no model: name one with --llm, or in {args.env_file}")
    trying = Trying(options, env, args.most_usd, model, args.engine)
    REPORT.mkdir(parents=True, exist_ok=True)
    slots = asyncio.Semaphore(args.at_once)

    async def one(name: str) -> Record:
        async with slots:
            record = await try_one(flows[name], trying)
        mark = "good" if record.good else "NOT GOOD"
        sys.stdout.write(f"{name}: {mark} ({record.outcome}, ${record.usd:.3f})\n")
        for problem in record.problems:
            sys.stdout.write(f"  {problem}\n")
        sys.stdout.flush()
        return record

    tried = await asyncio.gather(*map(one, args.names or sorted(flows)))
    good = sum(record.good for record in tried)
    cost = f"${trying.usd:.2f} in all, the people and the judge too"
    sys.stdout.write(f"\n{good} of {len(tried)} good. {cost}.\n{write().as_uri()}\n")
    return 0 if good == len(tried) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
