# SPDX-License-Identifier: Apache-2.0
"""The API reference: the Python package with pdoc, the React library with TypeDoc.

Both are themed as the guide (``docs/theme``) and link back to it. Neither makes
a link relative to the page it lands on, so their templates write `DOCS_ROOT`
for the site's root and `point_at_root` replaces it with the right ``../`` in
each page. A warning from either is a problem of the build: a docstring pdoc
cannot read, a type TypeDoc cannot link (its ``treatWarningsAsErrors``).
"""

import json
import pkgutil
import subprocess
import tempfile
import warnings
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path

import pdoc
import pdoc.extract
import pdoc.render

#: What the themes write where a link needs the site's root.
DOCS_ROOT = "@docs/"
#: How much of a failed TypeDoc run's output a problem shows.
OUTPUT_TAIL_LINES = 20

#: Runs a command in a folder; its exit code and what it printed.
Runner = Callable[[Sequence[str], Path], tuple[int, str]]


def run_command(command: Sequence[str], cwd: Path) -> tuple[int, str]:
    """``command`` run in ``cwd``: its exit code and its output, stdout and stderr together."""
    try:
        done = subprocess.run(  # noqa: S603  # the builder's own command, no shell
            list(command),
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return 127, f"{command[0]}: not found"
    return done.returncode, done.stdout + done.stderr


def point_at_root(text: str, depth: int) -> str:
    """``text``'s links and scripts at the site's root, from a page ``depth`` folders down."""
    up = "../" * depth
    return text.replace(f'href="{DOCS_ROOT}', f'href="{up}').replace(
        f'src="{DOCS_ROOT}', f'src="{up}'
    )


def point_pages_at_root(folder: Path, site: Path) -> None:
    """`point_at_root` in every page under ``folder``, as deep as each is in ``site``."""
    for page in folder.rglob("*.html"):
        text = page.read_text("utf-8")
        if DOCS_ROOT in text:
            depth = len(page.parent.relative_to(site).parts)
            _ = page.write_text(point_at_root(text, depth), "utf-8")


def public_modules(package: str) -> list[str]:
    """The modules pdoc is given for ``package``: each public one, once.

    A package that declares ``__all__`` documents only the submodules it names,
    and one that does not documents all of its own, so each module is given only
    when none given before already brings it. A module with a private part
    (``_version``) is left out.
    """
    root = import_module(package)
    names = [package]
    names += [
        found.name
        for found in pkgutil.walk_packages(root.__path__, f"{package}.")
        if not any(part.startswith("_") for part in found.name.split("."))
    ]
    given: list[str] = []
    covered: set[str] = set()
    for name in names:
        if name not in covered:
            given.append(name)
            covered.update(pdoc.extract.walk_specs([name]))
    return given


@dataclass(frozen=True)
class Theme:
    """Where the API reference's look is: the theme folder (``docs/theme``)."""

    folder: Path

    @property
    def pdoc(self) -> Path:
        """The templates and stylesheets pdoc reads."""
        return self.folder / "pdoc"

    @property
    def typedoc(self) -> Path:
        """TypeDoc's stylesheet."""
        return self.folder / "typedoc.css"


def build_python(package: str, out: Path, site: Path, theme: Theme) -> list[str]:
    """``package``'s reference with pdoc into ``out``; its warnings, as problems.

    A module that cannot be imported stops pdoc: that is a problem too, with why.
    """
    pdoc.render.configure(
        docformat="restructuredtext",
        template_directory=theme.pdoc,
        footer_text="Waldiez",
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            pdoc.pdoc(*public_modules(package), output_directory=out)
        except RuntimeError as failed:  # pdoc's "Error importing <module>"
            return [f"pdoc: {failed} ({failed.__cause__!r})"]
    point_pages_at_root(out, site)
    return [f"pdoc: {warning.message}" for warning in caught]


def build_react(
    library: Path, out: Path, site: Path, theme: Theme, run: Runner = run_command
) -> list[str]:
    """The library in ``library`` with TypeDoc into ``out``; why not, as problems.

    Its own ``typedoc.json`` is extended with where to write, the theme and a link
    back to the guide.
    """
    options = {
        "extends": [str(library / "typedoc.json")],
        "out": str(out),
        "customCss": str(theme.typedoc),
        "navigationLinks": {"Waldiez docs": f"{DOCS_ROOT}index.html"},
    }
    with tempfile.TemporaryDirectory(prefix="waldiez-typedoc-") as tmp:
        given = Path(tmp) / "typedoc.json"
        _ = given.write_text(json.dumps(options), "utf-8")
        code, said = run(["bun", "x", "typedoc", "--options", str(given)], library)
    if code != 0:
        tail = "\n".join(said.splitlines()[-OUTPUT_TAIL_LINES:])
        return [f"typedoc exited ({code}):\n{tail}"]
    point_pages_at_root(out, site)
    return []


__all__ = [
    "DOCS_ROOT",
    "Runner",
    "Theme",
    "build_python",
    "build_react",
    "point_at_root",
    "point_pages_at_root",
    "public_modules",
    "run_command",
]
