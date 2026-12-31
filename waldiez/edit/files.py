# SPDX-License-Identifier: Apache-2.0
"""The folder ``waldiez edit`` opened: its flow files, read and written by name.

A name is a file's own name, ending in ``.waldiez``, directly in the folder:
no folder part, nothing hidden, and never a link that leads out of it. A file
is written whole or not at all (written beside it, then moved over it), and
only as JSON text (strict: no ``NaN``), so a request can neither reach a file elsewhere nor leave a
half-written flow.

Each text has a version (`version_of`), which a write can be made over: a file
changed since its version was read is not written over.
"""

import hashlib
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

from waldiez.flow.values import strict_json

#: The version a write over whatever is there names (HTTP's ``If-Match: *``).
ANY_VERSION = "*"

#: A flow file's name: not hidden, no folder part, ending in ``.waldiez``.
NAME = re.compile(r"^(?![.])[^/\\\x00-\x1f]{1,200}\.waldiez$")
#: What Windows takes for something else than a file of that name: a device, a file's stream.
NOT_ON_WINDOWS = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)[ .]|[:*?\"<>|]", re.IGNORECASE)


class FolderError(ValueError):
    """A request the folder refuses, said for the person who made it."""

    @classmethod
    def bad_name(cls, name: str) -> "FolderError":
        """A name that is not a flow file's directly in the folder."""
        return cls(f"{name!r} is not a .waldiez file's name in this folder")

    @classmethod
    def not_text(cls, name: str) -> "FolderError":
        """A file that is not UTF-8."""
        return cls(f"{name} is not a flow: it is not text in UTF-8")

    @classmethod
    def no_folder(cls, folder: Path) -> "FolderError":
        """A file's folder that is not there."""
        return cls(f"there is no folder {str(folder)!r}")

    @classmethod
    def outside(cls, name: str) -> "FolderError":
        """A name whose file is a link leading out of the folder."""
        return cls(f"{name!r} leads out of this folder")

    @classmethod
    def missing(cls, name: str) -> "NoSuchFileError":
        """A file that is not there."""
        return NoSuchFileError(f"there is no {name!r} in this folder")

    @classmethod
    def exists(cls, name: str) -> "NameTakenError":
        """A new file's name that another file has."""
        return NameTakenError(f"{name!r} is already in this folder")

    @classmethod
    def changed(cls, name: str) -> "ChangedError":
        """A file that is not the version a write was made over."""
        return ChangedError(f"{name} was changed outside this page since it was opened")

    @classmethod
    def not_json(cls, name: str, why: str) -> "FolderError":
        """Text to write that is not JSON."""
        return cls(f"{name!r} is not written: the text is not JSON ({why})")

    @classmethod
    def failed(cls, name: str, why: OSError) -> "DiskError":
        """A file the system would not read or write."""
        return DiskError(f"{name}: {why if why.strerror is None else why.strerror}")


class DiskError(FolderError):
    """What the system said no to: a folder one may not write in, a full disk."""


class NoSuchFileError(FolderError):
    """A file asked for by a name no file in the folder has."""


class NameTakenError(FolderError):
    """A new file's name that a file in the folder already has."""


class ChangedError(FolderError):
    """A file changed (or gone) since the version a write was made over."""


def version_of(data: bytes) -> str:
    """The version of a file's bytes: what they hash to."""
    return hashlib.sha256(data).hexdigest()


def _add(written: Path, path: Path) -> None:
    """Give the file ``written`` the name ``path``, unless a file has it (`FileExistsError`)."""
    try:
        os.link(written, path)
    except FileExistsError:
        raise
    except OSError:
        # A disk with no links (a memory card's, a share's): the name is taken first, then
        # the file moved over it, so that it is never seen half written.
        path.touch(exist_ok=False)
        try:
            _ = written.replace(path)
        except OSError:
            path.unlink()
            raise


