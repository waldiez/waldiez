# SPDX-License-Identifier: Apache-2.0
"""Every example run as its README says to, on a real model: ``make try-examples``.

Each is ``waldiez run <flow> --json`` with the input its flow gives as an
example. Where it asks a person, a model answers from a brief (`PEOPLE`), typed
at the command's terminal (``person.waldiez``). A run is then judged by a model
against what the example's README says it shows (``judge.waldiez``): a first
reading, so read the transcript of what it doubts. It calls paid models, unless
``--llm`` is one of yours; what it cost is in the report, and no judge or person
is asked past ``--most-usd``.

The report (``e2e/out/examples/README.md``) and each transcript stay there.
"""

import argparse
import asyncio
import json
import re
import sys
import time
from collections.abc import Mapping
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from dotenv import dotenv_values

from e2e import stack

HERE = Path(__file__).parent
REPORT = stack.OUT / "examples"
#: Who answers in each example that asks a person, and what they want of it.
PEOPLE = {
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


@dataclass
class Tried:
    """One example's run."""

    name: str
    lines: list[str] = field(default_factory=list[str])
    outcome: str = "did not end"
    turns: int = 0
    usd: float = 0.0
    seconds: float = 0.0
    problems: list[str] = field(default_factory=list[str])

    @property
    def good(self) -> bool:
        """Whether it ended well, and was judged to have."""
        return self.outcome == "success" and self.problems == []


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


def _promise(folder: Path) -> str:
    """What the example's README says before how to run it."""
    return (folder / "README.md").read_text("utf-8").split("## Run it")[0]


async def try_one(flow: Path, trying: Trying) -> Tried:
    """The example whose flow is ``flow``, run, answered and judged."""
    folder = flow.parent
    tried = Tried(folder.name)
    began = time.monotonic()
    given = json.dumps(_given(flow))
    async with AsyncExitStack() as opened:
        arguments = ["run", str(flow), "--json", "-i", given, *trying.options]
        env = dict(trying.env)
        if _asks_an_agent(flow):
            work = REPORT / "broker"
            work.mkdir(exist_ok=True)
            port = await opened.enter_async_context(stack.broker(work))
            env |= {"MQTT_HOST": "127.0.0.1", "MQTT_PORT": str(port), "MQTT_TLS": ""}
            env |= {"PYTHONPATH": str(folder), "WACTORZ_AGENTS": "greenhouse:greenhouse"}
            arguments.append("--wactorz")
        command = stack.program(stack.WALDIEZ, *arguments, env=env, cwd=stack.ROOT)
        process = await opened.enter_async_context(command)
        try:
            async with asyncio.timeout(RUN_S):
                text = await _followed(process, folder.name, trying)
        except (TimeoutError, NotAskedError) as stopped:
            tried.problems.append(f"stopped: {stopped or 'it took too long'}")
            return tried
    tried.seconds = time.monotonic() - began
    _read(tried, text)
    trying.usd += tried.usd
    _ = (REPORT / f"{folder.name}.txt").write_text(f"{given}\n\n" + "\n".join(tried.lines), "utf-8")
    if tried.outcome == "success":
        try:
            run = f"input: {given}\n" + "\n".join(tried.lines)
            said = await trying.ask("judge.waldiez", {"promise": _promise(folder), "run": run})
        except NotAskedError as stopped:
            tried.problems.append(f"not judged: {stopped}")
            return tried
        verdict = cast("dict[str, object]", said["verdict"])
        if verdict["good"] is not True:
            tried.problems += cast("list[str]", verdict["problems"]) or ["judged not good"]
    return tried


async def _followed(process: asyncio.subprocess.Process, name: str, trying: Trying) -> str:
    """What the command printed to its end, its questions answered by the example's person."""
    assert process.stdout is not None
    assert process.stdin is not None
    text, answered = "", 0
    before: list[str] = []
    while (read := await process.stdout.read(65536)) != b"":
        text += read.decode()
        if PROMPT.search(text) is None:
            continue
        asked = "\n".join(
            line for line in text[answered:].splitlines() if not line.startswith('{"')
        )
        given = {"brief": PEOPLE[name], "before": before or "nothing", "asked": asked}
        answer = str((await trying.ask("person.waldiez", given))["answer"]).replace("\n", " ")
        before.append(f"{asked} -> {answer}")
        process.stdin.write(f"{answer}\n".encode())
        await process.stdin.drain()
        text += "\n"
        answered = len(text)
    _ = await process.wait()
    return text


def _read(tried: Tried, text: str) -> None:
    """The run's events, as a transcript and how it ended."""
    for event in _events(text):
        kind = event.get("event")
        if kind == "turn":
            tried.turns += 1
            where = f"{event.get('conversation')}, turn {event.get('turn')}"
            tried.lines.append(f"[{where}] {event.get('speaker')}: {event.get('text')}")
        elif kind == "end":
            tried.lines.append(f"[{event.get('conversation')} ended: {event.get('reason')}]")
        elif kind == "done":
            tried.outcome = str(event.get("outcome"))
            tried.usd = cast("float", event.get("total_cost_usd") or 0.0)
            output = json.dumps(event.get("output"), indent=2, ensure_ascii=False)
            tried.lines.append(f"output: {output}")
            if tried.outcome != "success":
                tried.problems.append(str(event.get("reason")))
    if tried.outcome == "did not end":
        tried.lines.append(text)
        tried.problems.append(text.strip().splitlines()[-1] if text.strip() else "it said nothing")


def report(tried: list[Tried], trying: Trying, model: str) -> str:
    """The examples' runs as a page."""
    rows = [
        f"| [{t.name}]({t.name}.txt) | {'yes' if t.good else '**no**'} | {t.outcome} | {t.turns}"
        f" | {t.seconds:.0f} s | ${t.usd:.3f} |"
        for t in tried
    ]
    doubts = [f"- **{t.name}**: {problem}" for t in tried for problem in t.problems]
    good = sum(t.good for t in tried)
    return "\n".join(
        [
            f"# The examples, on {model}",
            "",
            f"{good} of {len(tried)} good. ${trying.usd:.2f} in all, the people and the judge too.",
            "",
            "| Example | Good | Ended | Turns | Took | Cost |",
            "| --- | --- | --- | --- | --- | --- |",
            *rows,
            "",
            *(["What was wrong, or doubted:", "", *doubts, ""] if doubts else []),
        ]
    )


async def main() -> int:
    """Run the examples named, or all; 1 when one is not good."""
    parser = argparse.ArgumentParser(prog="e2e.try_examples", description=__doc__)
    flows = {flow.parent.name: flow for flow in stack.EXAMPLES.glob("*/*.waldiez")}
    _ = parser.add_argument("names", nargs="*", metavar="example", help="default: every one")
    _ = parser.add_argument("--llm", help="the provider (default: the settings file's)")
    _ = parser.add_argument("--model", help="its model")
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
    trying = Trying(options, env, args.most_usd)
    REPORT.mkdir(parents=True, exist_ok=True)
    slots = asyncio.Semaphore(args.at_once)

    async def one(name: str) -> Tried:
        async with slots:
            tried = await try_one(flows[name], trying)
        mark = "good" if tried.good else "NOT GOOD"
        sys.stdout.write(f"{name}: {mark} ({tried.outcome}, ${tried.usd:.3f})\n")
        sys.stdout.flush()
        return tried

    tried = await asyncio.gather(*map(one, args.names or sorted(flows)))
    page = report(tried, trying, model)
    _ = (REPORT / "README.md").write_text(page, "utf-8")
    sys.stdout.write(f"\n{page}\n")
    return 0 if all(t.good for t in tried) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
