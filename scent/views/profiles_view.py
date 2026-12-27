"""Profile save and restore controls."""

from __future__ import annotations

from typing import Callable

from gi.repository import Adw, Gtk

from scent.core.profiles import ProfileManager
from scent.core.service import ControlService
from scent.views.common import run_change, show_toast


class ProfilesView(Adw.PreferencesPage):
    def __init__(
        self,
        service: ControlService,
        window: Adw.PreferencesWindow,
        on_changed: Callable[[], None],
        profile_manager: ProfileManager,
    ):
        super().__init__()
        self.service = service
        self.window = window
        self.on_changed = on_changed
        self.profile_manager = profile_manager
        self._saved_rows: list[Adw.ActionRow] = []

        self.set_title("Backup and Profiles")
        self.set_icon_name("document-save-symbolic")

        self._build_backup_group()
        self._build_saved_profiles_group()

    def _build_backup_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Save Current Configuration")
        group.set_description(
            "Snapshot supported settings and managed CSS into a portable .scent profile."
        )
        self.add(group)

        self.name_entry = Adw.EntryRow()
        self.name_entry.set_title("Profile Name")
        self.name_entry.set_text("My Custom Desktop")
        group.add(self.name_entry)

        save_row = Adw.ActionRow()
        save_row.set_title("Create Profile")
        save_row.set_subtitle("Stores the profile in Scent's profiles directory")

        save_button = Gtk.Button()
        save_button.set_label("Save Profile")
        save_button.set_valign(Gtk.Align.CENTER)
        save_button.add_css_class("suggested-action")
        save_button.connect("clicked", self._on_save_clicked)
        save_row.add_suffix(save_button)
        group.add(save_row)

    def _build_saved_profiles_group(self) -> None:
        self.saved_group = Adw.PreferencesGroup()
        self.saved_group.set_title("Saved Profiles")
        self.saved_group.set_description("Restore a saved desktop configuration.")
        self.add(self.saved_group)
        self._refresh_saved_profiles()

    def _clear_saved_rows(self) -> None:
        for row in self._saved_rows:
            self.saved_group.remove(row)
        self._saved_rows.clear()

    def _refresh_saved_profiles(self) -> None:
        self._clear_saved_rows()
        profiles = self.profile_manager.list_saved_profiles()
        if not profiles:
            empty_row = Adw.ActionRow()
            empty_row.set_title("No saved profiles yet")
            empty_row.set_subtitle("Create your first profile above")
            self.saved_group.add(empty_row)
            self._saved_rows.append(empty_row)
            return

        for profile in profiles:
            row = Adw.ActionRow()
            row.set_title(profile.name)
            filename = profile.path.name if profile.path is not None else "profile"
            if profile.description:
                row.set_subtitle(f"{profile.description} — {filename}")
            else:
                row.set_subtitle(f"File: {filename}")
            row.set_icon_name("document-properties-symbolic")

            apply_button = Gtk.Button()
            apply_button.set_label("Restore")
            apply_button.set_valign(Gtk.Align.CENTER)
            apply_button.connect(
                "clicked", self._on_restore_clicked, profile
            )
            row.add_suffix(apply_button)
            self.saved_group.add(row)
            self._saved_rows.append(row)

    def _on_save_clicked(self, _button: Gtk.Button) -> None:
        name = self.name_entry.get_text().strip() or "Custom Desktop"
        try:
            saved = self.profile_manager.save_profile(name)
        except Exception as exc:
            show_toast(self.window, f"Could not save profile: {exc}")
            return
        self._refresh_saved_profiles()
        filename = saved.path.name if saved.path is not None else name
        show_toast(self.window, f"Saved profile to {filename}")

    def _on_restore_clicked(
        self, _button: Gtk.Button, profile
    ) -> None:
        run_change(
            self.window,
            lambda: self.profile_manager.apply_profile(profile),
            refresh=self.on_changed,
            success_message=f"Restored '{profile.name}' profile",
            error_prefix=f"Could not restore '{profile.name}'",
        )

    def reload(self) -> None:
        self._refresh_saved_profiles()
