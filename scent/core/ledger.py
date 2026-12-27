"""First-touch ownership records used to undo Scent-managed changes."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional

from scent.core.css_engine import CssSnapshot
from scent.core.errors import StorageError, ValidationError
from scent.core.gsettings import SettingState, SettingTarget
from scent.core.storage import atomic_write_json

LEDGER_VERSION = 1


def parse_target(identifier: str) -> SettingTarget:
    if not isinstance(identifier, str) or ":" not in identifier:
        raise ValidationError(f"Invalid stored setting identifier: {identifier!r}")
    schema_id, key = identifier.split(":", 1)
    if not schema_id or not key:
        raise ValidationError(f"Invalid stored setting identifier: {identifier!r}")
    return SettingTarget(schema_id=schema_id, key=key)


def _empty_data() -> dict[str, Any]:
    return {"version": LEDGER_VERSION, "settings": {}, "css": None}


def _validated_ledger_data(data: object) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise StorageError("Ownership ledger is not a JSON object")
    if data.get("version") != LEDGER_VERSION:
        raise StorageError("Unsupported ownership ledger version")
    raw_settings = data.get("settings")
    if not isinstance(raw_settings, dict):
        raise StorageError("Ownership ledger settings are invalid")
    for identifier, state_data in raw_settings.items():
        parse_target(identifier)
        try:
            SettingState.from_dict(state_data)
        except ValidationError as exc:
            raise StorageError(f"Ownership ledger entry {identifier!r} is invalid") from exc
    raw_css = data.get("css")
    if raw_css is not None:
        try:
            CssSnapshot.from_dict(raw_css)
        except Exception as exc:
            raise StorageError("Ownership ledger CSS entry is invalid") from exc
    return data


@dataclass(frozen=True)
class LedgerRecord:
    settings: Mapping[str, SettingState] = field(default_factory=dict)
    css: Optional[CssSnapshot] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": LEDGER_VERSION,
            "settings": {
                identifier: state.to_dict()
                for identifier, state in self.settings.items()
            },
            "css": self.css.to_dict() if self.css is not None else None,
        }

    @classmethod
    def from_dict(cls, data: object) -> "LedgerRecord":
        clean = _validated_ledger_data(data)
        settings = {
            identifier: SettingState.from_dict(state_data)
            for identifier, state_data in clean["settings"].items()
        }
        raw_css = clean.get("css")
        css = CssSnapshot.from_dict(raw_css) if raw_css is not None else None
        return cls(settings=settings, css=css)

    def setting_state(self, target: SettingTarget) -> Optional[SettingState]:
        return self.settings.get(target.identifier)

    def is_empty(self) -> bool:
        return not self.settings and self.css is None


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

    def record(
        self,
        settings: Mapping[SettingTarget, SettingState],
        css: Optional[CssSnapshot] = None,
    ) -> LedgerRecord:
        current = self.load()
        merged_settings = dict(current.settings)
        changed = False
        for target, state in settings.items():
            if target.identifier not in merged_settings:
                merged_settings[target.identifier] = state
                changed = True

        css_entry = current.css
        if css is not None and css_entry is None:
            css_entry = css
            changed = True

        if not changed:
            return current
        result = LedgerRecord(settings=merged_settings, css=css_entry)
        self.save(result)
        return result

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
