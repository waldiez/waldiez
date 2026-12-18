# SPDX-License-Identifier: Apache-2.0
"""A flow exported as code and run here, its models, people and actors scripted.

The folder's ``workflow`` package is the one in waldiez, under the names the
folder's code imports it by, so what the tests run is what they cover; its
models are given their scripts. `tests.test_code` runs a folder as it is, in a
process of its own.
"""

import importlib
import pkgutil
import sys
from collections.abc import Awaitable, Callable, Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, cast

import pytest
from ag2.config import ModelConfig
from ag2.config.client import LLMClient
from ag2.context import ConversationContext
from ag2.events import BaseEvent, ModelResponse
from ag2.response import ResponseProto
from ag2.tools.schemas import ToolSchema
from fast_depends.library.serializer import SerializerProto
from pydantic import JsonValue
from typing_extensions import override

from tests.ag2_scripted import Line, Scripted, Scripts, scripted
from tests.conftest import obj
from tests.langchain_scripted import Chat
from waldiez.engine import native
from waldiez.engine.ag2.graph import EMPTY
from waldiez.engine.ag2.models import CompleterClient, CompleterConfig, Meter
from waldiez.engine.engines import EngineName
from waldiez.export import _workflow, export
from waldiez.export._workflow import beside
from waldiez.export._workflow.parts import Question
from waldiez.export._workflow.runs import Flow
from waldiez.export._workflow.wactorz.models import HOST
from waldiez.flow.model import JsonObject
from waldiez.tools.load import resolve

if TYPE_CHECKING:
    from wactorz import FunctionAgent

#: The frameworks a flow is exported as code for.
CODE: tuple[EngineName, ...] = ("ag2", "langgraph", "wactorz")


def modules(engine: EngineName) -> dict[str, ModuleType]:
    """What a folder's code imports of its ``workflow``, by the name it has there."""
    own = importlib.import_module(f"{_workflow.__name__}.{engine}")
    found = {"workflow": own}
    for package in (_workflow, own):
        for module in pkgutil.iter_modules(package.__path__):
            if not module.ispkg:
                name = f"{package.__name__}.{module.name}"
                found[f"workflow.{module.name}"] = importlib.import_module(name)
    return found


class AsProviders(CompleterConfig):
    """A scripted model whose empty reply is nothing, as a provider's is (the engine marks it)."""

    @override
    def create(self) -> LLMClient:
        """The client of its turns."""
        return _AsProviders(self)


class _AsProviders(CompleterClient):
    @override
    async def __call__(
        self,
        messages: Sequence[BaseEvent],
        context: ConversationContext,
        *,
        tools: Iterable[ToolSchema],
        response_schema: ResponseProto[object] | None,
        serializer: SerializerProto,
    ) -> ModelResponse:
        response = await super().__call__(
            messages, context, tools=tools, response_schema=response_schema, serializer=serializer
        )
        return ModelResponse() if response.content == EMPTY else response


@contextmanager
def imported(
    folder: Path, given: Mapping[str, Scripted], engine: EngineName = "ag2"
) -> Generator[Flow[object]]:
    """``folder``'s ``FLOW``, each of its models the one ``given`` under its name."""

    def model(_provider: str | None = None, name: str = "", **_params: float) -> ModelConfig | Chat:
        if engine == "langgraph":
            return Chat(script=given[name])
        return AsProviders(given[name], {}, Meter())

    def made(_provider: str, name: str) -> Scripted:
        return given[name]

    known = modules(engine)
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(folder)  # pyright: ignore[reportUnknownMemberType]  # untyped there
        if engine != "wactorz":
            patch.setattr(known["workflow.models"], "model", model)
        else:
            patch.setattr(known["workflow.models"], "_made", made)
        patch.setattr(beside, "FOLDER", folder)
        before = set(sys.modules)
        for name, module in known.items():
            patch.setitem(sys.modules, name, module)
        try:
            yield cast("Flow[object]", importlib.import_module("flow").FLOW)
        finally:
            for name in set(sys.modules) - before - set(known):
                origin = getattr(sys.modules[name], "__file__", None)
                if name.partition(".")[0] == beside.PACKAGE or (
                    isinstance(origin, str) and Path(origin).is_relative_to(folder)
                ):
                    del sys.modules[name]


