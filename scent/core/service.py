"""Transactional operations over GSettings, managed CSS, and ownership data."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, Mapping, Optional, Sequence

from scent.core.css_engine import (
    CssEngine,
    CssSnapshot,
    extract_feature_css,
    parse_managed_css,
    remove_managed_block,
    update_managed_features,
)
from scent.core.errors import (
    CssError,
    RecoveryError,
    ScentError,
    StorageError,
    TransactionError,
    UnknownControlError,
    ValidationError,
)
from scent.core.gsettings import SettingSpec, SettingState, SettingTarget, SettingsBackend
from scent.core.ledger import LedgerRecord, OwnershipLedger, parse_target
from scent.core.layout import preserve_window_specials, parse_button_layout
from scent.core.paths import AppPaths
from scent.core.registry import (
    CONTROLS,
    CONTROLS_BY_TARGET,
    CSS_CONTROLS,
    CSS_SNIPPETS,
    PRESETS,
    SETTING_CONTROLS,
    get_control,
    preset_values,
)
from scent.core.storage import atomic_write_json, file_lock

JOURNAL_VERSION = 1
BUTTON_LAYOUT_CONTROL = "windows.button_layout"


@dataclass(frozen=True)
class TransactionResult:
    changed_controls: tuple[str, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.changed_controls)


@dataclass(frozen=True)
class SettingChange:
    target: SettingTarget
    value: Any = None
    reset: bool = False


@dataclass(frozen=True)
class CssAction:
    kind: Literal["update_features", "remove", "restore"]
    features: Mapping[str, Optional[str]] = field(default_factory=dict)
    snapshot: Optional[CssSnapshot] = None


@dataclass(frozen=True)
class _Journal:
    settings: Mapping[SettingTarget, SettingState]
    css: Optional[CssSnapshot]
    ledger_changed: bool
    old_ledger: Optional[LedgerRecord]


class ControlService:
    """Coordinates validated edits and crash-safe rollback for Scent."""

    def __init__(
        self,
        paths: AppPaths,
        backend: SettingsBackend,
        css_engine: Optional[CssEngine] = None,
        ledger: Optional[OwnershipLedger] = None,
    ):
        self.paths = paths
        self.backend = backend
        self.css_engine = css_engine or CssEngine(paths.css_file, paths.css_backup_file)
        self.ledger = ledger or OwnershipLedger(paths.ledger_file)
        self._signal_handlers: list[tuple[SettingTarget, int]] = []

    def _validate_value(self, target: SettingTarget, value: Any) -> Any:
        normalized = self.backend.validate(target.schema_id, target.key, value)
        if target == CONTROLS[BUTTON_LAYOUT_CONTROL].target:
            parse_button_layout(normalized)
        return normalized

    def _setting_value(self, control_id: str) -> Any:
        control = get_control(control_id)
        if control.target is None:
            raise ValidationError(f"{control_id} is not a GSettings control")
        return self.backend.get(control.target.schema_id, control.target.key)

    def _current_css_text(self) -> str:
        snapshot = self.css_engine.snapshot()
        return snapshot.text if snapshot.exists else ""

    def _css_values(self, text: str) -> dict[str, bool]:
        parsed = parse_managed_css(text)
        active = set(extract_feature_css(parsed.managed)) if parsed.managed else set()
        return {
            control.id: bool(control.css_feature in active)
            for control in CSS_CONTROLS
            if control.css_feature is not None
        }

    def get_value(self, control_id: str) -> Any:
        control = get_control(control_id)
        if control.target is not None:
            return self.backend.get(control.target.schema_id, control.target.key)
        if control.css_feature is not None:
            return self._css_values(self._current_css_text())[control.id]
        raise UnknownControlError(f"Control {control_id!r} has no value source")

    def get_css_values(self) -> dict[str, bool]:
        return self._css_values(self._current_css_text())

    def capture_values(self) -> dict[str, Any]:
        """Read every registered control for profile export."""
        values: dict[str, Any] = {}
        for control in SETTING_CONTROLS:
            assert control.target is not None
            values[control.id] = self.backend.get(control.target.schema_id, control.target.key)
        values.update(self.get_css_values())
        return values

    def set_value(self, control_id: str, value: Any) -> TransactionResult:
        return self.apply_values({control_id: value})

    def validate_values(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Validate a control mapping without changing any system state."""
        normalized: dict[str, Any] = {}
        for control_id, raw_value in values.items():
            control = get_control(control_id)
            if control.target is not None:
                normalized[control_id] = self._validate_value(control.target, raw_value)
            elif control.css_feature is not None:
                if type(raw_value) is not bool:
                    raise ValidationError(f"{control_id} expects a boolean")
                normalized[control_id] = raw_value
            else:
                raise UnknownControlError(f"Control {control_id!r} has no value source")
        return normalized

    def apply_values(self, values: Mapping[str, Any]) -> TransactionResult:
        if not values:
            return TransactionResult()
        changes, css_action, css_ids = self._build_changes(values)
        return self._execute(
            tuple(changes),
            css_action=css_action,
            changed_controls=self._ordered_control_ids(values.keys()),
            ownership=True,
            clear_ledger=False,
        )

    def _build_changes(
        self, values: Mapping[str, Any]
    ) -> tuple[list[SettingChange], Optional[CssAction], tuple[str, ...]]:
        changes: list[SettingChange] = []
        css_updates: dict[str, Optional[str]] = {}
        css_ids: list[str] = []
        used_targets: set[SettingTarget] = set()

        for control_id, raw_value in values.items():
            control = get_control(control_id)
            if control.target is not None:
                if control.target in used_targets:
                    raise ValidationError(f"Duplicate setting target for {control_id}")
                used_targets.add(control.target)
                normalized = self._validate_value(control.target, raw_value)
                changes.append(SettingChange(target=control.target, value=normalized))
                continue

            if type(raw_value) is not bool:
                raise ValidationError(f"{control_id} expects a boolean")
            if control.css_feature is None:
                raise UnknownControlError(f"Control {control_id!r} has no value source")
            css_updates[control.css_feature] = (
                CSS_SNIPPETS[control.css_feature] if raw_value else None
            )
            css_ids.append(control.id)

        css_action = None
        if css_updates:
            css_action = CssAction(kind="update_features", features=css_updates)
        return changes, css_action, tuple(css_ids)

    def _ordered_control_ids(self, control_ids: Sequence[str] | Any) -> tuple[str, ...]:
        wanted = list(control_ids)
        ordered = [control.id for control in (*SETTING_CONTROLS, *CSS_CONTROLS) if control.id in wanted]
        for control_id in wanted:
            if control_id not in ordered:
                ordered.append(control_id)
        return tuple(ordered)

    def apply_preset(self, preset_id: str) -> TransactionResult:
        try:
            preset = PRESETS[preset_id]
        except KeyError as exc:
            raise ValidationError(f"Unknown preset: {preset_id}") from exc
        if preset.reset_all:
            return self.reset_all()

        values = preset_values(preset)
        if BUTTON_LAYOUT_CONTROL in values:
            control = get_control(BUTTON_LAYOUT_CONTROL)
            assert control.target is not None
            current = self.backend.get(control.target.schema_id, control.target.key)
            values[BUTTON_LAYOUT_CONTROL] = preserve_window_specials(
                values[BUTTON_LAYOUT_CONTROL], current
            )
        return self.apply_values(values)

    def reset_all(self) -> TransactionResult:
        """Reset registered settings to schema defaults and remove managed CSS."""
        changes = [
            SettingChange(target=control.target, reset=True)
            for control in SETTING_CONTROLS
            if control.target is not None
        ]
        return self._execute(
            tuple(changes),
            css_action=CssAction(kind="remove"),
            changed_controls=tuple(control.id for control in (*SETTING_CONTROLS, *CSS_CONTROLS)),
            ownership=True,
            clear_ledger=False,
        )

    def revert_owned(self) -> TransactionResult:
        """Undo Scent-owned changes using immutable first-touch ledger entries."""
        with file_lock(self.paths.lock_file):
            record = self.ledger.load()
            if record.is_empty():
                return TransactionResult()
            changes: list[SettingChange] = []
            changed_controls: list[str] = []
            for identifier, state in record.settings.items():
                target = parse_target(identifier)
                control = CONTROLS_BY_TARGET.get(identifier)
                if state.user_set:
                    changes.append(
                        SettingChange(
                            target=target,
                            value=self._validate_value(target, state.value),
                        )
                    )
                else:
                    changes.append(SettingChange(target=target, reset=True))
                changed_controls.append(control.id if control is not None else identifier)

            css_action = None
            if record.css is not None:
                css_action = CssAction(kind="restore", snapshot=record.css)
                changed_controls.extend(control.id for control in CSS_CONTROLS)

            return self._execute_locked(
                tuple(changes),
                css_action=css_action,
                changed_controls=tuple(changed_controls),
                ownership=False,
                clear_ledger=True,
            )

    def connect_changed(
        self, control_id: str, callback: Callable[[str, Any], None]
    ) -> Optional[int]:
        control = get_control(control_id)
        if control.target is None:
            raise ValidationError(f"{control_id} does not support change notifications")
        target = control.target

        def _on_changed(_settings: Any, _key: str) -> None:
            try:
                value = self.backend.get(target.schema_id, target.key)
            except ScentError:
                return
            callback(control_id, value)

        handler_id = self.backend.connect_changed(
            target.schema_id, target.key, _on_changed
        )
        if handler_id is not None:
            self._signal_handlers.append((target, handler_id))
        return handler_id

    def has_pending_transaction(self) -> bool:
        return self.paths.journal_file.exists()

    def recover_interrupted(self) -> bool:
        """Roll back a pending journal left by a crash or failed rollback."""
        with file_lock(self.paths.lock_file):
            journal = self._load_journal()
            if journal is None:
                return False
            try:
                self._rollback(journal)
                self._remove_journal()
            except Exception as exc:
                raise RecoveryError(
                    f"Could not recover interrupted Scent transaction: {exc}"
                ) from exc
            return True

    def _execute(
        self,
        changes: tuple[SettingChange, ...],
        *,
        css_action: Optional[CssAction],
        changed_controls: tuple[str, ...],
        ownership: bool,
        clear_ledger: bool,
    ) -> TransactionResult:
        with file_lock(self.paths.lock_file):
            return self._execute_locked(
                changes,
                css_action=css_action,
                changed_controls=changed_controls,
                ownership=ownership,
                clear_ledger=clear_ledger,
            )

    def _execute_locked(
        self,
        changes: tuple[SettingChange, ...],
        *,
        css_action: Optional[CssAction],
        changed_controls: tuple[str, ...],
        ownership: bool,
        clear_ledger: bool,
    ) -> TransactionResult:
        if not changes and css_action is None and not clear_ledger:
            return TransactionResult()
        if self.paths.journal_file.exists():
            raise TransactionError(
                "A previous Scent transaction is still pending recovery. "
                "Resolve the pending journal before making more changes."
            )

        seen_targets: set[SettingTarget] = set()
        validated_changes: list[SettingChange] = []
        for change in changes:
            if change.target in seen_targets:
                raise ValidationError(f"Duplicate setting target: {change.target.identifier}")
            seen_targets.add(change.target)
            if change.reset:
                validated_changes.append(change)
            else:
                value = self._validate_value(change.target, change.value)
                validated_changes.append(SettingChange(target=change.target, value=value))

        pre_settings: dict[SettingTarget, SettingState] = {}
        for change in validated_changes:
            pre_settings[change.target] = self.backend.capture(
                change.target.schema_id, change.target.key
            )

        pre_css: Optional[CssSnapshot] = None
        expected_css: Optional[tuple[bool, str]] = None
        if css_action is not None:
            pre_css = self.css_engine.snapshot()
            expected_css = self._css_expected_state(pre_css, css_action)

        ledger_changed = ownership or clear_ledger
        old_ledger: Optional[LedgerRecord] = None
        if ledger_changed:
            old_ledger = self.ledger.load()
            if ownership:
                self.ledger.record(
                    pre_settings,
                    css=pre_css if css_action is not None and self._css_changes(pre_css, css_action) else None,
                )

        journal = _Journal(
            settings=pre_settings,
            css=pre_css,
            ledger_changed=ledger_changed,
            old_ledger=old_ledger,
        )
        try:
            self._write_journal(journal)
        except Exception as exc:
            if ledger_changed and old_ledger is not None:
                try:
                    self.ledger.restore(old_ledger)
                except Exception as ledger_exc:
                    raise TransactionError(
                        f"Could not write transaction journal and ledger rollback failed: {ledger_exc}"
                    ) from exc
            if isinstance(exc, ScentError):
                raise
            raise TransactionError(f"Could not write transaction journal: {exc}") from exc

        try:
            for change in validated_changes:
                if change.reset:
                    self.backend.reset(change.target.schema_id, change.target.key)
                else:
                    self.backend.set(
                        change.target.schema_id, change.target.key, change.value
                    )

            if css_action is not None:
                self._apply_css_action(css_action)

            self._verify(changes=validated_changes, expected_css=expected_css)
            if clear_ledger:
                self.ledger.clear()
            self._remove_journal()
        except Exception as original:
            try:
                self._rollback(journal)
            except Exception as rollback_exc:
                raise TransactionError(
                    f"Scent could not complete the change ({original}); "
                    f"rollback also failed ({rollback_exc}). "
                    "The pending transaction will be retried on startup."
                ) from rollback_exc
            try:
                self._remove_journal()
            except Exception as journal_exc:
                raise TransactionError(
                    f"Scent rolled back the change, but could not clear the "
                    f"transaction journal: {journal_exc}"
                ) from journal_exc
            if isinstance(original, ScentError):
                raise
            raise TransactionError(f"Scent could not complete the change: {original}") from original

        return TransactionResult(changed_controls=changed_controls)

    def _css_changes(self, pre: CssSnapshot, action: CssAction) -> bool:
        expected_exists, expected_text = self._css_expected_state(pre, action)
        return pre.exists != expected_exists or (
            (pre.exists or expected_exists) and pre.text != expected_text
        )

    def _css_expected_state(
        self, pre: CssSnapshot, action: CssAction
    ) -> tuple[bool, str]:
        if action.kind == "update_features":
            text, _legacy = update_managed_features(pre.text, action.features)
            exists = pre.exists or bool(text)
            return exists, text
        if action.kind == "remove":
            text, removed = remove_managed_block(pre.text)
            return pre.exists, text if removed else pre.text
        if action.kind == "restore":
            if action.snapshot is None:
                raise CssError("CSS restore action is missing its snapshot")
            return action.snapshot.exists, (
                action.snapshot.text if action.snapshot.exists else ""
            )
        raise CssError(f"Unknown CSS action: {action.kind!r}")

    def _apply_css_action(self, action: CssAction) -> None:
        if action.kind == "update_features":
            self.css_engine.update_features(action.features)
        elif action.kind == "remove":
            self.css_engine.remove_managed()
        elif action.kind == "restore":
            if action.snapshot is None:
                raise CssError("CSS restore action is missing its snapshot")
            self.css_engine.restore(action.snapshot)
        else:
            raise CssError(f"Unknown CSS action: {action.kind!r}")

    def _verify(
        self,
        *,
        changes: Sequence[SettingChange],
        expected_css: Optional[tuple[bool, str]],
    ) -> None:
        for change in changes:
            spec: SettingSpec = self.backend.describe(
                change.target.schema_id, change.target.key
            )
            expected = spec.default if change.reset else change.value
            actual = self.backend.get(change.target.schema_id, change.target.key)
            if actual != expected:
                raise TransactionError(
                    f"Verification failed for {change.target.identifier}: "
                    f"expected {expected!r}, observed {actual!r}"
                )
        if expected_css is not None:
            expected_exists, expected_text = expected_css
            actual_snapshot = self.css_engine.snapshot()
            if actual_snapshot.exists != expected_exists or (
                expected_exists and actual_snapshot.text != expected_text
            ):
                raise TransactionError("Verification failed for the managed GTK stylesheet")

    def _write_journal(self, journal: _Journal) -> None:
        data = {
            "version": JOURNAL_VERSION,
            "operation": "apply",
            "started_at": datetime.now(timezone.utc).isoformat(),
            "settings": {
                target.identifier: state.to_dict()
                for target, state in journal.settings.items()
            },
            "css": journal.css.to_dict() if journal.css is not None else None,
            "ledger_changed": journal.ledger_changed,
            "old_ledger": (
                journal.old_ledger.to_dict() if journal.old_ledger is not None else None
            ),
        }
        try:
            atomic_write_json(self.paths.journal_file, data, mode=0o600)
        except StorageError:
            raise
        except Exception as exc:
            raise StorageError(f"Could not write transaction journal: {exc}") from exc

    def _load_journal(self) -> Optional[_Journal]:
        if not self.paths.journal_file.exists():
            return None
        try:
            raw = self.paths.journal_file.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise RecoveryError(
                f"Could not read pending transaction journal: {exc}"
            ) from exc
        try:
            return self._parse_journal(data)
        except ScentError as exc:
            raise RecoveryError(f"Pending transaction journal is invalid: {exc}") from exc

    @staticmethod
    def _parse_journal(data: object) -> _Journal:
        if not isinstance(data, dict) or data.get("version") != JOURNAL_VERSION:
            raise StorageError("Unsupported transaction journal format")
        raw_settings = data.get("settings")
        if not isinstance(raw_settings, dict):
            raise StorageError("Transaction journal settings are invalid")
        settings: dict[SettingTarget, SettingState] = {}
        for identifier, state_data in raw_settings.items():
            target = parse_target(identifier)
            try:
                settings[target] = SettingState.from_dict(state_data)
            except ValidationError as exc:
                raise StorageError(
                    f"Transaction journal setting {identifier!r} is invalid"
                ) from exc

        raw_css = data.get("css")
        css = CssSnapshot.from_dict(raw_css) if raw_css is not None else None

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
        return _Journal(
            settings=settings,
            css=css,
            ledger_changed=ledger_changed,
            old_ledger=old_ledger,
        )

    def _remove_journal(self) -> None:
        try:
            self.paths.journal_file.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"Could not remove transaction journal: {exc}") from exc

    def _rollback(self, journal: _Journal) -> None:
        errors: list[str] = []
        if journal.css is not None:
            try:
                self.css_engine.restore(journal.css)
            except Exception as exc:
                errors.append(f"stylesheet: {exc}")
        for target, state in reversed(list(journal.settings.items())):
            try:
                self.backend.restore(target.schema_id, target.key, state)
            except Exception as exc:
                errors.append(f"{target.identifier}: {exc}")
        if journal.ledger_changed and journal.old_ledger is not None:
            try:
                self.ledger.restore(journal.old_ledger)
            except Exception as exc:
                errors.append(f"ownership ledger: {exc}")
        if errors:
            raise TransactionError("; ".join(errors))
