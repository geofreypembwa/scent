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
)
from scent.core.errors import (
    AssetError,
    RecoveryError,
    ScentError,
    ScentPausedError,
    SettingsUnavailableError,
    StorageError,
    TransactionError,
    UnknownControlError,
    ValidationError,
)
from scent.core.file_provider import AssetLocations, FileProvider
from scent.core.files import (
    FILE_PREFIX,
    FileSnapshot,
    file_resource_id,
    validate_asset_id,
)
from scent.core.gsettings import SettingSpec, SettingState, SettingTarget, SettingsBackend
from scent.core.layout import preserve_window_specials, parse_button_layout
from scent.core.ledger import LedgerRecord, OwnershipLedger
from scent.core.paths import AppPaths
from scent.core.providers import (
    CSS_GTK3_RESOURCE_ID,
    CSS_RESOURCE_ID,
    CSS_RESOURCE_IDS,
    CssProvider,
    GSettingsProvider,
    ResourceAction,
    ResourceProvider,
    css_snapshot_changed,
    expected_css_snapshot,
    is_css_resource,
    resource_id_for_target,
    target_for_resource_id,
)
from scent.core.registry import (
    CONTROLS,
    CONTROLS_BY_TARGET,
    CSS_CONTROLS,
    CSS_SNIPPETS,
    PRESETS,
    SETTING_CONTROLS,
    css_control_ids_for_resource,
    css_resource_for_feature,
    get_control,
    preset_values,
)
from scent.core.storage import atomic_write_json, file_lock

JOURNAL_VERSION = 2
BUTTON_LAYOUT_CONTROL = "windows.button_layout"
CSS_RESOURCE_ID = CSS_RESOURCE_ID


@dataclass(frozen=True)
class TransactionResult:
    changed_controls: tuple[str, ...] = ()
    skipped_controls: tuple[str, ...] = ()
    before_resources: Mapping[str, Mapping[str, Any]] = field(
        default_factory=dict, compare=False
    )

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
class ControlChange:
    control_id: str
    label: str
    current: Any
    default: Any


@dataclass(frozen=True)
class _Journal:
    resources: Mapping[str, Mapping[str, Any]]
    ledger_changed: bool
    old_ledger: Optional[LedgerRecord]
    operation: str = "apply"


