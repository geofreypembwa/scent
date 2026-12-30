"""Opt-in appearance extensions with one switch each."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from scent.core.assets.manager import AssetManager
from scent.core.errors import AssetError, ScentError, StorageError
from scent.core.transactions.service import ControlService, TransactionResult
from scent.core.storage import atomic_write_json


@dataclass(frozen=True)
class Extension:
    id: str
    name: str
    description: str
    icon: str
    kind: str  # "css" or "asset"
    control_id: Optional[str] = None
    asset_id: Optional[str] = None


EXTENSIONS: tuple[Extension, ...] = (
    Extension(
        id="traffic-lights",
        name="Traffic Light Window Controls",
        description=(
            "Paint window buttons as macOS-style colored circles in GTK 4 apps."
        ),
        icon="window-close-symbolic",
        kind="css",
        control_id="appearance.traffic_lights",
    ),
    Extension(
        id="macos-wallpaper-dark",
        name="macOS Dark Wallpaper",
        description=(
            "Download the pinned macKali dark wallpaper and set it for dark mode."
        ),
        icon="preferences-desktop-wallpaper-symbolic",
        kind="asset",
        asset_id="wallpaper-macos-dark",
    ),
    Extension(
        id="whitesur-dark-theme",
        name="WhiteSur Dark GTK Theme",
        description=(
            "Download the pinned WhiteSur Dark theme and select it for GTK apps."
        ),
        icon="applications-graphics-symbolic",
        kind="asset",
        asset_id="theme-whitesur-dark",
    ),
    Extension(
        id="inter-font",
        name="Inter Font",
        description=(
            "Download the pinned Inter font so it appears in font selectors."
        ),
        icon="preferences-desktop-font-symbolic",
        kind="asset",
        asset_id="font-inter",
    ),
)

_BY_ID = {extension.id: extension for extension in EXTENSIONS}


def get_extension(extension_id: str) -> Extension:
    try:
        return _BY_ID[extension_id]
    except KeyError as exc:
        raise AssetError(f"Unknown extension: {extension_id}") from exc


class ExtensionManager:
    """Enables and disables opt-in extensions without touching other features."""

    def __init__(
        self,
        service: ControlService,
        assets: AssetManager,
        state_file: Optional[Path] = None,
    ):
        self.service = service
        self.assets = assets
        self.state_file = state_file or service.paths.extensions_file

    def _load_state(self) -> dict[str, dict[str, Any]]:
        if not self.state_file.exists():
            return {}
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise StorageError(
                f"Could not read extension state: {exc}"
            ) from exc
        entries = raw.get("before") if isinstance(raw, dict) else None
        if not isinstance(entries, dict):
            raise StorageError("Extension state file is invalid")
        state: dict[str, dict[str, Any]] = {}
        for extension_id, resources in entries.items():
            if not isinstance(resources, dict):
                raise StorageError("Extension state entry is invalid")
            state[str(extension_id)] = {
                str(key): dict(value)
                for key, value in resources.items()
                if isinstance(value, dict)
            }
        return state

    def _save_state(self, state: dict[str, dict[str, Any]]) -> None:
        try:
            atomic_write_json(
                self.state_file, {"version": 1, "before": state}, mode=0o600
            )
        except StorageError as exc:
            raise AssetError(f"Could not save extension state: {exc}") from exc

    def is_enabled(self, extension_id: str) -> bool:
        extension = get_extension(extension_id)
        if extension.kind == "css":
            assert extension.control_id is not None
            try:
                return bool(self.service.get_value(extension.control_id))
            except ScentError:
                return False
        assert extension.asset_id is not None
        try:
            return self.assets.is_installed(extension.asset_id)
        except ScentError:
            return False

    def enabled_ids(self) -> tuple[str, ...]:
        return tuple(
            extension.id
            for extension in EXTENSIONS
            if self.is_enabled(extension.id)
        )

    def set_enabled(
        self, extension_id: str, enabled: bool
    ) -> TransactionResult:
        extension = get_extension(extension_id)
        if extension.kind == "css":
            assert extension.control_id is not None
            if self.is_enabled(extension_id) == enabled:
                return TransactionResult()
            return self.service.set_value(extension.control_id, enabled)
        assert extension.asset_id is not None
        if enabled:
            return self._enable_asset(extension)
        return self._disable_asset(extension)

    def _enable_asset(self, extension: Extension) -> TransactionResult:
        assert extension.asset_id is not None
        state = self._load_state()
        was_installed = self.assets.is_installed(extension.asset_id)
        result = self.assets.install(extension.asset_id)
        if not was_installed:
            before = {
                resource_id: dict(snapshot)
                for resource_id, snapshot in result.before_resources.items()
            }
            if before:
                state[extension.id] = before
                self._save_state(state)
        return result

    def _disable_asset(self, extension: Extension) -> TransactionResult:
        assert extension.asset_id is not None
        state = self._load_state()
        before = state.get(extension.id, {})
        if before:
            result = self.service.restore_resources(before)
            state.pop(extension.id, None)
            self._save_state(state)
            return result
        return self.assets.remove(extension.asset_id)
