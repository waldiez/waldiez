# SPDX-License-Identifier: Apache-2.0
"""The guide: Markdown pages, the sidebar that lists them, and the links between them.

The sidebar is ``docs/nav.toml``: sections of pages, then links to the rest of
the site (the API reference, the schema). A page is a Markdown file in
``docs/``, built into its section's folder; its title is its first heading.
Pages link to each other as ``name.md``, so the links also work where GitHub
shows the sources; the build points each at the page the site serves, and a
link to a page the sidebar does not list is a problem, not a broken link.
"""

import html
import posixpath
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from string import Template
from typing import cast

import markdown
from markdown.extensions.codehilite import CodeHiliteExtension

#: A link to a sibling page as the sources write it: ``name.md``, perhaps with a
#: ``#fragment``. A link with a scheme or a folder is left alone, and one in a
#: code block cannot match, its quotes being escaped there.
DOC_LINK = re.compile(r'href="([A-Za-z0-9_./-]+\.md)(#[^"]*)?"')
#: A screenshot's light image (``<name>-light.<ext>``, from docs/screenshots.py).
LIGHT_IMAGE = re.compile(r'<img alt="[^"]*" src="([^"]+)-light\.(\w+)" />')
#: A page's title: its first level-one heading.
TITLE = re.compile(r"^#\s+(.+)$", re.MULTILINE)


class NavError(ValueError):
    """``nav.toml`` does not say what the sidebar holds."""

    def __init__(self, path: Path, what: str) -> None:
        """What is wrong with the file at ``path``."""
        super().__init__(f"{path}: {what}")


@dataclass(frozen=True)
class Page:
    """A page of the guide: its sidebar label, its source, and its section's folder."""

    label: str
    #: The Markdown file, from ``docs/``: a page there, or a folder's ``README.md`` elsewhere
    #: (``../examples/reflection/README.md``), built as that folder's ``index.html``.
    source: str
    #: The folder it is built into, from the site's root; "" for the root.
    folder: str

    @property
    def target(self) -> str:
        """Where it is served, from the site's root: ``folder/name.html``.

        A README is its folder's page: ``folder/<its folder's name>/index.html``.
        """
        source = PurePosixPath(self.source)
        readme = source.name == "README.md"
        name = f"{source.parent.name}/index.html" if readme else f"{source.stem}.html"
        return f"{self.folder}/{name}" if self.folder != "" else name

    @property
    def root(self) -> str:
        """The site's root, from the page: as many ``../`` as it is deep."""
        return "../" * (self.target.count("/"))


@dataclass(frozen=True)
class Section:
    """A group of pages in the sidebar, under a label."""

    label: str
    pages: tuple[Page, ...]


@dataclass(frozen=True)
class Link:
    """A sidebar entry that is not a page: ``href`` from the site's root."""

    label: str
    href: str


@dataclass(frozen=True)
class Nav:
    """The sidebar: its sections, then its links."""

    sections: tuple[Section, ...]
    links: tuple[Link, ...]

    @property
    def pages(self) -> tuple[Page, ...]:
        """Every page, in the sidebar's order."""
        return tuple(page for section in self.sections for page in section.pages)

    @classmethod
    def read(cls, path: Path) -> "Nav":
        """The sidebar ``path`` describes; `NavError` when it does not."""
        data = cast("dict[str, object]", tomllib.loads(path.read_text("utf-8")))
        sections = tuple(_section(path, s) for s in _tables(path, data, "section"))
        links = tuple(
            Link(_text(path, t, "label"), _text(path, t, "href"))
            for t in _tables(path, data, "link")
        )
        nav = cls(sections, links)
        sources = [page.source for page in nav.pages]
        repeated = sorted({s for s in sources if sources.count(s) > 1})
        if repeated != []:
            raise NavError(path, f"listed twice: {', '.join(repeated)}")
        return nav

    def sidebar(self, current: Page) -> str:
        """The sidebar's HTML on ``current``'s page, which it marks."""
        lines: list[str] = []
        for section in self.sections:
            lines.append(f'    <p class="sidebar-label">{html.escape(section.label)}</p>')
            lines.append("    <ul>")
            for page in section.pages:
                here = ' aria-current="page"' if page == current else ""
                href = html.escape(current.root + page.target)
                lines.append(f'      <li><a href="{href}"{here}>{html.escape(page.label)}</a></li>')
            lines.append("    </ul>")
        if self.links != ():
            lines.append('    <p class="sidebar-label">Reference</p>')
            lines.append("    <ul>")
            for link in self.links:
                href = html.escape(current.root + link.href)
                lines.append(f'      <li><a href="{href}">{html.escape(link.label)}</a></li>')
            lines.append("    </ul>")
        return "\n".join(lines)


