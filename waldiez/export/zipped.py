# SPDX-License-Identifier: Apache-2.0
"""A flow's agent folder as one file: what an editor's page downloads (`zipped`)."""

import base64
import io
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from waldiez.flow import load
from waldiez.flow.model import JsonObject

from .folder import export


@dataclass(frozen=True)
class Zipped:
    """An exported folder, zipped: the file's name, its bytes, and what the exporter had to say."""

    file: str
    content: bytes
    warnings: list[str]

    def to_json(self) -> JsonObject:
        """What a page is answered: the bytes in base64 (``zip``), and the rest as it is."""
        return {
            "file": self.file,
            "zip": base64.b64encode(self.content).decode("ascii"),
            "warnings": [*self.warnings],
        }


def zipped(document: JsonObject, *, origin: Path) -> Zipped:
    """The folder `export` makes of ``document``, zipped under the agent's name.

    Its module tools are copied from ``origin``. Raises what `export` does;
    nothing is left on disk either way.
    """
    agent = load(document).flow.agent.name
    with tempfile.TemporaryDirectory(prefix="waldiez-export-") as tmp:
        root = Path(tmp)
        exported = export(document, root / "agent", origin=origin, agent=True)
        held = io.BytesIO()
        with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(exported.folder.rglob("*")):
                if path.is_file():
                    inside = path.relative_to(exported.folder).as_posix()
                    archive.write(path, f"{agent}/{inside}")
    return Zipped(f"{agent}.zip", held.getvalue(), exported.warnings)


__all__ = ["Zipped", "zipped"]
