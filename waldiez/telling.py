# SPDX-License-Identifier: Apache-2.0
"""A run told as text, a person asked in it, its pauses stepped: in a terminal, or a notebook.

Pure: each function gives lines, or reads what was typed; who prints them
(the terminal, a notebook's cell) and how a line is read is the caller's.

What a model, a tool or a flow says is shown, never obeyed: a terminal takes some
characters as orders (to move up, to clear), with which a text could hide a part of
itself from the person asked to approve it. `plain` writes them out.
"""

import json
import re
from typing import Literal

from pydantic import JsonValue

from waldiez.engine.native import Question
from waldiez.flow.model import JsonObject

#: What a terminal takes as an order rather than shows (all controls but tab and newline), and
#: the marks that turn the direction of text, which show it in another order than it has.
_ORDERS = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def plain(text: str) -> str:
    """``text`` with the characters a terminal obeys written out, as JSON writes them."""
    return _ORDERS.sub(lambda found: f"\\u{ord(found.group()):04x}", text)


def event_lines(event: JsonObject) -> list[str]:
    """An event, as a flow agent publishes it, as lines: turns, ends, and how the run ended."""
    return [plain(line) for line in _event_lines(event)]


def _event_lines(event: JsonObject) -> list[str]:
    kind = event.get("event")
    indent = "  " * _number(event.get("depth"))
    if kind == "turn":
        where = f"{event.get('conversation')}, turn {event.get('turn')}"
        said = [f"{indent}{line}" for line in str(event.get("text")).splitlines()]
        return [f"{indent}── {event.get('speaker')} ({where})", *said]
    if kind == "end":
        how = f"{event.get('reason')} ({event.get('outcome')})"
        return [f"{indent}── {event.get('conversation')} ended: {how}"]
    if kind == "done":
        spent = event.get("total_cost_usd")
        cost = f", ${spent:.4f}" if isinstance(spent, int | float) else ""
        said = f"done: {event.get('outcome')} ({event.get('reason')}{cost})"
        output = event.get("output")
        shown: list[str] = (
            [] if output is None else [json.dumps(output, indent=2, ensure_ascii=False)]
        )
        return [said, *shown]
    return []


def question_lines(question: Question) -> list[str]:
    """A person's question as lines: the message answered, the question, its options numbered."""
    context = [f"  > {line}" for line in question.context.splitlines()]
    options = [f"  {number}. {option}" for number, option in enumerate(question.options, start=1)]
    return [plain(line) for line in [*context, question.text, *options]]


def answer_prompt(question: Question) -> str:
    """What the line an answer is typed on begins with."""
    return "Your answer: " if question.words else f"Pick 1 to {len(question.options)}, or a name: "


def answer_of(question: Question, typed: str) -> str | None:
    """The answer in what was typed: the words, or an option by number or name (case aside).

    None when it is none: nothing typed for words, or no option for a pick
    (`not_an_option` says what is).
    """
    typed = typed.strip()
    if question.words:
        return typed if typed != "" else None
    if typed.isdigit() and 1 <= int(typed) <= len(question.options):
        return question.options[int(typed) - 1]
    picked = [o for o in question.options if o.lower() == typed.lower()]
    return picked[0] if picked != [] else None


def not_an_option(question: Question) -> str:
    """What is said when what was typed picks no option."""
    return f"  one of 1 to {len(question.options)}, or an option's name"


#: What a person types at a pause: go on (a step, or to the end), look at the run, or stop it.
Typed = Literal["step", "go", "view", "quit"]
#: What the line it is typed on begins with.
PAUSE_PROMPT = "[s]tep, [g]o, [v]iew, [q]uit? "
#: What is said when it is none of them.
NOT_A_STEP = "  s, g, v or q"
_TYPED: dict[str, Typed] = {"": "step", "s": "step", "g": "go", "v": "view", "q": "quit"}


def pause_line(stop: JsonObject) -> str:
    """Where a stepped run is held (``stop``, as its pause says it)."""
    speaker = stop.get("speaker")
    speaker = "no one" if speaker in {None, ""} else speaker
    at = f"{stop.get('kind')} of {stop.get('conversation')}, turn {stop.get('turn')}"
    return plain(f"paused at the {at} ({speaker}: {stop.get('why')})")


def step_of(typed: str) -> Typed | None:
    """What was typed at a pause (nothing typed: a step); None when it is none of them."""
    return _TYPED.get(typed.strip().lower())


def _number(value: JsonValue) -> int:
    return value if isinstance(value, int) else 0


__all__ = [
    "NOT_A_STEP",
    "PAUSE_PROMPT",
    "Typed",
    "answer_of",
    "answer_prompt",
    "event_lines",
    "not_an_option",
    "pause_line",
    "plain",
    "question_lines",
    "step_of",
]