def _tables(path: Path, data: Mapping[str, object], key: str) -> list[Mapping[str, object]]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(
        isinstance(t, dict) for t in cast("list[object]", value)
    ):
        raise NavError(path, f"{key} is a list of tables ([[{key}]])")
    return cast("list[Mapping[str, object]]", value)


def _text(path: Path, table: Mapping[str, object], key: str) -> str:
    value = table.get(key)
    if not isinstance(value, str):
        raise NavError(path, f"an entry has no {key} (text)")
    return value


def _section(path: Path, table: Mapping[str, object]) -> Section:
    label, folder = _text(path, table, "label"), _text(path, table, "folder")
    pages = tuple(
        Page(_text(path, p, "label"), _text(path, p, "source"), folder.strip("/"))
        for p in _tables(path, table, "pages")
    )
    return Section(label, pages)


def render_markdown(text: str) -> str:
    """``text``'s HTML: tables, fenced code coloured by pygments, heading ids."""
    converter = markdown.Markdown(
        extensions=[
            "fenced_code",
            "tables",
            "toc",
            "admonition",
            "attr_list",
            CodeHiliteExtension(css_class="highlight", guess_lang=False),
        ]
    )
    return converter.convert(text)


def _from_docs(path: str) -> str:
    """``path`` (from ``docs/``) as one name for one file: ``../docs/a.md`` is ``a.md``'s."""
    return posixpath.normpath(posixpath.join("docs", path))


def with_dark_twins(body: str) -> str:
    """Each light screenshot in ``body`` as a picture showing its ``-dark`` twin in the dark.

    Each is a link to itself at full size, in a new tab: the one shown (``currentSrc``), or
    the light one where scripts are off.
    """

    def pair(found: re.Match[str]) -> str:
        light = f"{found.group(1)}-light.{found.group(2)}"
        dark = f"{found.group(1)}-dark.{found.group(2)}"
        return (
            f'<a class="shot" href="{light}" target="_blank" rel="noopener" '
            "onclick=\"this.href = this.querySelector('img').currentSrc\">"
            f'<picture><source srcset="{dark}" media="(prefers-color-scheme: dark)" />'
            f"{found.group(0)}</picture></a>"
        )

    return LIGHT_IMAGE.sub(pair, body)


def title_of(text: str) -> str | None:
    """A page's title, its first level-one heading; None without one."""
    found = TITLE.search(text)
    return None if found is None else found.group(1).strip()


@dataclass(frozen=True)
class Rendered:
    """A page built: its HTML, and what is wrong with it (empty when nothing)."""

    html: str
    problems: tuple[str, ...]


def render_page(page: Page, nav: Nav, template: Template, version: str, text: str) -> Rendered:
    """``page`` (its Markdown in ``text``) in ``template``, its links pointed at the site."""
    problems: list[str] = []
    title = title_of(text)
    if title is None:
        problems.append(f"{page.source}: no title (a first line '# ...')")
    built = {_from_docs(p.source): p for p in nav.pages}
    here = posixpath.dirname(page.source)

    def point(found: re.Match[str]) -> str:
        name, fragment = found.group(1), cast("str | None", found.group(2))
        target = built.get(_from_docs(posixpath.join(here, name)))
        if target is None:
            problems.append(f"{page.source}: links to {name}, which nav.toml does not list")
            return found.group(0)
        return f'href="{page.root}{target.target}{fragment if fragment is not None else ""}"'

    body = with_dark_twins(DOC_LINK.sub(point, render_markdown(text)))
    filled = template.substitute(
        title=html.escape(title if title is not None else page.label),
        root=page.root,
        version=html.escape(version),
        sidebar=nav.sidebar(page),
        body=body,
    )
    return Rendered(filled, tuple(problems))


__all__ = [
    "Link",
    "Nav",
    "NavError",
    "Page",
    "Rendered",
    "Section",
    "render_markdown",
    "render_page",
    "title_of",
    "with_dark_twins",
]
