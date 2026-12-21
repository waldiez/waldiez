# SPDX-License-Identifier: Apache-2.0
"""An example's walkthrough: its steps, as its ``walkthrough/steps.toml`` says them.

Each step has a title, why it is done (``say``), what to do in the editor
(``do``), and whether to show the page after it (``shot``). What to do is a few
verbs, each naming a label the editor shows, so that the same words tell the
reader what to do (`scripts.walkthroughs.readme`) and the driver what to click
(``e2e/walkthroughs.py``).
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

#: The examples, each in its own folder.
EXAMPLES = Path(__file__).parent.parent.parent / "examples"
#: An example's walkthrough, in its folder: its steps and its pictures.
FOLDER = "walkthrough"
#: What a picture shows: the whole page, or one of its parts.
Shot = Literal["page", "library", "canvas", "inspector"]
SHOTS: tuple[Shot, ...] = ("page", "library", "canvas", "inspector")


class StepsError(ValueError):
    """A ``steps.toml`` does not say what to do."""

    def __init__(self, path: Path, what: str) -> None:
        """What is wrong with the file at ``path``."""
        super().__init__(f"{path}: {what}")


@dataclass(frozen=True)
class New:
    """A new flow of this name."""

    name: str


@dataclass(frozen=True)
class Select:
    """Something of the Library, by the name it shows."""

    name: str


@dataclass(frozen=True)
class Press:
    """A button, by its label; within a part of the page (``within``) when given."""

    button: str
    within: tuple[str, ...] = ()


@dataclass(frozen=True)
class Fill:
    """A box, by its label, given a value."""

    label: str
    text: str
    within: tuple[str, ...] = ()


@dataclass(frozen=True)
class Add:
    """A value added to a list of them (``Tags``), by the list's label: typed, then Enter."""

    label: str
    text: str
    within: tuple[str, ...] = ()


@dataclass(frozen=True)
class Pick:
    """A list's option, by the list's label and the option's."""

    label: str
    option: str
    within: tuple[str, ...] = ()


@dataclass(frozen=True)
class Check:
    """A checkbox, by its label, ticked; or cleared, when not ``ticked``."""

    label: str
    within: tuple[str, ...] = ()
    ticked: bool = True


@dataclass(frozen=True)
class Expand:
    """A folded part of the inspector (``Advanced``), opened."""

    name: str


Action = New | Select | Press | Fill | Add | Pick | Check | Expand


@dataclass(frozen=True)
class Step:
    """One step: its title, why, what to do, and the picture after it, if any."""

    title: str
    say: str
    do: tuple[Action, ...]
    shot: Shot | None = None


@dataclass(frozen=True)
class Walkthrough:
    """An example's steps, in order, and the files of its folder the reader starts with."""

    steps: tuple[Step, ...]
    #: Copied into the empty folder first: the example's own, such as its tools' ``tools.py``.
    files: tuple[str, ...] = ()

    @classmethod
    def read(cls, path: Path) -> "Walkthrough":
        """The steps ``path`` says; `StepsError` when it does not say them."""
        data = cast("dict[str, object]", tomllib.loads(path.read_text("utf-8")))
        extra = sorted(set(data) - {"step", "files"})
        if extra != []:
            raise StepsError(path, f"no such key {', '.join(extra)}")
        raw = data.get("step")
        if not isinstance(raw, list) or raw == []:
            raise StepsError(path, "no steps: each is a [[step]]")
        files = data.get("files", [])
        folder = path.parent.parent
        if not isinstance(files, list) or not all(
            isinstance(f, str) and (folder / f).is_file() for f in cast("list[object]", files)
        ):
            raise StepsError(path, "files is a list of the example's own files' names")
        steps = tuple(_step(path, n, s) for n, s in enumerate(cast("list[object]", raw), 1))
        return cls(steps, tuple(cast("list[str]", files)))


