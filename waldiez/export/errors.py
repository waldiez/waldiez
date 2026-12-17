# SPDX-License-Identifier: Apache-2.0
"""Why a flow cannot be exported where, or as, it was asked."""

from pathlib import Path

from waldiez.engine.engines import LABELS, EngineName

#: What to do with a flow that its framework's code alone cannot run.
AGENT_INSTEAD = "export it with --agent, as a wactorz agent that waldiez runs"


class ExportError(ValueError):
    """A flow that cannot be exported where, or as, it was asked."""

    @classmethod
    def bad_module(cls, name: str) -> "ExportError":
        """A module name that is not a Python identifier of its own."""
        return cls(f"{name!r} cannot name the agent's module: it is not a Python identifier")

    @classmethod
    def shadows(cls, name: str) -> "ExportError":
        """A module name that would hide an importable module (``json``, ``wactorz``…)."""
        return cls(
            f"a module named {name!r} would hide the one Python already imports by that name;"
            " name the agent otherwise, or its module with --module"
        )

    @classmethod
    def no_export_for(cls, engine: EngineName, *, chosen: bool) -> "ExportError":
        """A flow to export for an engine that is not built yet."""
        said = f"an export for the {LABELS[engine]} engine is not built yet"
        if chosen:
            return cls(said)
        named = f"the flow names the {LABELS[engine]} engine"
        return cls(f"{named}: {said}; --engine wactorz exports it for the native one")

    @classmethod
    def taken(cls, name: str, where: str) -> "ExportError":
        """A module that would be written over by one of the folder's own."""
        return cls(f"{where}: a module named {name!r} would be the folder's own")

    @classmethod
    def asks_actors(cls, actors: list[str]) -> "ExportError":
        """A flow that asks wactorz agents, as code that runs without wactorz."""
        return cls(
            f"it asks wactorz agents ({', '.join(actors)}), which AG2 code alone cannot:"
            f" {AGENT_INSTEAD}"
        )

    @classmethod
    def named_server(cls, tid: str, server: str) -> "ExportError":
        """An MCP server a wactorz deployment names, as code that runs without one."""
        return cls(
            f"/tools/{tid}/server: {server!r} is a name in a wactorz deployment, which code"
            " without waldiez cannot look up: give the tool the server's url or command, or"
            f" {AGENT_INSTEAD}"
        )

    @classmethod
    def names_no_agent(cls) -> "ExportError":
        """A name for the agent's module, of a folder that has none."""
        return cls("--module names the module of a wactorz agent, and this is code: add --agent")

    @classmethod
    def no_tool_module(cls, tid: str, top: str, folder: Path) -> "ExportError":
        """A module tool whose module is not in the flow's folder."""
        return cls(
            f"the tool {tid} is Python code in {top}.py, which is not in {folder}:"
            " put it there, beside the flow, and export again"
        )

    @classmethod
    def files_beside(cls, tids: list[str]) -> "ExportError":
        """Module tools, whose files are beside the flow, where there is only the document."""
        return cls(
            f"its tools {', '.join(tids)} are Python files beside the flow, which are not here:"
            " download the flow to their folder, and run `waldiez export` there"
        )

    @classmethod
    def tool_named_as_agent(cls, tid: str, name: str) -> "ExportError":
        """A module tool whose module has the agent module's name."""
        return cls(f"/tools/{tid}/ref: its module {name!r} has the agent module's name")

    @classmethod
    def not_empty(cls, folder: Path) -> "ExportError":
        """An export into a folder that already holds something."""
        return cls(f"{folder} is not empty: export with --force to write over its files")


__all__ = ["ExportError"]
