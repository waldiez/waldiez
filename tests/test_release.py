# SPDX-License-Identifier: Apache-2.0
"""The release script (`scripts.release`): one version everywhere, and its notes."""

import io
import re
import runpy
import sys

import pytest

from scripts.release import ROOT, channel, main, notes, npm_version, problems, section
from waldiez import __version__

CHANGELOG = """# Changelog

## [Unreleased]

### Added

- What comes next, in [the guide](docs/next.md).

## [0.8.0] - 2027-02-01

Done.

## [0.8.0rc1]

See [the guide](docs/flows.md), [above](#top) and [npm](https://npmjs.com).

### Fixed

- A thing.

[Unreleased]: https://github.com/waldiez/waldiez/compare/v0.8.0...dev
[0.8.0]: https://github.com/waldiez/waldiez/compare/v0.8.0rc1...v0.8.0
"""


@pytest.mark.parametrize(
    ("version", "npm"),
    [
        ("0.8.0", "0.8.0"),
        ("0.8.0a0", "0.8.0-alpha.0"),
        ("1.2.3b4", "1.2.3-beta.4"),
        ("0.8.0rc12", "0.8.0-rc.12"),
    ],
)
def test_npm_writes_the_version_its_own_way(version: str, npm: str) -> None:
    assert npm_version(version) == npm


def test_a_version_npm_has_no_way_to_write_is_refused() -> None:
    with pytest.raises(ValueError, match=r"0\.8\.0\.dev1: not a version like"):
        _ = npm_version("0.8.0.dev1")


@pytest.mark.parametrize(
    ("version", "under"),
    [
        ("0.9.0", "latest"),
        ("0.9.1", "latest"),
        ("0.10.0", "latest"),
        ("0.8.5", "release-0.8"),
        ("0.9.1rc1", "next"),
        ("0.8.5a1", "next"),
    ],
)
def test_only_the_newest_full_release_is_npm_s_latest(version: str, under: str) -> None:
    tags = ["v0.7.1\n", "v0.8.4", "v0.9.0", "v0.10.0a1", "v1", "nightly"]
    assert channel(version, tags) == under


def test_the_channel_of_this_checkout_is_printed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("v0.7.1\n"))
    assert main(["--channel"]) == 0
    assert capsys.readouterr().out.strip() == channel(__version__, ["v0.7.1"])


def test_a_release_is_built_with_the_image_s_uv() -> None:
    workflow = (ROOT / ".github" / "workflows" / "publish.yaml").read_text("utf-8")
    pinned = re.search(r"astral-sh/uv:([\d.]+)@", (ROOT / "Containerfile").read_text("utf-8"))
    assert pinned is not None
    assert f'version: "{pinned.group(1)}"' in workflow


def test_a_section_goes_up_to_the_next_version_or_the_links_at_the_end() -> None:
    assert section(CHANGELOG, "0.8.0") == ("2027-02-01", "Done.")
    about = section(CHANGELOG, "0.8.0rc1")
    assert about is not None
    assert about[0] is None
    assert about[1].endswith("- A thing.")
    assert section(CHANGELOG, "0.8") is None
    assert section("## [0.9.0] - 2027-03-01\n", "0.9.0") == ("2027-03-01", "")


def test_a_release_that_fits() -> None:
    assert problems("v0.8.0", "0.8.0", "0.8.0", CHANGELOG) == []


def test_what_does_not_fit_is_said() -> None:
    assert problems("v0.8.1", "0.8.0rc1", "0.8.0", CHANGELOG) == [
        "the tag is v0.8.1, and waldiez/_version.py says 0.8.0rc1",
        "package.json says 0.8.0: it should be 0.8.0-rc.1",
        "CHANGELOG.md gives 0.8.0rc1 no date, as in '## [0.8.0rc1] - 2027-01-31'",
        (
            "CHANGELOG.md ends with no link for [0.8.0rc1], as in "
            "'[0.8.0rc1]: https://github.com/waldiez/waldiez/releases/tag/v0.8.0rc1'"
        ),
    ]
    assert problems("v0.9.0", "0.9.0", "0.9.0", CHANGELOG) == [
        "CHANGELOG.md has no section '## [0.9.0] - <date>': name [Unreleased] so",
        (
            "CHANGELOG.md ends with no link for [0.9.0], as in "
            "'[0.9.0]: https://github.com/waldiez/waldiez/releases/tag/v0.9.0'"
        ),
    ]
    assert problems("v0.8.0", "0.8.0", "0.8.0", "## [0.8.0] - soon\n\n[0.8.0]: x") == [
        "CHANGELOG.md gives 0.8.0 no date, as in '## [0.8.0] - 2027-01-31'"
    ]
    assert problems(None, "0.9.0", "0.9.0", "# Changelog\n") == [
        "CHANGELOG.md has no section '## [Unreleased]' nor '## [0.9.0]'"
    ]


def test_a_rehearsal_needs_no_date_nor_a_section_of_its_own() -> None:
    assert problems(None, "0.8.0rc1", "0.8.0-rc.1", CHANGELOG) == []
    assert problems(None, "0.9.0", "0.9.0", CHANGELOG) == []  # Unreleased's


def test_the_notes_link_to_the_files_at_the_tag() -> None:
    text = notes(CHANGELOG, "0.8.0rc1")
    assert "(https://github.com/waldiez/waldiez/blob/v0.8.0rc1/docs/flows.md)" in text
    assert "[above](#top) and [npm](https://npmjs.com)" in text
    assert "[0.8.0]:" not in notes(CHANGELOG, "0.8.0")
    unreleased = notes(CHANGELOG, "0.9.0")  # no section yet: Unreleased's, links at its tag
    assert "(https://github.com/waldiez/waldiez/blob/v0.9.0/docs/next.md)" in unreleased
    assert notes("# Changelog\n", "0.9.0") == ""


def test_this_checkout_could_be_released(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert capsys.readouterr().out.strip() != ""


def test_another_release_s_tag_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["v0.0.1"]) == 1
    said = capsys.readouterr()
    assert said.out == ""
    assert f"the tag is v0.0.1, and waldiez/_version.py says {__version__}" in said.err


def test_it_runs_as_a_script(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["release", "v0.0.1"])
    monkeypatch.delitem(sys.modules, "scripts.release")
    with pytest.raises(SystemExit) as ended:
        _ = runpy.run_module("scripts.release", run_name="__main__")
    assert ended.value.code == 1
