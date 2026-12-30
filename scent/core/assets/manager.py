"""Verified asset install and removal built on the file resource provider."""

from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from scent.core.assets.catalog import CATALOG, AssetEntry, get_asset
from scent.core.assets.download import download_file
from scent.core.errors import AssetError, ScentError
from scent.core.transactions.files import (
    safe_extract_tar_xz,
    safe_extract_zip,
    temporary_directory,
    validate_relative_path,
    verify_sha256,
)
from scent.core.settings.registry import get_control
from scent.core.transactions.service import ControlService, TransactionResult

Fetcher = Callable[..., Path]


def _merge_results(*results: TransactionResult) -> TransactionResult:
    changed: list[str] = []
    before: dict[str, dict[str, Any]] = {}
    for result in results:
        for control_id in result.changed_controls:
            if control_id not in changed:
                changed.append(control_id)
        for resource_id, snapshot in result.before_resources.items():
            before.setdefault(resource_id, dict(snapshot))
    return TransactionResult(
        changed_controls=tuple(changed), before_resources=before
    )


class AssetManager:
    """Downloads, verifies, installs, and removes catalog assets."""

    def __init__(
        self,
        service: ControlService,
        *,
        fetcher: Optional[Fetcher] = None,
    ):
        self.service = service
        self.paths = service.paths
        self.fetcher: Fetcher = fetcher or download_file

    def target_path(self, asset_id: str) -> Path:
        entry = get_asset(asset_id)
        return self.service.asset_locations.resolve(entry.id)

    def is_installed(self, asset_id: str) -> bool:
        entry = get_asset(asset_id)
        target = self.service.asset_locations.resolve(entry.id)
        if not target.is_dir():
            return False
        if entry.kind == "file" and entry.filename:
            return (target / entry.filename).is_file()
        if entry.kind == "files":
            return bool(entry.files) and all(
                (target / item.path).is_file() for item in entry.files
            )
        return True

    def installed_ids(self) -> tuple[str, ...]:
        return tuple(
            entry.id for entry in CATALOG if self.is_installed(entry.id)
        )

    def installed_file_uri(self, asset_id: str) -> Optional[str]:
        entry = get_asset(asset_id)
        if entry.kind != "file" or not entry.filename:
            return None
        path = self.service.asset_locations.resolve(entry.id) / entry.filename
        if not path.is_file():
            return None
        return path.resolve().as_uri()

    def _download(self, entry: AssetEntry, destination: Path) -> Path:
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            result = self.fetcher(
                entry.url, destination, expected_sha256=entry.sha256
            )
        except TypeError:
            result = self.fetcher(entry.url, destination)
        target = Path(result) if result is not None else destination
        verify_sha256(target, entry.sha256)
        return target

    def _fetch(self, url: str, destination: Path, sha256: str) -> Path:
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            result = self.fetcher(
                url, destination, expected_sha256=sha256
            )
        except TypeError:
            result = self.fetcher(url, destination)
        target = Path(result) if result is not None else destination
        verify_sha256(target, sha256)
        return target

    def _stage(self, entry: AssetEntry, work: Path) -> Path:
        staging = work / "stage"
        if entry.kind == "files":
            if not entry.files:
                raise AssetError(f"Asset {entry.id} has no files")
            staging.mkdir(mode=0o700)
            groups: dict[tuple[str, str], list[Path]] = {}
            for item in entry.files:
                relative = validate_relative_path(item.path)
                key = (item.url, item.sha256)
                groups.setdefault(key, []).append(staging / relative)

            def fetch_group(
                group: tuple[tuple[str, str], list[Path]],
            ) -> None:
                (url, sha256), paths = group
                fetched = self._fetch(url, paths[0], sha256)
                for extra in paths[1:]:
                    extra.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    shutil.copyfile(fetched, extra)

            items = list(groups.items())
            with ThreadPoolExecutor(max_workers=min(8, len(items))) as pool:
                for _ in pool.map(fetch_group, items):
                    pass
            return staging
        downloads = work / "download"
        downloads.mkdir(mode=0o700, parents=True, exist_ok=True)
        download_name = entry.filename or entry.id
        archive = downloads / download_name
        archive = self._download(entry, archive)
        if entry.kind == "file":
            if not entry.filename:
                raise AssetError(f"Asset {entry.id} has no file name")
            staging.mkdir(mode=0o700)
            shutil.copyfile(archive, staging / entry.filename)
            return staging
        if entry.kind == "zip":
            safe_extract_zip(archive, staging, expected_sha256=entry.sha256)
        elif entry.kind == "tar.xz":
            safe_extract_tar_xz(archive, staging, expected_sha256=entry.sha256)
        else:
            raise AssetError(f"Unsupported asset archive type: {entry.kind!r}")
        children = list(staging.iterdir())
        if len(children) == 1 and children[0].is_dir():
            return children[0]
        return staging

    def _activate(self, entry: AssetEntry) -> TransactionResult:
        if not entry.activate:
            return TransactionResult()
        uri = self.installed_file_uri(entry.id)
        values: dict[str, Any] = {}
        for control_id, template in entry.activate.items():
            value = template
            if "{file}" in template:
                if uri is None:
                    raise AssetError(
                        f"Asset {entry.id} has no installed file for activation"
                    )
                value = template.replace("{file}", uri)
            try:
                current = self.service.get_value(control_id)
            except ScentError:
                continue
            if current != value:
                values[control_id] = value
        if not values:
            return TransactionResult()
        return self.service.apply_values(values)

    def install(self, asset_id: str) -> TransactionResult:
        entry = get_asset(asset_id)
        results: list[TransactionResult] = []
        if not self.is_installed(asset_id):
            work = temporary_directory(
                self.paths.downloads_dir, f"{entry.id}-"
            )
            try:
                source = self._stage(entry, work)
                self.service.asset_locations.register(
                    entry.id, entry.root, entry.target
                )
                results.append(self.service.install_asset(entry.id, source))
            finally:
                shutil.rmtree(work, ignore_errors=True)
        try:
            results.append(self._activate(entry))
        except Exception:
            if self.is_installed(asset_id):
                try:
                    self.service.remove_asset(asset_id)
                except Exception:
                    pass
            raise
        return _merge_results(*results)

    def _deactivate(self, entry: AssetEntry) -> TransactionResult:
        if not entry.activate:
            return TransactionResult()
        uri = self.installed_file_uri(entry.id)
        ledger = self.service.ledger.load().resources
        snapshots: dict[str, dict[str, Any]] = {}
        for control_id, template in entry.activate.items():
            expected = (
                template.replace("{file}", uri)
                if uri is not None and "{file}" in template
                else template
            )
            try:
                current = self.service.get_value(control_id)
            except ScentError:
                continue
            if current != expected:
                continue
            control = get_control(control_id)
            if control.target is None:
                continue
            resource_id = f"gsettings:{control.target.identifier}"
            snapshot = ledger.get(resource_id)
            if snapshot is not None:
                snapshots[resource_id] = dict(snapshot)
        if not snapshots:
            return TransactionResult()
        return self.service.restore_resources(snapshots)

    def remove(self, asset_id: str) -> TransactionResult:
        entry = get_asset(asset_id)
        if not self.is_installed(asset_id):
            return TransactionResult()
        results: list[TransactionResult] = []
        results.append(self._deactivate(entry))
        results.append(self.service.remove_asset(asset_id))
        return _merge_results(*results)
