# SPDX-License-Identifier: Apache-2.0
"""What the native runtime does not make yet, found before a run rather than in it."""

from collections.abc import Sequence

from waldiez.flow.errors import Problem
from waldiez.flow.model import ByParticipant, Choose, Flow, HumanParticipant, Model

#: The option a person picks to hand the turn to a participant: ``HAND_OFF_TO.format(name)``.
HAND_OFF_TO = "Hand off to {}"
#: The option a person picks to end the conversation.
FINISH_OPTION = "Finish"
#: What wactorz shows a person (`wactorz.core.outbound`): at most this many
#: options, each at most `MAX_OPTION_CHARS` long.
MAX_OPTIONS = 10
MAX_OPTION_CHARS = 60


class UnsupportedModelError(ValueError):
    """A model this runtime has no provider for."""

    def __init__(self, model_id: str, provider: str) -> None:
        """The error for model ``model_id`` of ``provider``."""
        super().__init__(
            f"model {model_id!r} ({provider}) needs a provider other than the system's,"
            " and this runtime was given no way to make one"
        )


class NoSystemModelError(ValueError):
    """A call to the system's model on a runtime that was given none."""

    def __init__(self) -> None:
        """The error for a call that needs the system's model."""
        super().__init__("this call needs the system's model, and this runtime was given none")


class UnsupportedTurnError(ValueError):
    """A turn of a kind the native runtime does not make yet."""

    def __init__(self, what: str) -> None:
        """The error for ``what`` the runtime cannot do."""
        super().__init__(f"the native runtime does not support {what} yet")

    @classmethod
    def missing_tool(cls, tid: str) -> "UnsupportedTurnError":
        """The error for a tool the runtime was not given."""
        return cls(f"a turn with tool {tid!r}, which this runtime was not given")

    @classmethod
    def no_operator(cls) -> "UnsupportedTurnError":
        """The error for a `human` turn on a runtime given no operator."""
        return cls("human participants without a way to ask a person (it was given none)")

    @classmethod
    def no_asker(cls) -> "UnsupportedTurnError":
        """The error for an `agent` turn on a runtime given no way to ask actors."""
        return cls("agent participants without a way to ask another actor (it was given none)")


def unsupported(flow: Flow, *, other_models: bool = False) -> list[Problem]:
    """What in ``flow`` the native runtime cannot run yet, where it is.

    ``other_models`` says whether the runtime will be given a `ModelResolver`;
    without one, every model a flow uses other than the system's is listed.
    """
    problems = _settings_problems(flow)
    speaking = {pid for conv in flow.conversations.values() for pid in conv.participants}
    for pid, part in flow.participants.items():
        if isinstance(part, HumanParticipant) and pid in speaking:
            problems += _option_problems(flow, f"/participants/{pid}", part)
    for cid, conv in flow.conversations.items():
        for at, tgt in conv.targets():
            if not isinstance(tgt, Choose) or not isinstance(tgt.by, ByParticipant):
                continue
            if isinstance(flow.participants.get(tgt.by.participant), HumanParticipant):
                names = [flow.participants[p].name for p in tgt.among]
                problems += _offer_problems(f"/conversations/{cid}/{at}/by", names)
    if not other_models:
        problems += [
            Problem(at, f"models other than the system's ({mid}: {model.provider})")
            for at, mid, model in other_models_used(flow)
        ]
    return problems


def _settings_problems(flow: Flow) -> list[Problem]:
    """The flow's own settings this runtime would otherwise load and ignore."""
    problems: list[Problem] = []
    if flow.engine not in {None, "wactorz"}:
        problems.append(Problem("/engine", f"flows written for the {flow.engine} engine"))
    if flow.agent.schedule is not None:
        problems.append(Problem("/agent/schedule", "scheduled runs"))
    return problems


