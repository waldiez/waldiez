# SPDX-License-Identifier: Apache-2.0
"""A flow agent's topics: whether it would hear itself, or one message twice.

A run's output published where the flow listens starts another run, whose output
starts the next: paid for, without end. Two flows that start each other cannot
be seen from here (the flow runner bounds them: ``WALDIEZ_MAX_RUNS_PER_HOUR``).
A message two of its subscriptions take in is delivered for each, and starts a
run for each.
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


def overlap(one: str, other: str) -> bool:
    """Whether some topic is taken in by both of the filters ``one`` and ``other``."""
    left, right = one.split("/"), other.split("/")
    for a, b in zip(left, right, strict=False):
        if "#" in {a, b}:
            return True
        if a != b and "+" not in {a, b}:
            return False
    longer = [*left[len(right) :], *right[len(left) :]]  # one of the two has nothing more
    return longer in ([], ["#"])  # "a/#" takes in "a" too


def topic_problems(agent: Agent) -> list[Problem]:
    """An error at each of ``agent``'s subscriptions that would start runs it should not."""
    given, publishes = agent.subscribes, agent.publishes
    if given is None:
        return []
    if isinstance(given, str):
        return _hears_itself("/agent/subscribes", given, publishes)
    problems: list[Problem] = []
    for i, topic in enumerate(given):
        at = f"/agent/subscribes/{i}"
        problems += _hears_itself(at, topic, publishes)
        also = next((before for before in given[:i] if overlap(before, topic)), None)
        if also is not None:
            why = f"{topic!r} takes in messages {also!r} does: each would start a run twice"
            problems.append(Problem(at, why))
    return problems


def _hears_itself(at: str, topic: str, publishes: str | None) -> list[Problem]:
    if publishes is None or not takes_in(topic, publishes):
        return []
    why = (
        f"{topic!r} takes in what this flow publishes ({publishes!r}):"
        " each run would start another, without end"
    )
    return [Problem(at, why)]


__all__ = ["overlap", "takes_in", "topic_problems"]
