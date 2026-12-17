# SPDX-License-Identifier: Apache-2.0
"""Python code written as ``ruff format`` lays it out: a person reads and changes it.

A value is turned into source with the indentation it stands at and how much of
its line is taken, on one line when it fits in `WIDTH`, else an item a line. A
long text is several strings in parentheses, cut after its line breaks and spaces.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

#: The most characters of a line.
WIDTH = 100
INDENT = "    "


@dataclass(frozen=True)
class Raw:
    """Code as it is: a name, an attribute."""

    code: str


@dataclass(frozen=True)
class Made:
    """A call: ``name(*args, **named)``; a named argument that is None is left out."""

    name: str
    args: tuple[object, ...] = ()
    named: Mapping[str, object] | None = None


def source(value: object, depth: int = 0, taken: int = 0) -> str:
    """``value`` as code at ``depth`` indentations, where ``taken`` characters are not its own."""
    flat = _flat(value)
    if len(INDENT) * depth + taken + len(flat) <= WIDTH:
        return flat
    if isinstance(value, str):
        return _text(value, depth)
    opening, items, closing = _items(value)
    if items == []:  # nothing to break at: a long name or number
        return opening + closing
    inner = INDENT * (depth + 1)
    lines = [f"{inner}{key}{source(item, depth + 1, len(key) + 1)},\n" for key, item in items]
    return f"{opening}\n{''.join(lines)}{INDENT * depth}{closing}"


@dataclass(frozen=True)
class Joined:
    """Conditions joined by ``and`` or ``or``."""

    word: str
    parts: tuple["Condition", ...]


@dataclass(frozen=True)
class Negated:
    """A condition that is not to hold."""

    part: "Condition"


#: A condition: a comparison or a call, or others joined.
Condition = Raw | Made | Joined | Negated


def if_line(condition: Condition, depth: int) -> str:
    """``if condition:`` at ``depth`` indentations, over several lines when one is too few."""
    flat = f"if {_condition(condition)}:"
    if len(INDENT) * depth + len(flat) <= WIDTH:
        return flat
    if isinstance(condition, Joined):
        return f"if {_in_lines(condition, depth)}:"
    return f"if {_wrapped(condition, depth, len('if '))}:"


def _condition(condition: Condition) -> str:
    """``condition`` on one line."""
    if isinstance(condition, Negated):
        return f"not {_within(condition.part)}"
    if isinstance(condition, Joined):
        return f" {condition.word} ".join(_within(part) for part in condition.parts)
    return _flat(condition)


def _within(part: Condition) -> str:
    """A part of another condition, on one line."""
    return f"({_condition(part)})" if isinstance(part, Joined) else _condition(part)


def _in_lines(condition: Joined, depth: int) -> str:
    """In parentheses, a part a line, each after its ``and`` or ``or``."""
    inner = INDENT * (depth + 1)
    lines: list[str] = []
    for part in condition.parts:
        word = "" if lines == [] else f"{condition.word} "
        lines.append(f"{inner}{word}{_wrapped(part, depth + 1, len(word))}\n")
    return f"(\n{''.join(lines)}{INDENT * depth})"


def _wrapped(part: Condition, depth: int, taken: int) -> str:
    """A part on the rest of its line, where ``taken`` characters are, or over more."""
    flat = _within(part)
    if len(INDENT) * depth + taken + len(flat) <= WIDTH:
        return flat
    if isinstance(part, Negated):
        return f"not {_wrapped(part.part, depth, taken + len('not '))}"
    return _in_lines(part, depth) if isinstance(part, Joined) else source(part, depth, taken)


def literal(text: str) -> str:
    """A string literal, with any character that is not printed escaped.

    In double quotes, unless the text holds more of those than of single ones.
    """
    quoted = json.dumps(text, ensure_ascii=False)
    if text.count('"') > text.count("'"):
        inside = quoted[1:-1].replace('\\"', '"').replace("'", "\\'")
        quoted = f"'{inside}'"
    return "".join(
        c if c.isprintable() else c.encode("unicode_escape", "surrogatepass").decode()
        for c in quoted
    )


def calls(value: object) -> set[str]:
    """The names of everything called in ``value``."""
    if isinstance(value, str | Raw):
        return set()
    found = {value.name} if isinstance(value, Made) else set[str]()
    for _, item in _items(value)[1]:
        found |= calls(item)
    return found


def imports(
    names: set[str], modules: Mapping[str, tuple[str, ...]], plain: Iterable[str] = ()
) -> str:
    """The imports of those of ``names`` each of ``modules`` has, installed packages first.

    ``plain`` are lines of their own, with the folder's.
    """
    installed: list[str] = []
    beside = sorted(plain)
    for module, offered in modules.items():
        wanted = sorted(names.intersection(offered), key=lambda n: (not n[0].isupper(), n))
        line = f"from {module} import {', '.join(wanted)}"
        if len(line) > WIDTH:
            line = f"from {module} import (\n{''.join(f'{INDENT}{n},{chr(10)}' for n in wanted)})"
        if wanted != []:
            (installed if module.partition(".")[0] != "workflow" else beside).append(line)
    return "\n\n".join("\n".join(lines) for lines in (installed, beside) if lines != [])


def _flat(value: object) -> str:
    """``value`` on one line."""
    if isinstance(value, str):
        return literal(value)
    opening, items, closing = _items(value)
    parts = [f"{key}{_flat(item)}" for key, item in items]
    one = "," if isinstance(value, tuple) and len(items) == 1 else ""
    return f"{opening}{', '.join(parts)}{one}{closing}"


def _items(value: object) -> tuple[str, list[tuple[str, object]], str]:
    """What opens ``value``, its items with what stands before each, and what closes it."""
    if isinstance(value, Raw):
        return value.code, [], ""
    if isinstance(value, Made):
        named: Mapping[str, object] = {} if value.named is None else value.named
        items = [("", arg) for arg in value.args]
        items += [(f"{key}=", item) for key, item in named.items() if item is not None]
        return f"{value.name}(", items, ")"
    if isinstance(value, Mapping):
        pairs: Mapping[object, object] = value  # pyright: ignore[reportUnknownVariableType]  # any
        return "{", [(f"{literal(str(k))}: ", item) for k, item in pairs.items()], "}"
    if isinstance(value, Sequence) and not isinstance(value, str):
        inside: Sequence[object] = value
        opening, closing = ("(", ")") if isinstance(value, tuple) else ("[", "]")
        return opening, [("", item) for item in inside], closing
    return repr(value), [], ""


def _text(text: str, depth: int) -> str:
    """A long text: a string for each of its lines, or for as many words as fit in one."""
    inner = INDENT * (depth + 1)
    room = WIDTH - len(inner)
    pieces: list[str] = []
    for line in text.splitlines(keepends=True):
        piece = ""
        for word in _words(line):
            if piece != "" and len(literal(piece + word)) > room:
                pieces.append(piece)
                piece = ""
            piece += word
        pieces.append(piece)
    if len(pieces) == 1:
        return literal(text)
    return "(\n" + "".join(f"{inner}{literal(p)}\n" for p in pieces) + f"{INDENT * depth})"


def _words(line: str) -> list[str]:
    """``line`` cut after each space."""
    words = line.split(" ")
    return [f"{word} " for word in words[:-1]] + [words[-1]]


__all__ = [
    "Condition",
    "Joined",
    "Made",
    "Negated",
    "Raw",
    "calls",
    "if_line",
    "imports",
    "literal",
    "source",
]
