"""Appearance, themes, typography, and managed CSS controls."""

from __future__ import annotations

from typing import Callable

from gi.repository import Adw, Gtk

from scent.core.service import ControlService
from scent.views.common import run_change


class AppearanceView(Adw.PreferencesPage):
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

        self.set_title("Appearance")
        self.set_icon_name("applications-graphics-symbolic")

        self._build_theme_group()
        self._build_typography_group()
        self._build_css_tweaks_group()
        self.reload()

    def _build_theme_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Color and Theme")
        group.set_description("Customize the color scheme and desktop accent color.")
        self.add(group)

        self.scheme_row = Adw.ComboRow()
        self.scheme_row.set_title("Color Scheme")
        self.scheme_options = [
            ("prefer-dark", "Dark Mode"),
            ("default", "Light Mode"),
            ("prefer-light", "Force Light"),
        ]
        self.scheme_row.set_model(
            Gtk.StringList.new([label for _value, label in self.scheme_options])
        )
        self.scheme_row.connect("notify::selected", self._on_scheme_changed)
        group.add(self.scheme_row)

        self.accent_row = Adw.ComboRow()
        self.accent_row.set_title("System Accent Color")
        self.accent_row.set_subtitle(
            "Affects buttons, selections, switches, and system highlights"
        )
        self.accent_options = [
            ("teal", "Teal"),
            ("blue", "Blue"),
            ("green", "Green"),
            ("yellow", "Yellow"),
            ("orange", "Orange"),
            ("red", "Red"),
            ("pink", "Pink"),
            ("purple", "Purple"),
            ("slate", "Slate"),
        ]
        self.accent_row.set_model(
            Gtk.StringList.new([label for _value, label in self.accent_options])
        )
        self.accent_row.connect("notify::selected", self._on_accent_changed)
        group.add(self.accent_row)

        self.animations_row = Adw.SwitchRow()
        self.animations_row.set_title("Desktop Animations")
        self.animations_row.set_subtitle(
            "Smooth window transitions. Turn off for instant UI response."
        )
        self.animations_row.connect("notify::active", self._on_animations_toggled)
        group.add(self.animations_row)

    def _build_typography_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Typography and Scaling")
        self.add(group)

        self.scale_row = Adw.SpinRow()
        self.scale_row.set_title("Text Scaling Factor")
        self.scale_row.set_subtitle(
            "Adjust interface text size without changing display resolution"
        )
        adjustment = Gtk.Adjustment.new(1.0, 0.75, 2.0, 0.05, 0.1, 0)
        self.scale_row.set_adjustment(adjustment)
        self.scale_row.set_digits(2)
        self.scale_row.connect("notify::value", self._on_scale_changed)
        group.add(self.scale_row)

    def _build_css_tweaks_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Managed CSS Tweaks")
        group.set_description(
            "Scent applies these visual tweaks in a bounded block in your GTK stylesheet."
        )
        self.add(group)

        self.rounded_row = Adw.SwitchRow()
        self.rounded_row.set_title("Modern Rounded Corners")
        self.rounded_row.set_subtitle("Apply rounded corners to application windows")
        self.rounded_row.connect("notify::active", self._on_rounded_toggled)
        group.add(self.rounded_row)

        self.borders_row = Adw.SwitchRow()
        self.borders_row.set_title("Subtle Window Outlines")
        self.borders_row.set_subtitle(
            "Add a fine border and shadow to client-side decorated windows"
        )
        self.borders_row.connect("notify::active", self._on_borders_toggled)
        group.add(self.borders_row)

    def reload(self) -> None:
        self._updating_ui = True
        try:
            scheme = self.service.get_value("appearance.color_scheme")
            self.scheme_row.set_selected(
                next(
                    (index for index, (value, _label) in enumerate(self.scheme_options) if value == scheme),
                    0,
                )
            )

            accent = self.service.get_value("appearance.accent_color")
            self.accent_row.set_selected(
                next(
                    (index for index, (value, _label) in enumerate(self.accent_options) if value == accent),
                    0,
                )
            )

            self.animations_row.set_active(
                bool(self.service.get_value("appearance.animations"))
            )
            self.scale_row.set_value(self.service.get_value("appearance.text_scale"))
            css_values = self.service.get_css_values()
            self.rounded_row.set_active(css_values["appearance.rounded_corners"])
            self.borders_row.set_active(css_values["appearance.subtle_borders"])
        finally:
            self._updating_ui = False

    def _on_scheme_changed(self, *_args) -> None:
        if self._updating_ui:
            return
        index = self.scheme_row.get_selected()
        if 0 <= index < len(self.scheme_options):
            value = self.scheme_options[index][0]
            run_change(
                self.window,
                lambda: self.service.set_value("appearance.color_scheme", value),
                refresh=self.on_changed,
                error_prefix="Could not set the color scheme",
            )

    def _on_accent_changed(self, *_args) -> None:
        if self._updating_ui:
            return
        index = self.accent_row.get_selected()
        if 0 <= index < len(self.accent_options):
            value = self.accent_options[index][0]
            run_change(
                self.window,
                lambda: self.service.set_value("appearance.accent_color", value),
                refresh=self.on_changed,
                error_prefix="Could not set the accent color",
            )

    def _on_animations_toggled(self, row: Adw.SwitchRow, *_args) -> None:
        if self._updating_ui:
            return
        value = row.get_active()
        run_change(
            self.window,
            lambda: self.service.set_value("appearance.animations", value),
            refresh=self.on_changed,
            error_prefix="Could not change animation settings",
        )

    def _on_scale_changed(self, row: Adw.SpinRow, *_args) -> None:
        if self._updating_ui:
            return
        value = round(float(row.get_value()), 2)
        run_change(
            self.window,
            lambda: self.service.set_value("appearance.text_scale", value),
            refresh=self.on_changed,
            error_prefix="Could not change text scaling",
        )

    def _on_rounded_toggled(self, row: Adw.SwitchRow, *_args) -> None:
        if self._updating_ui:
            return
        value = row.get_active()
        run_change(
            self.window,
            lambda: self.service.set_value("appearance.rounded_corners", value),
            refresh=self.on_changed,
            success_message="Window corner style updated",
            error_prefix="Could not update the stylesheet",
        )

    def _on_borders_toggled(self, row: Adw.SwitchRow, *_args) -> None:
        if self._updating_ui:
            return
        value = row.get_active()
        run_change(
            self.window,
            lambda: self.service.set_value("appearance.subtle_borders", value),
            refresh=self.on_changed,
            success_message="Window outline style updated",
            error_prefix="Could not update the stylesheet",
        )
