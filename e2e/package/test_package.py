# SPDX-License-Identifier: Apache-2.0
"""The packages in ``dist/``, as someone gets them: ``make package-check``.

The wheel is installed in an environment of its own, with the dependencies of
the day rather than those of ``uv.lock``, so a release of one of them that
breaks or clutters the command fails here first.
"""

import json
import os
import re
import subprocess
import tarfile
import venv
import zipfile
from collections.abc import Callable
from pathlib import Path
from urllib.request import urlopen

import pytest

from e2e.stack import FLOWS, ROOT, settings
from scripts.release import notes, npm_version
from waldiez import __version__

PYTHON = ROOT / "dist" / "python"
NPM = ROOT / "dist" / "npm"
#: The frontend's built files, which git does not hold and a wheel without them still installs.
BUILT = ("waldiez/edit/static/index.html", "waldiez/ext/panel.js", "waldiez/widget.js")
#: The notices of what those files hold of others' code, which its licences ask for.
NOTICES = (
    "waldiez/edit/static/licenses.txt",
    "waldiez/ext/panel.licenses.txt",
    "waldiez/widget.licenses.txt",
)
SCHEMA = "waldiez/flow/schema/"
#: The address of a file of the repository, at a branch or a tag.
IN_REPOSITORY = re.compile(
    r"https://(?:github\.com/waldiez/waldiez/(?:blob|tree)|raw\.githubusercontent\.com/waldiez/waldiez)"
    r"/(?P<at>[^/]+)/(?P<path>[^#?]*)(?:#(?P<heading>.+))?"
)


def only(folder: Path, pattern: str) -> Path:
    """The one file of ``folder`` that matches: another is a build left from before."""
    found = list(folder.glob(pattern))
    assert len(found) == 1, f"{pattern} in {folder}: {found}"
    return found[0]


