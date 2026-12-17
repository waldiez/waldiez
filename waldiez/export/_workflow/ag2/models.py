# SPDX-License-Identifier: Apache-2.0
"""A flow's models as AG2's own model configs, their keys from the environment.

One the flow names has its provider's key; one it leaves to where it runs is what
``LLM_PROVIDER`` (by default anthropic) and ``LLM_MODEL`` say, whose key may be
``LLM_API_KEY``. A server of your own: ``OPENAI_URL``, ``OLLAMA_URL``. OpenAI,
NVIDIA NIM and Ollama are all asked as OpenAI is, Ollama with no key.
"""

import os
from typing import TYPE_CHECKING

from ag2.config import (
    AnthropicConfig,
    GeminiConfig,
    ModelConfig,
    OpenAICompletionsConfig,
)

if TYPE_CHECKING:
    from ag2.config.openai.config import OpenAICompletionsConfigOverrides

NIM_URL = "https://integrate.api.nvidia.com/v1"
OLLAMA_URL = "http://localhost:11434"
#: What a Claude model may write in one reply, its thinking included, when the flow does not say.
MAX_TOKENS = 16384


class ModelError(ValueError):
    """A model that cannot be told from the flow and the environment."""

    @classmethod
    def unknown(cls, provider: str) -> "ModelError":
        """A provider there is no config for here."""
        return cls(f"LLM_PROVIDER is {provider!r}, not anthropic, openai, gemini, nim or ollama")

    @classmethod
    def unnamed(cls, provider: str) -> "ModelError":
        """A provider whose model is named nowhere."""
        return cls(f"no model is named for {provider}: set LLM_MODEL, in .env or the environment")


def model(
    provider: str | None = None,
    name: str | None = None,
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> ModelConfig:
    """The AG2 config of the model ``name`` of ``provider``: by default, the environment's."""
    said = _set("LLM_PROVIDER")
    system = "anthropic" if said is None else said.strip().lower()
    chosen = system if provider is None else provider
    named = _set("LLM_MODEL") if name is None else name
    if chosen not in {"anthropic", "openai", "gemini", "nim", "ollama"}:
        raise ModelError.unknown(chosen)
    if named is None:
        raise ModelError.unnamed(chosen)
    shared = ["LLM_API_KEY"] if chosen == system else []
    if chosen == "anthropic":
        return AnthropicConfig(
            named,
            max_tokens=MAX_TOKENS if max_tokens is None else max_tokens,
            api_key=_set("ANTHROPIC_API_KEY", *shared),
            extra_body=None if temperature is None else {"temperature": temperature},
        )
    if chosen == "gemini":
        return GeminiConfig(
            named,
            temperature=temperature,
            max_output_tokens=max_tokens,
            api_key=_set("GEMINI_API_KEY", "GOOGLE_API_KEY", *shared),
        )
    if chosen == "ollama":
        url = _set("OLLAMA_URL")
        key, url = "ollama", f"{(OLLAMA_URL if url is None else url).rstrip('/')}/v1"
    elif chosen == "nim":
        key, url = _set("NIM_API_KEY", "NVIDIA_API_KEY", *shared), NIM_URL
    else:
        key, url = _set("OPENAI_API_KEY", *shared), _set("OPENAI_URL")
    given: OpenAICompletionsConfigOverrides = {}
    if temperature is not None:
        given["temperature"] = temperature
    if max_tokens is not None:
        given["max_completion_tokens" if chosen == "openai" else "max_tokens"] = max_tokens
    return OpenAICompletionsConfig(named, api_key=key, base_url=url).copy(**given)


def _set(*variables: str) -> str | None:
    """The first of these variables that is set."""
    return next((os.environ[v] for v in variables if os.environ.get(v, "") != ""), None)


__all__ = ["ModelError", "model"]
