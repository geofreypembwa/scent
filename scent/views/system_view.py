"""Touchpad, workspace, and hot-corner controls."""

from __future__ import annotations

from typing import Callable

from gi.repository import Adw, Gtk

from scent.core.service import ControlService
from scent.views.common import run_change


class SystemView(Adw.PreferencesPage):
    def __init__(
        self,
        service: ControlService,
        window: Adw.PreferencesWindow,
        on_changed: Callable[[], None],
    ):
        super().__init__()
        self.service = service
        self.window = window
        self.on_changed = on_changed
        self._updating_ui = False

        self.set_title("System")
        self.set_icon_name("preferences-system-symbolic")

        self._build_touchpad_group()
        self._build_workspaces_group()
        self.reload()

    def _build_touchpad_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Touchpad and Navigation")
        group.set_description("Fine-tune touchpad responsiveness and gesture behavior.")
        self.add(group)

        self.tap_row = Adw.SwitchRow()
        self.tap_row.set_title("Tap to Click")
        self.tap_row.set_subtitle("Tap the touchpad with one finger to click")
        self.tap_row.connect(
            "notify::active", self._on_bool_changed, "system.tap_to_click"
        )
        group.add(self.tap_row)

        self.scroll_row = Adw.SwitchRow()
        self.scroll_row.set_title("Natural Scrolling")
        self.scroll_row.set_subtitle(
            "Content moves in the direction of your fingers (reverse scroll)"
        )
        self.scroll_row.connect(
            "notify::active", self._on_bool_changed, "system.natural_scroll"
        )
        group.add(self.scroll_row)

        self.speed_row = Adw.SpinRow()
        self.speed_row.set_title("Touchpad Pointer Speed")
        adjustment = Gtk.Adjustment.new(0.0, -1.0, 1.0, 0.05, 0.1, 0)
        self.speed_row.set_adjustment(adjustment)
        self.speed_row.set_digits(2)
        self.speed_row.connect("notify::value", self._on_speed_changed)
        group.add(self.speed_row)

    def _build_workspaces_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Workspaces and Overview")
        self.add(group)

        self.dynamic_ws_row = Adw.SwitchRow()
        self.dynamic_ws_row.set_title("Dynamic Workspaces")
        self.dynamic_ws_row.set_subtitle(
            "Automatically create or remove empty workspaces on demand"
        )
        self.dynamic_ws_row.connect(
            "notify::active", self._on_bool_changed, "system.dynamic_workspaces"
        )
        group.add(self.dynamic_ws_row)

        self.hot_corner_row = Adw.SwitchRow()
        self.hot_corner_row.set_title("Top-Left Hot Corner")
        self.hot_corner_row.set_subtitle(
            "Pushing the pointer into the top-left corner opens the Activities overview"
        )
        self.hot_corner_row.connect(
            "notify::active", self._on_bool_changed, "system.hot_corner"
        )
        group.add(self.hot_corner_row)

    def reload(self) -> None:
        self._updating_ui = True
        try:
            self.tap_row.set_active(bool(self.service.get_value("system.tap_to_click")))
            self.scroll_row.set_active(
                bool(self.service.get_value("system.natural_scroll"))
            )
            self.speed_row.set_value(self.service.get_value("system.pointer_speed"))
            self.dynamic_ws_row.set_active(
                bool(self.service.get_value("system.dynamic_workspaces"))
            )
            self.hot_corner_row.set_active(
                bool(self.service.get_value("system.hot_corner"))
            )
        finally:
            self._updating_ui = False

    def _on_bool_changed(self, row: Adw.SwitchRow, _param, control_id: str) -> None:
        if self._updating_ui:
            return
        value = row.get_active()
        run_change(
            self.window,
            lambda: self.service.set_value(control_id, value),
            refresh=self.on_changed,
            error_prefix="Could not update system settings",
        )

    def _on_speed_changed(self, row: Adw.SpinRow, *_args) -> None:
        if self._updating_ui:
            return
        value = round(float(row.get_value()), 2)
        run_change(
            self.window,
            lambda: self.service.set_value("system.pointer_speed", value),
            refresh=self.on_changed,
            error_prefix="Could not change touchpad pointer speed",
        )
