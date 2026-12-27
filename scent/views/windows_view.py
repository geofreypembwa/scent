"""Window button layout, focus, and tiling controls."""

from __future__ import annotations

from typing import Callable

from gi.repository import Adw, Gtk

from scent.core.layout import (
    build_button_layout,
    parse_button_layout,
    window_button_state,
)
from scent.core.service import ControlService
from scent.views.common import run_change


class WindowsView(Adw.PreferencesPage):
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

        self.set_title("Windows")
        self.set_icon_name("window-new-symbolic")

        self._build_controls_group()
        self._build_actions_group()
        self._build_tiling_group()
        self.reload()

        self.service.connect_changed(
            "windows.button_layout", lambda _control_id, _value: self.reload()
        )

    def _build_controls_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Titlebar Buttons")
        group.set_description("Control the placement and visibility of window buttons.")
        self.add(group)

        self.placement_row = Adw.ComboRow()
        self.placement_row.set_title("Button Placement")
        self.placement_row.set_subtitle(
            "Choose whether window controls appear on the left or right"
        )
        self.placement_row.set_model(
            Gtk.StringList.new(["Right (Standard)", "Left (macOS-style)"])
        )
        self.placement_row.connect("notify::selected", self._on_controls_changed)
        group.add(self.placement_row)

        self.show_close_row = Adw.SwitchRow()
        self.show_close_row.set_title("Show Close Button")
        self.show_close_row.connect("notify::active", self._on_controls_changed)
        group.add(self.show_close_row)

        self.show_min_row = Adw.SwitchRow()
        self.show_min_row.set_title("Show Minimize Button")
        self.show_min_row.connect("notify::active", self._on_controls_changed)
        group.add(self.show_min_row)

        self.show_max_row = Adw.SwitchRow()
        self.show_max_row.set_title("Show Maximize Button")
        self.show_max_row.connect("notify::active", self._on_controls_changed)
        group.add(self.show_max_row)

    def _build_actions_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Window Interactions")
        group.set_description("Configure titlebar clicking and window focusing behavior.")
        self.add(group)

        self.double_click_row = Adw.ComboRow()
        self.double_click_row.set_title("Titlebar Double-Click")
        self.double_click_row.set_subtitle("Action when double-clicking the titlebar")
        self.double_click_options = [
            ("toggle-maximize", "Toggle Maximize"),
            ("minimize", "Minimize Window"),
            ("toggle-shade", "Shade / Roll up"),
            ("none", "Do Nothing"),
        ]
        self.double_click_row.set_model(
            Gtk.StringList.new(
                [label for _value, label in self.double_click_options]
            )
        )
        self.double_click_row.connect("notify::selected", self._on_double_click_changed)
        group.add(self.double_click_row)

        self.focus_row = Adw.ComboRow()
        self.focus_row.set_title("Focus Mode")
        self.focus_row.set_subtitle("How windows become active")
        self.focus_options = [
            ("click", "Click to Focus (Default)"),
            ("sloppy", "Focus on Hover (Sloppy)"),
            ("mouse", "Focus strictly with Mouse"),
        ]
        self.focus_row.set_model(
            Gtk.StringList.new([label for _value, label in self.focus_options])
        )
        self.focus_row.connect("notify::selected", self._on_focus_changed)
        group.add(self.focus_row)

    def _build_tiling_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Multitasking and Tiling")
        self.add(group)

        self.tiling_row = Adw.SwitchRow()
        self.tiling_row.set_title("Edge Snapping and Tiling")
        self.tiling_row.set_subtitle(
            "Snap windows side-by-side when dragged to screen edges"
        )
        self.tiling_row.connect("notify::active", self._on_tiling_changed)
        group.add(self.tiling_row)

    def reload(self) -> None:
        self._updating_ui = True
        try:
            layout = self.service.get_value("windows.button_layout")
            parse_button_layout(layout)
            state = window_button_state(layout)
            self.placement_row.set_selected(1 if state.placement == "left" else 0)
            self.show_close_row.set_active(state.close)
            self.show_min_row.set_active(state.minimize)
            self.show_max_row.set_active(state.maximize)

            double_click = self.service.get_value("windows.double_click")
            self.double_click_row.set_selected(
                next(
                    (
                        index
                        for index, (value, _label) in enumerate(self.double_click_options)
                        if value == double_click
                    ),
                    0,
                )
            )

            focus = self.service.get_value("windows.focus_mode")
            self.focus_row.set_selected(
                next(
                    (
                        index
                        for index, (value, _label) in enumerate(self.focus_options)
                        if value == focus
                    ),
                    0,
                )
            )
            self.tiling_row.set_active(
                bool(self.service.get_value("windows.edge_tiling"))
            )
        finally:
            self._updating_ui = False

    def _apply_controls(self) -> None:
        placement = "left" if self.placement_row.get_selected() == 1 else "right"
        show_close = self.show_close_row.get_active()
        show_minimize = self.show_min_row.get_active()
        show_maximize = self.show_max_row.get_active()

        def operation() -> None:
            current_layout = self.service.get_value("windows.button_layout")
            state = window_button_state(current_layout)
            layout = build_button_layout(
                placement=placement,
                show_close=show_close,
                show_minimize=show_minimize,
                show_maximize=show_maximize,
                left_specials=state.left_specials,
                right_specials=state.right_specials,
            )
            self.service.set_value("windows.button_layout", layout)

        run_change(
            self.window,
            operation,
            refresh=self.on_changed,
            error_prefix="Could not change window buttons",
        )

    def _on_controls_changed(self, *_args) -> None:
        if self._updating_ui:
            return
        self._apply_controls()

    def _on_double_click_changed(self, *_args) -> None:
        if self._updating_ui:
            return
        index = self.double_click_row.get_selected()
        if 0 <= index < len(self.double_click_options):
            value = self.double_click_options[index][0]
            run_change(
                self.window,
                lambda: self.service.set_value("windows.double_click", value),
                refresh=self.on_changed,
                error_prefix="Could not change titlebar double-click behavior",
            )

    def _on_focus_changed(self, *_args) -> None:
        if self._updating_ui:
            return
        index = self.focus_row.get_selected()
        if 0 <= index < len(self.focus_options):
            value = self.focus_options[index][0]
            run_change(
                self.window,
                lambda: self.service.set_value("windows.focus_mode", value),
                refresh=self.on_changed,
                error_prefix="Could not change the focus mode",
            )

    def _on_tiling_changed(self, row: Adw.SwitchRow, *_args) -> None:
        if self._updating_ui:
            return
        value = row.get_active()
        run_change(
            self.window,
            lambda: self.service.set_value("windows.edge_tiling", value),
            refresh=self.on_changed,
            error_prefix="Could not change edge tiling",
        )
