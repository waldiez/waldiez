# SPDX-License-Identifier: Apache-2.0
"""The folder `waldiez edit` opened: its flow files by name, and nothing outside it."""

import errno
import os
import sys
from pathlib import Path

import pytest

from waldiez.edit.files import (
    ANY_VERSION,
    ChangedError,
    DiskError,
    Folder,
    FolderError,
    NameTakenError,
    NoSuchFileError,
    version_of,
)


def test_it_lists_its_own_flow_files_only(tmp_path: Path) -> None:
    for name in ["b.waldiez", "a.waldiez", ".hidden.waldiez", "notes.txt"]:
        _ = (tmp_path / name).write_text("{}", "utf-8")
    (tmp_path / "dir.waldiez").mkdir()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    _ = (outside / "x.waldiez").write_text("{}", "utf-8")
    (tmp_path / "away.waldiez").symlink_to(outside / "x.waldiez")
    (tmp_path / "here.waldiez").symlink_to(tmp_path / "a.waldiez")
    assert Folder(tmp_path).names() == ["a.waldiez", "b.waldiez", "here.waldiez"]


@pytest.mark.parametrize(
    "name", ["../x.waldiez", "sub/x.waldiez", ".x.waldiez", "x.json", "x\n.waldiez", ".waldiez"]
)
def test_a_name_that_is_not_a_flow_files_in_the_folder_is_refused(
    tmp_path: Path, name: str
) -> None:
    with pytest.raises(FolderError, match=r"is not a \.waldiez file's name in this folder"):
        _ = Folder(tmp_path).read(name)


