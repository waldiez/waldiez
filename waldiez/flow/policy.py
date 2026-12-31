# SPDX-License-Identifier: Apache-2.0
"""How a flow runner judges the flows it is handed, as the deployment sets it.

`DataPathPolicy` holds it; `waldiez.flow.data_path` applies it. A deployment sets
it in the environment (`DataPathPolicy.from_env`), as wactorz's extensions read
their settings, in the same ``.env`` as the system's keys: whoever can change
one can change the other. A spawn never sets it, since a spawn config may be
written by a model. Each variable is one field; one left unset keeps the
strict default, and one that cannot be read refuses the whole policy
(`PolicyError`), naming it, rather than falling back to a default unseen:

- ``WALDIEZ_ALLOWED_ACTORS``: the actors an ``agent`` participant may ask, comma
  separated; ``*`` any but wactorz's own. Default: none.
- ``WALDIEZ_ALLOWED_MODELS``: the models other than the system's a run may call,
  ``provider`` or ``provider:model``, comma separated; ``*`` any the system has a
  key for. Default: none.
- ``WALDIEZ_MAX_TURNS``, ``WALDIEZ_MAX_DEPTH``, ``WALDIEZ_MAX_RUN_TURNS``,
  ``WALDIEZ_MAX_CONCURRENCY``: whole numbers (depth from 0, the rest from 1).
- ``WALDIEZ_MAX_RUNS_PER_HOUR``: a whole number from 1, or ``none``.
- ``WALDIEZ_MIN_SCHEDULE_S``: seconds between scheduled runs, or ``none``.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TypeVar, cast, get_args

from pydantic import JsonValue

from .model import JsonObject, ProviderName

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


T = TypeVar("T")

#: Each field's variable.
ENV_VARS: dict[str, str] = {
    "actor_allowlist": "WALDIEZ_ALLOWED_ACTORS",
    "model_allowlist": "WALDIEZ_ALLOWED_MODELS",
    "max_turns": "WALDIEZ_MAX_TURNS",
    "max_depth": "WALDIEZ_MAX_DEPTH",
    "max_run_turns": "WALDIEZ_MAX_RUN_TURNS",
    "max_concurrency": "WALDIEZ_MAX_CONCURRENCY",
    "max_runs_per_hour": "WALDIEZ_MAX_RUNS_PER_HOUR",
    "min_schedule_s": "WALDIEZ_MIN_SCHEDULE_S",
}
#: The providers a model allowlist may name: the format's, but the system's (always allowed).
_PROVIDERS: frozenset[str] = frozenset(cast("tuple[str, ...]", get_args(ProviderName))) - {"system"}


class PolicyError(ValueError):
    """Settings the policy cannot be read from, each naming its variable."""

    def __init__(self, problems: list[str]) -> None:
        """The error, with every setting that could not be read."""
        super().__init__("the flow runner's policy cannot be read: " + "; ".join(problems))
        self.problems: list[str] = problems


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
    #: The most turns a run may take: a flow's own ``agent.max_run_turns``, or with
    #: none, every sub-conversation each turn may start, at every conversation's
    #: turn cap (`worst_turns`).
    max_run_turns: int = 250
    #: The most runs the flow agent may take at once (``agent.concurrency``).
    max_concurrency: int = 4
    #: The most runs a flow agent may start in an hour, whatever starts them: flows that
    #: start each other would go on without end. None: any number.
    max_runs_per_hour: int | None = 120
    #: The fewest seconds between two scheduled runs (`shortest_gap_s`). None: no floor.
    min_schedule_s: float | None = 300

    def as_json(self) -> JsonObject:
        """The policy as the editor takes it (its ``DataPathPolicy``): sets sorted, None as null.

        Without ``max_runs_per_hour``, which refuses runs and no flow: the editor judges flows.
        """
        return {
            "actor_allowlist": _sorted(self.actor_allowlist),
            "model_allowlist": _sorted(self.model_allowlist),
            "max_turns": self.max_turns,
            "max_depth": self.max_depth,
            "max_run_turns": self.max_run_turns,
            "max_concurrency": self.max_concurrency,
            "min_schedule_s": self.min_schedule_s,
        }

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> "DataPathPolicy":
        """The policy ``environ`` sets (see the module), the default where it sets nothing.

        Raises `PolicyError` naming every variable it cannot read.
        """
        read = _Reader(environ)
        default = cls()
        policy = cls(
            actor_allowlist=read("actor_allowlist", _actors, default.actor_allowlist),
            model_allowlist=read("model_allowlist", _models, default.model_allowlist),
            max_turns=read("max_turns", _at_least(1), default.max_turns),
            max_depth=read("max_depth", _at_least(0), default.max_depth),
            max_run_turns=read("max_run_turns", _at_least(1), default.max_run_turns),
            max_concurrency=read("max_concurrency", _at_least(1), default.max_concurrency),
            max_runs_per_hour=read("max_runs_per_hour", _count_or_none, default.max_runs_per_hour),
            min_schedule_s=read("min_schedule_s", _seconds, default.min_schedule_s),
        )
        if read.problems != []:
            raise PolicyError(read.problems)
        return policy


class _UnreadableError(ValueError):
    """Why one setting cannot be read (said after its variable and value)."""

    @classmethod
    def not_a_list(cls) -> "_UnreadableError":
        return cls("names separated by commas, or * alone for any")

    @classmethod
    def wactorz_own(cls, names: list[str]) -> "_UnreadableError":
        return cls(f"{', '.join(names)}: wactorz's own, which a flow never reaches")

    @classmethod
    def not_a_model(cls, names: list[str]) -> "_UnreadableError":
        known = ", ".join(sorted(_PROVIDERS))
        return cls(f"{', '.join(names)}: not provider or provider:model, provider one of {known}")

    @classmethod
    def not_a_count(cls, least: int) -> "_UnreadableError":
        return cls(f"a whole number, at least {least}")

    @classmethod
    def not_seconds(cls) -> "_UnreadableError":
        return cls("seconds, more than 0, or none for no floor")


@dataclass
class _Reader:
    """Reads one field from its variable, keeping what cannot be read."""

    environ: Mapping[str, str]
    problems: list[str] = field(default_factory=list[str])

    def __call__(self, name: str, reader: Callable[[str], T], default: T) -> T:
        variable = ENV_VARS[name]
        raw = self.environ.get(variable, "").strip()
        if raw == "":
            return default
        try:
            return reader(raw)
        except _UnreadableError as why:
            self.problems.append(f"{variable}={raw!r}: {why}")
            return default


def _sorted(names: frozenset[str] | None) -> list[JsonValue] | None:
    return None if names is None else list[JsonValue](sorted(names))


def _listed(raw: str) -> frozenset[str] | None:
    """A comma-separated list, or None for ``*`` (any)."""
    if raw == "*":
        return None
    names = [name.strip() for name in raw.split(",")]
    if "" in names or "*" in names:
        raise _UnreadableError.not_a_list()
    return frozenset(names)


def _actors(raw: str) -> frozenset[str] | None:
    listed = _listed(raw)
    own = sorted(WACTORZ_OWN_ACTORS & (frozenset() if listed is None else listed))
    if own != []:
        raise _UnreadableError.wactorz_own(own)
    return listed


def _models(raw: str) -> frozenset[str] | None:
    listed = _listed(raw)
    named: frozenset[str] = frozenset() if listed is None else listed
    unknown = sorted(m for m in named if m.partition(":")[0] not in _PROVIDERS)
    if unknown != []:
        raise _UnreadableError.not_a_model(unknown)
    return listed


def _at_least(least: int) -> Callable[[str], int]:
    def read(raw: str) -> int:
        try:
            value = int(raw)
        except ValueError:
            value = least - 1
        if value < least:
            raise _UnreadableError.not_a_count(least)
        return value

    return read


def _count_or_none(raw: str) -> int | None:
    return None if raw.lower() == "none" else _at_least(1)(raw)


def _seconds(raw: str) -> float | None:
    if raw.lower() == "none":
        return None
    try:
        value = float(raw)
    except ValueError:
        value = 0.0
    if not value > 0 or value == float("inf"):
        raise _UnreadableError.not_seconds()
    return value


def policy_state(environ: Mapping[str, str]) -> JsonObject:
    """The policy ``environ`` sets, as a host gives it to the editor, or why it cannot be read.

    ``{"policy": ..., "policy_problems": []}`` (`DataPathPolicy.as_json`), or
    ``{"policy": null, "policy_problems": [...]}``.
    """
    try:
        return {"policy": DataPathPolicy.from_env(environ).as_json(), "policy_problems": []}
    except PolicyError as error:
        return {"policy": None, "policy_problems": list[JsonValue](error.problems)}


__all__ = ["ENV_VARS", "WACTORZ_OWN_ACTORS", "DataPathPolicy", "PolicyError", "policy_state"]
