"""Crash-recovery journal persistence for transactions."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from scent.core.errors import (
    AssetError,
    RecoveryError,
    ScentError,
    StorageError,
)
from scent.core.settings.gsettings import SettingState, SettingTarget
from scent.core.storage import atomic_write_json
from scent.core.transactions.css_engine import CssSnapshot
from scent.core.transactions.files import FILE_PREFIX, FileSnapshot
from scent.core.transactions.ledger import LedgerRecord
from scent.core.transactions.providers import (
    CSS_RESOURCE_ID,
    is_css_resource,
    resource_id_for_target,
    target_for_resource_id,
)

JOURNAL_VERSION = 2


@dataclass(frozen=True)
class Journal:
    resources: Mapping[str, Mapping[str, Any]]
    ledger_changed: bool
    old_ledger: Optional[LedgerRecord]
    operation: str = "apply"


def write_journal(path: Path, journal: Journal) -> None:
    data = {
        "version": JOURNAL_VERSION,
        "operation": journal.operation,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "resources": {
            resource_id: dict(snapshot)
            for resource_id, snapshot in journal.resources.items()
        },
        "ledger_changed": journal.ledger_changed,
        "old_ledger": (
            journal.old_ledger.to_dict() if journal.old_ledger is not None else None
        ),
    }
    try:
        atomic_write_json(path, data, mode=0o600)
    except StorageError:
        raise
    except Exception as exc:
        raise StorageError(f"Could not write transaction journal: {exc}") from exc


def load_journal(path: Path) -> Optional[Journal]:
    if not path.exists():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RecoveryError(
            f"Could not read pending transaction journal: {exc}"
        ) from exc
    try:
        return parse_journal(data)
    except ScentError as exc:
        raise RecoveryError(f"Pending transaction journal is invalid: {exc}") from exc


def parse_journal(data: object) -> Journal:
    if not isinstance(data, dict):
        raise StorageError("Unsupported transaction journal format")
    version = data.get("version")
    resources: dict[str, dict[str, Any]] = {}
    if version == 1:
        raw_settings = data.get("settings")
        if not isinstance(raw_settings, dict):
            raise StorageError("Transaction journal settings are invalid")
        for identifier, state_data in raw_settings.items():
            target = SettingTarget(*str(identifier).split(":", 1))
            SettingState.from_dict(state_data)
            resources[resource_id_for_target(target)] = dict(state_data)
        raw_css = data.get("css")
        if raw_css is not None:
            CssSnapshot.from_dict(raw_css)
            resources[CSS_RESOURCE_ID] = dict(raw_css)
    elif version == JOURNAL_VERSION:
        raw_resources = data.get("resources")
        if not isinstance(raw_resources, dict):
            raise StorageError("Transaction journal resources are invalid")
        for resource_id, snapshot in raw_resources.items():
            if not isinstance(resource_id, str) or not isinstance(snapshot, dict):
                raise StorageError("Transaction journal resource is invalid")
            if is_css_resource(resource_id):
                CssSnapshot.from_dict(snapshot)
            elif resource_id.startswith(FILE_PREFIX):
                try:
                    FileSnapshot.from_dict(snapshot)
                except AssetError as exc:
                    raise StorageError(str(exc)) from exc
            else:
                target = target_for_resource_id(resource_id)
                SettingState.from_dict(snapshot)
            resources[resource_id] = dict(snapshot)
    else:
        raise StorageError("Unsupported transaction journal format")

    ledger_changed = data.get("ledger_changed")
    if not isinstance(ledger_changed, bool):
        raise StorageError("Transaction journal ledger_changed flag is invalid")
    raw_ledger = data.get("old_ledger")
    old_ledger = (
        LedgerRecord.from_dict(raw_ledger)
        if ledger_changed and raw_ledger is not None
        else None
    )
    if ledger_changed and old_ledger is None:
        raise StorageError("Transaction journal is missing its ledger snapshot")
    return Journal(
        resources=resources,
        ledger_changed=ledger_changed,
        old_ledger=old_ledger,
        operation=str(data.get("operation", "apply")),
    )


def remove_journal(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        raise StorageError(f"Could not remove transaction journal: {exc}") from exc


def rollback_journal(service: Any, journal: Journal) -> None:
    errors: list[str] = []
    for resource_id, snapshot in reversed(list(journal.resources.items())):
        try:
            service._provider(resource_id).restore(resource_id, snapshot)
        except Exception as exc:
            errors.append(f"{resource_id}: {exc}")
    if journal.ledger_changed and journal.old_ledger is not None:
        try:
            service.ledger.restore(journal.old_ledger)
        except Exception as exc:
            errors.append(f"ownership ledger: {exc}")
    if errors:
        raise TransactionError("; ".join(errors))
