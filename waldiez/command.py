# SPDX-License-Identifier: Apache-2.0
"""The ``waldiez`` command's entry: its settings file read before anything reads the environment.

wactorz reads its settings once, when it is first imported (``wactorz.config``):
``LLM_PROVIDER``, ``LLM_MODEL`` and ``LLM_API_KEY`` among them, and the commands
import it. So ``--env-file`` (or a ``.env`` in the working folder) is put in the
environment before the commands are: a run here (``waldiez run``, ``waldiez
edit``'s Run) takes the same settings as a wactorz started for the run. A
variable already set wins over the file, as it does over wactorz's own ``.env``.
"""

import sys
from pathlib import Path

from dotenv import load_dotenv

#: The option naming the settings file (`waldiez.cli.app.EnvFile`).
ENV_FILE = "--env-file"


def settings_file(argv: list[str]) -> Path:
    """The settings file ``argv`` names, else ./.env (`waldiez.cli.app.settings_environ`)."""
    for index, arg in enumerate(argv):
        if arg == ENV_FILE and index + 1 < len(argv):
            return Path(argv[index + 1])
        if arg.startswith(f"{ENV_FILE}="):
            return Path(arg.removeprefix(f"{ENV_FILE}="))
    return Path(".env")


def main() -> None:
    """Run the command line, its settings file in the environment first."""
    path = settings_file(sys.argv[1:])
    if path.is_file():
        _ = load_dotenv(path, override=False)
    # Only now: importing the commands imports wactorz, which reads its settings then.
    from waldiez.cli import main as command  # noqa: PLC0415

    command()


__all__ = ["ENV_FILE", "main", "settings_file"]