@pytest.fixture(name="installed", scope="module")
def installed_commands(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The folder of the commands of an environment the wheel was just installed in."""
    folder = tmp_path_factory.mktemp("installed")
    venv.create(folder, with_pip=True)
    commands = folder / ("Scripts" if os.name == "nt" else "bin")
    wheel = only(PYTHON, "*.whl")
    pip = [str(commands / "python"), "-m", "pip", "install", "--quiet", f"{wheel}[llm]"]
    _ = subprocess.run(pip, check=True)
    return commands


def said(*command: str | Path, cwd: Path) -> tuple[str, str]:
    """What ``command`` wrote, and what it wrote to stderr."""
    env = settings(PYTHONUTF8="1")
    ran = subprocess.run(
        command, cwd=cwd, env=env, check=True, capture_output=True, encoding="utf-8", timeout=120
    )
    return ran.stdout, ran.stderr


def test_the_built_files_are_in_both() -> None:
    with zipfile.ZipFile(only(PYTHON, "*.whl")) as wheel:
        in_wheel = set(wheel.namelist())
    with tarfile.open(only(PYTHON, "*.tar.gz")) as sdist:
        in_sdist = {name.split("/", 1)[-1] for name in sdist.getnames()}
    for names in (in_wheel, in_sdist):
        assert {*BUILT, *NOTICES} - names == set()
        assert any(name.startswith(SCHEMA) for name in names)


def pypi_s_page() -> str:
    with zipfile.ZipFile(only(PYTHON, "*.whl")) as wheel:
        return wheel.read(f"waldiez-{__version__}.dist-info/METADATA").decode()


def npm_s_page() -> str:
    with tarfile.open(only(NPM, "*.tgz")) as package:
        readme = package.extractfile("package/README.md")
        assert readme is not None
        return readme.read().decode()


def release_s_page() -> str:
    return notes((ROOT / "CHANGELOG.md").read_text("utf-8"), __version__)


def broken(link: str) -> bool:
    """Whether ``link`` leads nowhere from a page that has no files beside it.

    One to a file of the repository is to the release's tag, where what is here will be: to
    a branch, it would be another version's by the time it is followed.
    """
    if not link.startswith("https://"):
        return True
    file = IN_REPOSITORY.match(link)
    if file is None:
        return False
    path = ROOT / file["path"]
    if file["at"] != f"v{__version__}" or not path.exists():
        return True
    return file["heading"] is not None and file["heading"] not in headings(path)


def headings(page: Path) -> set[str]:
    """What GitHub calls ``page``'s headings in an address."""
    titles = re.findall(r"^#+ (.+)$", page.read_text("utf-8"), re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", title).lower().replace(" ", "-") for title in titles}


@pytest.mark.parametrize("page", [pypi_s_page, npm_s_page, release_s_page])
def test_every_link_of_a_release_s_pages_leads_somewhere(page: Callable[[], str]) -> None:
    links = re.findall(
        r'(?:\]\(|src="|srcset="|^Project-URL: .*, )([^)"\s]+)', page(), re.MULTILINE
    )
    assert links != []
    assert [link for link in links if broken(link)] == []


@pytest.mark.parametrize("module", ["nodenext", "esnext"])
def test_the_library_s_types_are_found_by_every_way_of_resolving(
    module: str, tmp_path: Path
) -> None:
    modules = ROOT / "frontend" / "node_modules"
    package = tmp_path / "node_modules" / "@waldiez"
    package.mkdir(parents=True)
    with tarfile.open(only(NPM, "*.tgz")) as packed:
        packed.extractall(package, filter="data")
    _ = (package / "package").rename(package / "react")
    for name in ("@types", "react"):
        beside = modules if (modules / name).exists() else ROOT / "frontend/react/node_modules"
        (tmp_path / "node_modules" / name).symlink_to(beside / name)
    # Were a type not found, it would be `any`, which takes a number for a flow.
    _ = (tmp_path / "uses.mts").write_text(
        """import { Editor, parseFlowText, readJson } from "@waldiez/react";
import type { EditorProps, Flow } from "@waldiez/react";
const parsed = parseFlowText("{}");
export const flow: Flow | undefined = parsed.ok ? parsed.flow : undefined;
export const props: EditorProps = { doc: {} };
// @ts-expect-error
export const wrong: Flow = 1;
// @ts-expect-error
export const worse: number = Editor;
export const read: unknown = readJson("1");
""",
        "utf-8",
    )
    resolution = "nodenext" if module == "nodenext" else "bundler"
    options = ["--noEmit", "--strict", "--target", "es2022", "--jsx", "react-jsx", "--types", ""]
    tsc = [str(modules / ".bin" / "tsc"), *options, "--skipLibCheck"]
    ran = subprocess.run(
        [*tsc, "--module", module, "--moduleResolution", resolution, "uses.mts"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        encoding="utf-8",
    )
    assert ran.stdout == ""
    assert ran.returncode == 0


def test_the_command_runs_and_says_nothing_else(installed: Path, tmp_path: Path) -> None:
    assert said(installed / "waldiez", "--version", cwd=tmp_path) == (
        f"waldiez {__version__}\n",
        "",
    )
    run = ("run", FLOWS / "review.waldiez", "--llm", "fake", "-i", "hi")
    out, err = said(installed / "waldiez", *run, cwd=tmp_path)
    assert "done: success" in out
    assert "Warning" not in err


def test_the_editor_serves_its_page(installed: Path, tmp_path: Path) -> None:
    edit = [installed / "waldiez", "edit", "--no-browser"]
    with subprocess.Popen(edit, cwd=tmp_path, env=settings(), stdout=subprocess.PIPE) as server:
        assert server.stdout is not None
        try:
            address = server.stdout.readline().decode().split(" at ")[-1].strip()
            with urlopen(address, timeout=30) as answer:  # noqa: S310  # its own loopback
                page: bytes = answer.read()
        finally:
            server.terminate()
    assert b"<script" in page


def test_the_npm_package_is_the_same_release() -> None:
    with tarfile.open(only(NPM, "*.tgz")) as package:
        names = set(package.getnames())
        manifest = package.extractfile("package/package.json")
        assert manifest is not None
        about = json.load(manifest)
    wanted = {"LICENSE", "README.md", "dist/index.d.ts", "dist/waldiez.js"}
    assert {f"package/{name}" for name in wanted} - names == set()
    assert about["version"] == npm_version(__version__)
