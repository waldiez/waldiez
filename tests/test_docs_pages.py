# SPDX-License-Identifier: Apache-2.0
"""The guide's pages: the sidebar nav.toml describes, and pages rendered into the template."""

import re
from pathlib import Path
from string import Template

import pytest

from scripts.docs.pages import Link, Nav, NavError, Page, Section, render_page, title_of

TEMPLATE = Template(
    "<title>$title</title><v>$version</v><nav>$sidebar</nav><main>$body</main>@$root"
)

NAV = """
[[section]]
label = "Waldiez"
folder = ""
pages = [{ label = "Overview", source = "index.md" }]

[[section]]
label = "Guide"
folder = "/guide/"
pages = [
    { label = "Flows", source = "flows.md" },
    { label = "Runs & steps", source = "runs.md" },
]

[[link]]
label = "Python API"
href = "api/python/waldiez.html"
"""


def nav(tmp_path: Path, text: str = NAV) -> Nav:
    path = tmp_path / "nav.toml"
    _ = path.write_text(text, "utf-8")
    return Nav.read(path)


def test_the_sidebar_is_read_in_order(tmp_path: Path) -> None:
    read = nav(tmp_path)
    assert read.sections == (
        Section("Waldiez", (Page("Overview", "index.md", ""),)),
        Section(
            "Guide", (Page("Flows", "flows.md", "guide"), Page("Runs & steps", "runs.md", "guide"))
        ),
    )
    assert read.links == (Link("Python API", "api/python/waldiez.html"),)
    assert [p.target for p in read.pages] == ["index.html", "guide/flows.html", "guide/runs.html"]
    assert [p.root for p in read.pages] == ["", "../", "../"]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("section = 1", "section is a list of tables"),
        ('[[section]]\nlabel = "A"\nfolder = ""\npages = [1]', "pages is a list of tables"),
        ('[[section]]\nfolder = ""', "an entry has no label"),
        ('[[link]]\nlabel = "A"', "an entry has no href"),
        (
            (
                '[[section]]\nlabel = "A"\nfolder = ""\n'
                'pages = [{ label = "x", source = "a.md" }]\n'
                '[[section]]\nlabel = "B"\nfolder = "b"\n'
                'pages = [{ label = "y", source = "a.md" }]'
            ),
            "listed twice: a.md",
        ),
    ],
)
def test_a_sidebar_that_says_nothing_clear_is_refused(tmp_path: Path, text: str, said: str) -> None:
    with pytest.raises(NavError, match=re.escape(said)):
        _ = nav(tmp_path, text)


def test_the_sidebar_marks_the_page_it_is_on(tmp_path: Path) -> None:
    read = nav(tmp_path)
    flows = read.pages[1]
    html = read.sidebar(flows)
    assert '<a href="../index.html">Overview</a>' in html
    assert '<a href="../guide/flows.html" aria-current="page">Flows</a>' in html
    assert "Runs &amp; steps" in html
    assert '<p class="sidebar-label">Reference</p>' in html
    assert '<a href="../api/python/waldiez.html">Python API</a>' in html
    assert "Reference" not in nav(tmp_path, NAV.split("[[link]]", 1)[0]).sidebar(flows)


def test_a_page_is_rendered_with_its_links_pointed_at_the_site(tmp_path: Path) -> None:
    read = nav(tmp_path)
    text = "# Flows & runs\n\nSee [runs](runs.md#steps), [home](index.md) and [x](https://x.org/a.md).\n"
    rendered = render_page(read.pages[1], read, TEMPLATE, "0.8 <a>", text)
    assert rendered.problems == ()
    assert "<title>Flows &amp; runs</title><v>0.8 &lt;a&gt;</v>" in rendered.html
    assert 'href="../guide/runs.html#steps"' in rendered.html
    assert 'href="../index.html"' in rendered.html
    assert 'href="https://x.org/a.md"' in rendered.html
    assert rendered.html.endswith("@../")


def test_a_page_without_a_title_or_with_a_link_nowhere_says_so(tmp_path: Path) -> None:
    read = nav(tmp_path)
    rendered = render_page(read.pages[0], read, TEMPLATE, "0.8", "No title.\n\n[gone](gone.md)\n")
    assert rendered.problems == (
        "index.md: no title (a first line '# ...')",
        "index.md: links to gone.md, which nav.toml does not list",
    )
    assert "<title>Overview</title>" in rendered.html  # the sidebar's label stands in
    assert 'href="gone.md"' in rendered.html


def test_code_is_coloured_and_headings_get_ids() -> None:
    read_title = title_of("intro\n#   Spaced title  \n")
    assert read_title == "Spaced title"
    assert title_of("## not one") is None
    html = render_page(
        Page("A", "a.md", ""),
        Nav((Section("S", (Page("A", "a.md", ""),)),), ()),
        Template("$body"),
        "0",
        "# A\n\n## Two words\n\n```python\nx = 1\n```\n",
    ).html
    assert 'id="two-words"' in html
    assert '<div class="highlight">' in html


def test_a_light_screenshot_is_shown_with_its_dark_twin_in_the_dark_and_opens_full_size() -> None:
    html = render_page(
        Page("A", "a.md", ""),
        Nav((Section("S", (Page("A", "a.md", ""),)),), ()),
        Template("$body"),
        "0",
        "# A\n\n![The editor](assets/editor/open-light.webp)\n\n![A diagram](assets/chat.svg)\n",
    ).html
    assert (
        '<a class="shot" href="assets/editor/open-light.webp" target="_blank" rel="noopener" '
        "onclick=\"this.href = this.querySelector('img').currentSrc\">"
        '<picture><source srcset="assets/editor/open-dark.webp" '
        'media="(prefers-color-scheme: dark)" />'
        '<img alt="The editor" src="assets/editor/open-light.webp" /></picture></a>'
    ) in html
    assert '<p><img alt="A diagram" src="assets/chat.svg" /></p>' in html  # one image, as it is
