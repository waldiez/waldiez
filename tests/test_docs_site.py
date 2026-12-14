# SPDX-License-Identifier: Apache-2.0
"""The docs site: the API reference, the whole site built and checked, and the command.

TypeDoc is a stand-in here (it needs bun); ``make docs-check`` runs the real one.
"""

import re
import runpy
import shutil
import sys
import threading
import urllib.request
from collections.abc import Sequence
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pdoc.doc
import pytest

from scripts.docs.api import (
    Theme,
    build_python,
    build_react,
    point_at_root,
    public_modules,
    run_command,
)
from scripts.docs.cli import main, make_server
from scripts.docs.site import MARK, ROOT, Options, OutError, Sources, build, check

if TYPE_CHECKING:
    from http.client import HTTPResponse

THEME = ROOT / "docs" / "theme"


def typedoc(code: int = 0, said: str = "") -> tuple[list[list[str]], Options]:
    """A stand-in TypeDoc that writes one page linking to the root, or fails."""
    ran: list[list[str]] = []

    def run(command: Sequence[str], cwd: Path) -> tuple[int, str]:
        ran.append([*command, str(cwd)])
        if code == 0:
            out = Path(command[-1]).read_text("utf-8").split('"out": "')[1].split('"')[0]
            page = Path(out) / "index.html"
            page.parent.mkdir(parents=True)
            _ = page.write_text('<a href="@docs/index.html">Waldiez docs</a>', "utf-8")
        return code, said

    return ran, Options(run=run)


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """A small package for pdoc: one subpackage with ``__all__``, one without, a private module."""
    root = tmp_path / "pkg" / "tiny"
    (root / "named").mkdir(parents=True)
    (root / "open").mkdir()
    _ = (root / "__init__.py").write_text('"""Tiny."""\n__all__ = ["named"]\n', "utf-8")
    _ = (root / "_private.py").write_text('"""Hidden."""\n', "utf-8")
    _ = (root / "named" / "__init__.py").write_text('"""Named."""\n__all__ = []\n', "utf-8")
    _ = (root / "named" / "inner.py").write_text('"""Inner: see ``code``."""\n', "utf-8")
    _ = (root / "open" / "__init__.py").write_text('"""Open."""\n', "utf-8")
    _ = (root / "open" / "leaf.py").write_text('"""Leaf."""\n', "utf-8")
    monkeypatch.setattr(sys, "path", [str(tmp_path / "pkg"), *sys.path])
    for name in [n for n in sys.modules if n == "tiny" or n.startswith("tiny.")]:
        monkeypatch.delitem(sys.modules, name)  # another test's package of the same name
    pdoc.doc.Module.from_name.cache_clear()  # pdoc remembers that one by its name too
    return "tiny"


#: The small docs tree's sidebar: a page at the root, one in a section and a folder's README
#: in it (``demo/thing``), two links.
SMALL_NAV = """
[[section]]
label = "Top"
folder = ""
pages = [{ label = "Home", source = "index.md" }]

[[section]]
label = "Guide"
folder = "guide"
pages = [
    { label = "Runs", source = "runs.md" },
    { label = "Thing", source = "../demo/thing/README.md" },
]

[[link]]
label = "Python API"
href = "api/python/tiny.html"

[[link]]
label = "Schema"
href = "schema/flow/1.json"
"""


@pytest.fixture
def sources(tmp_path: Path, package: str) -> Sources:
    """A docs tree of two pages and a README, the real theme, a schema and the small package."""
    docs = tmp_path / "docs"
    _ = shutil.copytree(THEME, docs / "theme")
    (docs / "assets").mkdir()
    _ = (docs / "assets" / "logo.svg").write_text("<svg/>", "utf-8")
    _ = (docs / "nav.toml").write_text(SMALL_NAV, "utf-8")
    _ = (docs / "index.md").write_text("# Home\n\n[Runs](runs.md)\n", "utf-8")
    _ = (docs / "runs.md").write_text("# Runs\n", "utf-8")
    thing = tmp_path / "demo" / "thing"
    thing.mkdir(parents=True)
    _ = (thing / "README.md").write_text("# Thing\n\n[Runs](../../docs/runs.md)\n", "utf-8")
    _ = (thing / "thing.waldiez").write_text("{}", "utf-8")
    schemas = tmp_path / "schema"
    schemas.mkdir()
    _ = (schemas / "flow-1.json").write_text('{"$id": "1"}', "utf-8")
    return Sources(docs, package, tmp_path / "react", schemas, "9.9")


