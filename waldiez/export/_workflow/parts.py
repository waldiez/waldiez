# SPDX-License-Identifier: Apache-2.0
"""What a flow is made of, whichever framework its models are asked through.

- `Person`: someone asked at each of their turns.
- `Step`: a function called with templated arguments, no model.
- `Conversation`: participants taking turns; `End`: how it ended.
- `Summary`: a conversation's result, written by a model.
"""

import asyncio
import contextvars
import inspect
import itertools
import json
import re
import threading
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from functools import partial
from typing import Generic, Literal, TypeVar, cast

from pydantic import ConfigDict, JsonValue, TypeAdapter, ValidationError, validate_call
from pydantic_core import to_jsonable_python
from typing_extensions import override

from .templates import Names, render_object

JsonObject = dict[str, JsonValue]
Outcome = Literal["success", "failure"]
#: A model, as the flow's framework has one.
M = TypeVar("M")
T = TypeVar("T")
#: How deep arrays and objects in JSON from outside may be nested (`read_json`).
MOST_NESTING = 256
#: A JSON string, escapes and all: what may hold brackets that nest nothing.
_STRING = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"')
#: What opens or closes an array or an object.
_BRACKET = re.compile(r"[\[\]{}]")


class InputError(ValueError):
    """A run's input that does not match the flow's ``input_schema``."""

    def __init__(self, problems: list[str]) -> None:
        """The error, with what is wrong."""
        super().__init__("the input does not fit: " + "; ".join(problems))


class TurnFailedError(Exception):
    """A turn that could not be taken: its conversation ends in failure, saying why."""

    @classmethod
    def no_answer(cls, who: str, timeout_s: float | None) -> "TurnFailedError":
        """A person who did not answer in time."""
        waited = "" if timeout_s is None else f" within {timeout_s:g}s"
        return cls(f"{who} did not answer{waited}")

    @classmethod
    def still_calling(cls, who: str, rounds: int) -> "TurnFailedError":
        """A model that goes on calling tools, and never says anything."""
        return cls(f"{who} was still calling tools at its {rounds}th reply, and gave no answer")

    @classmethod
    def tool_failed(cls, who: str, why: str) -> "TurnFailedError":
        """A step whose function failed."""
        return cls(f"{who}: {why}")

    @classmethod
    def bad_pick(cls, who: str, among: Sequence[str]) -> "TurnFailedError":
        """A pick of someone who is not a candidate."""
        return cls(f"the choice picked {who!r}, not one of {[*among]}")


@dataclass(frozen=True)
class End:
    """How a conversation ended."""

    reason: str
    outcome: Outcome = "success"


# ── people ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Question:
    """What a person is asked: in words, or to pick one of ``options``."""

    text: str
    options: tuple[str, ...]
    #: The message it answers.
    context: str
    timeout_s: float | None = None


#: Asks a person; raises ``TimeoutError`` when the question's ``timeout_s`` runs out.
Ask = Callable[[Question], Awaitable[str]]


# ── who takes turns ───────────────────────────────────────────────────────────


@dataclass(frozen=True, kw_only=True)
class Participant(ABC):
    """Someone who takes turns."""

    #: What others are told of them.
    description: str | None = None
    #: The context key their turns go to.
    writes: str | None = None

    @property
    @abstractmethod
    def known_as(self) -> str:
        """Their name."""

    @property
    def about(self) -> str:
        """What one handing off reads of them."""
        return self.known_as if self.description is None else self.description


@dataclass(frozen=True, kw_only=True)
class Chooser(Participant, ABC):
    """Someone who may say where the conversation goes."""

    #: Who they may hand the turn to, in a conversation they are in.
    handoffs: tuple[str, ...] = ()
    #: Whether they may end a conversation.
    finish: bool = False


class ModelSpeaker(Chooser, ABC, Generic[M]):
    """One whose turns a model takes."""

    @property
    @abstractmethod
    def prompts(self) -> list[str]:
        """Its own prompts, each a template."""

    @property
    @abstractmethod
    def model(self) -> M:
        """Its model."""


@dataclass(frozen=True)
class Person(Chooser):
    """Someone asked at each of their turns: one of ``options``, or in words when there are none."""

    name: str
    #: What they are asked, a template.
    prompt: str | None = None
    options: tuple[str, ...] = ()
    timeout_s: float | None = None

    @property
    @override
    def known_as(self) -> str:
        return self.name


class Worker(Participant, ABC):
    """One whose turns are a call's result: no model speaks, and no one is asked."""

    @property
    def tools(self) -> tuple[str, ...]:
        """The flow's tools a turn of theirs calls."""
        return ()

    @abstractmethod
    async def work(self, names: Names, said: str, among: Sequence[str] = ()) -> JsonValue:
        """A turn after the message ``said``; with ``among``, a pick of one of those."""


@dataclass(frozen=True)
class Step(Worker):
    """A function called at each of its turns, with ``args`` rendered: its turn is the return."""

    name: str
    function: Callable[..., object]
    #: The flow's name for the function.
    tool: str
    args: JsonObject

    @property
    @override
    def known_as(self) -> str:
        return self.name

    @property
    @override
    def tools(self) -> tuple[str, ...]:
        return (self.tool,)

    @override
    async def work(self, names: Names, said: str, among: Sequence[str] = ()) -> JsonValue:
        """What the function returns; one that fails fails the turn."""
        given = render_object(self.args, names)
        try:
            return await call(self.function, given)
        except Exception as problem:
            if type(problem).__module__.startswith("langgraph."):  # its own: a person is asked
                raise
            raise TurnFailedError.tool_failed(self.name, failure(problem)) from problem


