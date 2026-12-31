# SPDX-License-Identifier: Apache-2.0
"""The next speaker picked (a ``choose`` target) on AG2, asked as natively.

A pick is made when the agent that stands for picks in a channel is the next
speaker (`waldiez.engine.ag2.detours`): by a model (an AG2 agent of its own,
asked once with the native engine's words, `waldiez.engine.native.picks`), a
person, a function, or an actor (sent the last message's text and the
candidates, as natively); a random pick is the engine's own. The engine checks
the pick is one of the candidates.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ag2 import Agent

from waldiez.engine.history import Labels, transcript
from waldiez.engine.native import Asker, Completer, ModelResolver, Operator
from waldiez.engine.native.picks import person_question, pick_again, pick_system, picked
from waldiez.engine.native.runtime import REPLY_RETRIES, ask_actor, completer_for
from waldiez.engine.native.support import UnsupportedTurnError
from waldiez.engine.runtime import ChooseRequest, TurnFailedError
from waldiez.engine.tools import Toolset
from waldiez.flow.model import (
    AgentParticipant,
    ByModel,
    Flow,
    HumanParticipant,
    LlmParticipant,
)
from waldiez.flow.templates import as_text, render_object

from .graph import EMPTY
from .models import CompleterConfig, Meter

if TYPE_CHECKING:
    from pydantic import JsonValue

#: The name of the agent a model is asked a pick as.
PICKER = "picker"


@dataclass
class Picker:
    """Picks the next speaker as a ``choose`` target says."""

    flow: Flow
    system: Completer | None
    resolve: ModelResolver | None
    operator: Operator | None
    tools: Mapping[str, Toolset]
    asker: Asker | None

    async def pick(self, request: ChooseRequest, meter: Meter) -> str:
        """Who ``request.by`` picks among ``request.among`` (checked by the engine)."""
        by = request.by
        if isinstance(by, ByModel):
            return await self._model_pick(by.model, [], request, meter)
        part = self.flow.participants[by.participant]
        if isinstance(part, LlmParticipant):
            prompt = part.prompt if isinstance(part.prompt, str) else "\n".join(part.prompt)
            return await self._model_pick(part.model, [prompt], request, meter)
        if isinstance(part, HumanParticipant):
            return await self._person_pick(part, request)
        if isinstance(part, AgentParticipant):
            text = request.history[-1].text if request.history != () else ""
            payload: JsonValue = {"text": text, "among": list(request.among)}
            return as_text(await ask_actor(self.asker, part, payload)).strip()
        toolset = self.tools.get(part.tool)
        if toolset is None:
            raise UnsupportedTurnError.missing_tool(part.tool)
        args = render_object(part.call_args, request.names)
        return as_text(await toolset.call(str(toolset.specs[0]["name"]), args)).strip()

    async def _model_pick(
        self, model_id: str | None, prompts: list[str], request: ChooseRequest, meter: Meter
    ) -> str:
        """A model's pick, asked of an AG2 agent: its reply read as natively."""
        labels = Labels.of(self.flow)
        completer, params = completer_for(self.flow, model_id, self.system, self.resolve)
        config = CompleterConfig(completer, params, meter)
        agent = Agent(PICKER, pick_system(prompts, request, labels), config=config)
        pick, again = "", ""
        for _ in range(1 + REPLY_RETRIES):
            body = (await agent.ask(transcript(request.history, labels) + again)).body
            text = "" if body is None or body == EMPTY else body
            pick = picked(text, request.among, labels)
            if pick in request.among:
                break
            again = pick_again(text, request.among)
        return pick

    async def _person_pick(self, part: HumanParticipant, request: ChooseRequest) -> str:
        """A person's pick, among the candidates' names (an unknown answer is passed on)."""
        if self.operator is None:
            raise UnsupportedTurnError.no_operator()
        question, ids = person_question(part, request, Labels.of(self.flow))
        try:
            answer = (await self.operator.ask(question)).strip()
        except TimeoutError:
            raise TurnFailedError.no_answer(part.name, part.timeout_s) from None
        return ids.get(answer, answer)


__all__ = ["PICKER", "Picker"]
