# SPDX-License-Identifier: Apache-2.0
"""The seal on the runs a flow runner keeps: that it wrote them itself.

wactorz lets a spawn bring the agent's state with it, for an agent that comes
home from a node. A spawn may be written by a model, though, and a kept run is
resumed from what it says: a person's answers among it, never given. So the
flow runner seals each record with a key of this install, and takes up only
those whose seal holds. The key is ``WALDIEZ_STATE_KEY``, or else a file made in
wactorz's state folder. A record sealed on another machine holds here only where
both are given the same key.
"""

import hashlib
import hmac
import json
import os
from collections.abc import Mapping
from functools import cached_property
from pathlib import Path
from secrets import token_hex

from waldiez.flow import PolicyError
from waldiez.flow.model import JsonObject

#: The variable the key may be given in, and the file it is kept in otherwise.
KEY_VAR = "WALDIEZ_STATE_KEY"
KEY_FILE = "waldiez-state.key"
#: The key a sealed record has its seal under.
SEAL = "seal"
#: The fewest characters a key may have: one that is guessed seals nothing.
SHORTEST = 32


class Seal:
    """Seals the records of the agent ``name``, and says whether a seal holds."""

    def __init__(self, name: str, environ: Mapping[str, str], folder: Path) -> None:
        """The key is ``environ``'s, or ``folder``'s, read when it is first needed.

        Raises `PolicyError` for a key given that is too short.
        """
        self.name: str = name
        self._given: str = environ.get(KEY_VAR, "").strip()
        self._file: Path = folder / KEY_FILE
        if self._given != "" and len(self._given) < SHORTEST:
            raise PolicyError([f"{KEY_VAR}: at least {SHORTEST} characters"])

    @cached_property
    def _key(self) -> bytes:
        return (_kept(self._file) if self._given == "" else self._given).encode()

    def sealed(self, run_id: str, record: JsonObject) -> JsonObject:
        """``record`` of the run ``run_id``, with its seal."""
        return {**record, SEAL: self._of(run_id, record)}

    def holds(self, run_id: str, record: JsonObject) -> bool:
        """Whether ``record`` was sealed here, for this run and agent, and is as it was."""
        return hmac.compare_digest(
            str(record.get(SEAL)).encode(), self._of(run_id, record).encode()
        )

    def _of(self, run_id: str, record: JsonObject) -> str:
        said = {key: value for key, value in record.items() if key != SEAL}
        text = json.dumps([self.name, run_id, said], sort_keys=True, separators=(",", ":"))
        return hmac.new(self._key, text.encode(), hashlib.sha256).hexdigest()


def _kept(file: Path) -> str:
    """The key in ``file``, made there first if it has none; its owner's alone to read."""
    file.parent.mkdir(parents=True, exist_ok=True)
    handle = os.open(file, os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(handle, "r+", encoding="ascii") as kept:
        key = kept.read().strip()
        if len(key) < SHORTEST:
            key = token_hex(SHORTEST)
            _ = kept.seek(0)
            _ = kept.write(key)
    return key


__all__ = ["KEY_FILE", "KEY_VAR", "SEAL", "SHORTEST", "Seal"]
