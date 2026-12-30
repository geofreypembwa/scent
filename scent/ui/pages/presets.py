"""One-click desktop presets."""

from __future__ import annotations

from typing import Any, Callable, Optional

from gi.repository import Adw, Gtk

from scent.core.workflows.presets import PresetApplier, skipped_label
from scent.core.settings.registry import list_presets
from scent.core.transactions.service import ControlService, TransactionResult
from scent.ui.common import confirm_reset, run_change


class PresetsView(Adw.PreferencesPage):
    def __init__(
        self,
        service: ControlService,
        window: Adw.ApplicationWindow,
        on_changed: Callable[[], None],
        assets: Optional[Any] = None,
    ):
        super().__init__()
        self.service = service
        self.window = window
        self.on_changed = on_changed
        self.applier = PresetApplier(service, assets=assets)

        self.set_title("Presets")
        self.set_icon_name("starred-symbolic")

        group = Adw.PreferencesGroup()
        group.set_title("One-Click Desktop Presets")
        group.set_description(
            "Apply coordinated settings without installing extensions or conflicting tweaks."
        )
        self.add(group)

        for preset in list_presets():
            row = Adw.ActionRow()
            row.set_title(preset.name)
            row.set_subtitle(preset.description)
            row.set_icon_name(preset.icon)

            apply_button = Gtk.Button()
            apply_button.set_label("Apply")
            apply_button.set_valign(Gtk.Align.CENTER)
            apply_button.add_css_class("suggested-action")
            apply_button.connect("clicked", self._on_apply_preset, preset.id)
            row.add_suffix(apply_button)
            group.add(row)

    def _on_apply_preset(self, _button: Gtk.Button, preset_id: str) -> None:
        preset = next((item for item in list_presets() if item.id == preset_id), None)
        if preset is None:
            return
        if preset_id == "gnome_default":
            confirm_reset(self.window, self.service, self.on_changed)
            return
        def _apply() -> TransactionResult:
            return self.applier.apply(preset_id)

        def _result_message(result: object) -> Optional[str]:
            if not isinstance(result, TransactionResult):
                return None
            if not result.skipped_controls:
                return None
            labels = [
                skipped_label(item) for item in result.skipped_controls
            ]
            return f"Skipped: {', '.join(labels)}."

        run_change(
            self.window,
            _apply,
            refresh=self.on_changed,
            success_message=f"Applied '{preset.name}' preset",
            result_message=_result_message,
            error_prefix=f"Could not apply '{preset.name}'",
        )

    def reload(self) -> None:
        pass
