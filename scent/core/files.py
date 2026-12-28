"""File asset snapshots and safe, hash-checked archive extraction."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Optional

from scent.core.errors import AssetError

ASSET_ID_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789._-")
FILE_PREFIX = "file:"
DEFAULT_MAX_FILES = 10000
DEFAULT_MAX_BYTES = 256 * 1024 * 1024
_HASH_CHARS = set("0123456789abcdef")


def validate_asset_id(asset_id: object) -> str:
    if (
        not isinstance(asset_id, str)
        or not asset_id
        or asset_id.startswith(".")
        or ".." in asset_id
        or any(char not in ASSET_ID_CHARS for char in asset_id)
    ):
        raise AssetError(f"Invalid asset identifier: {asset_id!r}")
    return asset_id


def file_resource_id(asset_id: str) -> str:
    return f"{FILE_PREFIX}{validate_asset_id(asset_id)}"


def asset_id_for_resource_id(resource_id: str) -> str:
    if not isinstance(resource_id, str) or not resource_id.startswith(FILE_PREFIX):
        raise AssetError(f"Invalid file resource identifier: {resource_id!r}")
    return validate_asset_id(resource_id[len(FILE_PREFIX) :])


def validate_relative_path(path: object) -> str:
    if not isinstance(path, str) or not path or "\\" in path or "\x00" in path:
        raise AssetError(f"Invalid asset path: {path!r}")
    if path.startswith("/"):
        raise AssetError(f"Asset path must be relative: {path!r}")
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise AssetError(f"Asset path is not safe: {path!r}")
    if str(PurePosixPath(path)) != path:
        raise AssetError(f"Asset path is not normalized: {path!r}")
    return path


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in _HASH_CHARS for char in value)
    )


@dataclass(frozen=True)
class FileEntry:
    path: str
    kind: str
    mode: int
    sha256: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"path": self.path, "kind": self.kind, "mode": self.mode}
        if self.kind == "file":
            data["sha256"] = self.sha256
        return data

    @classmethod
    def from_dict(cls, data: object) -> "FileEntry":
        if not isinstance(data, dict):
            raise AssetError("Stored file entry is invalid")
        path = validate_relative_path(data.get("path"))
        kind = data.get("kind")
        mode = data.get("mode")
        if kind not in ("file", "dir"):
            raise AssetError(f"Unsupported file entry kind for {path!r}")
        if type(mode) is not int or not 0 <= mode <= 0o7777:
            raise AssetError(f"Invalid file mode for {path!r}")
        if kind == "file":
            digest = data.get("sha256")
            if not _is_sha256(digest):
                raise AssetError(f"Invalid file hash for {path!r}")
            return cls(path=path, kind=kind, mode=mode, sha256=digest)
        if "sha256" in data and data["sha256"] is not None:
            raise AssetError(f"Directory entry {path!r} cannot have a hash")
        return cls(path=path, kind=kind, mode=mode)


@dataclass(frozen=True)
class FileSnapshot:
    exists: bool
    entries: tuple[FileEntry, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "exists": self.exists,
            "entries": [entry.to_dict() for entry in self.entries],
        }

    @classmethod
    def from_dict(cls, data: object) -> "FileSnapshot":
        if not isinstance(data, dict):
            raise AssetError("Stored file snapshot is invalid")
        exists = data.get("exists")
        raw_entries = data.get("entries")
        if not isinstance(exists, bool) or not isinstance(raw_entries, list):
            raise AssetError("Stored file snapshot is invalid")
        entries: list[FileEntry] = []
        seen: set[str] = set()
        for raw in raw_entries:
            entry = FileEntry.from_dict(raw)
            if entry.path in seen:
                raise AssetError(f"Duplicate path in file snapshot: {entry.path!r}")
            seen.add(entry.path)
            entries.append(entry)
        if not exists and entries:
            raise AssetError("A missing file snapshot cannot contain entries")
        entries.sort(key=lambda entry: entry.path)
        return cls(exists=exists, entries=tuple(entries))

    def as_dict(self) -> dict[str, Any]:
        return self.to_dict()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise AssetError(f"Could not read {path}: {exc}") from exc
    return digest.hexdigest()


def verify_sha256(path: Path, expected: str) -> str:
    """Check a file against an expected SHA-256 digest."""
    if not _is_sha256(expected):
        raise AssetError(f"Invalid expected SHA-256 digest: {expected!r}")
    actual = sha256_file(path)
    if actual != expected:
        raise AssetError(
            f"SHA-256 mismatch for {path.name}: expected {expected}, got {actual}"
        )
    return actual


def _zip_member_path(info: zipfile.ZipInfo) -> tuple[str, bool]:
    raw_name = info.filename
    if not isinstance(raw_name, str) or not raw_name:
        raise AssetError("Archive contains an unnamed entry")
    if "\\" in raw_name or "\x00" in raw_name or raw_name.startswith("/"):
        raise AssetError(f"Archive entry has an unsafe path: {raw_name!r}")
    is_dir = raw_name.endswith("/")
    name = raw_name.rstrip("/")
    if not name:
        raise AssetError(f"Archive entry has an unsafe path: {raw_name!r}")
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise AssetError(f"Archive entry has an unsafe path: {raw_name!r}")
    if str(PurePosixPath(name)) != name:
        raise AssetError(f"Archive entry has an unsafe path: {raw_name!r}")
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise AssetError(f"Archive entry is a symlink: {raw_name!r}")
    file_type = stat.S_IFMT(mode)
    if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise AssetError(f"Archive entry has an unsupported type: {raw_name!r}")
    if is_dir and file_type == stat.S_IFREG:
        is_dir = False
    return name, is_dir


def safe_extract_zip(
    archive_path: Path,
    dest_dir: Path,
    *,
    expected_sha256: Optional[str] = None,
    max_files: int = DEFAULT_MAX_FILES,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> None:
    """Verify and extract a zip file into a new directory.

    Rejects absolute paths, parent traversal, symlinks, special files,
    encrypted entries, duplicate paths, and oversized archives.
    """
    archive_path = Path(archive_path)
    dest_dir = Path(dest_dir)
    if expected_sha256 is not None:
        verify_sha256(archive_path, expected_sha256)
    if dest_dir.exists():
        raise AssetError(f"Extraction target already exists: {dest_dir}")
    try:
        archive = zipfile.ZipFile(archive_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise AssetError(f"Could not open archive {archive_path}: {exc}") from exc

    with archive:
        infos = archive.infolist()
        if len(infos) > max_files:
            raise AssetError(f"Archive contains more than {max_files} entries")
        planned: list[tuple[zipfile.ZipInfo, str, bool]] = []
        seen: set[str] = set()
        declared_size = 0
        for info in infos:
            if info.flag_bits & 0x1:
                raise AssetError(f"Archive entry is encrypted: {info.filename!r}")
            name, is_dir = _zip_member_path(info)
            if name in seen:
                raise AssetError(f"Archive contains duplicate path: {name!r}")
            seen.add(name)
            if not is_dir:
                declared_size += info.file_size
                if declared_size > max_bytes:
                    raise AssetError(
                        f"Archive expands to more than {max_bytes} bytes"
                    )
            planned.append((info, name, is_dir))

        dest_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
        dest_root = dest_dir.resolve()
        written = 0
        try:
            for info, name, is_dir in planned:
                target = dest_dir / name
                if dest_root not in target.resolve(strict=False).parents:
                    raise AssetError(f"Archive entry escapes target: {name!r}")
                if is_dir:
                    target.mkdir(mode=0o700, parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                mode = (info.external_attr >> 16) & 0o777
                if not mode:
                    mode = 0o644
                mode &= ~0o6000
                mode |= 0o600
                with archive.open(info, "r") as source, target.open("xb") as output:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > max_bytes:
                            raise AssetError(
                                f"Archive expands to more than {max_bytes} bytes"
                            )
                        output.write(chunk)
                os.chmod(target, mode)
        except AssetError:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise AssetError(f"Could not extract archive: {exc}") from exc


def safe_extract_tar_xz(
    archive_path: Path,
    dest_dir: Path,
    *,
    expected_sha256: Optional[str] = None,
    max_files: int = DEFAULT_MAX_FILES,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> None:
    """Verify and extract a .tar.xz archive into a new directory.

    Rejects absolute paths, parent traversal, links, special files,
    duplicate paths, and oversized archives.
    """
    archive_path = Path(archive_path)
    dest_dir = Path(dest_dir)
    if expected_sha256 is not None:
        verify_sha256(archive_path, expected_sha256)
    if dest_dir.exists():
        raise AssetError(f"Extraction target already exists: {dest_dir}")
    try:
        archive = tarfile.open(archive_path, "r:xz")
    except (OSError, tarfile.TarError, EOFError, Exception) as exc:
        raise AssetError(f"Could not open archive {archive_path}: {exc}") from exc

    with archive:
        try:
            members = archive.getmembers()
        except (OSError, tarfile.TarError, EOFError) as exc:
            raise AssetError(f"Could not read archive {archive_path}: {exc}") from exc
        if len(members) > max_files:
            raise AssetError(f"Archive contains more than {max_files} entries")
        planned: list[tuple[tarfile.TarInfo, str]] = []
        links: list[tuple[str, str, int]] = []
        seen: set[str] = set()
        declared_size = 0
        for member in members:
            if member.issym() or member.islnk():
                name = member.name
                validate_relative_path(name)
                if name in seen:
                    raise AssetError(f"Archive contains duplicate path: {name!r}")
                seen.add(name)
                linkname = member.linkname
                if (
                    not isinstance(linkname, str)
                    or not linkname
                    or "\\" in linkname
                    or "\x00" in linkname
                    or linkname.startswith("/")
                ):
                    raise AssetError(
                        f"Archive link has an unsafe target: {member.name!r}"
                    )
                base = (
                    PurePosixPath(name).parent
                    if member.issym()
                    else PurePosixPath(".")
                )
                resolved = os.path.normpath(str(base / linkname)).replace(
                    "\\", "/"
                )
                if resolved in (".", "..") or resolved.startswith("../"):
                    raise AssetError(
                        f"Archive link has an unsafe target: {member.name!r}"
                    )
                validate_relative_path(resolved)
                links.append((name, resolved, member.mode & 0o777))
                continue
            if not (member.isdir() or member.isfile()):
                raise AssetError(
                    f"Archive entry has an unsupported type: {member.name!r}"
                )
            name = member.name.rstrip("/") if member.isdir() else member.name
            validate_relative_path(name)
            if name in seen:
                raise AssetError(f"Archive contains duplicate path: {name!r}")
            seen.add(name)
            if member.isfile():
                declared_size += member.size
                if declared_size > max_bytes:
                    raise AssetError(
                        f"Archive expands to more than {max_bytes} bytes"
                    )
            planned.append((member, name))

        dest_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
        dest_root = dest_dir.resolve()
        written = 0
        try:
            for member, name in planned:
                target = dest_dir / name
                if dest_root not in target.resolve(strict=False).parents:
                    raise AssetError(f"Archive entry escapes target: {name!r}")
                if member.isdir():
                    target.mkdir(mode=0o700, parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                mode = (member.mode & 0o777) or 0o644
                mode &= ~0o6000
                mode |= 0o600
                source = archive.extractfile(member)
                if source is None:
                    raise AssetError(f"Could not read archive entry: {name!r}")
                with source, target.open("xb") as output:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > max_bytes:
                            raise AssetError(
                                f"Archive expands to more than {max_bytes} bytes"
                            )
                        output.write(chunk)
                os.chmod(target, mode)
            pending = list(links)
            while pending:
                remaining: list[tuple[str, str, int]] = []
                for name, source_rel, mode in pending:
                    source = dest_dir / source_rel
                    target = dest_dir / name
                    if source.is_file():
                        if dest_root not in target.resolve(strict=False).parents:
                            raise AssetError(
                                f"Archive entry escapes target: {name!r}"
                            )
                        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                        with source.open("rb") as src, target.open("xb") as dst:
                            shutil.copyfileobj(src, dst, length=1024 * 1024)
                        file_mode = ((mode or 0o644) & ~0o6000) | 0o600
                        os.chmod(target, file_mode)
                    elif source.is_dir():
                        target.mkdir(mode=0o700, parents=True, exist_ok=True)
                    else:
                        remaining.append((name, source_rel, mode))
                if len(remaining) == len(pending):
                    raise AssetError(
                        "Archive contains a link with a missing or unsafe target"
                    )
                pending = remaining
        except AssetError:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise AssetError(f"Could not extract archive: {exc}") from exc


def temporary_directory(parent: Path, prefix: str) -> Path:
    """Create a private temporary directory under a parent path."""
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        name = tempfile.mkdtemp(prefix=prefix, dir=parent)
    except OSError as exc:
        raise AssetError(f"Could not create temporary directory: {exc}") from exc
    return Path(name)
