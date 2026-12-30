"""File resource provider for Scent-managed asset trees."""

from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Any, Mapping, Optional

from scent.core.errors import AssetError, StorageError, TransactionError, ValidationError
from scent.core.transactions.files import (
    FileEntry,
    FileSnapshot,
    asset_id_for_resource_id,
    validate_asset_id,
    validate_relative_path,
)
from scent.core.paths import AppPaths
from scent.core.transactions.providers import ResourceAction, ResourceProvider
from scent.core.storage import atomic_write_json

LOCATION_ROOTS = ("assets", "themes", "icons", "fonts", "sounds")


def _validate_target_name(name: object) -> str:
    if (
        not isinstance(name, str)
        or not name
        or name in (".", "..")
        or "/" in name
        or "\\" in name
        or "\x00" in name
    ):
        raise AssetError(f"Invalid asset target name: {name!r}")
    return name


class AssetLocations:
    """Maps asset identifiers to their install folders under XDG data dirs."""

    def __init__(self, paths: AppPaths):
        self.paths = paths
        self._roots = {
            "assets": paths.assets_dir,
            "themes": paths.themes_dir,
            "icons": paths.icons_dir,
            "fonts": paths.fonts_dir,
            "sounds": paths.sounds_dir,
        }
        self._cache: Optional[dict[str, dict[str, str]]] = None

    def _load(self) -> dict[str, dict[str, str]]:
        if self._cache is not None:
            return self._cache
        data: dict[str, dict[str, str]] = {}
        path = self.paths.asset_locations_file
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise StorageError(f"Could not read asset locations: {exc}") from exc
            entries = raw.get("assets") if isinstance(raw, dict) else None
            if not isinstance(entries, dict):
                raise StorageError("Asset locations file is invalid")
            for asset_id, info in entries.items():
                if not isinstance(info, dict):
                    raise StorageError("Asset location entry is invalid")
                root = info.get("root")
                name = info.get("name")
                if root not in LOCATION_ROOTS:
                    raise StorageError("Asset location root is invalid")
                validate_asset_id(asset_id)
                _validate_target_name(name)
                data[asset_id] = {"root": root, "name": name}
        self._cache = data
        return data

    def register(self, asset_id: str, root: str, name: str) -> None:
        validate_asset_id(asset_id)
        if root not in LOCATION_ROOTS:
            raise AssetError(f"Unknown asset location root: {root!r}")
        _validate_target_name(name)
        data = dict(self._load())
        data[asset_id] = {"root": root, "name": name}
        try:
            atomic_write_json(
                self.paths.asset_locations_file,
                {"version": 1, "assets": data},
                mode=0o600,
            )
        except StorageError as exc:
            raise AssetError(f"Could not save asset locations: {exc}") from exc
        self._cache = data

    def resolve(self, asset_id: str) -> Path:
        info = self._load().get(asset_id)
        if info is None:
            return self.paths.assets_dir / validate_asset_id(asset_id)
        root = info["root"]
        return self._roots[root] / info["name"]

    def target_for(self, asset_id: str) -> Path:
        return self.resolve(asset_id)


def _assert_plain_tree(root: Path) -> None:
    if not root.exists():
        raise AssetError(f"Asset source does not exist: {root}")
    if root.is_symlink() or not root.is_dir():
        raise AssetError(f"Asset source is not a directory: {root}")
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(current)
        for name in (*dirnames, *filenames):
            entry = base / name
            mode = entry.lstat().st_mode
            if stat.S_ISLNK(mode):
                raise AssetError(f"Asset tree contains a symlink: {entry}")
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise AssetError(f"Asset tree contains an unsupported file: {entry}")


