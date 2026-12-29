"""Unified macKali-style customization page with one switch per item."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from gi.repository import Adw, Gtk

from scent.core.assets import AssetManager
from scent.core.catalog import ASSET_CATEGORIES, assets_in_category, get_asset
from scent.core.extensions import EXTENSIONS, ExtensionManager, get_extension
from scent.core.service import ControlService
from scent.core.slideshow import SlideshowManager
from scent.views.common import run_change


def _size_label(size: int | None) -> str:
    if not size:
        return ""
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    return f"{max(1, size // 1024)} KB"


class CustomizeView(Adw.PreferencesPage):
    """One place for macKali wallpapers, themes, fonts, and window controls."""

    def __init__(
        self,
        service: ControlService,
        assets: AssetManager,
        extensions: ExtensionManager,
        window: Adw.ApplicationWindow,
        on_changed: Callable[[], None],
    ):
        super().__init__()
        self.service = service
        self.assets = assets
        self.extensions = extensions
        self.window = window
        self.on_changed = on_changed
        self._updating = False
        self._rows: dict[str, Adw.SwitchRow] = {}
        self.slideshow = SlideshowManager(service.paths)
        self._slideshow_row: Adw.ExpanderRow | None = None
        self._slideshow_folder: Adw.EntryRow | None = None
        self._slideshow_interval: Adw.SpinRow | None = None
        self._asset_extensions = {
            extension.asset_id: extension.id
            for extension in EXTENSIONS
            if extension.asset_id is not None
        }

        self.set_title("Customize")
        self.set_icon_name("applications-graphics-symbolic")

        intro = Adw.PreferencesGroup()
        intro.set_title("macKali Style")
        intro.set_description(
            "Wallpapers, themes, fonts, and window controls from macKali. "
            "Each item has one switch and one shared state."
        )
        self.add(intro)

        self._build_traffic_lights_group()
        for category, title, icon in ASSET_CATEGORIES:
            entries = assets_in_category(category)
            if not entries:
                continue
            group = Adw.PreferencesGroup()
            group.set_title(title)
            self.add(group)
            for entry in entries:
                row = Adw.SwitchRow()
                row.set_title(entry.name)
                parts = [entry.description]
                size = _size_label(entry.size)
                if size:
                    parts.append(size)
                if entry.license:
                    parts.append(entry.license)
                row.set_subtitle("  ".join(parts))
                row.set_icon_name(icon)
                row.connect("notify::active", self._on_asset_switch, entry.id)
                group.add(row)
                self._rows[entry.id] = row
        self._build_slideshow_group()
        self.reload()

    def _build_traffic_lights_group(self) -> None:
        extension = get_extension("traffic-lights")
        group = Adw.PreferencesGroup()
        group.set_title("Window Controls")
        self.add(group)
        row = Adw.SwitchRow()
        row.set_title(extension.name)
        row.set_subtitle(extension.description)
        row.set_icon_name(extension.icon)
        row.connect("notify::active", self._on_traffic_lights_switch)
        group.add(row)
        self._rows["traffic-lights"] = row

    def _build_slideshow_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Slideshow")
        group.set_description(
            "Change the wallpaper from a folder on a timer. This replaces the "
            "Wallpaper Slideshow extension. A user timer runs briefly at the "
            "set interval. No process stays running."
        )
        self.add(group)

        expander = Adw.ExpanderRow()
        expander.set_title("Wallpaper Slideshow")
        expander.set_subtitle(
            "Turn this switch on to rotate images from the folder below."
        )
        expander.set_icon_name("preferences-desktop-wallpaper-symbolic")
        expander.set_show_enable_switch(True)

        folder_row = Adw.EntryRow()
        folder_row.set_title("Wallpaper Folder")
        folder_row.set_show_apply_button(True)
        expander.add_row(folder_row)

        interval_row = Adw.SpinRow()
        interval_row.set_title("Interval (Minutes)")
        interval_row.set_digits(0)
        interval_row.set_adjustment(
            Gtk.Adjustment.new(60, 1, 1440, 1, 10, 0)
        )
        expander.add_row(interval_row)

        expander.connect("notify::enable-expansion", self._on_slideshow_toggle)
        folder_row.connect("apply", self._on_slideshow_folder_apply)
        interval_row.connect("notify::value", self._on_slideshow_interval_changed)
        group.add(expander)

        self._slideshow_row = expander
        self._slideshow_folder = folder_row
        self._slideshow_interval = interval_row

    def _slideshow_folder_value(self) -> str:
        assert self._slideshow_folder is not None
        text = self._slideshow_folder.get_text().strip()
        if text:
            return text
        configured = ""
        try:
            configured = self.slideshow.load().folder
        except Exception:
            configured = ""
        return configured or str(Path.home() / "Pictures")

    def _slideshow_interval_value(self) -> int:
        assert self._slideshow_interval is not None
        return max(1, int(round(self._slideshow_interval.get_value())))

    def _on_slideshow_toggle(
        self, row: Adw.ExpanderRow, _pspec
    ) -> None:
        if self._updating:
            return
        enabled = row.get_enable_expansion()
        folder = self._slideshow_folder_value()
        interval = self._slideshow_interval_value()
        operation = (
            (lambda: self.slideshow.enable(folder, interval))
            if enabled
            else (lambda: self.slideshow.disable())
        )
        run_change(
            self.window,
            operation,
            refresh=self.on_changed,
            success_message=(
                "Enabled wallpaper slideshow"
                if enabled
                else "Disabled wallpaper slideshow"
            ),
            error_prefix=(
                "Could not enable wallpaper slideshow"
                if enabled
                else "Could not disable wallpaper slideshow"
            ),
            history_label=(
                "Enable wallpaper slideshow"
                if enabled
                else "Disable wallpaper slideshow"
            ),
        )

    def _on_slideshow_folder_apply(self, _row: Adw.EntryRow) -> None:
        if self._updating:
            return
        folder = self._slideshow_folder_value()
        interval = self._slideshow_interval_value()
        active = bool(
            self._slideshow_row is not None
            and self._slideshow_row.get_enable_expansion()
        )
        operation = (
            (lambda: self.slideshow.enable(folder, interval))
            if active
            else (lambda: self.slideshow.update_options(folder, interval))
        )
        run_change(
            self.window,
            operation,
            refresh=self.on_changed,
            success_message="Saved wallpaper slideshow folder",
            error_prefix="Could not save wallpaper slideshow folder",
            history_label="Set wallpaper slideshow folder",
        )

    def _on_slideshow_interval_changed(
        self, _row: Adw.SpinRow, _pspec
    ) -> None:
        if self._updating:
            return
        active = bool(
            self._slideshow_row is not None
            and self._slideshow_row.get_enable_expansion()
        )
        folder = self._slideshow_folder_value()
        interval = self._slideshow_interval_value()
        if active:
            run_change(
                self.window,
                lambda: self.slideshow.enable(folder, interval),
                refresh=self.on_changed,
                success_message="Updated wallpaper slideshow interval",
                error_prefix="Could not update wallpaper slideshow interval",
                history_label="Set wallpaper slideshow interval",
            )
        else:
            try:
                self.slideshow.update_options(folder, interval)
            except Exception:
                pass

    def _on_traffic_lights_switch(
        self, row: Adw.SwitchRow, _pspec
    ) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        name = get_extension("traffic-lights").name
        run_change(
            self.window,
            lambda: self.extensions.set_enabled("traffic-lights", enabled),
            refresh=self.on_changed,
            success_message=f"{'Enabled' if enabled else 'Disabled'} {name}",
            error_prefix=(
                f"Could not {'enable' if enabled else 'disable'} {name}"
            ),
            history_label=f"{'Enable' if enabled else 'Disable'} {name}",
        )

    def _on_asset_switch(
        self, row: Adw.SwitchRow, _pspec, asset_id: str
    ) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        entry = get_asset(asset_id)
        extension_id = self._asset_extensions.get(asset_id)
        if extension_id is not None:
            operation = lambda: self.extensions.set_enabled(
                extension_id, enabled
            )
            verb = "Enabled" if enabled else "Disabled"
            error_verb = "enable" if enabled else "disable"
        else:
            operation = (
                (lambda: self.assets.install(asset_id))
                if enabled
                else (lambda: self.assets.remove(asset_id))
            )
            verb = "Installed" if enabled else "Removed"
            error_verb = "install" if enabled else "remove"
        run_change(
            self.window,
            operation,
            refresh=self.on_changed,
            success_message=f"{verb} {entry.name}",
            error_prefix=f"Could not {error_verb} {entry.name}",
            history_label=f"{verb} {entry.name}",
        )

    def reload(self) -> None:
        self._updating = True
        try:
            try:
                config = self.slideshow.load()
            except Exception:
                config = None
            if (
                config is not None
                and self._slideshow_row is not None
                and self._slideshow_folder is not None
                and self._slideshow_interval is not None
            ):
                self._slideshow_row.set_enable_expansion(config.enabled)
                self._slideshow_folder.set_text(
                    config.folder or str(Path.home() / "Pictures")
                )
                self._slideshow_interval.set_value(
                    float(max(1, config.interval_minutes))
                )
            for key, row in self._rows.items():
                try:
                    if key == "traffic-lights":
                        active = self.extensions.is_enabled("traffic-lights")
                    elif key in self._asset_extensions:
                        active = self.extensions.is_enabled(
                            self._asset_extensions[key]
                        )
                    else:
                        active = self.assets.is_installed(key)
                except Exception:
                    active = False
                row.set_active(active)
        finally:
            self._updating = False
