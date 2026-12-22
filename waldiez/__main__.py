# SPDX-License-Identifier: Apache-2.0
"""``python -m waldiez``: the ``waldiez`` command, by the interpreter it is installed for.

For a program that knows the interpreter and not where its scripts are, as VS Code does. Such a
program gives Python ``-P`` too, or the folder it starts in comes first on the import path, and
a ``json.py`` there would be taken for Python's own.
"""

from waldiez.command import main

if __name__ == "__main__":
    main()
