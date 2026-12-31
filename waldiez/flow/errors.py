# SPDX-License-Identifier: Apache-2.0
"""What the loader says about a flow it will not take, or takes with a remark.

A flow is checked whole, so the loader reports every problem it finds rather
than the first; each one names where it is as a JSON pointer into the file,
which is also how the editor places it on the canvas.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from typing_extensions import override

Severity = Literal["error", "warning"]


@dataclass(frozen=True)
class Problem:
    """One thing wrong with (or worth saying about) a flow, and where it is."""

    pointer: str
    message: str
    severity: Severity = "error"

    @override
    def __str__(self) -> str:
        return f"{self.pointer if self.pointer != '' else '/'}: {self.message}"


class FlowError(ValueError):
    """A flow the loader refuses, with every problem it found."""

    def __init__(self, problems: list[Problem], summary: str = "invalid flow") -> None:
        """Keep the errors among ``problems``, and say them under ``summary``."""
        #: The errors found (warnings found alongside them are not kept).
        self.problems: list[Problem] = [p for p in problems if p.severity == "error"]
        lines = "\n".join(f"  {p}" for p in self.problems)
        super().__init__(f"{summary}:\n{lines}" if lines != "" else summary)

    @classmethod
    def not_json(cls, detail: str) -> "FlowError":
        """The error for a file that is not JSON."""
        return cls([Problem("", f"not JSON: {detail}")], "not a flow")

    @classmethod
    def not_an_object(cls) -> "FlowError":
        """The error for JSON that is not an object."""
        return cls([Problem("", "a flow is a JSON object")], "not a flow")

    @classmethod
    def no_schema(cls) -> "FlowError":
        """The error for an object with no ``schema`` that is no 0.7 flow either."""
        return cls(
            [Problem("", "not a flow: it has no 'schema' (a flow file begins with \"schema\": 1)")],
            "not a flow",
        )

    @classmethod
    def not_text(cls) -> "FlowError":
        """The error for a file in another encoding, as some Windows programs write."""
        return cls([Problem("", "it is not text in UTF-8: save it as UTF-8")], "not a flow")

    @classmethod
    def too_deep(cls) -> "FlowError":
        """The error for a flow with more inside one another than can be followed."""
        return cls(
            [
                Problem(
                    "",
                    "too much of it is inside something else to be checked: a schema or a"
                    " condition nested too deep, or conversations that call one another too far",
                )
            ]
        )


class LegacyFlowError(FlowError):
    """A waldiez 0.7 (or older) file: recognised, and not read by this version."""

    def __init__(self, version: str | None) -> None:
        """The error for a 0.7 file, naming the ``version`` that wrote it when known."""
        written = "" if version is None else f" (written by waldiez {version})"
        super().__init__(
            [
                Problem(
                    "",
                    f"this is a waldiez 0.7 flow{written}; waldiez 0.8 reads the new"
                    " format only (files with a top-level 'schema'). Open it with"
                    " waldiez 0.7.x, or rebuild it in the 0.8 editor.",
                )
            ],
            "legacy flow",
        )


class UnsupportedSchemaError(FlowError):
    """A flow in a schema version this waldiez does not know."""

    def __init__(self, schema: object, supported: tuple[int, ...]) -> None:
        """The error for a ``schema`` value that is not one of ``supported``."""
        super().__init__(
            [Problem("/schema", f"schema {schema!r} is not one this waldiez reads {supported}")],
            "unsupported flow schema",
        )


def pointer(parts: Iterable[str | int]) -> str:
    """The JSON pointer of a path's ``parts``."""
    return "".join(f"/{str(p).replace('~', '~0').replace('/', '~1')}" for p in parts)


__all__ = [
    "FlowError",
    "LegacyFlowError",
    "Problem",
    "Severity",
    "UnsupportedSchemaError",
    "pointer",
]
