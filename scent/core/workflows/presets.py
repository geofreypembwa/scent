"""Apply one-click presets, including their pinned assets and Scent extras.

A preset can carry GSettings and CSS values, verified catalog assets, Scent
Shell options, a Scent Shell add-on, and the terminal profile. Downloads and
local writes happen only when the user presses Apply for that preset.

Expected availability failures are reported as skipped items. Unexpected
failures roll back the extras completed during the same apply, so a preset
does not leave half of its assets, shell options, or terminal profile behind.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from scent.core.errors import (
    ScentError,
    TransactionError,
    UnknownControlError,
    ValidationError,
)
from scent.core.integrations.terminal_profile import TerminalProfileManager
from scent.core.settings.registry import PRESETS, get_control
from scent.core.shell.config import load_config, save_config
from scent.core.shell.extensions import ShellAddonManager
from scent.core.storage import atomic_write_bytes
from scent.core.transactions.service import ControlService, TransactionResult


def _merge_results(*results: TransactionResult) -> TransactionResult:
    changed: list[str] = []
    before: dict[str, dict[str, Any]] = {}
    skipped: list[str] = []
    for result in results:
        for control_id in result.changed_controls:
            if control_id not in changed:
                changed.append(control_id)
        for resource_id, snapshot in result.before_resources.items():
            before.setdefault(resource_id, dict(snapshot))
        for item in result.skipped_controls:
            if item not in skipped:
                skipped.append(item)
    return TransactionResult(
        changed_controls=tuple(changed),
        skipped_controls=tuple(skipped),
        before_resources=before,
    )


class _Rollback:
    """Tracks completed extras so an unexpected failure can undo them."""

    def __init__(self, service: ControlService, assets: Optional[Any]) -> None:
        self.service = service
        self.assets = assets
        self.installed_assets: list[str] = []
        self.enabled_addons: list[str] = []
        self.shell_manager: Optional[Any] = None
        self.user_extensions_changed = False
        self.terminal: Optional[Any] = None
        self.terminal_enabled = False
        self.shell_config_path: Optional[Path] = None
        self.shell_config_existed = False
        self.shell_config_data = b""
        self.shell_config_mode = 0o600
        self.shell_config_changed = False
        self.settings_result: Optional[TransactionResult] = None

    def capture_shell_config(self, path: Path) -> None:
        self.shell_config_path = path
        if path.exists():
            self.shell_config_existed = True
            self.shell_config_data = path.read_bytes()
            self.shell_config_mode = path.stat().st_mode & 0o777
        else:
            self.shell_config_existed = False
            self.shell_config_data = b""
            self.shell_config_mode = 0o600

    def rollback(self) -> list[str]:
        errors: list[str] = []
        for addon_id in reversed(self.enabled_addons):
            try:
                self.shell_manager.disable(addon_id)
            except Exception as exc:
                errors.append(f"disable shell add-on {addon_id}: {exc}")
        if self.user_extensions_changed:
            try:
                self.shell_manager.set_user_extensions_allowed(False)
            except Exception as exc:
                errors.append(f"restore shell extension permission: {exc}")
        if self.terminal_enabled:
            try:
                self.terminal.set_enabled(False)
            except Exception as exc:
                errors.append(f"restore terminal profile: {exc}")
        if self.shell_config_changed and self.shell_config_path is not None:
            try:
                if self.shell_config_existed:
                    atomic_write_bytes(
                        self.shell_config_path,
                        self.shell_config_data,
                        mode=self.shell_config_mode,
                    )
                else:
                    self.shell_config_path.unlink(missing_ok=True)
            except Exception as exc:
                errors.append(f"restore shell options: {exc}")
        for asset_id in reversed(self.installed_assets):
            try:
                self.assets.remove(asset_id)
            except Exception as exc:
                errors.append(f"remove asset {asset_id}: {exc}")
        if self.settings_result is not None and self.settings_result.before_resources:
            try:
                self.service.restore_resources(
                    self.settings_result.before_resources
                )
            except Exception as exc:
                errors.append(f"restore settings: {exc}")
        return errors


class PresetApplier:
    """Applies a preset and its optional Scent extras."""

    def __init__(
        self,
        service: ControlService,
        *,
        assets: Optional[Any] = None,
        shell_manager: Optional[Any] = None,
        terminal: Optional[Any] = None,
    ) -> None:
        self.service = service
        self.assets = assets
        self.shell_manager = shell_manager
        self.terminal = terminal

    def _default_shell_manager(self):
        if self.shell_manager is None:
            self.shell_manager = ShellAddonManager(self.service.paths)
        return self.shell_manager

    def _default_terminal(self):
        if self.terminal is None:
            self.terminal = TerminalProfileManager(self.service.paths)
        return self.terminal

    def apply(self, preset_id: str) -> TransactionResult:
        try:
            preset = PRESETS[preset_id]
        except KeyError as exc:
            raise ValidationError(f"Unknown preset: {preset_id}") from exc
        if preset.reset_all:
            return self.service.apply_preset(preset_id)

        results: list[TransactionResult] = []
        skipped: list[str] = []
        rollback = _Rollback(self.service, self.assets)
        try:
            if self.assets is not None:
                for asset_id in preset.assets:
                    try:
                        if not self.assets.is_installed(asset_id):
                            results.append(self.assets.install(asset_id))
                            rollback.installed_assets.append(asset_id)
                    except ScentError:
                        skipped.append(asset_id)

            rollback.settings_result = self.service.apply_preset(preset_id)
            results.append(rollback.settings_result)

            if preset.shell_options:
                try:
                    path = self.service.paths.shell_config_file
                    rollback.capture_shell_config(path)
                    config = load_config(path).updated(
                        dict(preset.shell_options)
                    )
                    save_config(path, config)
                    rollback.shell_config_changed = True
                except ScentError:
                    skipped.append("scent-shell-options")

            if preset.shell_addons:
                manager = self._default_shell_manager()
                rollback.shell_manager = manager
                try:
                    if not manager.user_extensions_allowed():
                        manager.set_user_extensions_allowed(True)
                        rollback.user_extensions_changed = True
                except ScentError:
                    for addon_id in preset.shell_addons:
                        if addon_id not in skipped:
                            skipped.append(addon_id)
                else:
                    for addon_id in preset.shell_addons:
                        try:
                            if not manager.is_active(addon_id):
                                manager.enable(addon_id)
                                rollback.enabled_addons.append(addon_id)
                        except ScentError:
                            skipped.append(addon_id)

            if preset.terminal_profile:
                try:
                    terminal = self._default_terminal()
                    rollback.terminal = terminal
                    if not terminal.is_enabled():
                        terminal.set_enabled(True)
                        rollback.terminal_enabled = True
                except ScentError:
                    skipped.append("terminal-profile")
        except BaseException as exc:
            rollback_errors = rollback.rollback()
            if rollback_errors:
                raise TransactionError(
                    "Preset failed and cleanup was incomplete: "
                    + "; ".join(rollback_errors)
                ) from exc
            raise

        result = _merge_results(*results)
        ordered = list(result.skipped_controls)
        for item in skipped:
            if item not in ordered:
                ordered.append(item)
        return TransactionResult(
            changed_controls=result.changed_controls,
            skipped_controls=tuple(ordered),
            before_resources=result.before_resources,
        )


def skipped_label(control_id: str) -> str:
    try:
        return get_control(control_id).label
    except UnknownControlError:
        labels = {
            "theme-mactahoe-dark": "MacTahoe Dark GTK Theme",
            "cursors-mactahoe": "MacTahoe Cursors",
            "sound-mackali": "macKali Sound Theme",
            "wallpaper-alpine-meadow": "Alpine Meadow wallpaper",
            "monitor": "Scent Shell (Top Bar)",
            "terminal-profile": "GNOME Terminal Profile",
            "scent-shell-options": "Scent Shell options",
        }
        return labels.get(control_id, control_id)