class Folder:
    """The folder's flow files, read and written by name."""

    def __init__(self, root: Path) -> None:
        """The folder at ``root``, which exists."""
        self.root: Path = root.resolve()

    def names(self) -> list[str]:
        """The flow files directly in the folder, by name, sorted."""
        found = (p for p in self.root.iterdir() if NAME.match(p.name) is not None)
        return sorted(p.name for p in found if self._inside(p) and p.is_file())

    def read(self, name: str) -> str:
        """The text of the file ``name``.

        Raises `FolderError` for a name the folder refuses or a file not there.
        """
        try:
            path = self.path(name)
            if not path.is_file():
                raise FolderError.missing(name)
            return path.read_bytes().decode("utf-8")  # as it is: its version is of these bytes
        except UnicodeDecodeError:
            raise FolderError.not_text(name) from None
        except OSError as why:
            raise FolderError.failed(name, why) from None

    def write(self, name: str, text: str, *, new: bool = False, over: str | None = None) -> None:
        """Write ``text``, JSON, as the file ``name``: the whole of it or nothing.

        The file keeps its permissions (a new one gets those the process gives a
        new file), and a link in the folder stays one: its file is written.
        With ``new``, a file already there is not written over; with ``over``, a
        version, only that version is (`ANY_VERSION`: whatever is there). The
        version is checked just before the write: this guards against an editor
        elsewhere, not against a race. Raises `FolderError` for a name the folder
        refuses, text that is not JSON, (with ``new``) a file already there, or
        (with ``over``) a file changed or gone, and what the system said no to (`DiskError`).
        """
        try:
            self._write(name, text, new=new, over=over)
        except FileExistsError:
            raise FolderError.exists(name) from None
        except OSError as why:
            raise FolderError.failed(name, why) from None

    def _write(self, name: str, text: str, *, new: bool, over: str | None) -> None:
        path = self.path(name)
        try:
            _ = strict_json(text)
        except ValueError as why:
            raise FolderError.not_json(name, str(why)) from None
        if new and path.exists():
            raise FolderError.exists(name)
        if over not in {None, ANY_VERSION} and self._version(path) != over:
            raise FolderError.changed(name)
        target = path.resolve()  # in the folder (`path` checks), through any link
        handle, temporary = tempfile.mkstemp(dir=self.root, prefix=".waldiez-", suffix=".tmp")
        try:
            # The bytes the page's version is of: as text, Windows would write other line ends.
            with os.fdopen(handle, "wb") as out:
                _ = out.write(text.encode("utf-8"))
                out.flush()
                os.fsync(out.fileno())  # else a power cut could leave the name with nothing in it
            Path(temporary).chmod(_mode_of(target))
            if new:
                # Linked in only if nothing took the name since: a link never replaces.
                _add(Path(temporary), path)
            else:
                _ = Path(temporary).replace(target)
        finally:
            Path(temporary).unlink(missing_ok=True)

    @staticmethod
    def _version(path: Path) -> str | None:
        """The version of the file at ``path``; None when it is not there."""
        try:
            return version_of(path.read_bytes())
        except FileNotFoundError:
            return None

    def path(self, name: str) -> Path:
        """Where the file ``name`` is; a name the folder refuses raises `FolderError`."""
        elsewhere = NOT_ON_WINDOWS.search(name) if sys.platform == "win32" else None
        if NAME.match(name) is None or elsewhere is not None:
            raise FolderError.bad_name(name)
        path = self.root / name
        if not self._inside(path):
            raise FolderError.outside(name)
        return path

    def _inside(self, path: Path) -> bool:
        """Whether ``path``, followed through any link, is directly in the folder."""
        return path.resolve().parent == self.root


def _umask() -> int:
    """What the process leaves out of a new file's permissions."""
    umask = os.umask(0)  # read by setting it: there is no other way to ask
    _ = os.umask(umask)
    return umask


#: Read once, before any run: a file one makes while it is being read could be written by all.
_UMASK = _umask()


def _mode_of(path: Path) -> int:
    """The permissions of the file at ``path``; for none there, those of a new file."""
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        return 0o666 & ~_UMASK


__all__ = ["NAME", "Folder", "FolderError", "NameTakenError", "NoSuchFileError"]