async def call(function: Callable[..., object], given: Mapping[str, object]) -> JsonValue:
    """What ``function`` returns for its named arguments, held to its signature, as JSON."""
    checked = held_to_its_types(function)
    if inspect.iscoroutinefunction(function):
        result = checked(**given)
    else:
        result = await in_a_thread(partial(checked, **given))
    if inspect.isawaitable(result):
        result = cast("object", await result)
    return in_json(result)


def failure(problem: Exception) -> str:
    """What is said of a call that failed."""
    if not isinstance(problem, ValidationError):
        return f"{type(problem).__name__}: {problem}"
    wrong = [
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
        for error in problem.errors(include_url=False, include_input=False)
    ]
    return f"the arguments do not fit: {'; '.join(wrong)}"


def held_to_its_types(function: Callable[..., object]) -> Callable[..., object]:
    """``function``, its arguments read as the types it says."""
    return validate_call(config=ConfigDict(arbitrary_types_allowed=True))(function)


def in_json(value: object) -> JsonValue:
    """``value`` as JSON; raises ``ValueError`` for what is not, as NaN is not."""
    given = cast("JsonValue", to_jsonable_python(value))
    _ = json.dumps(given, allow_nan=False)
    return given


def described(function: Callable[..., object]) -> str:
    """What a model is told of ``function``: the first lines of its docstring; "" with none."""
    doc = inspect.getdoc(function)
    return "" if doc is None else doc.partition("\n\n")[0].replace("\n", " ").strip()


def arguments(function: Callable[..., object]) -> dict[str, object]:
    """The JSON Schema of the arguments ``function`` takes."""
    schema = cast("dict[str, object]", TypeAdapter(cast("type[object]", function)).json_schema())
    for argument in cast("dict[str, dict[str, object]]", schema.get("properties", {})).values():
        _ = argument.pop("title", None)
    return schema


async def in_a_thread(work: Callable[[], T]) -> T:
    """What ``work`` returns, done in a thread of its own, let go if it outlives the wait.

    `asyncio.to_thread` takes one of a few, which functions that never return would use up.
    """
    loop = asyncio.get_running_loop()
    done: asyncio.Future[Callable[[], T]] = loop.create_future()
    context = contextvars.copy_context()

    def tell(outcome: Callable[[], T]) -> None:
        if not done.done():
            done.set_result(outcome)

    def run() -> None:
        outcome = _outcome(context, work)
        with suppress(RuntimeError):  # the loop has closed: nobody waits for it
            _ = loop.call_soon_threadsafe(tell, outcome)

    threading.Thread(target=run, daemon=True).start()
    return (await done)()


def _outcome(context: contextvars.Context, work: Callable[[], T]) -> Callable[[], T]:
    """What ``work`` came to: called, it returns that, or raises it."""
    try:
        value = context.run(work)
    except BaseException as problem:  # noqa: BLE001  # raised where it is waited for
        failed = problem

        def fail() -> T:
            raise failed

        return fail
    return lambda: value


# ── where ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Summary(Generic[M]):
    """A conversation's result, written by a model once it has ended."""

    model: M
    prompt: str = "Summarize the conversation above: what was decided, and what is left open."


@dataclass(frozen=True, kw_only=True)
class Conversation(Generic[M]):
    """Participants taking turns until something ends it."""

    #: In turn order.
    participants: Mapping[str, Participant]
    #: What opens it, a template.
    message: str
    context: JsonObject = field(default_factory=dict[str, JsonValue])
    #: How it ends when it has taken its most turns.
    max_turns_outcome: Outcome = "success"
    timeout_s: float | None = None
    #: What it yields: its last turn, this participant's last one, or a summary.
    result: str | Summary[M] | None = None
    name: str | None = None


def read_json(text: str) -> JsonValue:
    """``text`` read as JSON, strictly; raises ``ValueError`` for what is not.

    Python's json reads ``NaN`` and ``Infinity``, which JSON does not have, and nests as
    deep as the text goes, until its own recursion breaks: a limit of its own instead.
    """
    bare = _STRING.sub('""', text)
    steps = (1 if found.group() in "[{" else -1 for found in _BRACKET.finditer(bare))
    if max(itertools.accumulate(steps, initial=0)) > MOST_NESTING:
        problem = f"it is nested too deep to be read (at most {MOST_NESTING} levels)"
        raise ValueError(problem)
    return cast("JsonValue", json.loads(text, parse_constant=_not_json))


def _not_json(constant: str) -> None:
    """Refuse what Python reads and JSON does not have."""
    problem = f"{constant} is not a JSON value"
    raise ValueError(problem)


__all__ = [
    "MOST_NESTING",
    "Ask",
    "Chooser",
    "Conversation",
    "End",
    "InputError",
    "JsonObject",
    "M",
    "ModelSpeaker",
    "Outcome",
    "Participant",
    "Person",
    "Question",
    "Step",
    "Summary",
    "TurnFailedError",
    "Worker",
    "arguments",
    "call",
    "described",
    "held_to_its_types",
    "in_a_thread",
    "in_json",
    "read_json",
]
