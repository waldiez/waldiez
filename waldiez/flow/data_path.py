# SPDX-License-Identifier: Apache-2.0
"""What the flow runner refuses that an export accepts.

The flow runner builds a flow from a spawn config, and a spawn config may be
written by a model. So on that path a flow is data and nothing else: it
cannot bring code, start a program, install a package, talk to an actor the
deployment has not allowed, reach an address of its choosing (an MCP server is
one the deployment names), or bring a schema that can take time without bound to
match (a regex, items compared with one another, or one that contains itself). It
calls only the models the deployment allows: the system's, and others only when the
policy names them (they are paid for with the system's keys). Nor can it ask for more
than the deployment allows of what a run uses up: turns, each of which makes a bounded
number of model calls (each conversation's turn cap, how deep sub-conversations nest,
and the most turns a run can take with all of them) and slots (its ``concurrency``).
Wall time is not capped: a run waiting on a person costs one slot, and a deadline
would end the flows that wait on people. A schedule may not run the flow more often
than the deployment allows, and a cron schedule, whose rate is not known without
reading it, is export only.
The same file stays valid for an export, where a person chose to ship the folder
it lives in.
(No flow, on any path, names a key, an endpoint or a price: wactorz has its own.)
"""

from collections.abc import Callable, Iterator
from importlib import metadata

from packaging.requirements import Requirement

from .errors import Problem, pointer
from .model import (
    AgentParticipant,
    Flow,
    JsonSchema,
    McpTool,
    Model,
    ModuleTool,
    ToConversation,
)
from .policy import WACTORZ_OWN_ACTORS, DataPathPolicy
from .schedules import CronSchedule, shortest_gap_s
from .schemas import keywords, ref_problems, unbounded

#: The JSON Schema keywords that match a regex against the data.
REGEX_KEYWORDS: frozenset[str] = frozenset({"pattern", "patternProperties"})
#: The keywords that match all beside them again, so that a few nested take for ever.
REMATCHING_KEYWORDS: frozenset[str] = frozenset({"unevaluatedItems", "unevaluatedProperties"})
#: The keyword that compares each item with every other: thousands of objects take a minute.
COMPARING_KEYWORD = "uniqueItems"

#: Tells whether a requirement is met where the flow would run.
Installed = Callable[[Requirement], bool]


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
        *_schema_refusals(flow),
        *_cap_refusals(flow, policy),
    ]


def worst_turns(flow: Flow) -> dict[str, int]:
    """The most turns each conversation can take, its sub-conversations' included.

    After each of its turns, a conversation's routing runs one target, which may
    start sub-conversations (one, then its ``return_to``'s). So at most it takes
    its turn cap, and that many times every sub-conversation it can start. The
    loader refuses conversations that call each other in a cycle, and ids there are not:
    here they count as nothing, so that is what is said of the flow.
    """
    found: dict[str, int] = {}

    def worst(cid: str) -> int:
        conv = flow.conversations.get(cid)
        if conv is None:
            return 0
        if cid not in found:
            found[cid] = 0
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
        conv = flow.conversations.get(cid)
        if conv is None:
            return 0
        if cid not in found:
            found[cid] = 0
            below = [
                depth(t.conversation) for _at, t in conv.targets() if isinstance(t, ToConversation)
            ]
            found[cid] = 1 + max(below) if below != [] else 0
        return found[cid]

    for cid in flow.conversations:
        _ = depth(cid)
    return found


def _run_turn_refusals(flow: Flow, policy: DataPathPolicy) -> Iterator[Problem]:
    """A run that can take more turns than the policy allows.

    A flow's own ``max_run_turns`` is held at run time, so it is judged in place
    of the most turns its conversations could take.
    """
    cap = flow.agent.max_run_turns
    if cap is not None:
        if cap > policy.max_run_turns:
            yield Problem(
                "/agent/max_run_turns",
                f"{cap} turns a run, more than the {policy.max_run_turns} this flow runner allows",
            )
        return
    worst = worst_turns(flow)
    total = sum(worst.get(cid, 0) for cid in flow.agent.sequence)
    if total > policy.max_run_turns:
        yield Problem(
            "/agent",
            f"a run can take {total} turns with its sub-conversations,"
            f" more than the {policy.max_run_turns} this flow runner allows",
        )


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
        if depths.get(cid, 0) > policy.max_depth:
            yield Problem(
                "/agent/entry" if i == 0 else f"/agent/then/{i - 1}",
                f"sub-conversations nest {depths[cid]} deep below {cid!r},"
                f" more than the {policy.max_depth} this flow runner allows",
            )
    yield from _run_turn_refusals(flow, policy)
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


def _schema_refusals(flow: Flow) -> Iterator[Problem]:
    for at, schema in flow.schemas():
        for parts, why in schema_refusals(schema):
            yield Problem(at + pointer(parts), why)


def schema_refusals(schema: JsonSchema) -> Iterator[tuple[list[str | int], str]]:
    """What in ``schema`` can take time without bound to match, each by its path."""
    without_bound = "can take time without bound to match: export only, refused by the flow runner"
    for parts, key, value in keywords(schema):
        if key in REGEX_KEYWORDS:
            yield parts, f"a regex {without_bound}"
        elif key in REMATCHING_KEYWORDS:
            yield parts, f"{key} {without_bound}"
        elif key == COMPARING_KEYWORD and value is True:
            yield parts, f"{key} compares every item with every other, and {without_bound}"
    if ref_problems(schema) == []:  # else refused already, on every path
        what = unbounded(schema)
        if what is not None:
            yield [], f"{what} {without_bound}"


def _package_refusals(flow: Flow, is_installed: Installed) -> Iterator[Problem]:
    requires = flow.agent.requires
    for i, spec in enumerate([] if requires is None else requires.packages):
        at = f"/agent/requires/packages/{i}"
        if not is_installed(Requirement(spec)):  # one, as the loader checked
            yield Problem(at, f"{spec!r} is not installed; the flow runner never installs packages")


__all__ = [
    "COMPARING_KEYWORD",
    "REGEX_KEYWORDS",
    "REMATCHING_KEYWORDS",
    "WACTORZ_OWN_ACTORS",
    "DataPathPolicy",
    "Installed",
    "installed",
    "nesting",
    "refusals",
    "schema_refusals",
    "worst_turns",
]
