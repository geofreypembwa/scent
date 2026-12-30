"""Read-only Compatibility page: system info, extension check, coverage."""

from __future__ import annotations

from typing import Iterable

from gi.repository import Adw, Gdk, Gtk

from scent.core.diagnostics.compatibility import (
    FEDORA_INSTALL_COMMAND,
    SHELL_ONLY_FEATURES,
    CompatibilityReport,
    collect_report,
)
from scent.core.transactions.service import ControlService
from scent.ui.common import escape_markup, show_toast

_KIND_ICONS = {
    "conflict": "dialog-warning-symbolic",
    "warning": "dialog-warning-symbolic",
    "stale": "dialog-warning-symbolic",
    "info": "dialog-information-symbolic",
}


class CompatibilityView(Adw.PreferencesPage):
    """Shows system facts and limits. It never changes the desktop."""

    def __init__(self, service: ControlService, window: Adw.ApplicationWindow):
        super().__init__()
        self.service = service
        self.window = window
        self.set_title("Compatibility")
        self.set_icon_name("help-about-symbolic")

        self.system_group = Adw.PreferencesGroup()
        self.system_group.set_title("This System")
        self.system_group.set_description(
            "Read-only check of GNOME and the libraries Scent needs. "
            "Scent changes nothing here."
        )
        self.add(self.system_group)

        self.system_row = Adw.ActionRow()
        self.system_row.set_title("GNOME Shell")
        self.system_row.set_icon_name("dialog-information-symbolic")
        self.system_group.add(self.system_row)

        self.libraries_row = Adw.ActionRow()
        self.libraries_row.set_title("Runtime Libraries")
        self.libraries_row.set_icon_name("dialog-information-symbolic")
        self.system_group.add(self.libraries_row)

        self.packages_row = Adw.ActionRow()
        self.packages_row.set_title("Fedora Packages")
        self.packages_row.set_subtitle(
            escape_markup(
                "On a new Fedora computer, install the runtime first: "
                f"{FEDORA_INSTALL_COMMAND}"
            )
        )
        self.packages_row.set_icon_name("dialog-information-symbolic")
        copy_button = Gtk.Button.new_from_icon_name("edit-copy-symbolic")
        copy_button.set_tooltip_text("Copy package install command")
        copy_button.set_valign(Gtk.Align.CENTER)
        copy_button.add_css_class("flat")
        copy_button.connect("clicked", self._on_copy_command)
        self.packages_row.add_suffix(copy_button)
        self.system_group.add(self.packages_row)

        self.coverage_group = Adw.PreferencesGroup()
        self.coverage_group.set_title("Scent Coverage")
        self.coverage_group.set_description(
            "Counts the controls that exist in this GNOME version."
        )
        self.add(self.coverage_group)

        self.coverage_row = Adw.ActionRow()
        self.coverage_row.set_title("Available Controls")
        self.coverage_row.set_icon_name("dialog-information-symbolic")
        self.coverage_group.add(self.coverage_row)
        self._unavailable_rows: list[Adw.ActionRow] = []

        self.extensions_group = Adw.PreferencesGroup()
        self.extensions_group.set_title("Enabled GNOME Shell Extensions")
        self.extensions_group.set_description(
            "Read-only check. Scent does not install, remove, enable, "
            "or disable extensions."
        )
        self.add(self.extensions_group)
        self._extension_rows: list[Adw.ActionRow] = []

        self.shell_only_group = Adw.PreferencesGroup()
        self.shell_only_group.set_title("Needs a GNOME Shell Extension")
        self.shell_only_group.set_description(
            "These desktop parts live inside GNOME Shell. Scent's own "
            "small extensions cover some of them on the Shell Add-ons "
            "page. The rest still needs another extension."
        )
        self.add(self.shell_only_group)
        for title, reason in SHELL_ONLY_FEATURES:
            row = Adw.ActionRow()
            row.set_title(title)
            row.set_subtitle(escape_markup(reason))
            row.set_icon_name("dialog-information-symbolic")
            self.shell_only_group.add(row)

        self.reload()

    def _on_copy_command(self, _button: Gtk.Button) -> None:
        display = Gdk.Display.get_default()
        if display is None:
            show_toast(self.window, "Could not copy the command")
            return
        display.get_clipboard().set(FEDORA_INSTALL_COMMAND)
        show_toast(self.window, "Copied Fedora install command")

    @staticmethod
    def _clear_group(
        group: Adw.PreferencesGroup, rows: Iterable[Adw.ActionRow]
    ) -> None:
        for row in list(rows):
            group.remove(row)

    def reload(self) -> None:
        try:
            report = collect_report(self.service)
        except Exception as exc:
            self.system_row.set_subtitle(
                escape_markup(f"Could not read compatibility data: {exc}")
            )
            self.system_row.set_icon_name("dialog-warning-symbolic")
            return
        self._apply_report(report)

    def _apply_report(self, report: CompatibilityReport) -> None:
        self.system_row.set_subtitle(
            escape_markup(
                f"Version {report.gnome_version} detected."
                if report.gnome_version != "Unknown"
                else "GNOME Shell version could not be read."
            )
        )
        self.system_row.set_icon_name(
            "dialog-information-symbolic"
            if report.gnome_version != "Unknown"
            else "dialog-warning-symbolic"
        )

        missing = [
            name for name, version in report.libraries if version == "Missing"
        ]
        library_text = ", ".join(
            f"{name} {version}" for name, version in report.libraries
        )
        if missing:
            self.libraries_row.set_subtitle(
                escape_markup(
                    f"Missing: {', '.join(missing)}. "
                    f"Install with: {FEDORA_INSTALL_COMMAND}"
                )
            )
            self.libraries_row.set_icon_name("dialog-warning-symbolic")
        else:
            self.libraries_row.set_subtitle(
                escape_markup(f"All found: {library_text}.")
            )
            self.libraries_row.set_icon_name("dialog-information-symbolic")

        unavailable_count = len(report.unavailable)
        coverage_text = (
            f"{report.available_controls} of {report.total_controls} "
            "registered controls are available on this system."
        )
        if unavailable_count:
            coverage_text += (
                f" {unavailable_count} unavailable and listed below."
            )
        self.coverage_row.set_subtitle(escape_markup(coverage_text))
        self.coverage_row.set_icon_name(
            "dialog-warning-symbolic"
            if unavailable_count
            else "dialog-information-symbolic"
        )

        self._clear_group(self.coverage_group, self._unavailable_rows)
        self._unavailable_rows = []
        for control in report.unavailable:
            row = Adw.ActionRow()
            row.set_title(control.label)
            row.set_subtitle(escape_markup(control.reason))
            row.set_icon_name("dialog-warning-symbolic")
            self.coverage_group.add(row)
            self._unavailable_rows.append(row)

        self._clear_group(self.extensions_group, self._extension_rows)
        self._extension_rows = []
        if report.extensions_error is not None:
            row = Adw.ActionRow()
            row.set_title("Could not read enabled extensions")
            row.set_subtitle(escape_markup(report.extensions_error))
            row.set_icon_name("dialog-warning-symbolic")
            self.extensions_group.add(row)
            self._extension_rows.append(row)
        elif not report.extensions:
            row = Adw.ActionRow()
            row.set_title("No enabled GNOME Shell extensions found")
            row.set_subtitle(
                escape_markup("GNOME Shell reports no enabled extensions.")
            )
            row.set_icon_name("dialog-information-symbolic")
            self.extensions_group.add(row)
            self._extension_rows.append(row)
        else:
            for extension in report.extensions:
                row = Adw.ActionRow()
                row.set_title(extension.id)
                row.set_subtitle(escape_markup(extension.note))
                row.set_icon_name(
                    _KIND_ICONS.get(extension.kind, "dialog-information-symbolic")
                )
                self.extensions_group.add(row)
                self._extension_rows.append(row)
