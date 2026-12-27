"""Top bar clock, indicator, and compact styling controls."""

from __future__ import annotations

from typing import Callable

from gi.repository import Adw, Gtk

from scent.core.service import ControlService
from scent.views.common import run_change


class TopBarView(Adw.PreferencesPage):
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

        self.set_title("Top Bar")
        self.set_icon_name("preferences-system-time-symbolic")

        self._build_clock_group()
        self._build_battery_group()
        self._build_styling_group()
        self.reload()

    def _build_clock_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Clock and Calendar")
        group.set_description("Customize how the date and time appear in the top bar.")
        self.add(group)

        self.weekday_row = Adw.SwitchRow()
        self.weekday_row.set_title("Show Weekday")
        self.weekday_row.set_subtitle("Display the current day of the week (for example, Mon)")
        self.weekday_row.connect(
            "notify::active", self._on_bool_changed, "topbar.show_weekday"
        )
        group.add(self.weekday_row)

        self.seconds_row = Adw.SwitchRow()
        self.seconds_row.set_title("Show Seconds")
        self.seconds_row.set_subtitle("Display seconds in the clock")
        self.seconds_row.connect(
            "notify::active", self._on_bool_changed, "topbar.show_seconds"
        )
        group.add(self.seconds_row)

        self.format_row = Adw.ComboRow()
        self.format_row.set_title("Time Format")
        self.format_options = [
            ("24h", "24-Hour (14:30)"),
            ("12h", "12-Hour AM/PM (2:30 PM)"),
        ]
        self.format_row.set_model(
            Gtk.StringList.new([label for _value, label in self.format_options])
        )
        self.format_row.connect("notify::selected", self._on_format_changed)
        group.add(self.format_row)

    def _build_battery_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("System Indicators")
        self.add(group)

        self.battery_row = Adw.SwitchRow()
        self.battery_row.set_title("Show Battery Percentage")
        self.battery_row.set_subtitle("Always display the numeric battery percentage")
        self.battery_row.connect(
            "notify::active", self._on_bool_changed, "topbar.show_battery_percentage"
        )
        group.add(self.battery_row)

    def _build_styling_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Compact Styling")
        group.set_description("Reduce padding through Scent's managed stylesheet block.")
        self.add(group)

        self.compact_row = Adw.SwitchRow()
        self.compact_row.set_title("Compact UI Padding")
        self.compact_row.set_subtitle("Reduce padding in header bars and titlebar controls")
        self.compact_row.connect("notify::active", self._on_compact_toggled)
        group.add(self.compact_row)

    def reload(self) -> None:
        self._updating_ui = True
        try:
            self.weekday_row.set_active(bool(self.service.get_value("topbar.show_weekday")))
            self.seconds_row.set_active(bool(self.service.get_value("topbar.show_seconds")))
            self.battery_row.set_active(
                bool(self.service.get_value("topbar.show_battery_percentage"))
            )

            clock_format = self.service.get_value("topbar.clock_format")
            self.format_row.set_selected(
                next(
                    (
                        index
                        for index, (value, _label) in enumerate(self.format_options)
                        if value == clock_format
                    ),
                    0,
                )
            )
            css_values = self.service.get_css_values()
            self.compact_row.set_active(css_values["topbar.compact_headers"])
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
            error_prefix="Could not update top bar settings",
        )

    def _on_format_changed(self, *_args) -> None:
        if self._updating_ui:
            return
        index = self.format_row.get_selected()
        if 0 <= index < len(self.format_options):
            value = self.format_options[index][0]
            run_change(
                self.window,
                lambda: self.service.set_value("topbar.clock_format", value),
                refresh=self.on_changed,
                error_prefix="Could not set the clock format",
            )

    def _on_compact_toggled(self, row: Adw.SwitchRow, *_args) -> None:
        if self._updating_ui:
            return
        value = row.get_active()
        run_change(
            self.window,
            lambda: self.service.set_value("topbar.compact_headers", value),
            refresh=self.on_changed,
            success_message="Compact styling updated; restart apps to refresh their padding",
            error_prefix="Could not update the stylesheet",
        )