def test_each_public_module_is_given_once(package: str) -> None:
    # `named` has __all__ (its inner module is given on its own); `open` brings its leaf.
    # `tiny`'s __all__ brings `named`, whose empty one leaves `inner` to be given on its
    # own; `open` has none, so it brings its leaf.
    assert public_modules(package) == ["tiny", "tiny.named.inner", "tiny.open"]


def test_links_to_the_root_are_made_relative_to_each_page() -> None:
    assert point_at_root('<a href="@docs/index.html">', 2) == '<a href="../../index.html">'
    assert point_at_root('<a href="@docs/a.html">', 0) == '<a href="a.html">'
    assert point_at_root('<script src="@docs/assets/theme.js">', 1) == (
        '<script src="../assets/theme.js">'
    )


def test_a_command_says_its_code_and_output(tmp_path: Path) -> None:
    assert run_command([sys.executable, "-c", "print('hi')"], tmp_path) == (0, "hi\n")
    assert run_command(["no-such-command-here"], tmp_path) == (
        127,
        "no-such-command-here: not found",
    )


def test_pdoc_warnings_are_problems(tmp_path: Path, package: str) -> None:
    init = tmp_path / "pkg" / package / "__init__.py"
    _ = init.write_text('"""Tiny."""\n__all__ = ["named", "missing"]\n', "utf-8")
    problems = build_python(package, tmp_path / "site" / "api", tmp_path / "site", Theme(THEME))
    said = "Found 'missing' in tiny.__all__, but it does not resolve: Error importing tiny.missing"
    assert problems == [f"pdoc: {said}"]


def test_a_module_that_will_not_import_is_a_problem(tmp_path: Path, package: str) -> None:
    broken = tmp_path / "pkg" / package / "open" / "broken.py"
    _ = broken.write_text('"""Broken."""\nraise ValueError("no")\n', "utf-8")
    problems = build_python(package, tmp_path / "site" / "api", tmp_path / "site", Theme(THEME))
    assert problems == ["pdoc: Error importing tiny.open.broken (ValueError('no'))"]


def test_typedoc_is_given_the_libraries_own_options_and_the_theme(tmp_path: Path) -> None:
    ran, options = typedoc()
    site = tmp_path / "site"
    assert (
        build_react(tmp_path / "react", site / "api" / "react", site, Theme(THEME), options.run)
        == []
    )
    [command] = ran
    assert command[:4] == ["bun", "x", "typedoc", "--options"]
    assert command[-1] == str(tmp_path / "react")
    assert (site / "api" / "react" / "index.html").read_text("utf-8") == (
        '<a href="../../index.html">Waldiez docs</a>'
    )


def test_typedoc_that_fails_is_a_problem_with_its_output(tmp_path: Path) -> None:
    _, options = typedoc(2, "\n".join(f"line {n}" for n in range(30)))
    [problem] = build_react(tmp_path, tmp_path / "out", tmp_path, Theme(THEME), options.run)
    assert problem.startswith("typedoc exited (2):\nline 10\n")
    assert problem.endswith("line 29")


def test_the_site_is_built_with_the_guide_the_reference_and_the_schema(
    tmp_path: Path, sources: Sources
) -> None:
    _, options = typedoc()
    out = tmp_path / "site"
    assert build(sources, out, options) == []
    home = (out / "index.html").read_text("utf-8")
    assert '<span class="topbar-version">9.9</span>' in home
    assert 'href="guide/runs.html"' in home
    assert '<link rel="stylesheet" href="../assets/site.css"/>' in (
        out / "guide" / "runs.html"
    ).read_text("utf-8")
    assert 'url=runs.html"' in (out / "guide" / "index.html").read_text("utf-8")
    # A README is its folder's page, the folder's files beside it, its links from where it is.
    thing = (out / "guide" / "thing" / "index.html").read_text("utf-8")
    assert '<a href="../../guide/runs.html">Runs</a>' in thing
    assert (out / "guide" / "thing" / "thing.waldiez").read_text("utf-8") == "{}"
    assert not (out / "guide" / "thing" / "README.md").exists()
    assert (out / "assets" / "logo.svg").is_file()
    # The theme switch on each page, its script beside the stylesheet.
    assert '<select class="wz-theme" aria-label="Colour scheme">' in home
    assert '<script src="../assets/theme.js" defer></script>' in (
        out / "guide" / "runs.html"
    ).read_text("utf-8")
    assert (out / "assets" / "theme.js").is_file()
    assert (out / "schema" / "flow" / "1.json").read_text("utf-8") == '{"$id": "1"}'
    module = (out / "api" / "python" / "tiny" / "named" / "inner.html").read_text("utf-8")
    assert 'href="../../../../index.html"' in module
    assert "<code>code</code>" in module
    assert (out / MARK).is_file()


