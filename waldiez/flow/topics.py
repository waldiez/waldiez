# SPDX-License-Identifier: Apache-2.0
"""A flow agent's topics: whether it would hear what it publishes.

A run's output published where the flow listens starts another run, whose output
starts the next: paid for, without end. Two flows that start each other cannot
be seen from here.
"""

from .errors import Problem
from .model import Agent


def takes_in(subscribed: str, topic: str) -> bool:
    """Whether the MQTT filter ``subscribed`` takes in ``topic``: ``+`` a level, ``#`` the rest."""
    levels = topic.split("/")
    for at, level in enumerate(subscribed.split("/")):
        if level == "#":
            return True
        if at == len(levels) or level not in {"+", levels[at]}:
            return False
    return len(levels) == subscribed.count("/") + 1


def topic_problems(agent: Agent) -> list[Problem]:
    """An error at each of ``agent``'s subscriptions that takes in what it publishes."""
    given, publishes = agent.subscribes, agent.publishes
    if given is None or publishes is None:
        return []
    several = isinstance(given, list)
    return [
        Problem(
            f"/agent/subscribes/{i}" if several else "/agent/subscribes",
            f"{topic!r} takes in what this flow publishes ({publishes!r}):"
            " each run would start another, without end",
        )
        for i, topic in enumerate(given if several else [given])
        if takes_in(topic, publishes)
    ]


__all__ = ["takes_in", "topic_problems"]
