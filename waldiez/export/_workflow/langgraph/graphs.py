# SPDX-License-Identifier: Apache-2.0
"""A ``StateGraph`` made of nodes that each say where they go next."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Generic, Protocol, TypeVar, cast

from langgraph.graph import START, StateGraph  # pyright: ignore[reportMissingTypeStubs]  # typed, but in a namespace package
from langgraph.types import Command

S = TypeVar("S")
C_co = TypeVar("C_co", covariant=True)


class Told(Protocol[C_co]):
    """What is used here of LangGraph's ``Runtime``."""

    @property
    def context(self) -> C_co:
        """What the graph's run is given besides its state."""
        ...

    @property
    def stream_writer(self) -> Callable[[object], None]:
        """Writes to its ``custom`` stream."""
        ...


#: A node's function: the graph's state, and what its run is given, to what is new and who is next.
Node = Callable[[S, Told[C_co]], Awaitable[Command[str]]]


@dataclass(frozen=True)
class Graph(Generic[S, C_co]):
    """A graph to compile."""

    state: type[S]
    #: By name: what each node does, and where it may go.
    nodes: Mapping[str, tuple[Node[S, C_co], tuple[str, ...]]]
    start: str
    name: str | None
    #: What it is given and gives back, when that is not its state.
    given: type[object] | None = None
    gives: type[object] | None = None

    def compile(self, checkpointer: object = None) -> "Compiled":
        """The graph, ready to run."""
        made = cast("Callable[..., _Building]", StateGraph)
        graph = made(self.state, input_schema=self.given, output_schema=self.gives)
        for name, (node, to) in self.nodes.items():
            _ = graph.add_node(name, node, destinations=to)
        _ = graph.add_edge(START, self.start)
        return graph.compile(checkpointer, name=self.name)


class Compiled(Protocol):
    """What is used here of LangGraph's ``CompiledStateGraph``."""

    async def ainvoke(
        self, given: object, config: Mapping[str, object] | None = None, /, *, context: object
    ) -> Mapping[str, object]:
        """What the graph gives back for what it is ``given``."""
        ...


class _Building(Protocol):
    """What is used here of a ``StateGraph``, whose own types leave parts unknown."""

    def add_node(self, name: str, action: object, /, *, destinations: tuple[str, ...]) -> object:
        """Another node."""
        ...

    def add_edge(self, start: str, end: str, /) -> object:
        """An edge always taken."""
        ...

    def compile(self, checkpointer: object, /, *, name: str | None) -> Compiled:
        """The graph, ready to run."""
        ...


__all__ = ["Compiled", "Graph", "Node", "Told"]
