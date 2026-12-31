# SPDX-License-Identifier: Apache-2.0
"""``waldiez stdio``: `waldiez.edit.stdio`, for an editor that starts it (VS Code's extension).

Not listed by ``--help``: it is no use at a terminal. The editor starts it with the interpreter
waldiez is installed for, in the folder its settings (``.env``) are in:
``python -P -m waldiez stdio``.
"""

import asyncio

from waldiez.edit.stdio import serve, wire
from waldiez.launch import Launch

from .app import (
    EnvFile,
    ModelName,
    Provider,
    app,
    settings_environ,
    settings_folder,
    stopped_as_by_ctrl_c,
)


@app.command(hidden=True)
def stdio(llm: Provider = None, model: ModelName = None, env_file: EnvFile = None) -> None:
    """Run flows for an editor that starts this, over its input and output."""
    environ = settings_environ(env_file)
    launch = Launch(environ, llm, model, cwd=settings_folder(env_file))
    with wire() as (reads, writes), stopped_as_by_ctrl_c():
        asyncio.run(serve(reads, writes, environ, launch))


__all__ = ["stdio"]
