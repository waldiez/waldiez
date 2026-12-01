# SPDX-License-Identifier: Apache-2.0
"""What the flow runner refuses that an export accepts.

The flow runner builds a flow from a spawn config, and a spawn config may be
written by a model. So on that path a flow is data and nothing else: it
cannot bring code, start a program, install a package, talk to an actor the
deployment has not allowed, reach an address of its choosing (an MCP server is
one the deployment names), or bring a regex, which can take time without bound
to match. It calls only the models the deployment allows: the system's, and
others only when the policy names them (they are paid for with the system's
keys). Nor can it ask for more than the deployment allows of what a run
uses up: model calls (each conversation's turn cap, how deep sub-conversations
nest, and the most turns a run can take with all of them) and slots (its
``concurrency``). Wall time is not capped: a run waiting on a person costs one
slot, and a deadline would end the flows that wait on people. A schedule may
not run the flow more often than the deployment allows, and a cron schedule,
whose rate is not known without reading it, is export only. The same file
stays valid for an export, where a person chose to ship the folder it lives in.
(No flow, on any path, names a key, an endpoint or a price: wactorz has its own.)
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from importlib import metadata

from packaging.requirements import InvalidRequirement, Requirement
from pydantic import JsonValue

from .errors import Problem, pointer
from .model import AgentParticipant, Flow, McpTool, Model, ModuleTool, ToConversation
from .schedules import CronSchedule, shortest_gap_s

#: The agents wactorz keeps for itself (`PROTECTED_AGENTS` in
#: `wactorz.agents.main.lifecycle`, which is internal there and so mirrored
#: here; a test compares the two). A flow never reaches these.
WACTORZ_OWN_ACTORS: frozenset[str] = frozenset(
    {
        "main",
        "monitor",
        "installer",
        "home-assistant-agent",
        "anomaly-detector",
        "code-agent",
        "catalog",
    }
)

#: The JSON Schema keywords that match a regex against the data.
REGEX_KEYWORDS: frozenset[str] = frozenset({"pattern", "patternProperties"})
#: Keywords whose value maps names (not keywords) to subschemas.
_NAMED_SUBSCHEMAS = frozenset(
    {"$defs", "definitions", "dependentSchemas", "patternProperties", "properties"}
)
#: Keywords whose value is data, never a schema.
_DATA = frozenset({"const", "default", "enum", "examples"})

#: Tells whether a requirement is met where the flow would run.
Installed = Callable[[Requirement], bool]


@dataclass(frozen=True)
class DataPathPolicy:
    """How a flow runner is configured to judge the flows it is handed."""

    #: Actors an `agent` participant may name; none unless the deployment says.
    #: None: any actor that is not wactorz's own.
    actor_allowlist: frozenset[str] | None = frozenset()
    #: Models other than the system's a run may call: ``provider`` for any of
    #: its models, or ``provider:model`` for one (``ollama:qwen2.5:7b``). None
    #: unless the deployment says; None: any the system has a key for.
    model_allowlist: frozenset[str] | None = frozenset()
    #: The most turns one conversation may take (its ``max_turns``, or the default).
    max_turns: int = 25
    #: How deep sub-conversations may nest below a conversation of the sequence.
    max_depth: int = 3
    #: The most turns a run may take, counting every sub-conversation each turn
    #: may start, at every conversation's turn cap (`worst_turns`).
    max_run_turns: int = 250
    #: The most runs the flow agent may take at once (``agent.concurrency``).
    max_concurrency: int = 4
    #: The fewest seconds between two scheduled runs (`shortest_gap_s`). None: no floor.
    min_schedule_s: float | None = 300


def installed(requirement: Requirement) -> bool:
    """Whether a distribution meeting ``requirement`` is installed here."""
    try:
        version = metadata.version(requirement.name)
    except metadata.PackageNotFoundError:
        return False
    return requirement.specifier.contains(version, prereleases=True)


def refusals(
    flow: Flow, policy: DataPathPolicy | None = None, is_installed: Installed = installed
) -> list[Problem]:
    """What keeps ``flow`` off the data path."""
    policy = DataPathPolicy() if policy is None else policy
    return [
        *_tool_refusals(flow),
        *_actor_refusals(flow, policy),
        *_model_refusals(flow, policy),
        *_package_refusals(flow, is_installed),
        *_regex_refusals(flow),
        *_cap_refusals(flow, policy),
    ]


def worst_turns(flow: Flow) -> dict[str, int]:
    """The most turns each conversation can take, its sub-conversations' included.

    After each of its turns, a conversation's routing runs one target, which may
    start sub-conversations (one, then its ``return_to``'s). So at most it takes
    its turn cap, and that many times every sub-conversation it can start. The
    loader refuses conversations that call each other in a cycle, so it ends.
    """
    found: dict[str, int] = {}

    def worst(cid: str) -> int:
        if cid not in found:
            conv = flow.conversations[cid]
            subs = sum(
                worst(t.conversation) for _at, t in conv.targets() if isinstance(t, ToConversation)
            )
            found[cid] = conv.turn_cap * (1 + subs)
        return found[cid]

    for cid in flow.conversations:
        _ = worst(cid)
    return found


def nesting(flow: Flow) -> dict[str, int]:
    """How many levels of sub-conversation each conversation can start below it."""
    found: dict[str, int] = {}

    def depth(cid: str) -> int:
        if cid not in found:
            conv = flow.conversations[cid]
            below = [
                depth(t.conversation) for _at, t in conv.targets() if isinstance(t, ToConversation)
            ]
            found[cid] = 1 + max(below) if below != [] else 0
        return found[cid]

    for cid in flow.conversations:
        _ = depth(cid)
    return found


def _cap_refusals(flow: Flow, policy: DataPathPolicy) -> Iterator[Problem]:
    for cid, conv in flow.conversations.items():
        if conv.turn_cap > policy.max_turns:
            yield Problem(
                f"/conversations/{cid}/max_turns",
                f"{conv.turn_cap} turns, more than the {policy.max_turns} this flow runner allows",
            )
    sequence = flow.agent.sequence
    depths = nesting(flow)
    for i, cid in enumerate(sequence):
        if depths[cid] > policy.max_depth:
            yield Problem(
                "/agent/entry" if i == 0 else f"/agent/then/{i - 1}",
                f"sub-conversations nest {depths[cid]} deep below {cid!r},"
                f" more than the {policy.max_depth} this flow runner allows",
            )
    worst = worst_turns(flow)
    total = sum(worst[cid] for cid in sequence)
    if total > policy.max_run_turns:
        yield Problem(
            "/agent",
            f"a run can take {total} turns with its sub-conversations,"
            f" more than the {policy.max_run_turns} this flow runner allows",
        )
    if flow.agent.concurrency > policy.max_concurrency:
        yield Problem(
            "/agent/concurrency",
            f"{flow.agent.concurrency} runs at once,"
            f" more than the {policy.max_concurrency} this flow runner allows",
        )
    yield from _schedule_refusals(flow, policy)


def _schedule_refusals(flow: Flow, policy: DataPathPolicy) -> Iterator[Problem]:
    schedule = flow.agent.schedule
    if schedule is None:
        return
    if isinstance(schedule, CronSchedule):
        yield Problem(
            "/agent/schedule",
            "a cron schedule is export only: its rate is not known without reading it;"
            " use interval, daily, weekly or once",
        )
        return
    gap = shortest_gap_s(schedule)
    floor = policy.min_schedule_s
    if floor is not None and gap is not None and gap < floor:
        yield Problem(
            "/agent/schedule",
            f"a run every {gap:g}s, more often than the every {floor:g}s this flow runner allows",
        )


def _tool_refusals(flow: Flow) -> Iterator[Problem]:
    for tid, tool in flow.tools.items():
        if isinstance(tool, ModuleTool):
            yield Problem(
                f"/tools/{tid}", "a module tool is code: export only, refused by the flow runner"
            )
        elif isinstance(tool, McpTool) and tool.command is not None:
            yield Problem(
                f"/tools/{tid}/command",
                "an MCP server started by command is a program: export only;"
                " name a server the deployment lists instead",
            )
        elif isinstance(tool, McpTool) and tool.url is not None:
            yield Problem(
                f"/tools/{tid}/url",
                "an MCP server by url is export only: the flow runner reaches only servers"
                " the deployment names; name one instead",
            )


def _actor_refusals(flow: Flow, policy: DataPathPolicy) -> Iterator[Problem]:
    for pid, part in flow.participants.items():
        if not isinstance(part, AgentParticipant):
            continue
        at = f"/participants/{pid}/actor"
        if part.actor in WACTORZ_OWN_ACTORS:
            yield Problem(at, f"{part.actor!r} is one of wactorz's own actors")
        elif policy.actor_allowlist is not None and part.actor not in policy.actor_allowlist:
            yield Problem(
                at,
                f"{part.actor!r} is not in this flow runner's allowlist"
                " (the deployment sets which actors a flow may ask)",
            )


def _model_refusals(flow: Flow, policy: DataPathPolicy) -> Iterator[Problem]:
    """Each model a run can call that the policy does not allow, once, at the model."""
    allowed = policy.model_allowlist
    if allowed is None:
        return
    called: dict[str, Model] = {}
    for _at, ref in flow.model_refs():
        found = flow.model_for(ref)
        if found is not None:  # None: the system's model, implied
            called[found[0]] = found[1]
    for mid, model in called.items():
        if model.provider == "system" or model.provider in allowed:
            continue
        if f"{model.provider}:{model.model}" not in allowed:
            yield Problem(
                f"/models/{mid}",
                f"{model.provider} model {model.model!r} is not in this flow runner's"
                " model allowlist (the deployment sets which models other than the"
                " system's a flow may call)",
            )


def _regex_refusals(flow: Flow) -> Iterator[Problem]:
    for at, schema in flow.schemas():
        for parts in regexes(schema):
            yield Problem(
                at + pointer(parts),
                "a regex can take time without bound to match: export only,"
                " refused by the flow runner",
            )


def regexes(schema: JsonValue) -> Iterator[list[str | int]]:
    """Where in ``schema`` a regex keyword is, as path parts."""
    return _regexes(schema, [])


def _regexes(schema: JsonValue, at: list[str | int]) -> Iterator[list[str | int]]:
    """Where in ``schema``, found at ``at``, a regex keyword is, as path parts.

    A ``$ref`` may point anywhere in a schema, so every value is walked as one
    may be a schema, except data (``const``, ``enum``…) and the names a keyword
    such as ``properties`` maps from.
    """
    if isinstance(schema, list):
        for i, item in enumerate(schema):
            yield from _regexes(item, [*at, i])
        return
    if not isinstance(schema, dict):
        return
    for key, value in schema.items():
        if key in REGEX_KEYWORDS:
            yield [*at, key]
        if key in _DATA:
            continue
        if key in _NAMED_SUBSCHEMAS and isinstance(value, dict):
            for name, sub in value.items():
                yield from _regexes(sub, [*at, key, name])
        else:
            yield from _regexes(value, [*at, key])


def _package_refusals(flow: Flow, is_installed: Installed) -> Iterator[Problem]:
    requires = flow.agent.requires
    for i, spec in enumerate([] if requires is None else requires.packages):
        at = f"/agent/requires/packages/{i}"
        try:
            requirement = Requirement(spec)
        except InvalidRequirement:
            yield Problem(at, f"{spec!r} is not a package requirement")
            continue
        if not is_installed(requirement):
            yield Problem(at, f"{spec!r} is not installed; the flow runner never installs packages")


__all__ = [
    "REGEX_KEYWORDS",
    "WACTORZ_OWN_ACTORS",
    "DataPathPolicy",
    "Installed",
    "installed",
    "nesting",
    "refusals",
    "regexes",
    "worst_turns",
]
