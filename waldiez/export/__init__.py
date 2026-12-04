# SPDX-License-Identifier: Apache-2.0
"""The export path: a flow as an agent class, and as an agent folder for wactorz.

- `bind`: `build`, a flow bound to a `FlowAgent` subclass, which an exported
  folder's module registers with wactorz.
- `folder`: `export`, a flow written out as that folder.
- `texts`: what the folder's files say.
"""

from .bind import build
from .folder import Exported, ExportError, export

__all__ = ["ExportError", "Exported", "build", "export"]