class FileProvider(ResourceProvider):
    """Captures and restores asset trees under an assets root directory."""

    name = "file"

    def __init__(
        self,
        assets_dir: Path,
        backup_dir: Path,
        locations: Optional[AssetLocations] = None,
    ):
        self.assets_dir = Path(assets_dir)
        self.backup_dir = Path(backup_dir)
        self.locations = locations

    def _target_dir(self, resource_id: str) -> Path:
        asset_id = asset_id_for_resource_id(resource_id)
        if self.locations is not None:
            return self.locations.resolve(asset_id)
        return self.assets_dir / asset_id

    def _store_blob(self, path: Path, digest: str) -> None:
        blob = self.backup_dir / digest
        if blob.exists():
            return
        self.backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp_name = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=self.backup_dir,
                prefix=f".{digest}.",
                suffix=".tmp",
                delete=False,
            ) as output:
                tmp_name = output.name
                with path.open("rb") as source:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
                os.fchmod(output.fileno(), 0o600)
            os.replace(tmp_name, blob)
            tmp_name = None
        except OSError as exc:
            raise AssetError(f"Could not back up asset file {path}: {exc}") from exc
        finally:
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

    def _snapshot_tree(self, root: Path, *, store_blobs: bool) -> FileSnapshot:
        if not root.exists():
            return FileSnapshot(exists=False)
        _assert_plain_tree(root)
        entries: list[FileEntry] = []
        for current, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames.sort()
            filenames.sort()
            base = Path(current)
            for name in dirnames:
                entry = base / name
                relative = entry.relative_to(root).as_posix()
                mode = stat.S_IMODE(entry.lstat().st_mode)
                entries.append(FileEntry(path=relative, kind="dir", mode=mode))
            for name in filenames:
                entry = base / name
                relative = entry.relative_to(root).as_posix()
                info = entry.lstat()
                if not stat.S_ISREG(info.st_mode):
                    raise AssetError(f"Asset tree contains an unsupported file: {entry}")
                digest = _hash_file(entry)
                if store_blobs:
                    self._store_blob(entry, digest)
                entries.append(
                    FileEntry(
                        path=relative,
                        kind="file",
                        mode=stat.S_IMODE(info.st_mode),
                        sha256=digest,
                    )
                )
        entries.sort(key=lambda item: item.path)
        return FileSnapshot(exists=True, entries=tuple(entries))

    def capture(self, resource_id: str) -> dict[str, Any]:
        root = self._target_dir(resource_id)
        return self._snapshot_tree(root, store_blobs=True).to_dict()

    def _copy_tree(self, source: Path, destination: Path) -> None:
        _assert_plain_tree(source)
        self._build_tree(
            destination,
            lambda stage: _copy_plain_tree(source, stage),
        )

    def _build_tree(self, destination: Path, writer) -> None:
        self.assets_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        stage = Path(
            tempfile.mkdtemp(
                prefix=f".{destination.name}.",
                suffix=".stage",
                dir=self.assets_dir,
            )
        )
        old: Path | None = None
        try:
            shutil.rmtree(stage)
            writer(stage)
            if destination.exists() or destination.is_symlink():
                old = destination.with_name(
                    f".{destination.name}.{os.getpid()}.old"
                )
                if old.exists():
                    shutil.rmtree(old)
                os.replace(destination, old)
            os.replace(stage, destination)
            stage = None  # type: ignore[assignment]
        except Exception:
            if stage is not None and stage.exists():
                shutil.rmtree(stage, ignore_errors=True)
            if old is not None and old.exists() and not destination.exists():
                try:
                    os.replace(old, destination)
                    old = None
                except OSError:
                    pass
            raise
        finally:
            if old is not None and old.exists():
                shutil.rmtree(old, ignore_errors=True)

    def _write_snapshot(self, root: Path, snapshot: FileSnapshot) -> None:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        for entry in snapshot.entries:
            target = root / entry.path
            if entry.kind == "dir":
                target.mkdir(mode=0o700, parents=True, exist_ok=True)
                continue
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            assert entry.sha256 is not None
            blob = self.backup_dir / entry.sha256
            if not blob.is_file():
                raise AssetError(
                    f"Backup content for {entry.path!r} is missing"
                )
            with blob.open("rb") as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
            os.chmod(target, entry.mode & 0o777)
        for entry in reversed(snapshot.entries):
            if entry.kind == "dir":
                os.chmod(root / entry.path, entry.mode & 0o777)
        os.chmod(root, 0o700)

    def apply(self, action: ResourceAction) -> None:
        destination = self._target_dir(action.resource_id)
        if action.kind == "install":
            source = action.payload.get("source")
            if not isinstance(source, (str, os.PathLike)):
                raise TransactionError("File install action has no source directory")
            self._copy_tree(Path(source), destination)
            return
        if action.kind == "remove":
            self._remove_tree(destination)
            return
        if action.kind == "restore":
            snapshot = action.payload.get("snapshot")
            if not isinstance(snapshot, Mapping):
                raise TransactionError("File restore action has no snapshot")
            self.restore(action.resource_id, snapshot)
            return
        raise TransactionError(f"Unknown file transaction action: {action.kind!r}")

    def _remove_tree(self, destination: Path) -> None:
        if not destination.exists() and not destination.is_symlink():
            return
        if destination.is_symlink():
            raise AssetError(f"Refusing to remove symlink asset path: {destination}")
        try:
            shutil.rmtree(destination)
        except OSError as exc:
            raise AssetError(f"Could not remove asset files: {exc}") from exc

    def restore(self, resource_id: str, snapshot: Mapping[str, Any]) -> None:
        destination = self._target_dir(resource_id)
        parsed = FileSnapshot.from_dict(dict(snapshot))
        if not parsed.exists:
            self._remove_tree(destination)
            return
        try:
            self._build_tree(
                destination, lambda stage: self._write_snapshot(stage, parsed)
            )
        except AssetError:
            raise
        except OSError as exc:
            raise AssetError(f"Could not restore asset files: {exc}") from exc

    def verify(self, resource_id: str, expected: Mapping[str, Any]) -> None:
        destination = self._target_dir(resource_id)
        actual = self._snapshot_tree(destination, store_blobs=False)
        wanted = FileSnapshot.from_dict(dict(expected))
        if actual != wanted:
            raise TransactionError(
                f"Verification failed for {resource_id}: "
                "installed asset files do not match the expected state"
            )

    def expected_snapshot(
        self,
        resource_id: str,
        pre: Mapping[str, Any],
        action: ResourceAction,
    ) -> dict[str, Any]:
        """Compute the state an action must produce for post-apply verify."""
        asset_id_for_resource_id(resource_id)
        if action.kind == "install":
            source = action.payload.get("source")
            if not isinstance(source, (str, os.PathLike)):
                raise TransactionError("File install action has no source directory")
            return self._snapshot_tree(Path(source), store_blobs=False).to_dict()
        if action.kind == "remove":
            return FileSnapshot(exists=False).to_dict()
        if action.kind == "restore":
            snapshot = action.payload.get("snapshot")
            if not isinstance(snapshot, Mapping):
                raise TransactionError("File restore action has no snapshot")
            FileSnapshot.from_dict(dict(snapshot))
            return dict(snapshot)
        raise TransactionError(f"Unknown file transaction action: {action.kind!r}")


