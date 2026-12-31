# SPDX-License-Identifier: Apache-2.0
"""The settings file of the ``waldiez`` command, and what one merely found is not trusted with.

A ``.env`` in the working folder is read without being asked for, and the folder may
be somebody else's. ``waldiez run`` runs that folder's code anyway. ``waldiez edit``
does not until Run is pressed, so what would start a program as the page opens is
not taken from it (`LEFT_OUT`), and the browser is opened with the environment as it
was before (`GIVEN`). A file named with ``--env-file`` is taken whole.

Nothing here imports wactorz, which reads its settings as it is imported.
"""

import os
import sys
from collections.abc import Mapping, MutableMapping
from pathlib import Path

from dotenv import dotenv_values

#: The option naming the settings file (`waldiez.cli.app.EnvFile`).
ENV_FILE = "--env-file"
#: The settings file read when none is named.
HERE = Path(".env")
#: What names the file wactorz reads by itself: set, and empty, it reads none.
WACTORZ_ENV_FILE = "WACTORZ_ENV_FILE"
#: What names programs the editor starts by itself: the MCP servers it lists the tools of.
LEFT_OUT = frozenset({"WALDIEZ_MCP_SERVERS"})
#: The environment as this process was given it, with no settings file in it.
GIVEN: Mapping[str, str] = dict(os.environ)


def settings_file(argv: list[str]) -> Path | None:
    """The settings file ``argv`` names, if it names one."""
    for index, arg in enumerate(argv):
        if arg == ENV_FILE and index + 1 < len(argv):
            return Path(argv[index + 1])
        if arg.startswith(f"{ENV_FILE}="):
            return Path(arg.removeprefix(f"{ENV_FILE}="))
    return None


def read(path: Path | None, *, whole: bool = True) -> dict[str, str]:
    """The settings in ``path``, or in `HERE` if there is one; not ``whole``: but `LEFT_OUT`."""
    chosen = HERE if path is None else path
    try:
        found = dotenv_values(chosen, encoding="utf-8-sig") if chosen.is_file() else {}
    except (OSError, UnicodeDecodeError) as problem:
        msg = f"waldiez: the settings file {chosen} cannot be read: {problem}"
        raise SystemExit(msg) from None
    left_out = frozenset[str]() if whole or path is not None else LEFT_OUT
    return {k: v for k, v in found.items() if v is not None and k not in left_out}


def left_out(environ: Mapping[str, str]) -> list[str]:
    """What `HERE` sets that is not taken from it, and that ``environ`` does not set itself."""
    return sorted(name for name in LEFT_OUT & read(None).keys() if name not in environ)


def put(argv: list[str], environ: MutableMapping[str, str]) -> None:
    """Put the settings for the command line ``argv`` in ``environ``, whose own values win."""
    for name, value in read(settings_file(argv), whole=argv[:1] != ["edit"]).items():
        _ = environ.setdefault(name, value)


def put_here() -> None:
    """Put `HERE`'s settings in the environment for a run in a notebook or a script, as the command.

    wactorz would else look for a ``.env`` of its own: in every folder above, or beside where it
    is installed, whose keys are another project's. Nothing is read once wactorz has read its own.
    """
    if "wactorz.config" not in sys.modules:
        put([], os.environ)
        _ = os.environ.setdefault(WACTORZ_ENV_FILE, "")


__all__ = [
    "ENV_FILE",
    "GIVEN",
    "HERE",
    "LEFT_OUT",
    "WACTORZ_ENV_FILE",
    "left_out",
    "put",
    "put_here",
    "read",
    "settings_file",
]
