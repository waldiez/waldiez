# SPDX-License-Identifier: Apache-2.0
"""A flow exported as AG2 code and run here, its models and people scripted.

The folder's ``workflow`` package is the one in waldiez, under the name the
folder's code imports it by, so what the tests run is what they cover; its
``model`` gives each model its script. `tests.test_ag2_code` runs a folder as it
is, in a process of its own.
"""

import importlib
import sys
from collections.abc import Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

import pytest
from ag2.config import ModelConfig
from ag2.config.client import LLMClient
from ag2.context import ConversationContext
from ag2.events import BaseEvent, ModelResponse
from ag2.response import ResponseProto
from ag2.tools.schemas import ToolSchema
from fast_depends.library.serializer import SerializerProto
from typing_extensions import override

from tests.ag2_scripted import Line, Scripts, scripted
from tests.conftest import obj
from waldiez.engine import native
from waldiez.engine.ag2.graph import EMPTY
from waldiez.engine.ag2.models import CompleterClient, CompleterConfig, Meter
from waldiez.export import export
from waldiez.export._workflow import beside, graph, models, parts, servers
from waldiez.export._workflow.parts import Flow
from waldiez.export._workflow.picks import Question
from waldiez.export._workflow.runner import Runner
from waldiez.flow.model import JsonObject
from waldiez.tools.load import resolve

#: What a folder's code imports of its ``workflow``.
MODULES = {
    "workflow": importlib.import_module("waldiez.export._workflow"),
    "workflow.beside": beside,
    "workflow.graph": graph,
    "workflow.models": models,
    "workflow.parts": parts,
    "workflow.servers": servers,
}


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
def imported(folder: Path, given: Mapping[str, ModelConfig]) -> Generator[Flow]:
    """``folder``'s ``FLOW``, each of its models the one ``given`` under its name."""

    def model(_provider: str | None = None, name: str = "", **_params: float) -> ModelConfig:
        return given[name]

    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(folder)  # pyright: ignore[reportUnknownMemberType]  # untyped there
        patch.setattr(models, "model", model)
        patch.setattr(beside, "FOLDER", folder)
        before = set(sys.modules)
        for name, module in MODULES.items():
            patch.setitem(sys.modules, name, module)
        try:
            yield cast("Flow", importlib.import_module("flow").FLOW)
        finally:
            for name in set(sys.modules) - before - set(MODULES):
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


async def run_code(
    scripts: Scripts, folder: Path, given: JsonObject, origin: Path | None = None
) -> list[JsonObject]:
    """The events of a run of ``scripts``' flow exported to ``folder`` as AG2 code."""
    done = export(scripts.flow.to_json(), folder, origin=origin, engine="ag2")
    speaking = {**scripts.llms, **scripts.pickers}
    configs = {mid: AsProviders(script, {}, Meter()) for mid, script in speaking.items()}
    people = scripts.people

    async def ask(question: Question) -> str:
        same = native.Question(
            question.text, question.options, question.context, question.timeout_s
        )
        return await people.ask(same)

    told = Told()
    with imported(done.folder, configs) as flow:
        _ = await Runner(flow, told.listen, ask).run(obj(given))
    return told.events


async def same_as_native(  # noqa: PLR0913  # a run's scripts, and where its code goes
    raw: JsonObject,
    folder: Path,
    lines: Mapping[str, list[Line]],
    picks: Mapping[str, list[str]] | None = None,
    *,
    origin: Path | None = None,
    given: JsonObject | None = None,
) -> tuple[Scripts, list[JsonObject]]:
    """``raw`` run as AG2 code in ``folder`` as it runs natively, on the same scripts.

    ``origin`` is where its module tools are. The events are the same, but for
    those of a turn's start, which the code does not tell.
    """
    start: JsonObject = {"text": "bees"} if given is None else given
    own = scripted(raw, lines, picks)
    tools = resolve(own.flow, folder=origin)
    _ = await own.native(tools).run(start)
    run = scripted(raw, lines, picks)
    events = await run_code(run, folder, start, origin)
    assert events == [e for e in own.said() if e["event"] != "speaking"]
    assert [q.text for q in run.people.questions] == [q.text for q in own.people.questions]
    return run, events


__all__ = ["MODULES", "Told", "imported", "run_code", "same_as_native"]
