# SPDX-License-Identifier: Apache-2.0
"""The export path: a flow as an agent class, and as an agent folder for wactorz.

- `bind`: `build`, a flow bound to a `FlowAgent` subclass, which an exported
  folder's module registers with wactorz.
- `folder`: `export`, a flow written out as that folder.
- `code_folder`: a flow as code of its own instead, which needs no waldiez: its `agents`
  and `flows`, with the routing of `ag2_graphs` or `wactorz_routes`, and `wactorz_agent`;
  ``_workflow`` is copied with it (`copied`), and imports nothing of waldiez.
- `errors`: why a flow is not exported.
- `texts`: what the folder's files say.
- `zipped`: `zipped`, the folder as one file, for a page to download.
"""

from .bind import build
from .errors import ExportError
from .folder import Exported, export
from .zipped import Zipped, zipped

__all__ = ["ExportError", "Exported", "Zipped", "build", "export", "zipped"]
