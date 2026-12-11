# SPDX-License-Identifier: Apache-2.0
"""A run told as text, and a person asked in it: what ``waldiez run`` prints, and a notebook.

Pure: each function gives lines, or reads what was typed; who prints them
(the terminal, a notebook's cell) and how a line is read is the caller's.
"""

import json

from pydantic import JsonValue

from waldiez.engine.native import Question
from waldiez.flow.model import JsonObject


def event_lines(event: JsonObject) -> list[str]:
    """An event, as a flow agent publishes it, as lines: turns, ends, and how the run ended."""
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
    return [*context, question.text, *options]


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


def _number(value: JsonValue) -> int:
    return value if isinstance(value, int) else 0


__all__ = ["answer_of", "answer_prompt", "event_lines", "not_an_option", "question_lines"]
