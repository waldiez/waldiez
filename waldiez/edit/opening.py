# SPDX-License-Identifier: Apache-2.0
"""The address a browser is started with: it opens the page once, and holds no token.

What a program is started with can be read by every user of the machine. So the
browser is given a code instead of the token, which this server trades for it once;
and where the system says whose connection it is (Linux), only for this user's.
"""

import hmac
import os
import secrets
from pathlib import Path
from typing import cast

from aiohttp import web

#: The connections of this machine, each with its owner. Only Linux has it.
CONNECTIONS = Path("/proc/net/tcp")
#: How it says that one is open.
_OPEN = "01"

#: An end of a connection: its host and port.
Address = tuple[str, int]


class Opening:
    """A code that is good once."""

    def __init__(self) -> None:
        """A code no one can guess."""
        self.code: str = secrets.token_urlsafe(24)
        self._used: bool = False

    def take(self, given: str) -> bool:
        """Whether ``given`` is the code, and is the first to be."""
        if self._used or not hmac.compare_digest(given.encode(), self.code.encode()):
            return False
        self._used = True
        return True


def opened_by_us(request: web.Request) -> bool:
    """Whether ``request`` comes from a program of this user, as far as the system says."""
    transport = request.transport
    if transport is None or not CONNECTIONS.is_file():
        return True
    ends = [cast("Address", transport.get_extra_info(end)) for end in ("peername", "sockname")]
    owner = owner_of(ends[0], ends[1], CONNECTIONS.read_text("ascii"))
    return owner is None or owner == os.getuid()


def owner_of(there: Address, here: Address, connections: str) -> int | None:
    """The user whose open connection goes from ``there`` to ``here``; None: not listed."""
    wanted = [_listed(there), _listed(here), _OPEN]
    for line in connections.splitlines()[1:]:
        fields = line.split()
        if fields[1:4] == wanted:
            return int(fields[7])
    return None


def _listed(address: Address) -> str:
    """An address as Linux lists it: its bytes the other way round, in hexadecimal."""
    host, port = address
    return "".join(f"{int(part):02X}" for part in reversed(host.split("."))) + f":{port:04X}"


__all__ = ["CONNECTIONS", "Opening", "opened_by_us", "owner_of"]
