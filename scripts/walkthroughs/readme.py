# SPDX-License-Identifier: Apache-2.0
"""An example's README section, "Build it in the editor", written from its steps.

Each step is a heading, why it is done, what to do as a list, and its picture.
What to do names the labels the editor shows, as the driver clicks them. A
short value is given in the line; a long one after it: JSON as a code block,
text as a quote, wrapped to the line limit (Markdown in it escaped, its own
line breaks kept), so a prompt reads as it is and is copied as it is. JSON with
a line longer than the limit (a long text in it, which JSON cannot break) is a
code span instead, wrapped at its own spaces: Markdown shows each line break in
a code span as the space it was, so it reads, and is copied, as the JSON.
"""

import json
import re
import textwrap
from typing import cast

from .steps import (
    Action,
    Add,
    Check,
    Fill,
    New,
    Pick,
    Press,
    Select,
    Walkthrough,
    picture,
)

#: Where the README's section starts, and ends.
BEGIN = (
    "<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->"
)
END = "<!-- walkthrough: end -->"
#: A value longer than this is shown after its line, not in it.
INLINE = 60
#: A space that is not broken at, while a line is wrapped.
NBSP = "\u00a0"
#: markdownlint's line length.
LIMIT = 100
#: A quote's line but for its "> " and a line break's two spaces: within the limit.
WIDTH = LIMIT - 6
#: What Markdown reads as markup anywhere in a line. ``<`` has no escape the site's
#: Markdown knows: it is written as an entity. ``_`` is markup only beside a word's edge.
MARKUP = re.compile(r"[\\`*\[\]]|(?<!\w)_|_(?!\w)")
#: What makes a line other than text, at its start: a heading, a quote, or a list's item
#: (``-``, or a number and its ``.``, which is what is escaped).
LINE_START = re.compile(r"^(?:[#>+*-](?=\s|$)|\d+(?=\.(?:\s|$)))")
#: What a line may not start with, in a code span wrapped over lines: what could make it
#: other than the paragraph's (a list's item, a heading, a quote, a fence, a rule, HTML).
SPAN_LINE_START = re.compile(r"^[-+*#>=<`~_|\d]")


def _escaped(text: str) -> str:
    """``text`` as Markdown that shows it as it is."""
    return MARKUP.sub(lambda found: "\\" + found.group(0), text).replace("<", "&lt;")


def _plain_start(line: str) -> str:
    found = LINE_START.match(line)
    if found is None:
        return line
    if found.group(0)[0].isdigit():  # 1. is a list's item; 1\. is text
        return f"{found.group(0)}\\{line[found.end() :]}"
    return f"\\{line}"


def quote(text: str) -> str:
    """``text`` as a Markdown quote: wrapped, its paragraphs and line breaks kept."""
    lines: list[str] = []
    for number, paragraph in enumerate(text.split("\n\n")):
        if number > 0:
            lines.append(">")
        rows = paragraph.split("\n")
        for row_number, row in enumerate(rows):
            pieces = textwrap.wrap(
                _escaped(row.strip()), WIDTH, break_long_words=False, break_on_hyphens=False
            )
            if pieces == []:  # a blank line, which in a quote ends its paragraph
                lines.append(">")
                continue
            for piece_number, piece in enumerate(pieces):
                broken = piece_number == len(pieces) - 1 and row_number < len(rows) - 1
                line = f"> {_plain_start(piece)}".rstrip(" ")
                lines.append(f"{line}  " if broken else line)  # two spaces: a line break
    return "\n".join(lines)


def _json(text: str) -> bool:
    """Whether ``text`` is a JSON object or array."""
    try:
        _ = cast("object", json.loads(text))
    except ValueError:
        return False
    return text.lstrip().startswith(("{", "["))  # not a string, a number, true…


def span(code: str) -> str:
    """``code`` as a code span over lines within the limit, broken only at its spaces.

    A line is broken before a word that may start one: not one that would make it
    other than text, nor an empty one (of two spaces). Past the limit, it is broken
    before the last such word in it; a line with none goes over, as it must.
    """
    runs = [len(found.group(0)) for found in re.finditer("`+", code)]
    fence = "`" * (max(runs, default=0) + 1)
    pad = " " if code.startswith("`") or code.endswith("`") else ""
    lines: list[list[str]] = [[]]
    for word in f"{fence}{pad}{code}{pad}{fence}".split(" "):
        lines[-1].append(word)
        line = lines[-1]
        if len(" ".join(line)) > LIMIT:
            starts = [
                n
                for n, word in enumerate(line)
                if n > 0 and word != "" and SPAN_LINE_START.match(word) is None
            ]
            if starts != []:
                lines[-1:] = [line[: starts[-1]], line[starts[-1] :]]
    return "\n".join(" ".join(line) for line in lines)


