"""Profile save, restore, import/export, and recovery controls."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from gi.repository import Adw, Gio, GLib, Gtk

from scent.core.errors import ValidationError
from scent.core.profiles import PROFILE_SUFFIX, Profile, ProfileManager
from scent.core.service import ControlService
from scent.views.common import (
    confirm_action,
    confirm_reset,
    run_change,
    show_toast,
    skipped_message,
)


class ProfilesView(Adw.PreferencesPage):
    def __init__(
        self,
        service: ControlService,
        window: Adw.ApplicationWindow,
        on_changed: Callable[[], None],
        profile_manager: ProfileManager,
    ):
        super().__init__()
        self.service = service
        self.window = window
        self.on_changed = on_changed
        self.profile_manager = profile_manager
        self._saved_rows: list[Adw.ActionRow] = []
        self._scent_filter: Optional[Gtk.FileFilter] = None

        self.set_title("Backup and Profiles")
        self.set_icon_name("document-save-symbolic")

        self._build_recovery_group()
        self._build_backup_group()
        self._build_import_group()
        self._build_saved_profiles_group()
        self.reload()

    def _build_recovery_group(self) -> None:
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

        self.description_entry = Adw.EntryRow()
        self.description_entry.set_title("Description (Optional)")
        group.add(self.description_entry)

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

    def _build_import_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Import Profile")
        group.set_description(
            "Bring in a .scent profile exported from Scent and store a private copy."
        )
        self.add(group)

        row = Adw.ActionRow()
        row.set_title("Import from File")
        row.set_subtitle("The file is validated before anything is saved or applied")
        row.set_icon_name("document-open-symbolic")

        import_button = Gtk.Button()
        import_button.set_label("Import")
        import_button.set_valign(Gtk.Align.CENTER)
        import_button.connect("clicked", self._on_import_clicked)
        row.add_suffix(import_button)
        group.add(row)

    def _build_saved_profiles_group(self) -> None:
        self.saved_group = Adw.PreferencesGroup()
        self.saved_group.set_title("Saved Profiles")
        self.saved_group.set_description(
            "Restore, export, or delete profiles stored in Scent."
        )
        self.add(self.saved_group)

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
            empty_row.set_subtitle("Create or import your first profile above")
            self.saved_group.add(empty_row)
            self._saved_rows.append(empty_row)
            return

        for profile in profiles:
            row = Adw.ActionRow()
            row.set_title(profile.name)
            filename = profile.path.name if profile.path is not None else "profile"
            subtitle_parts: list[str] = []
            if profile.description:
                subtitle_parts.append(profile.description)
            else:
                subtitle_parts.append(f"File: {filename}")
            if profile.skipped:
                count = len(profile.skipped)
                noun = "control" if count == 1 else "controls"
                subtitle_parts.append(f"{count} unavailable {noun} will be skipped")
            row.set_subtitle(" — ".join(subtitle_parts))
            row.set_tooltip_text(
                f"{profile.description or profile.name}\nFile: {filename}"
            )
            row.set_icon_name("document-properties-symbolic")

            apply_button = Gtk.Button()
            apply_button.set_label("Restore")
            apply_button.set_valign(Gtk.Align.CENTER)
            apply_button.set_tooltip_text(f"Apply '{profile.name}'")
            apply_button.connect("clicked", self._on_restore_clicked, profile)
            row.add_suffix(apply_button)

            export_button = Gtk.Button()
            export_button.set_label("Export")
            export_button.set_valign(Gtk.Align.CENTER)
            export_button.set_tooltip_text(f"Export '{profile.name}' as a .scent file")
            export_button.connect("clicked", self._on_export_clicked, profile)
            row.add_suffix(export_button)

            delete_button = Gtk.Button()
            delete_button.set_label("Delete")
            delete_button.set_valign(Gtk.Align.CENTER)
            delete_button.add_css_class("destructive-action")
            delete_button.set_tooltip_text(f"Delete '{profile.name}'")
            delete_button.connect("clicked", self._on_delete_clicked, profile)
            row.add_suffix(delete_button)

            self.saved_group.add(row)
            self._saved_rows.append(row)

    def _refresh_recovery(self) -> None:
        state_error: Optional[str] = None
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
        self.reset_button.set_sensitive(True if resettable is None else resettable)

        if state_error is not None:
            self.recovery_status_row.set_subtitle(
                f"Some ownership state could not be checked: {state_error}"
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
        self.recovery_status_row.set_subtitle(text)

    def _on_revert_clicked(self, _button: Gtk.Button) -> None:
        def _revert() -> None:
            run_change(
                self.window,
                self.service.revert_owned,
                refresh=self.on_changed,
                success_message="Reverted Scent-managed changes",
                result_message=lambda result: skipped_message(self.service, result),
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

    def _on_save_clicked(self, _button: Gtk.Button) -> None:
        name = self.name_entry.get_text().strip() or "Custom Desktop"
        description = self.description_entry.get_text().strip()
        self._save_profile(name, description, overwrite=False)

    def _save_profile(self, name: str, description: str, *, overwrite: bool) -> None:
        try:
            saved = self.profile_manager.save_profile(
                name, description, overwrite=overwrite
            )
        except ValidationError as exc:
            if not overwrite and "already exists" in str(exc):
                confirm_action(
                    self.window,
                    heading="Replace saved profile?",
                    body=(
                        f"A profile named '{name}' already exists. Replacing it "
                        "overwrites that profile with the current configuration."
                    ),
                    confirm_label="Replace",
                    on_confirm=lambda: self._save_profile(
                        name, description, overwrite=True
                    ),
                    destructive=True,
                )
                return
            show_toast(self.window, f"Could not save profile: {exc}")
            return
        except Exception as exc:
            show_toast(self.window, f"Could not save profile: {exc}")
            return
        self._refresh_saved_profiles()
        filename = saved.path.name if saved.path is not None else name
        show_toast(self.window, f"Saved profile to {filename}")

    def _on_restore_clicked(self, _button: Gtk.Button, profile: Profile) -> None:
        run_change(
            self.window,
            lambda: self.profile_manager.apply_profile(profile),
            refresh=self.on_changed,
            success_message=f"Restored '{profile.name}' profile",
            result_message=lambda result: skipped_message(self.service, result),
            error_prefix=f"Could not restore '{profile.name}'",
        )

    def _on_export_clicked(self, _button: Gtk.Button, profile: Profile) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title(f"Export '{profile.name}'")
        dialog.set_modal(True)
        dialog.set_filters(self._file_filters())
        dialog.set_default_filter(self._scent_file_filter())
        filename = (
            profile.path.name
            if profile.path is not None
            else f"{profile.name.strip() or 'profile'}{PROFILE_SUFFIX}"
        )
        if not filename.endswith(PROFILE_SUFFIX):
            filename = f"{filename}{PROFILE_SUFFIX}"
        dialog.set_initial_name(filename)
        dialog.save(self.window, None, self._on_export_dialog_finish, profile)

    def _on_export_dialog_finish(
        self, dialog: Gtk.FileDialog, result: Gio.AsyncResult, profile: Profile
    ) -> None:
        try:
            selected = dialog.save_finish(result)
        except GLib.Error:
            return
        if selected is None:
            return
        raw_path = selected.get_path()
        if raw_path is None:
            show_toast(self.window, "Only local export files are supported")
            return
        destination = Path(raw_path)
        if destination.suffix != PROFILE_SUFFIX:
            destination = destination.with_name(destination.name + PROFILE_SUFFIX)
        self._export_to_path(profile, destination, overwrite=False)

    def _export_to_path(
        self, profile: Profile, destination: Path, *, overwrite: bool
    ) -> None:
        try:
            exported = self.profile_manager.export_profile(
                profile, destination, overwrite=overwrite
            )
        except ValidationError as exc:
            if not overwrite and "already exists" in str(exc):
                confirm_action(
                    self.window,
                    heading="Replace export file?",
                    body=(
                        f"{destination} already exists. Replacing it overwrites "
                        "that file with the selected profile."
                    ),
                    confirm_label="Replace",
                    on_confirm=lambda: self._export_to_path(
                        profile, destination, overwrite=True
                    ),
                    destructive=True,
                )
                return
            show_toast(self.window, f"Could not export profile: {exc}")
            return
        except Exception as exc:
            show_toast(self.window, f"Could not export profile: {exc}")
            return
        show_toast(self.window, f"Exported '{profile.name}' to {exported}")

    def _on_import_clicked(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title("Import Scent Profile")
        dialog.set_modal(True)
        dialog.set_filters(self._file_filters())
        dialog.set_default_filter(self._scent_file_filter())
        dialog.open(self.window, None, self._on_import_dialog_finish)

    def _on_import_dialog_finish(
        self, dialog: Gtk.FileDialog, result: Gio.AsyncResult
    ) -> None:
        try:
            selected = dialog.open_finish(result)
        except GLib.Error:
            return
        if selected is None:
            return
        raw_path = selected.get_path()
        if raw_path is None:
            show_toast(self.window, "Only local profile files are supported")
            return
        self._import_from_path(Path(raw_path), overwrite=False)

    def _import_from_path(self, source: Path, *, overwrite: bool) -> None:
        try:
            imported = self.profile_manager.import_profile(
                source, overwrite=overwrite
            )
        except ValidationError as exc:
            if not overwrite and "already exists" in str(exc):
                confirm_action(
                    self.window,
                    heading="Replace existing profile?",
                    body=(
                        "A profile with this name already exists in your profiles "
                        "folder. Replacing it overwrites that saved profile. The "
                        "imported file itself is not changed."
                    ),
                    confirm_label="Replace",
                    on_confirm=lambda: self._import_from_path(
                        source, overwrite=True
                    ),
                    destructive=True,
                )
                return
            show_toast(self.window, f"Could not import profile: {exc}")
            return
        except Exception as exc:
            show_toast(self.window, f"Could not import profile: {exc}")
            return

        self._refresh_saved_profiles()
        filename = imported.path.name if imported.path is not None else source.name
        extra = ""
        if imported.skipped:
            extra = " Some controls are unavailable here and will be skipped on restore."
        show_toast(self.window, f"Imported '{imported.name}' as {filename}.{extra}")

    def _on_delete_clicked(self, _button: Gtk.Button, profile: Profile) -> None:
        filename = profile.path.name if profile.path is not None else profile.name
        confirm_action(
            self.window,
            heading="Delete saved profile?",
            body=(
                f"Delete '{profile.name}' ({filename}) from Scent's profiles folder? "
                "This cannot be undone. Exported copies elsewhere are not affected."
            ),
            confirm_label="Delete",
            on_confirm=lambda: self._delete_profile(profile),
            destructive=True,
        )

    def _delete_profile(self, profile: Profile) -> None:
        try:
            self.profile_manager.delete_profile(profile)
        except Exception as exc:
            self._refresh_saved_profiles()
            show_toast(self.window, f"Could not delete profile: {exc}")
            return
        self._refresh_saved_profiles()
        show_toast(self.window, f"Deleted '{profile.name}'")

    def _scent_file_filter(self) -> Gtk.FileFilter:
        if self._scent_filter is None:
            file_filter = Gtk.FileFilter()
            file_filter.set_name("Scent profiles (*.scent)")
            file_filter.add_pattern(f"*{PROFILE_SUFFIX}")
            self._scent_filter = file_filter
        return self._scent_filter

    def _file_filters(self) -> Gio.ListStore:
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(self._scent_file_filter())
        return filters

    def reload(self) -> None:
        self._refresh_recovery()
        self._refresh_saved_profiles()
