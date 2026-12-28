"""One-click desktop presets."""

from __future__ import annotations

from typing import Callable

from gi.repository import Adw, Gtk

from scent.core.registry import list_presets
from scent.core.service import ControlService
from scent.views.common import (
    confirm_reset,
    run_change,
    skipped_message,
)


class PresetsView(Adw.PreferencesPage):
    def __init__(
        self,
        service: ControlService,
        window: Adw.ApplicationWindow,
        on_changed: Callable[[], None],
    ):
        super().__init__()
        self.service = service
        self.window = window
        self.on_changed = on_changed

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
        run_change(
            self.window,
            lambda: self.service.apply_preset(preset_id),
            refresh=self.on_changed,
            success_message=f"Applied '{preset.name}' preset",
            result_message=lambda result: skipped_message(self.service, result),
            error_prefix=f"Could not apply '{preset.name}'",
        )

    def reload(self) -> None:
        pass