def _table(path: Path, where: str, value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise StepsError(path, f"{where}: not a table")
    return cast("dict[str, object]", value)


def _text(path: Path, where: str, table: dict[str, object], key: str) -> str:
    value = table.get(key)
    if not isinstance(value, str) or value.strip() == "":
        raise StepsError(path, f"{where}: no {key} (text)")
    return value


def _within(path: Path, where: str, table: dict[str, object]) -> tuple[str, ...]:
    value = table.get("in", [])
    parts = [value] if isinstance(value, str) else value
    if not isinstance(parts, list) or not all(
        isinstance(p, str) for p in cast("list[object]", parts)
    ):
        raise StepsError(path, f"{where}: in is a part's name, or a list of them")
    return tuple(cast("list[str]", parts))


#: Each verb, and the keys it takes besides itself.
VERBS: dict[str, frozenset[str]] = {
    "new": frozenset(),
    "select": frozenset(),
    "press": frozenset({"in"}),
    "fill": frozenset({"text", "in"}),
    "add": frozenset({"to", "in"}),
    "pick": frozenset({"option", "in"}),
    "check": frozenset({"in"}),
    "uncheck": frozenset({"in"}),
    "expand": frozenset(),
}


def _verb(path: Path, where: str, table: dict[str, object]) -> str:
    """The one verb ``table`` names, taking only its own keys."""
    verbs = [key for key in table if key in VERBS]
    if len(verbs) != 1:
        raise StepsError(path, f"{where}: one of {', '.join(VERBS)}")
    verb = verbs[0]
    extra = sorted(set(table) - {verb} - VERBS[verb])
    if extra != []:
        raise StepsError(path, f"{where}: {verb} takes no {', '.join(extra)}")
    return verb


def _action(path: Path, where: str, value: object) -> Action:
    table = _table(path, where, value)
    verb = _verb(path, where, table)
    named = _text(path, where, table, verb)
    within = _within(path, where, table)
    match verb:
        case "new":
            action: Action = New(named)
        case "select":
            action = Select(named)
        case "press":
            action = Press(named, within)
        case "fill":
            typed = table.get("text")
            if not isinstance(typed, str):
                raise StepsError(path, f"{where}: no text (text, empty to clear the box)")
            action = Fill(named, typed, within)
        case "add":
            action = Add(_text(path, where, table, "to"), named, within)
        case "pick":
            action = Pick(named, _text(path, where, table, "option"), within)
        case "check":
            action = Check(named, within)
        case "uncheck":
            action = Check(named, within, ticked=False)
        case _:
            action = Expand(named)
    return action


def _step(path: Path, number: int, value: object) -> Step:
    where = f"step {number}"
    table = _table(path, where, value)
    extra = sorted(set(table) - {"title", "say", "do", "shot"})
    if extra != []:
        raise StepsError(path, f"{where}: no such key {', '.join(extra)}")
    do = table.get("do")
    if not isinstance(do, list) or do == []:
        raise StepsError(path, f"{where}: no do (a list of actions)")
    actions = tuple(
        _action(path, f"{where}, action {n}", a) for n, a in enumerate(cast("list[object]", do), 1)
    )
    shot = table.get("shot")
    if shot is not None and shot not in SHOTS:
        raise StepsError(path, f"{where}: shot is one of {', '.join(SHOTS)}")
    return Step(
        _text(path, where, table, "title"),
        _text(path, where, table, "say").strip(),
        actions,
        shot,
    )


def picture(number: int) -> str:
    """Step ``number``'s picture, from the example's folder: in light only, as a README shows."""
    return f"{FOLDER}/{number:02d}.webp"


__all__ = [
    "EXAMPLES",
    "FOLDER",
    "SHOTS",
    "Action",
    "Add",
    "Check",
    "Expand",
    "Fill",
    "New",
    "Pick",
    "Press",
    "Select",
    "Shot",
    "Step",
    "StepsError",
    "Walkthrough",
    "picture",
]
