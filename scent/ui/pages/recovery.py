"""Recovery page for reverting Scent changes and resetting GNOME defaults."""

from __future__ import annotations

from typing import Callable

from gi.repository import Adw, Gtk

from scent.core.transactions.service import ControlService
from scent.ui.common import (
    confirm_action,
    confirm_reset,
    escape_markup,
    run_change,
    skipped_message,
)


class RecoveryView(Adw.PreferencesPage):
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

        self.set_title("Recovery")
        self.set_icon_name("view-refresh-symbolic")

        group = Adw.PreferencesGroup()
        group.set_title("Safety and Recovery")
        group.set_description(
            "Undo changes Scent made or return available supported settings to GNOME defaults."
        )
        self.add(group)

        self.recovery_status_row = Adw.ActionRow()
        self.recovery_status_row.set_title("Scent State")
        self.recovery_status_row.set_icon_name("dialog-information-symbolic")
        group.add(self.recovery_status_row)

        self.revert_row = Adw.ActionRow()
        self.revert_row.set_title("Revert Scent Changes")
        self.revert_row.set_subtitle(
            "Restore settings and CSS recorded in Scent's ownership ledger"
        )
        self.revert_button = Gtk.Button()
        self.revert_button.set_label("Revert")
        self.revert_button.set_valign(Gtk.Align.CENTER)
        self.revert_button.connect("clicked", self._on_revert_clicked)
        self.revert_row.add_suffix(self.revert_button)
        group.add(self.revert_row)

        self.reset_row = Adw.ActionRow()
        self.reset_row.set_title("Reset to GNOME Defaults")
        self.reset_row.set_subtitle(
            "Reset all available supported settings and remove Scent-managed CSS"
        )
        self.reset_button = Gtk.Button()
        self.reset_button.set_label("Reset")
        self.reset_button.set_valign(Gtk.Align.CENTER)
        self.reset_button.add_css_class("destructive-action")
        self.reset_button.connect("clicked", self._on_reset_clicked)
        self.reset_row.add_suffix(self.reset_button)
        group.add(self.reset_row)
        self.reload()

    def _refresh_recovery(self) -> None:
        state_error: str | None = None
        try:
            owned = self.service.has_owned_changes()
        except Exception as exc:
            owned = None
            state_error = str(exc)
        try:
            resettable = self.service.has_resettable_changes()
        except Exception as exc:
            resettable = None
            if state_error is None:
                state_error = str(exc)

        self.revert_button.set_sensitive(True if owned is None else owned)
        self.reset_button.set_sensitive(
            True if resettable is None else resettable
        )

        if state_error is not None:
            self.recovery_status_row.set_subtitle(
                escape_markup(
                    f"Some ownership state could not be checked: {state_error}"
                )
            )
            self.recovery_status_row.set_icon_name("dialog-warning-symbolic")
            return

        self.recovery_status_row.set_icon_name("dialog-information-symbolic")
        if owned:
            text = (
                "Scent has recorded changes it can revert. Resetting resets all "
                "available settings and removes managed CSS."
            )
        elif resettable:
            text = (
                "Supported settings differ from GNOME defaults or Scent manages "
                "CSS. Revert is unavailable because no Scent ownership record exists."
            )
        else:
            text = (
                "No Scent-owned changes are recorded and available supported "
                "settings match their defaults."
            )
        self.recovery_status_row.set_subtitle(escape_markup(text))

    def _on_revert_clicked(self, _button: Gtk.Button) -> None:
        def _revert() -> None:
            run_change(
                self.window,
                self.service.revert_owned,
                refresh=self.on_changed,
                success_message="Reverted Scent-managed changes",
                result_message=lambda result: skipped_message(
                    self.service, result
                ),
                error_prefix="Could not revert Scent changes",
            )

        confirm_action(
            self.window,
            heading="Revert Scent changes?",
            body=(
                "Settings and stylesheet content recorded in Scent's ownership "
                "ledger will be restored to their pre-Scent values. Changes made "
                "outside Scent are not touched."
            ),
            confirm_label="Revert",
            on_confirm=_revert,
            destructive=True,
        )

    def _on_reset_clicked(self, _button: Gtk.Button) -> None:
        confirm_reset(self.window, self.service, self.on_changed)

    def reload(self) -> None:
        self._refresh_recovery()
