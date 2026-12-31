# SPDX-License-Identifier: Apache-2.0
"""A flow agent's topics: whether each can be one, and whether it would hear itself, or twice.

A broker refuses a filter it cannot read, and with it all the agent listens on; one topic
it cannot read ends the connection every agent of the wactorz publishes on.

A run's output published where the flow listens starts another run, whose output
starts the next: paid for, without end. Two flows that start each other cannot
be seen from here (the flow runner bounds them: ``WALDIEZ_MAX_RUNS_PER_HOUR``).
A message two of its subscriptions take in is delivered for each, and starts a
run for each.
"""

import re

from .errors import Problem
from .model import Agent

#: The most bytes a topic takes: MQTT sends its length in two.
MOST_BYTES = 65535
#: What no topic holds: control characters, and half of a character written in two.
_UNSENDABLE = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]")


def spelling(topic: str, *, listening: bool) -> str | None:
    """Why ``topic`` is none (or no filter, for ``listening``), or None when it is one."""
    if _UNSENDABLE.search(topic) is not None:
        return f"{topic!r} holds a control character, which no topic can"
    if len(topic.encode("utf-8")) > MOST_BYTES:
        return f"a topic takes at most {MOST_BYTES} bytes"
    if not listening:
        wild = "+" in topic or "#" in topic
        return f"{topic!r} is not one topic: + and # are for listening only" if wild else None
    *before, last = topic.split("/")
    read = all(_level(level) for level in before) and (last == "#" or _level(last))
    why = "+ stands for one whole level, and # for all that is left, at the end"
    return None if read else f"{topic!r} cannot be listened on: {why}"


def _level(level: str) -> bool:
    """Whether ``level`` is one level of a filter: a name, or ``+``."""
    return level == "+" or not ("+" in level or "#" in level)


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
    """An error at each of ``agent``'s topics that is none, or would start runs it should not."""
    given, publishes = agent.subscribes, agent.publishes
    problems: list[Problem] = []
    unsent = None if publishes is None else spelling(publishes, listening=False)
    if unsent is not None:
        problems.append(Problem("/agent/publishes", unsent))
        publishes = None
    if isinstance(given, str):
        return [*problems, *_listens("/agent/subscribes", given, publishes)]
    heard: list[str] = []
    for i, topic in enumerate([] if given is None else given):
        at = f"/agent/subscribes/{i}"
        problems += _listens(at, topic, publishes)
        if spelling(topic, listening=True) is not None:
            continue
        also = next((before for before in heard if overlap(before, topic)), None)
        heard.append(topic)
        if also is not None:
            why = f"{topic!r} takes in messages {also!r} does: each would start a run twice"
            problems.append(Problem(at, why))
    return problems


def _listens(at: str, topic: str, publishes: str | None) -> list[Problem]:
    unread = spelling(topic, listening=True)
    if unread is not None:
        return [Problem(at, unread)]
    if publishes is None or not takes_in(topic, publishes):
        return []
    why = (
        f"{topic!r} takes in what this flow publishes ({publishes!r}):"
        " each run would start another, without end"
    )
    return [Problem(at, why)]


__all__ = ["overlap", "spelling", "takes_in", "topic_problems"]
