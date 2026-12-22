# SPDX-License-Identifier: Apache-2.0
"""The ``waldiez`` command's entry: its settings file read before anything reads the environment.

wactorz reads its settings once, when it is first imported (``wactorz.config``):
``LLM_PROVIDER``, ``LLM_MODEL`` and ``LLM_API_KEY`` among them, and the commands
import it. So ``--env-file`` (or a ``.env`` in the working folder) is put in the
environment before the commands are: a run here (``waldiez run``, ``waldiez
edit``'s Run) takes the same settings as a wactorz started for the run. A
variable already set wins over the file. No other file is read.

The terminal is read and written as UTF-8, as exported code's is (`in_utf8`): a pipe or
a file on Windows has the system's code page, which cannot write a heading's ``──``.
"""

import os
import sys
import warnings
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
    # Else wactorz looks for a .env of its own, upwards from where it is installed: one in a
    # project's virtual environment would take that project's keys, wherever this is run.
    _ = os.environ.setdefault("WACTORZ_ENV_FILE", "")
    # asyncssh, which wactorz imports, uses what newer cryptography releases deprecate: nothing
    # for the person at the terminal to do. After the filters given (`python -W`), which win.
    warnings.filterwarnings("ignore", module=r"asyncssh\.", append=True)
    # Only now: importing the commands imports wactorz, which reads its settings then.
    from waldiez.cli import main as command  # noqa: PLC0415
    from waldiez.export._workflow.terminal import in_utf8  # noqa: PLC0415

    in_utf8(sys.stdin, sys.stdout, sys.stderr)
    command()


def run_exported(flow: Path, argv: list[str] | None = None) -> None:
    """``waldiez run`` on ``flow``, with its folder's settings: what an exported ``run.py`` does.

    ``argv`` (by default the script's own arguments) are ``waldiez run``'s, but for a
    first one that is not an option: that is the run's input (``-i``). The settings
    are the ``.env`` beside the flow, wherever it is run from, unless ``argv`` names a file.
    """
    args = sys.argv[1:] if argv is None else list(argv)
    if args != [] and not args[0].startswith("-"):
        args = ["-i", *args]
    env = flow.parent / ".env"
    named = any(a == ENV_FILE or a.startswith(f"{ENV_FILE}=") for a in args)
    if not named and env.is_file():
        args += [ENV_FILE, str(env)]
    sys.argv = ["waldiez", "run", str(flow), *args]
    main()


__all__ = ["ENV_FILE", "main", "run_exported", "settings_file"]
