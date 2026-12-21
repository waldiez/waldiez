# SPDX-License-Identifier: Apache-2.0
"""The whole site in one folder: the guide, the API reference and the flow schema.

`build` renders into a temporary folder and puts it in place only when nothing
is wrong, so a broken build leaves the last good one. It replaces only a folder
it built itself (with `MARK` in it): anything else at that path is refused,
never deleted. `check` renders and keeps nothing: what CI runs.

The schema is served beside the pages, ``schema/flow/<n>.json`` for
``waldiez/flow/schema/flow-<n>.json``, which is where its ``$id`` says it is
once waldiez/docs mounts the branch's ``schema`` folder at ``/schema/``.
"""

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from string import Template

from scripts.walkthroughs.steps import FOLDER
from waldiez import __version__

from .api import Runner, Theme, build_python, build_react, run_command
from .pages import Nav, render_page

#: The checkout's root.
ROOT = Path(__file__).resolve().parents[2]
#: The file a built site holds, so that `build` knows it may replace the folder.
MARK = ".waldiez-docs"
#: Where each version of the flow schema is kept: ``flow-<n>.json``.
SCHEMA_GLOB = "flow-*.json"


class OutError(ValueError):
    """The folder to build into holds something else, which a build will not delete."""

    def __init__(self, out: Path) -> None:
        """The folder ``out``, refused."""
        super().__init__(
            f"{out} is not a site this builder wrote (no {MARK} in it): choose another --out,"
            " or remove it yourself"
        )


@dataclass(frozen=True)
class Sources:
    """What the site is built from."""

    #: The guide's pages, ``nav.toml`` and ``theme/``.
    docs: Path
    #: The Python package pdoc documents.
    package: str
    #: The React library TypeDoc documents (its folder, with ``typedoc.json``).
    library: Path
    #: The folder of the flow schema's versions.
    schemas: Path
    #: Shown in the top bar.
    version: str

    @classmethod
    def checkout(cls, root: Path = ROOT) -> "Sources":
        """The sources in the checkout at ``root``."""
        return cls(
            docs=root / "docs",
            package="waldiez",
            library=root / "frontend" / "react",
            schemas=root / "waldiez" / "flow" / "schema",
            version=__version__,
        )


@dataclass(frozen=True)
class Options:
    """How the site is built."""

    #: With the API reference; without it, the guide and the schema alone (quick).
    api: bool = True
    #: Runs TypeDoc; tests give a stand-in.
    run: Runner = run_command


def _redirect(target: str) -> str:
    return (
        f'<!DOCTYPE html>\n<meta http-equiv="refresh" content="0; url={target}">\n'
        f'<a href="{target}">{target}</a>\n'
    )


def _write(path: Path, text: str) -> None:
    """``text`` written with LF line endings, whatever the system writes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as out:
        _ = out.write(text)


def _guide(sources: Sources, nav: Nav, into: Path) -> list[str]:
    """The guide's pages into ``into``; what is wrong with them."""
    template = Template((sources.docs / "theme" / "page.html").read_text("utf-8"))
    problems: list[str] = []
    for page in nav.pages:
        source = sources.docs / page.source
        if not source.is_file():
            problems.append(f"{page.source}: nav.toml lists it, and docs/ has no such file")
            continue
        rendered = render_page(page, nav, template, sources.version, source.read_text("utf-8"))
        problems.extend(rendered.problems)
        _write(into / page.target, rendered.html)
        if source.name == "README.md":  # its folder's page: the folder's files beside it
            beside = (into / page.target).parent
            for kept in source.parent.iterdir():
                if kept.is_file() and kept != source:
                    _ = shutil.copyfile(kept, beside / kept.name)
            pictures = source.parent / FOLDER  # an example's walkthrough's, not its steps
            if pictures.is_dir():
                ignored = shutil.ignore_patterns("*.toml")
                _ = shutil.copytree(pictures, beside / FOLDER, ignore=ignored, dirs_exist_ok=True)
    for section in nav.sections:
        first = section.pages[0] if section.pages != () else None
        folder = into / first.folder if first is not None else into
        if first is not None and not (folder / "index.html").exists():
            _write(folder / "index.html", _redirect(first.target.rsplit("/", 1)[-1]))
    return problems


def _assets(sources: Sources, into: Path) -> None:
    """The stylesheet, the theme switch and the guide's files (``docs/assets``), in ``assets/``."""
    assets = into / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    _ = shutil.copyfile(sources.docs / "theme" / "site.css", assets / "site.css")
    _ = shutil.copyfile(sources.docs / "theme" / "theme.js", assets / "theme.js")
    own = sources.docs / "assets"
    if own.is_dir():
        _ = shutil.copytree(own, assets, dirs_exist_ok=True)


def _schemas(sources: Sources, into: Path) -> list[str]:
    """Each version of the flow schema, as ``schema/flow/<n>.json``."""
    found = sorted(sources.schemas.glob(SCHEMA_GLOB))
    if found == []:
        return [f"no flow schema in {sources.schemas} ({SCHEMA_GLOB})"]
    for schema in found:
        version = schema.stem.removeprefix("flow-")
        target = into / "schema" / "flow" / f"{version}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        _ = shutil.copyfile(schema, target)
    return []


def render(sources: Sources, into: Path, options: Options) -> list[str]:
    """The site written into ``into``, an empty folder; what is wrong with it."""
    nav = Nav.read(sources.docs / "nav.toml")
    problems = _guide(sources, nav, into)
    _assets(sources, into)
    problems += _schemas(sources, into)
    if options.api:
        theme = Theme(sources.docs / "theme")
        problems += build_python(sources.package, into / "api" / "python", into, theme)
        problems += build_react(sources.library, into / "api" / "react", into, theme, options.run)
    for link in nav.links:
        skipped = not options.api and link.href.startswith("api/")
        if not skipped and not (into / link.href).is_file():
            problems.append(f"nav.toml links to {link.href}, which the build did not write")
    _write(into / MARK, "Built by `python -m scripts.docs`: replaced by the next build.\n")
    return problems


def check(sources: Sources, options: Options) -> list[str]:
    """What is wrong with the site, built and thrown away; empty when nothing."""
    with tempfile.TemporaryDirectory(prefix="waldiez-docs-") as tmp:
        return render(sources, Path(tmp), options)


def build(sources: Sources, out: Path, options: Options) -> list[str]:
    """The site built into ``out`` when nothing is wrong with it; else what is, and ``out`` kept.

    Raises `OutError` when ``out`` holds something this builder did not write.
    """
    if out.exists() and not (out / MARK).is_file():
        raise OutError(out)
    with tempfile.TemporaryDirectory(prefix="waldiez-docs-") as tmp:
        built = Path(tmp) / "site"
        built.mkdir()
        problems = render(sources, built, options)
        if problems != []:
            return problems
        if out.exists():
            shutil.rmtree(out)
        _ = shutil.copytree(built, out)
    return []


__all__ = ["MARK", "ROOT", "Options", "OutError", "Sources", "build", "check", "render"]
