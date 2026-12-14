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
from pathlib import Path
from urllib.request import urlopen

import pytest

from e2e.stack import FLOWS, ROOT, settings
from scripts.release import npm_version
from waldiez import __version__

PYTHON = ROOT / "dist" / "python"
NPM = ROOT / "dist" / "npm"
#: The frontend's built files, which git does not hold and a wheel without them still installs.
BUILT = ("waldiez/edit/static/index.html", "waldiez/ext/panel.js", "waldiez/widget.js")
SCHEMA = "waldiez/flow/schema/"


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
        assert set(BUILT) - names == set()
        assert any(name.startswith(SCHEMA) for name in names)


def test_pypi_s_page_has_no_link_to_a_file_beside_it() -> None:
    with zipfile.ZipFile(only(PYTHON, "*.whl")) as wheel:
        page = wheel.read(f"waldiez-{__version__}.dist-info/METADATA").decode()
    links = re.findall(r'(?:\]\(|src="|srcset=")([^)"\s]+)', page)
    assert links != []
    assert [link for link in links if not link.startswith(("https://", "#"))] == []
    assert f"/v{__version__}/docs/assets/" in page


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