def human_options(flow: Flow, part: HumanParticipant) -> tuple[str, ...]:
    """Every option a person is offered at a turn of ``part``, wherever it may hand off.

    Its own ``options``, then one per participant it may hand off to and the
    finish, when it may (a turn offers those of them in its conversation).
    """
    handoffs = part.handoffs
    if handoffs is None:
        return person_options(part, (), can_finish=False)
    names = [flow.participants[p].name for p in handoffs.to]
    return person_options(part, names, can_finish=handoffs.finish)


def person_options(
    part: HumanParticipant, hand_to: Sequence[str], *, can_finish: bool
) -> tuple[str, ...]:
    """What a person is offered at a turn of ``part``, in order.

    Its own options, then one per participant it may hand off to (by name, in
    ``hand_to``), then the finish when it may finish.
    """
    ends = [HAND_OFF_TO.format(name) for name in hand_to]
    return (*own_options(part), *ends, *([FINISH_OPTION] if can_finish else []))


def own_options(part: HumanParticipant) -> tuple[str, ...]:
    """The options ``part`` gives itself, trimmed."""
    return tuple(o.strip() for o in ([] if part.options is None else part.options))


def _option_problems(flow: Flow, at: str, part: HumanParticipant) -> list[Problem]:
    return _offer_problems(at, human_options(flow, part))


def asks_for_words(flow: Flow) -> list[str]:
    """Where a run of ``flow`` asks a person for words: each `human` participant that may.

    A person's turn offers its own options, then the handoffs and the finish
    open in that conversation (`person_options`); one that offers nothing in
    some conversation it speaks in asks for words there.
    """
    found: list[str] = []
    for conv in flow.conversations.values():
        for pid in conv.participants:
            part = flow.participants[pid]
            if not isinstance(part, HumanParticipant) or f"/participants/{pid}" in found:
                continue
            handoffs = part.handoffs
            to: list[str] = (
                [] if handoffs is None else [p for p in handoffs.to if p in conv.participants]
            )
            names = [flow.participants[p].name for p in to]
            can_finish = handoffs is not None and handoffs.finish
            if person_options(part, names, can_finish=can_finish) == ():
                found.append(f"/participants/{pid}")
    return found


def _offer_problems(at: str, options: Sequence[str]) -> list[Problem]:
    """What wactorz cannot show a person among ``options``: too many, too long, twice."""
    problems: list[Problem] = []
    if len(options) > MAX_OPTIONS:
        problems.append(
            Problem(at, f"more than {MAX_OPTIONS} options for a person, with its handoffs")
        )
    seen: set[str] = set()
    for option in options:
        if option == "" or len(option) > MAX_OPTION_CHARS:
            problems.append(Problem(at, f"option {option!r} (1 to {MAX_OPTION_CHARS} characters)"))
        elif option.casefold() in seen:
            problems.append(Problem(at, f"option {option!r} offered twice"))
        seen.add(option.casefold())
    return problems


def uses_system_model(flow: Flow) -> bool:
    """Whether a run of ``flow`` can call the system's model.

    It can when a participant, choice or summary names a model of provider
    ``system``, or names none and the flow has no ``default`` model. A flow
    with no `llm` participants, model choices or summaries never does.
    """
    for _at, ref in flow.model_refs():
        found = flow.model_for(ref)
        if found is None or found[1].provider == "system":
            return True
    return False


def other_models_used(flow: Flow) -> list[tuple[str, str, Model]]:
    """Every model other than the system's a run can call: where it is named, its id, itself.

    A model named in several places is listed at each; the flow's ``default``
    is listed wherever a participant, choice or summary names no model.
    """
    used: list[tuple[str, str, Model]] = []
    for at, ref in flow.model_refs():
        found = flow.model_for(ref)
        if found is not None and found[1].provider != "system":
            used.append((at, found[0], found[1]))
    return used


__all__ = [
    "FINISH_OPTION",
    "HAND_OFF_TO",
    "MAX_OPTIONS",
    "MAX_OPTION_CHARS",
    "NoSystemModelError",
    "UnsupportedModelError",
    "UnsupportedTurnError",
    "asks_for_words",
    "human_options",
    "other_models_used",
    "own_options",
    "person_options",
    "unsupported",
    "uses_system_model",
]
