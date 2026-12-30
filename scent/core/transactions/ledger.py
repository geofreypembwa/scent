"""First-touch ownership records used to undo Scent-managed changes."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional

from scent.core.transactions.css_engine import CssSnapshot
from scent.core.errors import AssetError, StorageError, ValidationError
from scent.core.transactions.files import FILE_PREFIX, FileSnapshot
from scent.core.settings.gsettings import SettingState, SettingTarget
from scent.core.storage import atomic_write_json

LEDGER_VERSION = 2
CSS_RESOURCE_ID = "css:gtk4"
CSS_GTK3_RESOURCE_ID = "css:gtk3"
CSS_RESOURCE_IDS = (CSS_RESOURCE_ID, CSS_GTK3_RESOURCE_ID)
GSETTINGS_PREFIX = "gsettings:"


def parse_target(identifier: str) -> SettingTarget:
    if not isinstance(identifier, str) or ":" not in identifier:
        raise ValidationError(f"Invalid stored setting identifier: {identifier!r}")
    schema_id, key = identifier.split(":", 1)
    if not schema_id or not key:
        raise ValidationError(f"Invalid stored setting identifier: {identifier!r}")
    return SettingTarget(schema_id=schema_id, key=key)


def parse_resource_target(resource_id: str) -> SettingTarget:
    if not isinstance(resource_id, str) or not resource_id.startswith(GSETTINGS_PREFIX):
        raise ValidationError(f"Invalid GSettings resource identifier: {resource_id!r}")
    return parse_target(resource_id[len(GSETTINGS_PREFIX) :])


def _empty_data() -> dict[str, Any]:
    return {"version": LEDGER_VERSION, "resources": {}}


def _validated_snapshot(resource_id: str, snapshot: Any) -> dict[str, Any]:
    if not isinstance(resource_id, str):
        raise StorageError("Ownership ledger resource identifier is invalid")
    if resource_id.startswith(GSETTINGS_PREFIX):
        try:
            parse_resource_target(resource_id)
            SettingState.from_dict(snapshot)
        except ValidationError as exc:
            raise StorageError(
                f"Ownership ledger entry {resource_id!r} is invalid"
            ) from exc
        return snapshot
    if resource_id in CSS_RESOURCE_IDS:
        try:
            CssSnapshot.from_dict(snapshot)
        except Exception as exc:
            raise StorageError("Ownership ledger CSS entry is invalid") from exc
        return snapshot
    if resource_id.startswith(FILE_PREFIX):
        try:
            return FileSnapshot.from_dict(snapshot).to_dict()
        except AssetError as exc:
            raise StorageError(
                f"Ownership ledger file entry {resource_id!r} is invalid"
            ) from exc
    raise StorageError(f"Unsupported ownership ledger resource: {resource_id!r}")


def _normalize_ledger_data(data: object) -> dict[str, dict[str, Any]]:
    if not isinstance(data, dict):
        raise StorageError("Ownership ledger is not a JSON object")
    version = data.get("version")
    resources: dict[str, dict[str, Any]] = {}
    if version == 1:
        raw_settings = data.get("settings")
        if not isinstance(raw_settings, dict):
            raise StorageError("Ownership ledger settings are invalid")
        for identifier, state_data in raw_settings.items():
            try:
                target = parse_target(identifier)
            except ValidationError as exc:
                raise StorageError(
                    f"Ownership ledger entry {identifier!r} is invalid"
                ) from exc
            resource_id = f"{GSETTINGS_PREFIX}{target.identifier}"
            resources[resource_id] = _validated_snapshot(resource_id, state_data)
        raw_css = data.get("css")
        if raw_css is not None:
            resources[CSS_RESOURCE_ID] = _validated_snapshot(
                CSS_RESOURCE_ID, raw_css
            )
        return resources
    if version != LEDGER_VERSION:
        raise StorageError("Unsupported ownership ledger version")
    raw_resources = data.get("resources")
    if not isinstance(raw_resources, dict):
        raise StorageError("Ownership ledger resources are invalid")
    for resource_id, snapshot in raw_resources.items():
        resources[resource_id] = _validated_snapshot(resource_id, snapshot)
    return resources


@dataclass(frozen=True)
class LedgerRecord:
    resources: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    @property
    def settings(self) -> Mapping[str, SettingState]:
        settings: dict[str, SettingState] = {}
        for resource_id, snapshot in self.resources.items():
            if not resource_id.startswith(GSETTINGS_PREFIX):
                continue
            identifier = parse_resource_target(resource_id).identifier
            settings[identifier] = SettingState.from_dict(dict(snapshot))
        return settings

    @property
    def css(self) -> Optional[CssSnapshot]:
        snapshot = self.resources.get(CSS_RESOURCE_ID)
        if snapshot is None:
            return None
        return CssSnapshot.from_dict(dict(snapshot))

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": LEDGER_VERSION,
            "resources": {
                resource_id: dict(snapshot)
                for resource_id, snapshot in self.resources.items()
            },
        }

    @classmethod
    def from_dict(cls, data: object) -> "LedgerRecord":
        resources = _normalize_ledger_data(data)
        return cls(resources=resources)

    def setting_state(self, target: SettingTarget) -> Optional[SettingState]:
        snapshot = self.resources.get(f"{GSETTINGS_PREFIX}{target.identifier}")
        if snapshot is None:
            return None
        return SettingState.from_dict(dict(snapshot))

    def is_empty(self) -> bool:
        return not self.resources


class OwnershipLedger:
    """Persistent first-touch snapshots; entries are never overwritten."""

    def __init__(self, path: Path):
        self.path = path

    def load(self) -> LedgerRecord:
        if not self.path.exists():
            return LedgerRecord()
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise StorageError(f"Could not read ownership ledger {self.path}: {exc}") from exc
        try:
            return LedgerRecord.from_dict(data)
        except StorageError:
            raise
        except Exception as exc:
            raise StorageError(f"Ownership ledger {self.path} is invalid: {exc}") from exc

    def save(self, record: LedgerRecord) -> None:
        try:
            atomic_write_json(self.path, record.to_dict(), mode=0o600)
        except StorageError:
            raise
        except Exception as exc:
            raise StorageError(f"Could not save ownership ledger: {exc}") from exc

    def record_resources(
        self, resources: Mapping[str, Mapping[str, Any]]
    ) -> LedgerRecord:
        current = self.load()
        merged = dict(current.resources)
        changed = False
        for resource_id, snapshot in resources.items():
            _validated_snapshot(resource_id, snapshot)
            if resource_id not in merged:
                merged[resource_id] = dict(snapshot)
                changed = True
        if not changed:
            return current
        result = LedgerRecord(resources=merged)
        self.save(result)
        return result

    def record(
        self,
        settings: Mapping[SettingTarget, SettingState],
        css: Optional[CssSnapshot] = None,
    ) -> LedgerRecord:
        resources: dict[str, dict[str, Any]] = {
            f"{GSETTINGS_PREFIX}{target.identifier}": state.to_dict()
            for target, state in settings.items()
        }
        if css is not None:
            resources[CSS_RESOURCE_ID] = css.to_dict()
        return self.record_resources(resources)

    def restore(self, record: LedgerRecord) -> None:
        if record.is_empty():
            self.clear()
        else:
            self.save(record)

    def clear(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"Could not clear ownership ledger: {exc}") from exc