@dataclass
class Told:
    """What a run told."""

    events: list[JsonObject] = field(default_factory=list[JsonObject])

    async def listen(self, event: JsonObject) -> None:
        """Keep the event."""
        self.events.append(event)


@dataclass
class _Host:
    """The wactorz agent a run is for: whom it asks, and its scripted models."""

    scripts: Scripts
    made: Callable[[str, str], Scripted]
    #: Its own model: none, as every model a flow names here is scripted.
    llm: object = None

    async def ask(self, actor: str, task: JsonValue, *, timeout: float) -> object:  # noqa: ASYNC109  # wactorz's own parameter
        """The scripted actor's answer."""
        asked: Callable[[str, JsonValue, float], Awaitable[object]] = self.scripts.actors
        return await asked(actor, task, timeout)

    def llm_for(self, provider: str, name: str) -> Scripted:
        """The scripted model ``name``."""
        return self.made(provider, name)


@dataclass(frozen=True)
class Code:
    """Flows as the code of one framework."""

    engine: EngineName

    async def run(
        self, scripts: Scripts, folder: Path, given: JsonObject, origin: Path | None = None
    ) -> list[JsonObject]:
        """The events of a run of ``scripts``' flow exported to ``folder`` as code."""
        done = export(scripts.flow.to_json(), folder, origin=origin, engine=self.engine)
        speaking = {**scripts.llms, **scripts.pickers}
        people = scripts.people

        async def ask(question: Question) -> str:
            same = native.Question(
                question.text, question.options, question.context, question.timeout_s
            )
            return await people.ask(same)

        told = Told()
        host = _Host(scripts, lambda _provider, name: speaking[name])
        token = HOST.set(cast("FunctionAgent", cast("object", host)))
        try:
            with imported(done.folder, speaking, self.engine) as flow:
                _ = await flow.run(obj(given), told.listen, ask)
        finally:
            HOST.reset(token)
        return told.events

    async def same_as_native(  # noqa: PLR0913  # a run's scripts, and where its code goes
        self,
        raw: JsonObject,
        folder: Path,
        lines: Mapping[str, list[Line]],
        picks: Mapping[str, list[str]] | None = None,
        *,
        origin: Path | None = None,
        given: JsonObject | None = None,
        actors: Mapping[str, list[object]] | None = None,
    ) -> tuple[Scripts, list[JsonObject]]:
        """``raw`` run as code in ``folder`` as it runs natively, on the same scripts.

        ``origin`` is where its module tools are. The events are the same, but for
        those of a turn's start, which the code does not tell.
        """
        start: JsonObject = {"text": "bees"} if given is None else given
        own = scripted(raw, lines, picks, actors)
        tools = resolve(own.flow, folder=origin)
        _ = await own.native(tools).run(start)
        run = scripted(raw, lines, picks, actors)
        events = await self.run(run, folder, start, origin)
        assert events == [e for e in own.said() if e["event"] != "speaking"]
        if self.engine != "ag2":  # its models are asked exactly what the engine asks them
            for mid, script in {**run.llms, **run.pickers}.items():
                engines = {**own.llms, **own.pickers}[mid]
                assert script.prompts == engines.prompts
                assert script.offered == engines.offered
                for asked, its in zip(script.calls, engines.calls, strict=True):
                    assert asked == its[: len(asked)]  # the engine adds to the list it gave
            waits = [(who, sent, 60 if t is None else t) for who, sent, t in own.actors.sent]
            assert run.actors.sent == waits  # none given is wactorz's own
        assert [q.text for q in run.people.questions] == [q.text for q in own.people.questions]
        return run, events


__all__ = ["CODE", "Code", "Told", "imported", "modules"]
