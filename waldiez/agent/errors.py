# SPDX-License-Identifier: Apache-2.0
"""Why a flow agent refuses to be made, or to run: the errors `waldiez.agent` raises."""

from waldiez.engine.engines import EngineName, no_stepping
from waldiez.flow.topics import spelling

from .binding import events_topic


class NoModelError(RuntimeError):
    """A flow agent started without the system's model, which its flow needs."""

    def __init__(self, actor_name: str) -> None:
        """The error for actor ``actor_name``."""
        super().__init__(
            f"{actor_name}: wactorz gave this agent no model (it runs without an LLM),"
            " and its flow calls the system's model"
        )


class NoWordsError(RuntimeError):
    """A flow agent that may not ask a person for words, which its flow does."""

    def __init__(self, actor_name: str, where: list[str]) -> None:
        """The error for actor ``actor_name``, whose flow asks for words at ``where``."""
        super().__init__(
            f"{actor_name}: wactorz lets this agent ask a person for options only (on a node,"
            " words need main's signature enforced), and its flow asks for words at "
            + ", ".join(where)
        )


class NameRefusedError(ValueError):
    """A flow agent's name that its topics, or the dashboard's address, cannot hold."""

    def __init__(self, actor_name: str) -> None:
        """The error for the name ``actor_name``."""
        super().__init__(
            f"{actor_name!r} cannot name a flow agent: a name has no / and no control character,"
            f" and {EDITOR!r} is the dashboard's editor"
        )


#: The editor's place in the dashboard tab's address, where an agent's name goes (`PanelApp.tsx`).
EDITOR = "_edit"


def check_name(actor_name: str) -> None:
    """Refuse a name, a spawn's to give, that no run of the agent could be followed by."""
    if (
        actor_name == EDITOR
        or "/" in actor_name
        or spelling(actor_name, listening=False) is not None
    ):
        raise NameRefusedError(actor_name)


class AskSelfError(ValueError):
    """An `agent` participant naming the flow's own agent, which would wait on its own turn."""

    def __init__(self, actor_name: str) -> None:
        """The error for actor ``actor_name``."""
        super().__init__(f"{actor_name}: an agent participant cannot ask the flow's own agent")


class HearsItselfError(ValueError):
    """A subscription that takes in the agent's own events, each of which would start a run."""

    def __init__(self, actor_name: str, topic: str) -> None:
        """The error for actor ``actor_name`` subscribing to ``topic``."""
        super().__init__(
            f"{actor_name}: subscribing to {topic!r} would take in its own events"
            f" ({events_topic(actor_name)}), each starting a run"
        )


class BusyError(RuntimeError):
    """A run started from outside (the runs route) while as many as the flow allows are going."""

    def __init__(self, actor_name: str, most: int) -> None:
        """The error for actor ``actor_name``, which has at most ``most`` runs at once."""
        super().__init__(
            f"{actor_name}: {most} run{'' if most == 1 else 's'}"
            f" {'is' if most == 1 else 'are'} going or waiting (its agent.concurrency);"
            " start another when one ends"
        )
        self.most: int = most


class RunBudgetError(RuntimeError):
    """A new run refused: the agent has started as many in the last hour as it may."""

    def __init__(self, actor_name: str, an_hour: int) -> None:
        """The error for actor ``actor_name``, which may start ``an_hour`` runs in an hour."""
        super().__init__(
            f"{actor_name}: {an_hour} runs started in the last hour, as many as this flow"
            " runner allows (WALDIEZ_MAX_RUNS_PER_HOUR)"
        )


class StartingError(RuntimeError):
    """A run asked of an agent that has not started, or has stopped: its tools are not open."""

    def __init__(self, actor_name: str) -> None:
        """The error for actor ``actor_name``."""
        super().__init__(f"{actor_name} has not started yet (it opens its tools first): try again")


class InvalidInputError(ValueError):
    """A run's input that breaks the flow's ``agent.input_schema``; nothing ran."""

    def __init__(self, errors: list[str]) -> None:
        """The error listing what is wrong with the input."""
        super().__init__("the input breaks the flow's input_schema: " + "; ".join(errors))
        self.errors: list[str] = errors


class FlowOptionError(ValueError):
    """A flow runner spawned without a flow, or with one where none belongs."""

    @classmethod
    def missing(cls) -> "FlowOptionError":
        """The error for a flow runner spawned with no ``flow`` option."""
        return cls("a flow runner needs the flow to run: spawn it with options {'flow': {...}}")

    @classmethod
    def not_an_object(cls) -> "FlowOptionError":
        """The error for a ``flow`` option that is not the flow's JSON object."""
        return cls("the 'flow' option is the flow's JSON object (never a path or text)")

    @classmethod
    def unexpected(cls, agent_name: str) -> "FlowOptionError":
        """The error for a flow handed to an agent that runs its own."""
        return cls(f"{agent_name} runs its own flow; it takes no 'flow' option")


class DebugLimitError(RuntimeError):
    """A debug run refused: the agent has as many going as it allows."""

    def __init__(self, actor_name: str, limit: int) -> None:
        """The error for actor ``actor_name``, which allows ``limit`` at once."""
        super().__init__(
            f"{actor_name}: {limit} debug runs are going, as many as this agent allows;"
            " stop one first"
        )


class NoSteppingError(RuntimeError):
    """A debug run refused: the flow's engine cannot hold a run at its stops."""

    def __init__(self, actor_name: str, engine: EngineName) -> None:
        """The error for actor ``actor_name``, whose flow runs on ``engine``."""
        super().__init__(f"{actor_name}: {no_stepping(engine)}")


class RecordingError(LookupError):
    """A recorded run that cannot be replayed here."""

    @classmethod
    def missing(cls, run_id: str) -> "RecordingError":
        """No recorded run ``run_id`` is kept (never recorded, or no longer)."""
        return cls(f"no recorded run {run_id!r} is kept")

    @classmethod
    def of_another_flow(cls, run_id: str) -> "RecordingError":
        """Run ``run_id`` was recorded on another flow than this agent runs now."""
        return cls(f"run {run_id!r} was recorded on another flow")

    @classmethod
    def unreadable(cls, run_id: str) -> "RecordingError":
        """Run ``run_id`` was recorded in a form this version does not read."""
        return cls(f"run {run_id!r} was recorded by another version, in a form not read here")


__all__ = [
    "AskSelfError",
    "DebugLimitError",
    "FlowOptionError",
    "HearsItselfError",
    "InvalidInputError",
    "NameRefusedError",
    "NoModelError",
    "NoSteppingError",
    "NoWordsError",
    "RecordingError",
    "RunBudgetError",
    "StartingError",
    "check_name",
]
