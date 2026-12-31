# SPDX-License-Identifier: Apache-2.0
"""An MCP server that starts and never answers (run as a script), noting its process id."""

import os
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    _ = Path(sys.argv[1]).write_text(str(os.getpid()), "utf-8")
    time.sleep(120)
