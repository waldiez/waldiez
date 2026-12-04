# SPDX-License-Identifier: Apache-2.0
"""What wactorz is told about a flow's agent, and what of it the data path refuses.

`binding` reads a flow's ``agent`` section once, for both ways of deploying it:
the agent class `waldiez.export.build` makes, and the `FlowAgent` a spawn makes
on the data path. `topic_refusals` holds what only wactorz can judge about a
flow's topics, for a flow that arrives as data. `redacted` is a run event as it
may go on the broker.
"""

import logging
from dataclasses import dataclass

from pydantic import JsonValue
from wactorz.core.avatars import Avatar, AvatarError, checked_avatar
from wactorz.core.topics import OWN_ROOTS, publish_topic_error
from wactorz.monitoring.log_redaction import REDACTED, redact

from waldiez.flow import Flow, Problem
from waldiez.flow.model import JsonObject

#: The topic family a flow agent's events go out on: ``waldiez/<actor>/turns``.
EVENTS_PREFIX = "waldiez"

logger = logging.getLogger(__name__)


def events_topic(actor_name: str) -> str:
    """Where the actor named ``actor_name`` publishes its runs' events."""
    return f"{EVENTS_PREFIX}/{actor_name}/turns"


@dataclass(frozen=True)
class Binding:
    """What wactorz is told about a flow's agent, worked out in one place."""

    name: str
    description: str
    subscribes: tuple[str, ...]
    publishes: str | None
    input_schema: JsonObject
    output_schema: JsonObject
    requires: JsonObject
    concurrency: int
    #: What the dashboard draws for the agent; None leaves it to wactorz. A
    #: spawn's own ``avatar`` is put on after, so it comes first.
    avatar: Avatar | None


def binding(flow: Flow) -> Binding:
    """The wactorz side of ``flow``'s ``agent`` section."""
    agent = flow.agent
    subscribes = agent.subscribes
    return Binding(
        name=agent.name,
        description=flow.name if agent.description is None else agent.description,
        subscribes=() if subscribes is None else _as_tuple(subscribes),
        publishes=agent.publishes,
        input_schema={} if agent.input_schema is None else dict(agent.input_schema),
        output_schema={} if agent.output_schema is None else dict(agent.output_schema),
        requires={} if agent.requires is None else agent.requires.model_dump(exclude_none=True),
        concurrency=agent.concurrency,
        avatar=worn_avatar(flow),
    )


def worn_avatar(flow: Flow) -> Avatar | None:
    """The flow's ``agent.avatar`` as wactorz checks it, or None.

    The format checks an avatar as wactorz does, so wactorz refusing one means
    the two have drifted apart. An avatar is decoration (wactorz's own rule):
    one wactorz refuses is left out with a warning, and the agent still runs.
    """
    avatar = flow.agent.avatar
    if avatar is None:
        return None
    try:
        return checked_avatar(avatar)
    except AvatarError as problem:
        logger.warning("Flow agent '%s' runs without its avatar: %s", flow.agent.name, problem)
        return None


def topic_refusals(flow: Flow) -> list[Problem]:
    """What the data path refuses in a flow's topics, beyond what cannot be published.

    wactorz's own roots are refused, and so is ``waldiez/``, where every flow
    agent's run events go: a flow there could read other runs, or publish as
    another agent and so fake its canvas.
    """
    problems: list[Problem] = []
    subs = binding(flow).subscribes
    for i, topic in enumerate(subs):
        at = (
            "/agent/subscribes"
            if isinstance(flow.agent.subscribes, str)
            else f"/agent/subscribes/{i}"
        )
        root = topic.split("/", 1)[0]
        if root in OWN_ROOTS or root in {"#", "+"} or root.startswith("$"):
            problems.append(Problem(at, f"{topic!r} reaches wactorz's own topics"))
        elif root == EVENTS_PREFIX:
            problems.append(Problem(at, f"{topic!r} reaches flow agents' run events"))
    publishes = flow.agent.publishes
    if publishes is not None:
        error = publish_topic_error(publishes)
        if error is not None:
            problems.append(
                Problem("/agent/publishes", f"{publishes!r} cannot be published: {error}")
            )
        elif publishes.split("/", 1)[0] in OWN_ROOTS:
            problems.append(
                Problem("/agent/publishes", f"{publishes!r} is one of wactorz's own topics")
            )
        elif publishes.split("/", 1)[0] == EVENTS_PREFIX:
            problems.append(
                Problem("/agent/publishes", f"{publishes!r} is where flow agents' events go")
            )
    return problems


def redacted(value: JsonValue) -> JsonValue:
    """``value`` as it may go on the broker, with what looks like a secret replaced.

    Text is redacted as wactorz redacts a log line (keys, tokens, passwords,
    credentials in URLs), and the value under a key named like a secret
    (``api_key``, ``password``, ``OPENAI_API_KEY``) is replaced whole, since a
    bare secret has no shape to find. Best-effort, as wactorz's own is.
    """
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [redacted(item) for item in value]
    if isinstance(value, dict):
        return {k: REDACTED if _names_a_secret(k) else redacted(v) for k, v in value.items()}
    return value


def _names_a_secret(key: str) -> bool:
    """Whether wactorz would hide the value of ``key`` written as ``key=value``."""
    probe = f"{key}=x"
    return redact(probe) != probe


def _as_tuple(value: str | list[str]) -> tuple[str, ...]:
    return (value,) if isinstance(value, str) else tuple(value)


__all__ = [
    "EVENTS_PREFIX",
    "Binding",
    "binding",
    "events_topic",
    "redacted",
    "topic_refusals",
    "worn_avatar",
]