def _hash_file(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise AssetError(f"Could not read {path}: {exc}") from exc
    return digest.hexdigest()


def _copy_plain_tree(source: Path, destination: Path) -> None:
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    for current, dirnames, filenames in os.walk(source, followlinks=False):
        dirnames.sort()
        filenames.sort()
        base = Path(current)
        relative = base.relative_to(source)
        target_base = destination / relative
        target_base.mkdir(mode=0o700, parents=True, exist_ok=True)
        for name in dirnames:
            entry = base / name
            info = entry.lstat()
            target = target_base / name
            target.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(target, stat.S_IMODE(info.st_mode) & 0o777)
        for name in filenames:
            entry = base / name
            info = entry.lstat()
            target = target_base / name
            if not stat.S_ISREG(info.st_mode):
                raise AssetError(f"Asset tree contains an unsupported file: {entry}")
            with entry.open("rb") as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
            os.chmod(target, stat.S_IMODE(info.st_mode) & 0o777)
    for current, dirnames, _ in os.walk(source, topdown=False, followlinks=False):
        base = Path(current)
        relative = base.relative_to(source)
        source_info = base.lstat()
        target = destination / relative
        if target.exists():
            os.chmod(target, stat.S_IMODE(source_info.st_mode) & 0o777)


def validate_file_snapshot(snapshot: object) -> dict[str, Any]:
    """Validate and normalize a stored file snapshot."""
    try:
        parsed = FileSnapshot.from_dict(snapshot)
    except AssetError as exc:
        raise ValidationError(str(exc)) from exc
    for entry in parsed.entries:
        validate_relative_path(entry.path)
    return parsed.to_dict()
