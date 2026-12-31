# SPDX-License-Identifier: Apache-2.0
"""The keys of the flow's models, looked for before a run does anything."""

import os
import sys
from collections.abc import Mapping

#: The variables each provider's key is read from; any one will do. Ollama takes none.
KEYS: Mapping[str, tuple[str, ...]] = {
    "anthropic": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"),
    "openai": ("OPENAI_API_KEY",),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "nim": ("NIM_API_KEY", "NVIDIA_API_KEY"),
}
#: The key of the provider ``LLM_PROVIDER`` names, whichever it is.
SHARED = "LLM_API_KEY"


def require(*providers: str) -> None:
    """Exit, saying what to set, when the key of one of ``providers`` is not.

    Found only as its model's turn comes, tools would have run by then, and people answered.
    ``""`` is the provider that ``LLM_PROVIDER`` names (by default anthropic).
    """
    said = os.environ.get("LLM_PROVIDER", "").strip().lower()
    system = "anthropic" if said == "" else said
    if system == "fake":  # wactorz's, which answers for every model
        return
    wanted = dict.fromkeys(system if each == "" else each for each in providers)
    missing: list[str] = []
    for provider in wanted:
        read = KEYS.get(provider, ())
        if provider == system and read != ():
            read = (*read, SHARED)
        if read != () and not any(os.environ.get(name, "") != "" for name in read):
            missing.append(f"{provider}'s key is not set ({' or '.join(read)})")
    if missing != []:
        sys.exit("\n".join([*missing, "Set it in .env, beside run.py: see .env.example."]))


__all__ = ["require"]
