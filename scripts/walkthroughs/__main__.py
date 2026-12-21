# SPDX-License-Identifier: Apache-2.0
"""``python -m scripts.walkthroughs``."""

import sys

from . import main

raise SystemExit(main(sys.argv[1:]))
