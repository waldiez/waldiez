# SPDX-License-Identifier: Apache-2.0
"""What the flow runner refuses that an export accepts.

The flow runner builds a flow from a spawn config, and a spawn config may be
written by a model. So on that path a flow is data and nothing else: it
cannot bring code, start a program, under-report what it costs, install a
package, or talk to the runtime's own actors. The same file stays valid for an
export, where a person chose to ship the folder it lives in. (No flow, on any
path, names a key or an endpoint: wactorz reads both from its environment.)
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from importlib import metadata

from packaging.requirements import InvalidRequirement, Requirement

from .errors import Problem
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

#: Tells whether a requirement is met where the flow would run.
Installed = Callable[[Requirement], bool]


@dataclass(frozen=True)
class DataPathPolicy:
    """How a flow runner is configured to judge the flows it is handed."""

    #: Actors an `agent` participant may name. None: any actor that is not
    #: wactorz's own.
    actor_allowlist: frozenset[str] | None = None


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
    """What keeps ``flow`` off the data path (errors), and what changes on it (warnings)."""
    return [
        *_tool_refusals(flow),
        *_model_refusals(flow),
        *_actor_refusals(flow, DataPathPolicy() if policy is None else policy),
        *_package_refusals(flow, is_installed),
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
                " use a url or a server registered in configuration",
            )


def _model_refusals(flow: Flow) -> Iterator[Problem]:
    for mid, model in flow.models.items():
        if model.prices is not None:
            yield Problem(
                f"/models/{mid}/prices",
                "ignored by the flow runner: wactorz's own prices apply",
                "warning",
            )


def _actor_refusals(flow: Flow, policy: DataPathPolicy) -> Iterator[Problem]:
    for pid, part in flow.participants.items():
        if not isinstance(part, AgentParticipant):
            continue
        at = f"/participants/{pid}/actor"
        if part.actor in WACTORZ_OWN_ACTORS:
            yield Problem(at, f"{part.actor!r} is one of wactorz's own actors")
        elif policy.actor_allowlist is not None and part.actor not in policy.actor_allowlist:
            yield Problem(at, f"{part.actor!r} is not in this flow runner's allowlist")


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
    "WACTORZ_OWN_ACTORS",
    "DataPathPolicy",
    "Installed",
    "installed",
    "refusals",
]
