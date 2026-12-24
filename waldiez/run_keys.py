# SPDX-License-Identifier: Apache-2.0
"""Models made with one run's own keys, not the environment's (`waldiez.local.prepare`).

For a process that runs flows for several owners, each paying for their own. Such
a run never falls back on a key of the process: an owner whose key is missing is
refused, not served at another's cost.
"""

from collections.abc import Callable, Mapping

from wactorz.agents.llm.base import LLMProvider
from wactorz.agents.llm.providers.anthropic import AnthropicProvider
from wactorz.agents.llm.providers.gemini import GeminiProvider
from wactorz.agents.llm.providers.nim import NIMProvider
from wactorz.agents.llm.providers.openai import OpenAIProvider
from wactorz.config import CONFIG
from wactorz.llm_factory import ProviderUnavailableError, agent_provider


def _openai(model: str, key: str) -> LLMProvider:
    server = None if CONFIG.openai_url == "" else CONFIG.openai_url
    return OpenAIProvider(model=model, api_key=key, base_url=server)


#: The providers a key can be given for, each with the wactorz extra that brings its
#: package, and how it is made: as `wactorz.llm_factory` does, but for where the key is from.
KEYED: Mapping[str, tuple[str, Callable[[str, str], LLMProvider]]] = {
    "anthropic": ("anthropic", lambda model, key: AnthropicProvider(model=model, api_key=key)),
    "gemini": ("google", lambda model, key: GeminiProvider(model=model, api_key=key)),
    "nim": ("openai", lambda model, key: NIMProvider(model=model, api_key=key)),
    "openai": ("openai", _openai),
}

#: The provider that takes no key, only the process's own AWS credentials.
ON_THE_PROCESS = "bedrock"


def with_keys(provider: str, model: str, keys: Mapping[str, str]) -> LLMProvider:
    """``provider``'s ``model`` on its key in ``keys``, or `ProviderUnavailableError`.

    A provider that needs no key, as Ollama, is made as always.
    """
    name = provider.strip().lower()
    if name == ON_THE_PROCESS:
        msg = f"Provider {name!r} has no key to give: it uses this process's own credentials"
        raise ProviderUnavailableError(msg)
    if name not in KEYED:
        return agent_provider(name, model)
    key = keys.get(name, "")
    if key == "":
        msg = f"This run was given no key for provider {name!r}"
        raise ProviderUnavailableError(msg)
    if model.strip() == "":
        raise ProviderUnavailableError.no_model(name)
    extra, make = KEYED[name]
    try:
        return make(model, key)
    except ImportError:
        raise ProviderUnavailableError.not_installed(name, extra) from None


__all__ = ["KEYED", "with_keys"]