def test_a_link_out_of_the_folder_is_refused(tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    inside = tmp_path / "inside"
    inside.mkdir()
    (inside / "away.waldiez").symlink_to(outside / "x.waldiez")
    with pytest.raises(FolderError, match="leads out of this folder"):
        Folder(inside).write("away.waldiez", "{}")
    assert not (outside / "x.waldiez").exists()


def test_a_file_is_read_and_written_whole(tmp_path: Path) -> None:
    folder = Folder(tmp_path)
    folder.write("a.waldiez", '{"id": "a"}')
    assert folder.read("a.waldiez") == '{"id": "a"}'
    folder.write("a.waldiez", '{"id": "b"}')
    assert folder.read("a.waldiez") == '{"id": "b"}'
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.waldiez"]


def test_a_missing_file_is_said(tmp_path: Path) -> None:
    with pytest.raises(NoSuchFileError, match=r"there is no 'a\.waldiez' in this folder"):
        _ = Folder(tmp_path).read("a.waldiez")


def test_text_that_is_not_json_is_not_written(tmp_path: Path) -> None:
    folder = Folder(tmp_path)
    folder.write("a.waldiez", "{}")
    for text in ["{", '{"x": NaN}']:
        with pytest.raises(FolderError, match="the text is not JSON"):
            folder.write("a.waldiez", text)
    assert folder.read("a.waldiez") == "{}"


def test_a_new_file_never_replaces_one(tmp_path: Path) -> None:
    folder = Folder(tmp_path)
    folder.write("a.waldiez", "{}", new=True)
    with pytest.raises(NameTakenError, match=r"'a\.waldiez' is already in this folder"):
        folder.write("a.waldiez", "[]", new=True)
    assert folder.read("a.waldiez") == "{}"


def test_a_name_taken_while_writing_is_not_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = Folder(tmp_path)
    real = os.link

    def racing(source: str, target: Path) -> None:
        _ = target.write_text("theirs", "utf-8")
        real(source, target)

    monkeypatch.setattr(os, "link", racing)
    with pytest.raises(NameTakenError):
        folder.write("a.waldiez", "{}", new=True)
    assert folder.read("a.waldiez") == "theirs"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.waldiez"]


GROUP_READS = 0o640


@pytest.mark.skipif(sys.platform == "win32", reason="Windows itself opens a device")
def test_a_name_windows_reads_otherwise_is_refused_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = Folder(tmp_path)
    names = ("CON.waldiez", "a:b.waldiez", "lpt1.old.waldiez", "what?.waldiez")
    monkeypatch.setattr(sys, "platform", "linux")
    assert [folder.path(name).name for name in names] == [*names]
    monkeypatch.setattr(sys, "platform", "win32")
    for name in names:
        with pytest.raises(FolderError, match="file's name in this folder"):
            _ = folder.path(name)
    assert folder.path("console.waldiez").name == "console.waldiez"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows files have no such modes")
def test_a_file_keeps_its_permissions_and_a_new_one_gets_a_new_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = Folder(tmp_path)
    shared = tmp_path / "shared.waldiez"
    _ = shared.write_text("{}")
    shared.chmod(GROUP_READS)
    folder.write("shared.waldiez", '{"id": "s"}')
    assert shared.stat().st_mode & 0o777 == GROUP_READS
    monkeypatch.setattr("waldiez.edit.files._UMASK", 0o027)
    folder.write("new.waldiez", "{}", new=True)
    assert (tmp_path / "new.waldiez").stat().st_mode & 0o777 == GROUP_READS


def test_a_link_in_the_folder_stays_one_and_its_file_is_written(tmp_path: Path) -> None:
    folder = Folder(tmp_path)
    _ = (tmp_path / "real.waldiez").write_text("{}")
    (tmp_path / "alias.waldiez").symlink_to("real.waldiez")
    folder.write("alias.waldiez", '{"id": "a"}')
    assert (tmp_path / "alias.waldiez").is_symlink()
    assert folder.read("real.waldiez") == '{"id": "a"}'


def test_a_write_over_a_version_is_refused_once_the_file_changed(tmp_path: Path) -> None:
    folder = Folder(tmp_path)
    folder.write("a.waldiez", '{"id": "a"}')
    read = version_of(folder.read("a.waldiez").encode())
    folder.write("a.waldiez", '{"id": "b"}', over=read)
    _ = (tmp_path / "a.waldiez").write_text('{"id": "elsewhere"}')
    with pytest.raises(ChangedError, match=r"a\.waldiez was changed outside this page"):
        folder.write("a.waldiez", '{"id": "c"}', over=version_of(b'{"id": "b"}'))
    assert folder.read("a.waldiez") == '{"id": "elsewhere"}'
    folder.write("a.waldiez", '{"id": "c"}', over=ANY_VERSION)
    assert folder.read("a.waldiez") == '{"id": "c"}'
    (tmp_path / "a.waldiez").unlink()
    with pytest.raises(ChangedError):
        folder.write("a.waldiez", "{}", over=read)


def test_a_file_is_read_as_it_is_its_version_of_its_bytes(tmp_path: Path) -> None:
    _ = (tmp_path / "a.waldiez").write_bytes(b'{\r\n"id": "a"}')
    assert Folder(tmp_path).read("a.waldiez") == '{\r\n"id": "a"}'


def test_a_file_is_written_as_its_version_says_whatever_the_system_ends_lines_with(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = os.fdopen

    def windows(handle: int, mode: str, encoding: str | None = None) -> object:
        """As a file opened for text is on Windows, where a line ends in two characters."""
        if "b" in mode:
            return real(handle, mode)
        return real(handle, mode, encoding=encoding, newline="\r\n")

    monkeypatch.setattr(os, "fdopen", windows)
    folder = Folder(tmp_path)
    text = '{\n  "id": "a"\n}\n'
    folder.write("a.waldiez", text)
    folder.write("a.waldiez", text, over=version_of(text.encode()))  # not "changed elsewhere"
    assert (tmp_path / "a.waldiez").read_bytes() == text.encode()


def _no_links(_source: object, _target: object) -> None:
    raise PermissionError(errno.EPERM, "Operation not permitted")


def test_a_new_file_is_saved_on_a_disk_with_no_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "link", _no_links)
    folder = Folder(tmp_path)
    folder.write("a.waldiez", "{}", new=True)
    assert folder.read("a.waldiez") == "{}"
    with pytest.raises(NameTakenError):
        folder.write("a.waldiez", "[]", new=True)
    assert [p.name for p in tmp_path.iterdir()] == ["a.waldiez"]


def test_what_the_system_says_no_to_is_said_and_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = Folder(tmp_path)
    folder.write("a.waldiez", "{}")

    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "link", _no_links)
    monkeypatch.setattr(Path, "replace", full)
    with pytest.raises(DiskError, match=r"^b\.waldiez: No space left on device$"):
        folder.write("b.waldiez", "{}", new=True)
    monkeypatch.setattr(Path, "read_bytes", full)
    with pytest.raises(DiskError, match=r"^a\.waldiez: No space left on device$"):
        _ = folder.read("a.waldiez")
    assert [p.name for p in tmp_path.iterdir()] == ["a.waldiez"]
    assert str(FolderError.failed("a", OSError("odd"))) == "a: odd"