def test_a_build_replaces_its_own_last_build(tmp_path: Path, sources: Sources) -> None:
    out = tmp_path / "site"
    out.mkdir()
    _ = (out / MARK).write_text("", "utf-8")
    _ = (out / "stale.html").write_text("old", "utf-8")
    assert build(sources, out, Options(api=False)) == []
    assert not (out / "stale.html").exists()
    assert (out / "index.html").is_file()


def test_a_build_never_replaces_a_folder_it_did_not_write(tmp_path: Path, sources: Sources) -> None:
    out = tmp_path / "mine"
    out.mkdir()
    _ = (out / "notes.txt").write_text("keep", "utf-8")
    with pytest.raises(OutError, match=r"mine is not a site this builder wrote"):
        _ = build(sources, out, Options(api=False))
    assert (out / "notes.txt").read_text("utf-8") == "keep"


def test_a_build_with_problems_writes_nothing(tmp_path: Path, sources: Sources) -> None:
    (sources.docs / "runs.md").unlink()
    (sources.schemas / "flow-1.json").unlink()
    out = tmp_path / "site"
    problems = build(sources, out, Options(api=False))
    assert problems == [
        "runs.md: nav.toml lists it, and docs/ has no such file",
        f"no flow schema in {sources.schemas} (flow-*.json)",
        "nav.toml links to schema/flow/1.json, which the build did not write",
    ]
    assert not out.exists()


def test_a_check_builds_and_keeps_nothing(sources: Sources) -> None:
    _, options = typedoc()
    assert check(sources, options) == []
    _ = (sources.docs / "assets").rename(sources.docs / "moved")  # the guide needs none of its own
    _ = (sources.docs / "index.md").write_text("no title", "utf-8")
    assert check(sources, Options(api=False)) == ["index.md: no title (a first line '# ...')"]


def test_the_real_guide_builds_with_no_problems() -> None:
    assert check(Sources.checkout(), Options(api=False)) == []


def palette(path: Path) -> str:
    found = re.search(r"/\* palette:.*?/\* palette: end \*/", path.read_text("utf-8"), re.DOTALL)
    assert found is not None, path
    return found.group(0)


def test_the_three_stylesheets_share_one_palette() -> None:
    guide = palette(THEME / "site.css")
    assert palette(THEME / "pdoc" / "theme.css") == guide
    assert palette(THEME / "typedoc.css") == guide


def test_the_command_builds_checks_and_says_why_not(
    tmp_path: Path, sources: Sources, capsys: pytest.CaptureFixture[str]
) -> None:
    _, options = typedoc()
    out = tmp_path / "site"
    assert main(["--out", str(out)], sources, options) == 0
    assert capsys.readouterr().out == f"Built {out}\n"
    assert main(["--check", "--guide-only"], sources, options) == 0
    assert capsys.readouterr().out == "The docs build with no problems.\n"
    assert main(["--out", str(tmp_path / "docs")], sources, options) == 1
    assert "is not a site this builder wrote" in capsys.readouterr().err
    _ = (sources.docs / "runs.md").write_text("untitled", "utf-8")
    assert main(["--out", str(out)], sources, options) == 1
    assert (
        capsys.readouterr().err
        == "The docs have problems:\n  runs.md: no title (a first line '# ...')\n"
    )
    assert main(["--check"], sources, options) == 1


def test_the_command_serves_the_site_until_stopped(
    tmp_path: Path,
    sources: Sources,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    served: list[int] = []

    def stop(*_: object) -> None:
        served.append(1)
        raise KeyboardInterrupt

    monkeypatch.setattr(ThreadingHTTPServer, "serve_forever", stop)
    assert main(["--out", str(tmp_path / "site"), "--guide-only", "--serve", "0"], sources) == 0
    assert served == [1]
    assert capsys.readouterr().out.endswith("(Ctrl-C stops)\nStopped.\n")


def test_the_server_serves_the_folder_on_loopback(tmp_path: Path) -> None:
    _ = (tmp_path / "index.html").write_text("home", "utf-8")
    server = make_server(tmp_path, 0)
    host, port = server.server_address[:2]
    assert host == "127.0.0.1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with cast("HTTPResponse", urllib.request.urlopen(f"http://127.0.0.1:{port}/")) as answer:
            assert answer.read() == b"home"
    finally:
        server.shutdown()
        server.server_close()


def test_it_runs_as_a_module(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["scripts.docs", "--help"])
    with pytest.raises(SystemExit) as ended:
        _ = runpy.run_module("scripts.docs", run_name="__main__")
    assert ended.value.code == 0
    assert "Build the docs site" in capsys.readouterr().out
