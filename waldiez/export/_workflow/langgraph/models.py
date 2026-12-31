# SPDX-License-Identifier: Apache-2.0
"""A flow's models as LangChain's own chat models, their keys from the environment.

One the flow names has its provider's key; one it leaves to where it runs is what
``LLM_PROVIDER`` (by default anthropic) and ``LLM_MODEL`` say, whose key may be
``LLM_API_KEY``. A server of your own: ``OPENAI_URL``, ``OLLAMA_URL``. OpenAI,
NVIDIA NIM and Ollama are all asked as OpenAI is, Ollama with no key.
"""

import os
from typing import TYPE_CHECKING, cast

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

if TYPE_CHECKING:
    from collections.abc import Callable

    from openai import DefaultAsyncHttpxClient

NIM_URL = "https://integrate.api.nvidia.com/v1"
OLLAMA_URL = "http://localhost:11434"
#: What a Claude model may write in one reply, its thinking included, when the flow does not say.
MAX_TOKENS = 16384


class ModelError(ValueError):
    """A model that cannot be told from the flow and the environment."""

    @classmethod
    def unknown(cls, provider: str) -> "ModelError":
        """A provider there is no model for here."""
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
) -> BaseChatModel:
    """LangChain's model ``name`` of ``provider``: by default, the environment's."""
    said = _set("LLM_PROVIDER")
    system = "anthropic" if said is None else said.strip().lower()
    chosen = system if provider is None else provider
    named = _set("LLM_MODEL") if name is None else name
    if chosen not in {"anthropic", "openai", "gemini", "nim", "ollama"}:
        raise ModelError.unknown(chosen)
    if named is None:
        raise ModelError.unnamed(chosen)
    shared = ["LLM_API_KEY"] if chosen == system else []
    given: dict[str, object] = {"temperature": temperature, "max_tokens": max_tokens}
    by = "openai"
    if chosen == "anthropic":
        by = "anthropic"
        given["max_tokens"] = MAX_TOKENS if max_tokens is None else max_tokens
        given["api_key"] = _set("ANTHROPIC_API_KEY", *shared)
    elif chosen == "gemini":
        by = "google_genai"
        given["api_key"] = _set("GEMINI_API_KEY", "GOOGLE_API_KEY", *shared)
    elif chosen == "openai":
        given |= {"api_key": _set("OPENAI_API_KEY", *shared), "base_url": _set("OPENAI_URL")}
    else:  # other servers know OpenAI's older name for the limit
        given["max_tokens"] = None
        given["extra_body"] = None if max_tokens is None else {"max_tokens": max_tokens}
        if chosen == "nim":
            given |= {"api_key": _set("NIM_API_KEY", "NVIDIA_API_KEY", *shared)}
            given["base_url"] = NIM_URL
        else:
            url = _set("OLLAMA_URL")
            own = (OLLAMA_URL if url is None else url).rstrip("/")
            given |= {"api_key": "ollama", "base_url": f"{own}/v1"}
    if by == "openai":
        given["http_async_client"] = _on_any_loop()
    settings = {key: value for key, value in given.items() if value is not None}
    made = cast("Callable[..., BaseChatModel]", init_chat_model)
    return made(named, model_provider=by, **settings)


def _on_any_loop() -> "DefaultAsyncHttpxClient":
    """What OpenAI's client asks through, keeping no connection open.

    A connection is its event loop's: kept, it would break the next ``asyncio.run`` of a
    program that runs the flow more than once.
    """
    # There if a model is asked so. Its limits are of whichever httpx it is built on.
    from openai import DEFAULT_CONNECTION_LIMITS, DefaultAsyncHttpxClient  # noqa: PLC0415

    none_kept = type(DEFAULT_CONNECTION_LIMITS)(max_keepalive_connections=0)
    return DefaultAsyncHttpxClient(limits=none_kept)


def _set(*variables: str) -> str | None:
    """The first of these variables that is set."""
    return next((os.environ[v] for v in variables if os.environ.get(v, "") != ""), None)


__all__ = ["ModelError", "model"]
