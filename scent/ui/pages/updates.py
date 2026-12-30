"""Updates page with manual update checks and optional notifications."""

from __future__ import annotations

from typing import Optional

from gi.repository import Adw, Gio, GLib, Gtk

from scent.core.diagnostics.updates import UpdateChecker
from scent.ui.common import escape_markup, show_toast


class UpdatesView(Adw.PreferencesPage):
    def __init__(
        self,
        updates: Optional[UpdateChecker],
        window: Adw.ApplicationWindow,
    ):
        super().__init__()
        self.updates = updates
        self.window = window
        self._updating_updates = False

        self.set_title("Updates")
        self.set_icon_name("software-update-available-symbolic")

        if self.updates is None:
            return

        group = Adw.PreferencesGroup()
        group.set_title("Updates")
        group.set_description(
            "Update checks run only when you press Check. Scent never checks at startup."
        )
        self.add(group)

        self.update_row = Adw.ActionRow()
        self.update_row.set_title("Check for Updates")
        self.update_row.set_subtitle(
            f"Installed version {self.updates.current_version}"
        )
        self.update_row.set_icon_name("software-update-available-symbolic")
        self.check_button = Gtk.Button()
        self.check_button.set_label("Check")
        self.check_button.set_valign(Gtk.Align.CENTER)
        self.check_button.connect("clicked", self._on_check_updates)
        self.update_row.add_suffix(self.check_button)
        group.add(self.update_row)

        self.notify_row = Adw.SwitchRow()
        self.notify_row.set_title("Update Notification")
        self.notify_row.set_subtitle(
            "Send a desktop notification when a manual check finds a new version."
        )
        self._updating_updates = True
        try:
            self.notify_row.set_active(self.updates.notify_enabled())
        except Exception:
            self.notify_row.set_active(False)
        finally:
            self._updating_updates = False
        self.notify_row.connect("notify::active", self._on_notify_toggled)
        group.add(self.notify_row)

    def _on_notify_toggled(
        self, row: Adw.SwitchRow, _pspec
    ) -> None:
        if self._updating_updates or self.updates is None:
            return
        try:
            self.updates.set_notify_enabled(row.get_active())
        except Exception as exc:
            show_toast(self.window, f"Could not save update options: {exc}")
            self._updating_updates = True
            try:
                row.set_active(self.updates.notify_enabled())
            except Exception:
                pass
            finally:
                self._updating_updates = False

    def _on_check_updates(self, _button: Gtk.Button) -> None:
        if self.updates is None:
            return
        checker = self.updates
        self.update_row.set_subtitle("Checking for updates...")
        self.check_button.set_sensitive(False)
        try:
            info = checker.check()
        except Exception as exc:
            self.check_button.set_sensitive(True)
            message = str(exc)
            if not message.startswith("Could not check for updates:"):
                message = f"Could not check for updates: {message}"
            self.update_row.set_subtitle(escape_markup(message))
            show_toast(self.window, message)
            return
        self.check_button.set_sensitive(True)
        if info.newer:
            self.update_row.set_subtitle(
                escape_markup(
                    f"Update available: {info.latest} (installed {info.current}). "
                    f"Get it at {info.url}"
                )
            )
            show_toast(
                self.window,
                f"Scent {info.latest} is available.",
            )
            if checker.notify_enabled():
                self._send_update_notification(info)
        else:
            self.update_row.set_subtitle(
                f"Scent is up to date (version {info.current})."
            )
            show_toast(self.window, "Scent is up to date.")

    def _send_update_notification(self, info: object) -> None:
        try:
            app = self.window.get_application()
            if app is None:
                return
            notification = Gio.Notification.new("Scent update available")
            notification.set_body(
                f"Version {info.latest} is available (installed {info.current})."
            )
            app.send_notification("scent-update", notification)
            GLib.idle_add(lambda: False)
        except Exception:
            pass

    def reload(self) -> None:
        pass