class ControlService:
    """Coordinates validated edits and crash-safe rollback for Scent."""

    def __init__(
        self,
        paths: AppPaths,
        backend: SettingsBackend,
        css_engine: Optional[CssEngine] = None,
        ledger: Optional[OwnershipLedger] = None,
        gtk3_css_engine: Optional[CssEngine] = None,
    ):
        self.paths = paths
        self.backend = backend
        self.css_engine = css_engine or CssEngine(paths.css_file, paths.css_backup_file)
        self.gtk3_css_engine = gtk3_css_engine or CssEngine(
            paths.gtk3_css_file, paths.gtk3_css_backup_file
        )
        self._css_engines = {
            CSS_RESOURCE_ID: self.css_engine,
            CSS_GTK3_RESOURCE_ID: self.gtk3_css_engine,
        }
        self.ledger = ledger or OwnershipLedger(paths.ledger_file)
        self.asset_locations = AssetLocations(paths)
        self._providers: dict[str, ResourceProvider] = {
            "gsettings": GSettingsProvider(backend),
            "css": CssProvider(self._css_engines),
            "file": FileProvider(
                paths.assets_dir,
                paths.file_backups_dir,
                self.asset_locations,
            ),
        }
        self._signal_handlers: list[tuple[SettingTarget, int]] = []
        self._specs: dict[str, SettingSpec] = {}
        self._unavailable: dict[str, str] = {}
        for control in SETTING_CONTROLS:
            assert control.target is not None
            try:
                self._specs[control.id] = backend.describe(
                    control.target.schema_id, control.target.key
                )
            except SettingsUnavailableError as exc:
                self._unavailable[control.id] = str(exc)

    def is_available(self, control_id: str) -> bool:
        control = get_control(control_id)
        if control.target is None:
            return control.css_feature is not None
        return control_id in self._specs

    def availability_reason(self, control_id: str) -> Optional[str]:
        if self.is_available(control_id):
            return None
        return self._unavailable.get(control_id, "This control is unavailable on this system")

    def allowed_choices(self, control_id: str) -> Optional[tuple[Any, ...]]:
        spec = self._specs.get(control_id) if self.is_available(control_id) else None
        return spec.choices if spec is not None else None

    def number_bounds(
        self, control_id: str
    ) -> Optional[tuple[Optional[float], Optional[float]]]:
        spec = self._specs.get(control_id) if self.is_available(control_id) else None
        if spec is None or spec.minimum is None and spec.maximum is None:
            return None
        return spec.minimum, spec.maximum

    def value_type(self, control_id: str) -> Optional[str]:
        spec = self._specs.get(control_id) if self.is_available(control_id) else None
        return spec.value_type if spec is not None else None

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

    def _current_css_text(self, resource_id: str = CSS_RESOURCE_ID) -> str:
        snapshot = self._css_engines[resource_id].snapshot()
        return snapshot.text if snapshot.exists else ""

    def _css_values(
        self, text: str, resource_id: str = CSS_RESOURCE_ID
    ) -> dict[str, bool]:
        parsed = parse_managed_css(text)
        active = set(extract_feature_css(parsed.managed)) if parsed.managed else set()
        return {
            control.id: bool(control.css_feature in active)
            for control in CSS_CONTROLS
            if control.css_feature is not None
            and css_resource_for_feature(control.css_feature) == resource_id
        }

    def get_value(self, control_id: str) -> Any:
        control = get_control(control_id)
        if control.target is not None:
            if not self.is_available(control_id):
                raise SettingsUnavailableError(
                    self.availability_reason(control_id)
                    or f"Control {control_id} is unavailable"
                )
            return self.backend.get(control.target.schema_id, control.target.key)
        if control.css_feature is not None:
            resource = css_resource_for_feature(control.css_feature)
            return self._css_values(
                self._current_css_text(resource), resource
            )[control.id]
        raise UnknownControlError(f"Control {control_id!r} has no value source")

    def get_css_values(self) -> dict[str, bool]:
        values: dict[str, bool] = {}
        for resource_id in CSS_RESOURCE_IDS:
            values.update(
                self._css_values(self._current_css_text(resource_id), resource_id)
            )
        return values

    def capture_values(self) -> dict[str, Any]:
        """Read every available registered control for profile export."""
        values: dict[str, Any] = {}
        for control in SETTING_CONTROLS:
            if not self.is_available(control.id):
                continue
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
                if not self.is_available(control_id):
                    raise SettingsUnavailableError(
                        self.availability_reason(control_id)
                        or f"Control {control_id} is unavailable"
                    )
                normalized[control_id] = self._validate_value(control.target, raw_value)
            elif control.css_feature is not None:
                if type(raw_value) is not bool:
                    raise ValidationError(f"{control_id} expects a boolean")
                normalized[control_id] = raw_value
            else:
                raise UnknownControlError(f"Control {control_id!r} has no value source")
        return normalized

    def review_changes(
        self, control_ids: Optional[Sequence[str]] = None
    ) -> tuple[ControlChange, ...]:
        """Return controls whose current value differs from the native default."""
        allowed = set(control_ids) if control_ids is not None else None
        changes: list[ControlChange] = []
        for control in (*SETTING_CONTROLS, *CSS_CONTROLS):
            if allowed is not None and control.id not in allowed:
                continue
            if not self.is_available(control.id):
                continue
            if control.target is not None:
                spec = self._specs[control.id]
                try:
                    current = self.backend.get(
                        control.target.schema_id, control.target.key
                    )
                except SettingsUnavailableError:
                    continue
                if current != spec.default:
                    changes.append(
                        ControlChange(control.id, control.label, current, spec.default)
                    )
            else:
                current = self.get_value(control.id)
                if current:
                    changes.append(ControlChange(control.id, control.label, current, False))
        return tuple(changes)

    def reset_control(self, control_id: str) -> TransactionResult:
        control = get_control(control_id)
        if control.target is not None:
            if not self.is_available(control_id):
                raise SettingsUnavailableError(
                    self.availability_reason(control_id)
                    or f"Control {control_id} is unavailable"
                )
            actions = [ResourceAction(resource_id_for_target(control.target), "reset")]
        elif control.css_feature is not None:
            resource = css_resource_for_feature(control.css_feature)
            actions = [
                ResourceAction(
                    resource,
                    "update_features",
                    {"features": {control.css_feature: None}},
                )
            ]
        else:
            raise UnknownControlError(f"Control {control_id!r} has no value source")
        return self._execute_actions(
            actions,
            changed_controls=(control_id,),
            ownership=True,
            clear_ledger=False,
            operation="reset-control",
        )

    def apply_values(self, values: Mapping[str, Any]) -> TransactionResult:
        if not values:
            return TransactionResult()
        ordered_ids = self._ordered_control_ids(values.keys())
        ordered_values = {control_id: values[control_id] for control_id in ordered_ids}
        actions, css_ids, normalized_values = self._build_actions(ordered_values)
        changed_controls = self._ordered_control_ids(
            [cid for cid in ordered_ids if cid in normalized_values] + css_ids
        )
        return self._execute_actions(
            actions,
            changed_controls=changed_controls,
            ownership=True,
            clear_ledger=False,
            operation="apply",
        )

    def _build_actions(
        self, values: Mapping[str, Any]
    ) -> tuple[list[ResourceAction], list[str], dict[str, Any]]:
        actions: list[ResourceAction] = []
        css_updates: dict[str, dict[str, Optional[str]]] = {}
        css_ids: list[str] = []
        used_targets: set[SettingTarget] = set()
        normalized_values: dict[str, Any] = {}

        for control_id, raw_value in values.items():
            control = get_control(control_id)
            if control.target is not None:
                if not self.is_available(control_id):
                    raise SettingsUnavailableError(
                        self.availability_reason(control_id)
                        or f"Control {control_id} is unavailable"
                    )
                if control.target in used_targets:
                    raise ValidationError(f"Duplicate setting target for {control_id}")
                used_targets.add(control.target)
                normalized = self._validate_value(control.target, raw_value)
                normalized_values[control_id] = normalized
                actions.append(
                    ResourceAction(
                        resource_id_for_target(control.target),
                        "set",
                        {"value": normalized},
                    )
                )
                continue

            if type(raw_value) is not bool:
                raise ValidationError(f"{control_id} expects a boolean")
            if control.css_feature is None:
                raise UnknownControlError(f"Control {control_id!r} has no value source")
            resource = css_resource_for_feature(control.css_feature)
            css_updates.setdefault(resource, {})[control.css_feature] = (
                CSS_SNIPPETS[control.css_feature] if raw_value else None
            )
            css_ids.append(control.id)

        for resource, updates in css_updates.items():
            actions.append(
                ResourceAction(resource, "update_features", {"features": updates})
            )
        return actions, css_ids, normalized_values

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
        filtered: dict[str, Any] = {}
        skipped: list[str] = []
        for control_id, value in values.items():
            if not self.is_available(control_id):
                skipped.append(control_id)
                continue
            try:
                self.validate_values({control_id: value})
            except SettingsUnavailableError as exc:
                self._unavailable[control_id] = str(exc)
                skipped.append(control_id)
                continue
            except ValidationError:
                skipped.append(control_id)
                continue
            filtered[control_id] = value

        if BUTTON_LAYOUT_CONTROL in filtered:
            control = get_control(BUTTON_LAYOUT_CONTROL)
            assert control.target is not None
            current = self.backend.get(control.target.schema_id, control.target.key)
            filtered[BUTTON_LAYOUT_CONTROL] = preserve_window_specials(
                filtered[BUTTON_LAYOUT_CONTROL], current
            )
        result = self.apply_values(filtered)
        return TransactionResult(
            changed_controls=result.changed_controls,
            skipped_controls=self._ordered_control_ids(skipped),
            before_resources=result.before_resources,
        )

    def reset_all(self) -> TransactionResult:
        """Reset available settings to schema defaults and remove managed CSS."""
        actions: list[ResourceAction] = []
        available_ids: list[str] = []
        skipped: list[str] = []
        for control in SETTING_CONTROLS:
            if control.target is None:
                continue
            if self.is_available(control.id):
                available_ids.append(control.id)
                actions.append(
                    ResourceAction(resource_id_for_target(control.target), "reset")
                )
            else:
                skipped.append(control.id)
        for resource_id in CSS_RESOURCE_IDS:
            actions.append(ResourceAction(resource_id, "remove"))
        changed_controls = self._ordered_control_ids(
            [*available_ids, *(control.id for control in CSS_CONTROLS)]
        )
        result = self._execute_actions(
            actions,
            changed_controls=changed_controls,
            ownership=True,
            clear_ledger=False,
            operation="reset",
        )
        return TransactionResult(
            changed_controls=result.changed_controls,
            skipped_controls=self._ordered_control_ids(skipped),
            before_resources=result.before_resources,
        )

    def revert_owned(self) -> TransactionResult:
        """Undo Scent-owned changes using immutable first-touch ledger entries."""
        with file_lock(self.paths.lock_file):
            record = self.ledger.load()
            if record.is_empty():
                return TransactionResult()

            actions: list[ResourceAction] = []
            changed_controls: list[str] = []
            for resource_id, snapshot in record.resources.items():
                if is_css_resource(resource_id):
                    actions.append(
                        ResourceAction(
                            resource_id, "restore", {"snapshot": dict(snapshot)}
                        )
                    )
                    changed_controls.extend(
                        css_control_ids_for_resource(resource_id)
                    )
                    continue
                if resource_id.startswith(FILE_PREFIX):
                    try:
                        FileSnapshot.from_dict(dict(snapshot))
                    except AssetError as exc:
                        raise ValidationError(
                            f"Cannot revert invalid file record {resource_id!r}: {exc}"
                        ) from exc
                    actions.append(
                        ResourceAction(
                            resource_id, "restore", {"snapshot": dict(snapshot)}
                        )
                    )
                    changed_controls.append(resource_id)
                    continue
                target = target_for_resource_id(resource_id)
                try:
                    spec = self.backend.describe(target.schema_id, target.key)
                except SettingsUnavailableError as exc:
                    raise SettingsUnavailableError(
                        f"Cannot revert because recorded setting "
                        f"{target.identifier} is unavailable: {exc}"
                    ) from exc
                state = SettingState.from_dict(dict(snapshot))
                control = CONTROLS_BY_TARGET.get(target.identifier)
                if state.user_set:
                    value = self._validate_value(target, state.value)
                    actions.append(
                        ResourceAction(resource_id, "set", {"value": value})
                    )
                else:
                    actions.append(ResourceAction(resource_id, "reset"))
                if control is not None:
                    changed_controls.append(control.id)
                else:
                    changed_controls.append(target.identifier)

            return self._execute_locked(
                actions,
                changed_controls=self._ordered_control_ids(changed_controls),
                ownership=False,
                clear_ledger=True,
                operation="revert",
            )

    def restore_resources(
        self, resources: Mapping[str, Mapping[str, Any]]
    ) -> TransactionResult:
        """Restore a captured resource snapshot without changing ownership."""
        actions: list[ResourceAction] = []
        changed_controls: list[str] = []
        for resource_id, snapshot in resources.items():
            self._validate_resource_snapshot(resource_id, snapshot)
            actions.append(
                ResourceAction(
                    resource_id, "restore", {"snapshot": dict(snapshot)}
                )
            )
            if is_css_resource(resource_id):
                changed_controls.extend(css_control_ids_for_resource(resource_id))
            elif resource_id.startswith(FILE_PREFIX):
                changed_controls.append(resource_id)
            else:
                target = target_for_resource_id(resource_id)
                control = CONTROLS_BY_TARGET.get(target.identifier)
                changed_controls.append(
                    control.id if control is not None else target.identifier
                )
        return self._execute_actions(
            actions,
            changed_controls=self._ordered_control_ids(changed_controls),
            ownership=False,
            clear_ledger=False,
            operation="restore",
        )

    def install_asset(self, asset_id: str, source_dir: str | Path) -> TransactionResult:
        """Install a prepared asset tree through the transaction journal."""
        resource_id = file_resource_id(asset_id)
        action = ResourceAction(
            resource_id, "install", {"source": str(source_dir)}
        )
        return self._execute_actions(
            [action],
            changed_controls=(resource_id,),
            ownership=True,
            clear_ledger=False,
            operation="install-asset",
        )

    def remove_asset(self, asset_id: str) -> TransactionResult:
        """Remove a Scent-managed asset tree, keeping its first-touch record."""
        validate_asset_id(asset_id)
        resource_id = file_resource_id(asset_id)
        action = ResourceAction(resource_id, "remove")
        return self._execute_actions(
            [action],
            changed_controls=(resource_id,),
            ownership=True,
            clear_ledger=False,
            operation="remove-asset",
        )

    def has_owned_changes(self) -> bool:
        return not self.ledger.load().is_empty()

    def is_paused(self) -> bool:
        return self.paths.pause_file.exists()

    def _unlink_pause_file(self) -> None:
        try:
            self.paths.pause_file.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(
                f"Could not clear the paused state: {exc}"
            ) from exc

    def _load_pause_desired(self) -> dict[str, dict[str, Any]]:
        try:
            raw = json.loads(
                self.paths.pause_file.read_text(encoding="utf-8")
            )
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise RecoveryError(
                f"Could not read paused state: {exc}"
            ) from exc
        desired = raw.get("desired") if isinstance(raw, dict) else None
        if not isinstance(desired, dict):
            raise RecoveryError("Paused state file is invalid")
        result: dict[str, dict[str, Any]] = {}
        for resource_id, snapshot in desired.items():
            if not isinstance(resource_id, str) or not isinstance(snapshot, dict):
                raise RecoveryError("Paused state entry is invalid")
            self._validate_resource_snapshot(resource_id, snapshot)
            result[resource_id] = dict(snapshot)
        return result

    def pause(self) -> TransactionResult:
        """Temporarily restore pre-Scent state while keeping the ledger."""
        with file_lock(self.paths.lock_file):
            if self.is_paused():
                return TransactionResult()
            record = self.ledger.load()
            desired: dict[str, dict[str, Any]] = {}
            actions: list[ResourceAction] = []
            for resource_id, snapshot in record.resources.items():
                provider = self._provider(resource_id)
                try:
                    current = provider.capture(resource_id)
                except (ScentError, KeyError):
                    continue
                desired[resource_id] = current
                actions.append(
                    ResourceAction(
                        resource_id, "restore", {"snapshot": dict(snapshot)}
                    )
                )
            try:
                atomic_write_json(
                    self.paths.pause_file,
                    {"version": 1, "desired": desired},
                    mode=0o600,
                )
            except StorageError as exc:
                raise TransactionError(
                    f"Could not save paused state: {exc}"
                ) from exc
            try:
                result = self._execute_locked(
                    actions,
                    changed_controls=tuple(desired),
                    ownership=False,
                    clear_ledger=False,
                    operation="pause",
                )
            except Exception:
                self._unlink_pause_file()
                raise
            return TransactionResult(
                changed_controls=tuple(desired),
                before_resources=result.before_resources,
            )

    def resume(self) -> TransactionResult:
        """Reapply the changes saved when Scent was paused."""
        with file_lock(self.paths.lock_file):
            if not self.is_paused():
                return TransactionResult()
            desired = self._load_pause_desired()
            actions = [
                ResourceAction(
                    resource_id, "restore", {"snapshot": dict(snapshot)}
                )
                for resource_id, snapshot in desired.items()
            ]
            result = self._execute_locked(
                actions,
                changed_controls=tuple(desired),
                ownership=False,
                clear_ledger=False,
                operation="resume",
            )
            self._unlink_pause_file()
            return TransactionResult(
                changed_controls=tuple(desired),
                before_resources=result.before_resources,
            )

    def has_managed_css(self) -> bool:
        for engine in self._css_engines.values():
            snapshot = engine.snapshot()
            if snapshot.exists and parse_managed_css(snapshot.text).managed:
                return True
        return False

    def has_resettable_changes(self) -> bool:
        for control in SETTING_CONTROLS:
            if not self.is_available(control.id):
                continue
            assert control.target is not None
            if self.backend.capture(control.target.schema_id, control.target.key).user_set:
                return True
        return self.has_managed_css()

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
                if journal.operation == "pause":
                    try:
                        self.paths.pause_file.unlink(missing_ok=True)
                    except OSError:
                        pass
            except Exception as exc:
                raise RecoveryError(
                    f"Could not recover interrupted Scent transaction: {exc}"
                ) from exc
            return True

    def _provider(self, resource_id: str) -> ResourceProvider:
        return self._providers[resource_id.split(":", 1)[0]]

    def _validate_resource_snapshot(
        self, resource_id: str, snapshot: Mapping[str, Any]
    ) -> None:
        if not isinstance(snapshot, Mapping):
            raise ValidationError(f"Snapshot for {resource_id!r} is not an object")
        if is_css_resource(resource_id):
            CssSnapshot.from_dict(dict(snapshot))
            return
        if resource_id.startswith(FILE_PREFIX):
            try:
                FileSnapshot.from_dict(dict(snapshot))
            except AssetError as exc:
                raise ValidationError(str(exc)) from exc
            return
        target = target_for_resource_id(resource_id)
        self.backend.describe(target.schema_id, target.key)
        SettingState.from_dict(dict(snapshot))

    def _expected_states(
        self, actions: Sequence[ResourceAction], pre_resources: Mapping[str, Mapping[str, Any]]
    ) -> dict[str, dict[str, Any]]:
        expected: dict[str, dict[str, Any]] = {}
        for action in actions:
            if is_css_resource(action.resource_id):
                pre = CssSnapshot.from_dict(dict(pre_resources[action.resource_id]))
                anticipated = expected_css_snapshot(pre, action)
                expected[action.resource_id] = anticipated.to_dict()
                continue
            if action.resource_id.startswith(FILE_PREFIX):
                expected[action.resource_id] = self._provider(
                    action.resource_id
                ).expected_snapshot(
                    action.resource_id, pre_resources[action.resource_id], action
                )
                continue
            target = target_for_resource_id(action.resource_id)
            if action.kind == "set":
                expected[action.resource_id] = {"value": action.payload["value"]}
            elif action.kind == "reset":
                spec = self.backend.describe(target.schema_id, target.key)
                expected[action.resource_id] = {"value": spec.default}
            elif action.kind == "restore":
                expected[action.resource_id] = dict(action.payload["snapshot"])
            else:
                raise TransactionError(
                    f"Unknown transaction action for {action.resource_id}: {action.kind!r}"
                )
        return expected

    def _execute_actions(
        self,
        actions: Sequence[ResourceAction],
        *,
        changed_controls: tuple[str, ...],
        ownership: bool,
        clear_ledger: bool,
        operation: str,
    ) -> TransactionResult:
        with file_lock(self.paths.lock_file):
            return self._execute_locked(
                actions,
                changed_controls=changed_controls,
                ownership=ownership,
                clear_ledger=clear_ledger,
                operation=operation,
            )

    def _execute_locked(
        self,
        actions: Sequence[ResourceAction],
        *,
        changed_controls: tuple[str, ...],
        ownership: bool,
        clear_ledger: bool,
        operation: str,
    ) -> TransactionResult:
        action_list = list(actions)
        if self.paths.pause_file.exists() and operation not in (
            "pause",
            "resume",
        ):
            raise ScentPausedError(
                "Scent is paused. Resume Scent before making changes."
            )
        if not action_list and not clear_ledger:
            return TransactionResult()
        if self.paths.journal_file.exists():
            raise TransactionError(
                "A previous Scent transaction is still pending recovery. "
                "Resolve the pending journal before making more changes."
            )

        seen_resources: set[str] = set()
        for action in action_list:
            if action.resource_id in seen_resources:
                raise ValidationError(
                    f"Duplicate resource in transaction: {action.resource_id}"
                )
            seen_resources.add(action.resource_id)

        pre_resources: dict[str, dict[str, Any]] = {}
        for action in action_list:
            provider = self._provider(action.resource_id)
            pre_resources[action.resource_id] = provider.capture(action.resource_id)
        expected = self._expected_states(action_list, pre_resources)

        ledger_changed = ownership or clear_ledger
        old_ledger: Optional[LedgerRecord] = None
        if ledger_changed:
            old_ledger = self.ledger.load()
            if ownership:
                owned = dict(pre_resources)
                for resource_id in CSS_RESOURCE_IDS:
                    if resource_id not in owned:
                        continue
                    css_actions = [
                        action
                        for action in action_list
                        if action.resource_id == resource_id
                    ]
                    if css_actions:
                        pre_css = CssSnapshot.from_dict(owned[resource_id])
                        anticipated_css = CssSnapshot.from_dict(
                            expected[resource_id]
                        )
                        if not css_snapshot_changed(pre_css, anticipated_css):
                            owned.pop(resource_id, None)
                self.ledger.record_resources(owned)

        journal = _Journal(
            resources=pre_resources,
            ledger_changed=ledger_changed,
            old_ledger=old_ledger,
            operation=operation,
        )
        try:
            self._write_journal(journal)
        except Exception as exc:
            if ledger_changed and old_ledger is not None:
                try:
                    self.ledger.restore(old_ledger)
                except Exception as ledger_exc:
                    raise TransactionError(
                        f"Could not write transaction journal and ledger rollback "
                        f"failed: {ledger_exc}"
                    ) from exc
            if isinstance(exc, ScentError):
                raise
            raise TransactionError(
                f"Could not write transaction journal: {exc}"
            ) from exc

        try:
            for action in action_list:
                self._provider(action.resource_id).apply(action)
            for resource_id, state in expected.items():
                self._provider(resource_id).verify(resource_id, state)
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
            raise TransactionError(
                f"Scent could not complete the change: {original}"
            ) from original

        return TransactionResult(
            changed_controls=changed_controls,
            before_resources={
                resource_id: dict(snapshot)
                for resource_id, snapshot in pre_resources.items()
            },
        )

    def _write_journal(self, journal: _Journal) -> None:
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
            atomic_write_json(self.paths.journal_file, data, mode=0o600)
        except StorageError:
            raise
        except Exception as exc:
            raise StorageError(
                f"Could not write transaction journal: {exc}"
            ) from exc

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
            raise RecoveryError(
                f"Pending transaction journal is invalid: {exc}"
            ) from exc

    @staticmethod
    def _parse_journal(data: object) -> _Journal:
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
        return _Journal(
            resources=resources,
            ledger_changed=ledger_changed,
            old_ledger=old_ledger,
            operation=str(data.get("operation", "apply")),
        )

    def _remove_journal(self) -> None:
        try:
            self.paths.journal_file.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(
                f"Could not remove transaction journal: {exc}"
            ) from exc

    def _rollback(self, journal: _Journal) -> None:
        errors: list[str] = []
        for resource_id, snapshot in reversed(list(journal.resources.items())):
            try:
                self._provider(resource_id).restore(resource_id, snapshot)
            except Exception as exc:
                errors.append(f"{resource_id}: {exc}")
        if journal.ledger_changed and journal.old_ledger is not None:
            try:
                self.ledger.restore(journal.old_ledger)
            except Exception as exc:
                errors.append(f"ownership ledger: {exc}")
        if errors:
            raise TransactionError("; ".join(errors))
