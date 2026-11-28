# SPDX-License-Identifier: Apache-2.0
"""What the flow runner refuses that an export accepts.

The flow runner builds a flow from a spawn config, and a spawn config may be
written by a model. So on that path a flow is data and nothing else: it
cannot bring code, start a program, install a package, talk to an actor the
deployment has not allowed, reach an address of its choosing (an MCP server is
one the deployment names), or bring a regex, which can take time without bound
to match. The same file stays valid for an
export, where a person chose to ship the folder it lives in. (No flow, on any
path, names a key, an endpoint or a price: wactorz has its own.)
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from importlib import metadata

from packaging.requirements import InvalidRequirement, Requirement
from pydantic import JsonValue

from .errors import Problem, pointer
from .model import AgentParticipant, Flow, McpTool, ModuleTool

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
    return [
        *_tool_refusals(flow),
        *_actor_refusals(flow, DataPathPolicy() if policy is None else policy),
        *_package_refusals(flow, is_installed),
        *_regex_refusals(flow),
    ]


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


def _regex_refusals(flow: Flow) -> Iterator[Problem]:
    for at, schema in flow.schemas():
        for parts in _regexes(schema, []):
            yield Problem(
                at + pointer(parts),
                "a regex can take time without bound to match: export only,"
                " refused by the flow runner",
            )


def _regexes(schema: JsonValue, at: list[str | int]) -> Iterator[list[str | int]]:
    """Where in ``schema`` a regex keyword is, as path parts.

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
    "refusals",
]
