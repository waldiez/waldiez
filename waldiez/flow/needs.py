# SPDX-License-Identifier: Apache-2.0
"""What a flow needs from the environment it runs in: keys, by variable name.

A flow holds no secret. Where it needs one, it names the variable wactorz or a
tool reads it from, so a runner can check before a run, and a hosted runner can
ask for exactly those and nothing else. A `Need` is one thing to set: any one of
its variables will do (Anthropic's client reads ``ANTHROPIC_API_KEY`` or
``ANTHROPIC_AUTH_TOKEN``).

The models' needs are here; the tools' are `waldiez.tools.needs`, and a flow's
whole list is `waldiez.env_needs`.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from typing_extensions import override

from .model import Flow

#: The variables each provider's key is read from, as wactorz reads them
#: (`wactorz.llm_factory`). Ollama takes none, and ``system`` is whatever
#: wactorz already runs on, so a flow adds nothing for it.
PROVIDER_KEYS: Mapping[str, tuple[str, ...]] = {
    "anthropic": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"),
    "openai": ("OPENAI_API_KEY",),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "nim": ("NIM_API_KEY", "NVIDIA_API_KEY"),
}
#: The wactorz extra that brings a provider's SDK; a provider not here needs none.
PROVIDER_EXTRAS: Mapping[str, str] = {
    "anthropic": "anthropic",
    "openai": "openai",
    "nim": "openai",
    "gemini": "google",
}
#: The system provider's key, which wactorz also uses for that provider alone.
SHARED_KEY = "LLM_API_KEY"
#: The system provider, and wactorz's default for it.
SYSTEM_PROVIDER = "LLM_PROVIDER"
DEFAULT_SYSTEM_PROVIDER = "anthropic"


@dataclass(frozen=True)
class Need:
    """One variable to set (any one of ``variables``), and what in the flow needs it.

    ``provider`` is the model provider a key is for: wactorz also takes the
    system's ``LLM_API_KEY`` for it when it is the system's provider.
    """

    pointer: str
    variables: tuple[str, ...]
    provider: str | None = None

    def met(self, environ: Mapping[str, str]) -> bool:
        """Whether ``environ`` sets it."""
        if any(environ.get(v, "") != "" for v in self.variables):
            return True
        if self.provider is None or environ.get(SHARED_KEY, "") == "":
            return False
        system = environ.get(SYSTEM_PROVIDER, "").strip().lower()
        return (system if system != "" else DEFAULT_SYSTEM_PROVIDER) == self.provider

    @override
    def __str__(self) -> str:
        return f"{self.pointer}: {' or '.join(self.variables)}"


def model_needs(flow: Flow) -> list[Need]:
    """The keys of the providers ``flow``'s models use."""
    return [
        Need(f"/models/{mid}/provider", PROVIDER_KEYS[model.provider], model.provider)
        for mid, model in flow.models.items()
        if model.provider in PROVIDER_KEYS
    ]


def unmet(needs: list[Need], environ: Mapping[str, str]) -> list[Need]:
    """Those of ``needs`` that ``environ`` does not set."""
    return [n for n in needs if not n.met(environ)]


__all__ = ["PROVIDER_KEYS", "Need", "model_needs", "unmet"]
