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
from wactorz.core import topics
from wactorz.core.avatars import Avatar, AvatarError, checked_avatar
from wactorz.core.topic_bus import topic_matches
from wactorz.monitoring.log_redaction import REDACTED, redact

from waldiez.flow import Flow, Problem
from waldiez.flow.model import JsonObject

logger = logging.getLogger(__name__)


def events_topic(actor_name: str) -> str:
    """Where the actor named ``actor_name`` publishes its runs' events.

    ``extensions/waldiez/<actor>/turns``, under the root wactorz keeps for
    extensions. Bare, without the install's namespace: wactorz puts that on as a
    topic is published, subscribed to or followed by a tab, and takes it off
    what the dashboard is shown.
    """
    return topics.display_topic(topics.extension_topic("waldiez", actor_name, "turns"))


def hears(subscribed: str, topic: str) -> bool:
    """Whether subscribing to ``subscribed`` takes in ``topic``, either written bare or not."""
    return topic_matches(topics.wire_topic(subscribed), topics.wire_topic(topic))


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

    wactorz's own roots are refused, bare or under the install's namespace. Every
    flow agent's run events go under one of them (`events_topic`): a flow there
    could read other runs, or publish as another agent and so fake its canvas.
    """
    problems: list[Problem] = []
    subs = binding(flow).subscribes
    for i, topic in enumerate(subs):
        at = (
            "/agent/subscribes"
            if isinstance(flow.agent.subscribes, str)
            else f"/agent/subscribes/{i}"
        )
        roots = _roots(topic)
        if not roots.isdisjoint({*topics.OWN_ROOTS, "#", "+"}) or topic.startswith("$"):
            problems.append(Problem(at, f"{topic!r} reaches wactorz's own topics"))
    publishes = flow.agent.publishes
    if publishes is not None:
        error = topics.publish_topic_error(publishes)
        if error is not None:
            problems.append(
                Problem("/agent/publishes", f"{publishes!r} cannot be published: {error}")
            )
        elif not _roots(publishes).isdisjoint(topics.OWN_ROOTS):
            problems.append(
                Problem("/agent/publishes", f"{publishes!r} is one of wactorz's own topics")
            )
    return problems


def _roots(topic: str) -> set[str]:
    """The levels of ``topic`` that may be its root: the first, and the one after the namespace."""
    first, _, rest = topic.partition("/")
    under_namespace = topics.NAMESPACE != "" and first == topics.NAMESPACE
    return {first, rest.split("/", 1)[0]} if under_namespace else {first}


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
    "Binding",
    "binding",
    "events_topic",
    "hears",
    "redacted",
    "topic_refusals",
    "worn_avatar",
]
