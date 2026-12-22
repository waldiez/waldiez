# SPDX-License-Identifier: Apache-2.0
"""The MCP servers a deployment names, which a flow reaches by ``"server": "<name>"``.

The operator lists them in a file (TOML or JSON) that ``WALDIEZ_MCP_SERVERS``
points to; a flow or a spawn never sets it. A flow names a server and the file
says what that name is where the flow runs, so one flow runs on a laptop and on
a hosted runner, each with its own ``kb``::

    [kb]
    description = "The support knowledge base"
    url = "https://kb.internal/mcp"
    headers = { Authorization = "env:KB_TOKEN" }

    [files]
    command = ["npx", "-y", "@modelcontextprotocol/server-filesystem", "/data"]
    env = ["HOME"]

A header's value ``env:NAME`` is read from the environment when the server is
connected, so the file holds no secret itself and says which ones it needs.
"""

import os
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from waldiez.flow.values import strict_json

#: The environment variable naming the deployment's server file.
ENV_VAR = "WALDIEZ_MCP_SERVERS"
#: How a header names an environment variable instead of a value.
FROM_ENV = "env:"


class ServerFileError(ValueError):
    """A server file that cannot be read, or that says something it cannot mean."""

    @classmethod
    def unreadable(cls, path: Path, problem: Exception) -> "ServerFileError":
        """The error for a file that is missing or is not TOML or JSON."""
        return cls(f"{ENV_VAR}={path}: {problem}")

    @classmethod
    def invalid(cls, path: Path, problem: ValidationError) -> "ServerFileError":
        """The error for a file whose entries do not fit."""
        lines = [
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
            for e in problem.errors(include_url=False, include_input=False)
        ]
        return cls(f"{ENV_VAR}={path}: " + "; ".join(lines))


class MissingSecretError(LookupError):
    """A secret a server needs that is not set where it runs."""

    def __init__(self, name: str) -> None:
        """The error for the environment variable ``name``."""
        super().__init__(f"the environment variable {name} is not set")


class Server(BaseModel):
    """One named server: reached by ``url`` (with ``headers``), or started by ``command``."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    description: str | None = None
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict[str, str])
    command: list[str] | None = Field(default=None, min_length=1)
    #: Environment variables passed through to a started server.
    env: list[str] = Field(default_factory=list[str])

    @model_validator(mode="after")
    def _one_way_in(self) -> Self:
        if (self.url is None) == (self.command is None):
            msg = "give either url or command"
            raise ValueError(msg)
        if self.command is None and self.env != []:
            msg = "env is for a started server (command)"
            raise ValueError(msg)
        if self.url is None and self.headers != {}:
            msg = "headers are for a server reached by url"
            raise ValueError(msg)
        return self

    @property
    def secrets(self) -> list[str]:
        """The environment variables it needs: those its headers name and those it passes on."""
        named = [v.removeprefix(FROM_ENV) for v in self.headers.values() if v.startswith(FROM_ENV)]
        return [*named, *self.env]

    def resolved_headers(self, environ: Mapping[str, str]) -> dict[str, str]:
        """Its headers, with each ``env:NAME`` read from ``environ``."""
        return {key: _value(value, environ) for key, value in self.headers.items()}


def _value(value: str, environ: Mapping[str, str]) -> str:
    if not value.startswith(FROM_ENV):
        return value
    name = value.removeprefix(FROM_ENV)
    found = environ.get(name)
    if found is None:
        raise MissingSecretError(name)
    return found


def servers(environ: Mapping[str, str] | None = None) -> dict[str, Server]:
    """The servers the deployment names; none when ``WALDIEZ_MCP_SERVERS`` is not set."""
    env = os.environ if environ is None else environ
    setting = env.get(ENV_VAR, "").strip()
    if setting == "":
        return {}
    path = Path(setting)
    try:
        text = path.read_text("utf-8")
        raw: object = strict_json(text) if path.suffix == ".json" else tomllib.loads(text)
    except (OSError, ValueError) as problem:
        raise ServerFileError.unreadable(path, problem) from None
    try:
        return _Servers.model_validate({"servers": raw}).servers
    except ValidationError as problem:
        raise ServerFileError.invalid(path, problem) from None


class _Servers(BaseModel):
    servers: dict[str, Server]


__all__ = ["ENV_VAR", "MissingSecretError", "Server", "ServerFileError", "servers"]