def value(text: str) -> tuple[str, str | None]:
    """``text`` as the end of a line, and the block after it (None when it fits in the line)."""
    if text == "":
        return " empty.", None
    if "\n" not in text and len(text) <= INLINE and "`" not in text:
        stop = "" if text.endswith((".", "!", "?")) else "."  # its own ends the line
        return f" `{text}`{stop}", None
    if _json(text):
        if max(len(line) for line in text.split("\n")) > LIMIT:
            return ":", span(json.dumps(json.loads(text), ensure_ascii=False))
        return ":", f"```json\n{text}\n```"
    return ":", quote(text)


def _where(within: tuple[str, ...]) -> str:
    """Where a control is: the part it is in, in the one before it (Condition 1 in Condition 2)."""
    parts = " in ".join(f"**{part}**" for part in reversed(within))
    return "" if within == () else f"under {parts}, "


def _cap(line: str) -> str:
    return line[:1].upper() + line[1:]


def said(action: Action) -> tuple[str, str | None]:
    """What the reader is told to do: a line, and the block after it, if any."""
    block: str | None = None
    match action:
        case New(name):
            line = f"Type *{name}* in **New flow's name**, and press **New**."
        case Select(name):
            line = f"Select **{name}** in the Library."
        case Press(button, within):
            line = f"{_where(within)}press **{button}**."
        case Fill(label, text, within):
            end, block = value(text)
            line = f"{_where(within)}set **{label}** to{end}"
        case Add(label, text, within):
            line = f"{_where(within)}add `{text}` to **{label}**."
        case Pick(label, option, within):
            line = f"{_where(within)}set **{label}** to *{option}*."
        case Check(label, within, ticked):
            line = f"{_where(within)}{'tick' if ticked else 'untick'} **{label}**."
        case _:  # Expand: the last, so that no action goes unsaid
            line = f"Open **{action.name}**."
    return _cap(line), block


def _joined(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _same_list(one: Add, other: Add) -> bool:
    return (one.label, one.within) == (other.label, other.within)


def _merged(actions: tuple[Action, ...]) -> list[tuple[str, str | None]]:
    """What each action says, values added one after another to one list said once."""
    lines: list[tuple[str, str | None]] = []
    run: list[Add] = []
    for action in (*actions, None):
        if isinstance(action, Add) and (run == [] or _same_list(run[0], action)):
            run.append(action)
            continue
        if run != []:
            first = run[0]
            values = _joined([f"`{added.text}`" for added in run])
            lines.append((_cap(f"{_where(first.within)}add {values} to **{first.label}**."), None))
            run = []
        if isinstance(action, Add):
            run.append(action)
        elif action is not None:
            lines.append(said(action))
    return lines


def _todo(actions: tuple[Action, ...]) -> list[str]:
    """The step's list of what to do: a block ends the list, which goes on after it."""
    parts: list[str] = []
    items: list[str] = []
    for line, block in _merged(actions):
        items.append(f"- {line}")
        if block is not None:
            parts.extend(("\n".join(items), block))
            items = []
    if items != []:
        parts.append("\n".join(items))
    return parts


def _folder(files: tuple[str, ...]) -> str:
    """The folder the reader starts in: empty, or with copies of the example's ``files``."""
    if files == ():
        return "In an empty folder"
    return "In a folder with a copy of " + _joined([f"[{name}]({name})" for name in files])


def _intro(files: tuple[str, ...]) -> str:
    """Where to start, wrapped within the limit, the command kept in one line."""
    command = "`waldiez edit .`."
    said = f"{_folder(files)}, start the editor: {command.replace(' ', NBSP)} Then, step by step:"
    wrapped = textwrap.fill(said, LIMIT, break_long_words=False, break_on_hyphens=False)
    return wrapped.replace(NBSP, " ")


def section(walkthrough: Walkthrough) -> str:
    """The README's section: every step, with its picture."""
    parts = [
        BEGIN,
        "## Build it in the editor",
        _intro(walkthrough.files),
    ]
    for number, step in enumerate(walkthrough.steps, 1):
        parts.append(f"### {number}. {step.title}")
        parts.append(step.say)
        parts.extend(_todo(step.do))
        if step.shot is not None:
            parts.append(f"![{step.title}]({picture(number)})")
    parts.append(END)
    return "\n\n".join(parts) + "\n"


def with_section(readme: str, walkthrough: Walkthrough) -> str:
    """``readme`` with its section written anew: in place, or at its end when it has none."""
    start, end = readme.find(BEGIN), readme.find(END)
    written = section(walkthrough)
    if start == -1 or end < start:
        return readme.rstrip("\n") + "\n\n" + written
    return readme[:start] + written + readme[end + len(END) + 1 :]


__all__ = ["BEGIN", "END", "quote", "said", "section", "span", "value", "with_section"]
