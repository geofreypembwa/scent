"""Shell Add-ons page: Scent's own GNOME Shell extensions and helper service."""

from __future__ import annotations

from typing import Optional

from gi.repository import Adw, Gtk

from scent.core.errors import ScentError
from scent.core.integrations.gdm import GdmThemeManager
from scent.core.integrations.keyd import KeydShortcutsManager
from scent.core.transactions.service import ControlService
from scent.core.shell.config import (
    MAX_CLIPBOARD_SIZE,
    MIN_CLIPBOARD_SIZE,
    ShellConfig,
)
from scent.core.shell.effects import EFFECTS, EffectManager, get_effect
from scent.core.shell.extensions import (
    SHELL_ADDONS,
    ShellAddonManager,
    get_addon,
)
from scent.core.integrations.terminal_profile import TerminalProfileManager
from scent.ui.common import escape_markup, show_toast

_ALLOW_SUBTITLE = (
    "GNOME needs this switch on to load Scent's extensions. "
    "It also turns on any other user extensions in your list."
)


class ShellAddonsView(Adw.PreferencesPage):
    """Turns Scent's own shell extensions and helper service on or off."""

    def __init__(
        self,
        service: ControlService,
        window: Adw.ApplicationWindow,
        manager: Optional[ShellAddonManager] = None,
    ) -> None:
        super().__init__()
        self.service = service
        self.window = window
        self.manager = manager or ShellAddonManager(service.paths)
        self._updating = False
        self._rows: dict[str, Adw.SwitchRow] = {}
        self._option_rows: dict[str, Adw.SwitchRow] = {}
        self._clipboard_size_row: Adw.SpinRow | None = None
        self._clipboard_rows: dict[str, Adw.SwitchRow] = {}
        self._world_clocks_row: Adw.EntryRow | None = None
        self._text_rows: dict[str, Adw.EntryRow] = {}
        self.effects = EffectManager(service.paths)
        self._effect_rows: dict[str, Adw.SwitchRow] = {}
        self.terminal = TerminalProfileManager(service.paths)
        self.gdm = GdmThemeManager(service.paths)
        self.keyd = KeydShortcutsManager(service.paths)
        self._terminal_row: Adw.SwitchRow | None = None
        self._gdm_row: Adw.SwitchRow | None = None
        self._keyd_row: Adw.SwitchRow | None = None

        self.set_title("Shell Add-ons")
        self.set_icon_name("application-x-addon-symbolic")

        addons_group = Adw.PreferencesGroup()
        addons_group.set_title("Scent Shell Extensions")
        addons_group.set_description(
            "Small extensions that Scent writes into your home folder. "
            "No downloads and no root. Each switch installs or removes only "
            "its own extension. On Wayland, log out and back in after a "
            "change."
        )
        self.add(addons_group)

        for addon in SHELL_ADDONS:
            row = Adw.SwitchRow()
            row.set_title(addon.name)
            row.set_subtitle(escape_markup(addon.description))
            row.set_icon_name(addon.icon)
            row.connect("notify::active", self._on_addon_switch, addon.id)
            addons_group.add(row)
            self._rows[addon.id] = row

        allow_group = Adw.PreferencesGroup()
        allow_group.set_title("GNOME User Extensions")
        allow_group.set_description(
            "GNOME loads no user extensions while this is blocked. "
            "Scent's extensions need it allowed."
        )
        self.add(allow_group)

        self.allow_row = Adw.SwitchRow()
        self.allow_row.set_title("Allow User Extensions")
        self.allow_row.set_subtitle(escape_markup(_ALLOW_SUBTITLE))
        self.allow_row.set_icon_name("system-users-symbolic")
        self.allow_row.connect("notify::active", self._on_allow_switch)
        allow_group.add(self.allow_row)

        self._build_shell_options(addons_group)
        self._build_clipboard_options()
        self._build_effects_group()
        self._build_desktop_extras_group()

        helper_group = Adw.PreferencesGroup()
        helper_group.set_title("Helper Service")
        helper_group.set_description(
            "A user service with no root. It reads live system stats and "
            "keeps clipboard history for the Scent extensions."
        )
        self.add(helper_group)

        self.helper_row = Adw.ActionRow()
        self.helper_row.set_title("Scent Helper")
        self.helper_row.set_icon_name("emblem-system-symbolic")
        helper_group.add(self.helper_row)

        self.reload()

    def _build_shell_options(self, parent: Adw.PreferencesGroup) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Scent Shell Options")
        group.set_description(
            "Extra controls for the Scent Shell extension. Turn on Scent Shell "
            "(Top Bar) above to use them. Each switch changes only its own "
            "part. On Wayland, log out and back in after a change."
        )
        self.add(group)
        options = (
            (
                "menu_bar",
                "Menu Bar",
                "Add a Scent logo menu on the left, show the focused app "
                "name, and hide the Activities label.",
                "view-app-grid-symbolic",
            ),
            (
                "dynamic_island",
                "Dynamic Island",
                "Add a center pill with the clock, media controls, live "
                "stats, and clipboard access.",
                "media-record-symbolic",
            ),
            (
                "desktop_widgets",
                "Desktop Clock and Calendar Widgets",
                "Show a clock, date, and monthly calendar on the desktop.",
                "x-office-calendar-symbolic",
            ),
            (
                "dock",
                "Dock",
                "Show your favourite apps in a bottom dock with hover "
                "magnify.",
                "user-desktop-symbolic",
            ),
            (
                "control_center",
                "Control Center",
                "Add a top-right panel with Wi-Fi, Bluetooth, night light, "
                "dark style, notifications, lock, and settings.",
                "emblem-system-symbolic",
            ),
            (
                "spotlight",
                "Spotlight Search (Alt+Space)",
                "Open a small app search window with Alt+Space.",
                "system-search-symbolic",
            ),
            (
                "weather",
                "Weather Widget (uses the network)",
                "Show live weather on the desktop from open-meteo.com. "
                "Scent sends requests only while this switch is on.",
                "weather-few-clouds-symbolic",
            ),
            (
                "sun_widget",
                "Sunset and Sunrise Widget (no network)",
                "Show today's sunset and sunrise times. Scent computes them "
                "on this computer from your latitude and longitude.",
                "weather-clear-symbolic",
            ),
            (
                "widget_gravity",
                "Desktop Widget Gravity",
                "Let the desktop widget fall and bounce to the bottom edge "
                "with a small gravity mark.",
                "go-down-symbolic",
            ),
        )
        for key, title, subtitle, icon in options:
            row = Adw.SwitchRow()
            row.set_title(title)
            row.set_subtitle(escape_markup(subtitle))
            row.set_icon_name(icon)
            row.connect("notify::active", self._on_option_switch, key)
            group.add(row)
            self._option_rows[key] = row

        clocks_row = Adw.EntryRow()
        clocks_row.set_title("Widget World Clocks (time zones)")
        clocks_row.set_show_apply_button(True)
        clocks_row.connect("apply", self._on_world_clocks_apply)
        group.add(clocks_row)
        self._world_clocks_row = clocks_row

        for key, title in (
            ("weather_city", "Weather City (empty = use latitude and longitude)"),
            ("latitude", "Latitude (for example 52.52)"),
            ("longitude", "Longitude (for example 13.40)"),
        ):
            entry = Adw.EntryRow()
            entry.set_title(title)
            entry.set_show_apply_button(True)
            entry.connect("apply", self._on_text_option_apply, key)
            group.add(entry)
            self._text_rows[key] = entry

    def _on_world_clocks_apply(self, row: Adw.EntryRow) -> None:
        if self._updating:
            return
        try:
            self.manager.update_config(
                {"world_clocks": row.get_text().strip()}
            )
        except Exception as exc:
            show_toast(self.window, f"Could not save world clocks: {exc}")
            self.reload()
            return
        show_toast(self.window, "Saved world clocks for the desktop widget.")

    def _on_text_option_apply(self, row: Adw.EntryRow, key: str) -> None:
        if self._updating:
            return
        text = row.get_text().strip()
        if key in ("latitude", "longitude") and text:
            try:
                number = float(text)
            except ValueError:
                show_toast(
                    self.window,
                    f"Could not save {key.replace('_', ' ')}: use a number such as 52.52.",
                )
                self.reload()
                return
            limit = 90 if key == "latitude" else 180
            if not -limit <= number <= limit:
                show_toast(
                    self.window,
                    f"Could not save {key.replace('_', ' ')}: use a value from -{limit} to {limit}.",
                )
                self.reload()
                return
        try:
            self.manager.update_config({key: text})
        except Exception as exc:
            show_toast(
                self.window,
                f"Could not save {key.replace('_', ' ')}: {exc}",
            )
            self.reload()
            return
        show_toast(
            self.window,
            f"Saved {key.replace('_', ' ')} for the desktop widget.",
        )

    def _build_effects_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Shell Effects and Animations")
        group.set_description(
            "These effects run inside Scent Shell. No downloads and no extra "
            "extensions. Each switch turns on only its own effect, and Scent "
            "Shell applies it within a few seconds. Turn on Scent Shell (Top "
            "Bar) above to use them."
        )
        self.add(group)
        for effect in EFFECTS:
            row = Adw.SwitchRow()
            row.set_title(effect.name)
            row.set_subtitle(escape_markup(effect.description))
            row.set_icon_name(effect.icon)
            row.connect("notify::active", self._on_effect_switch, effect.id)
            group.add(row)
            self._effect_rows[effect.id] = row

    def _build_desktop_extras_group(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Desktop Extras")
        group.set_description(
            "Optional extras from macKali. Each switch changes only its own "
            "part. Terminal Profile needs no admin rights. Login Screen and "
            "Cmd Shortcuts ask for the administrator password through the "
            "system dialog once."
        )
        self.add(group)

        terminal_row = Adw.SwitchRow()
        terminal_row.set_title("GNOME Terminal Profile")
        terminal_row.set_subtitle(
            escape_markup(
                "Add a macOS-style Scent profile to GNOME Terminal and make "
                "it the default. No root. Appearance sync keeps its colors "
                "in step with Light and Dark mode."
            )
        )
        terminal_row.set_icon_name("utilities-terminal-symbolic")
        terminal_row.connect("notify::active", self._on_terminal_switch)
        group.add(terminal_row)
        self._terminal_row = terminal_row

        gdm_row = Adw.SwitchRow()
        gdm_row.set_title("GDM Login Screen Theme")
        gdm_row.set_subtitle(
            escape_markup(
                "Use the current wallpaper on the GDM login screen. Scent "
                "builds the theme as your user, then asks for the "
                "administrator password to back up the stock file and "
                "install the new one. It shows on the next login screen."
            )
        )
        gdm_row.set_icon_name("system-lock-screen-symbolic")
        gdm_row.connect("notify::active", self._on_gdm_switch)
        group.add(gdm_row)
        self._gdm_row = gdm_row

        keyd_row = Adw.SwitchRow()
        keyd_row.set_title("Super as Command Shortcuts (keyd)")
        keyd_row.set_subtitle(
            escape_markup(
                "Hold Super as macOS Command (Cmd+C, Cmd+V, Cmd+W, Cmd+Q, "
                "Cmd+Tab, Cmd+Space). Scent asks for the administrator "
                "password once and installs keyd when it is missing."
            )
        )
        keyd_row.set_icon_name("input-keyboard-symbolic")
        keyd_row.connect("notify::active", self._on_keyd_switch)
        group.add(keyd_row)
        self._keyd_row = keyd_row

    def _on_effect_switch(
        self, row: Adw.SwitchRow, _pspec, effect_id: str
    ) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        effect = get_effect(effect_id)
        try:
            self.manager.update_config({effect_id: enabled})
        except Exception as exc:
            show_toast(self.window, f"Could not change {effect.name}: {exc}")
            self.reload()
            return
        self.reload()
        show_toast(
            self.window,
            f"Turned {'on' if enabled else 'off'} {effect.name}.",
        )

    def _on_terminal_switch(
        self, row: Adw.SwitchRow, _pspec
    ) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        try:
            self.terminal.set_enabled(enabled)
        except Exception as exc:
            show_toast(self.window, f"Could not change terminal profile: {exc}")
            self.reload()
            return
        self.reload()
        show_toast(
            self.window,
            "Turned on the Scent terminal profile."
            if enabled
            else "Turned off the Scent terminal profile and restored the old one.",
        )

    def _on_gdm_switch(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        try:
            self.gdm.set_enabled(enabled)
        except Exception as exc:
            show_toast(self.window, f"Could not change the login screen: {exc}")
            self.reload()
            return
        self.reload()
        show_toast(
            self.window,
            "Installed the login screen theme. Log out to see it."
            if enabled
            else "Restored the stock login screen theme.",
        )

    def _on_keyd_switch(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        try:
            self.keyd.set_enabled(enabled)
        except Exception as exc:
            show_toast(self.window, f"Could not change keyd shortcuts: {exc}")
            self.reload()
            return
        self.reload()
        show_toast(
            self.window,
            "Turned on Super as Command shortcuts."
            if enabled
            else "Turned off Super as Command shortcuts.",
        )
    def _build_clipboard_options(self) -> None:
        group = Adw.PreferencesGroup()
        group.set_title("Clipboard Options")
        group.set_description(
            "These limits apply to the Scent helper. The helper picks them "
            "up within two seconds. Memory Only keeps copied texts on "
            "disk never."
        )
        self.add(group)

        size_row = Adw.SpinRow()
        size_row.set_title("History Size")
        size_row.set_subtitle("Number of copied texts to keep.")
        size_row.set_digits(0)
        size_row.set_adjustment(
            Gtk.Adjustment.new(
                25, MIN_CLIPBOARD_SIZE, MAX_CLIPBOARD_SIZE, 1, 5, 0
            )
        )
        size_row.connect("notify::value", self._on_clipboard_size)
        group.add(size_row)
        self._clipboard_size_row = size_row

        rows = (
            (
                "memory_only",
                "Memory Only",
                "Keep clipboard history in memory only. Scent removes the "
                "history file.",
                "drive-harddisk-symbolic",
            ),
            (
                "clear_on_lock",
                "Clear on Lock",
                "Clear the clipboard history when the screen locks.",
                "system-lock-screen-symbolic",
            ),
        )
        for key, title, subtitle, icon in rows:
            row = Adw.SwitchRow()
            row.set_title(title)
            row.set_subtitle(escape_markup(subtitle))
            row.set_icon_name(icon)
            row.connect("notify::active", self._on_clipboard_switch, key)
            group.add(row)
            self._clipboard_rows[key] = row

    def _on_option_switch(
        self, row: Adw.SwitchRow, _pspec, key: str
    ) -> None:
        if self._updating:
            return
        try:
            self.manager.update_config({key: bool(row.get_active())})
        except Exception as exc:
            show_toast(self.window, f"Could not save shell option: {exc}")
            self.reload()
            return
        show_toast(
            self.window,
            "Saved shell option. Log out and back in to load it.",
        )

    def _on_clipboard_size(self, row: Adw.SpinRow, _pspec) -> None:
        if self._updating:
            return
        try:
            self.manager.update_config(
                {"clipboard_size": int(round(row.get_value()))}
            )
        except Exception as exc:
            show_toast(self.window, f"Could not save clipboard size: {exc}")
            self.reload()
            return
        show_toast(self.window, "Saved clipboard history size.")

    def _on_clipboard_switch(
        self, row: Adw.SwitchRow, _pspec, key: str
    ) -> None:
        if self._updating:
            return
        try:
            self.manager.update_config({key: bool(row.get_active())})
        except Exception as exc:
            show_toast(self.window, f"Could not save clipboard option: {exc}")
            self.reload()
            return
        show_toast(self.window, "Saved clipboard option.")

    def _on_addon_switch(
        self, row: Adw.SwitchRow, _pspec, addon_id: str
    ) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        addon = get_addon(addon_id)
        try:
            if enabled:
                self.manager.enable(addon_id)
            else:
                self.manager.disable(addon_id)
        except ScentError as exc:
            show_toast(self.window, f"Could not change {addon.name}: {exc}")
            self.reload()
            return
        self.reload()
        if enabled:
            show_toast(
                self.window,
                f"Turned on {addon.name}. Log out and back in to load it.",
            )
        else:
            show_toast(self.window, f"Turned off {addon.name} and removed it.")

    def _on_allow_switch(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating:
            return
        allowed = row.get_active()
        try:
            self.manager.set_user_extensions_allowed(allowed)
        except Exception as exc:
            show_toast(
                self.window, f"Could not change user extension access: {exc}"
            )
            self.reload()
            return
        self.reload()
        show_toast(
            self.window,
            "GNOME can now load user extensions."
            if allowed
            else "GNOME will not load user extensions.",
        )

    def reload(self) -> None:
        self._updating = True
        try:
            for addon in SHELL_ADDONS:
                try:
                    active = self.manager.is_installed(
                        addon.id
                    ) and self.manager.is_enabled(addon.id)
                except Exception:
                    active = False
                self._rows[addon.id].set_active(active)

            try:
                config = self.manager.load_config()
            except Exception:
                config = ShellConfig()
            for key, row in self._option_rows.items():
                row.set_active(bool(getattr(config, key)))
            if self._world_clocks_row is not None:
                self._world_clocks_row.set_text(config.world_clocks)
            for key, entry in self._text_rows.items():
                entry.set_text(str(getattr(config, key)))
            if self._clipboard_size_row is not None:
                self._clipboard_size_row.set_value(float(config.clipboard_size))
            for key, row in self._clipboard_rows.items():
                row.set_active(bool(getattr(config, key)))

            try:
                self.allow_row.set_active(
                    self.manager.user_extensions_allowed()
                )
                self.allow_row.set_subtitle(escape_markup(_ALLOW_SUBTITLE))
            except Exception as exc:
                self.allow_row.set_active(False)
                self.allow_row.set_subtitle(
                    escape_markup(
                        "Could not read the GNOME user extension setting: "
                        f"{exc}"
                    )
                )

            for effect_id, row in self._effect_rows.items():
                try:
                    row.set_active(self.effects.is_enabled(effect_id))
                except Exception:
                    row.set_active(False)

            if self._terminal_row is not None:
                try:
                    self._terminal_row.set_active(self.terminal.is_enabled())
                except Exception:
                    self._terminal_row.set_active(False)
            if self._gdm_row is not None:
                try:
                    available = self.gdm.available()
                    self._gdm_row.set_sensitive(available)
                    self._gdm_row.set_active(self.gdm.is_installed())
                except Exception:
                    self._gdm_row.set_active(False)
            if self._keyd_row is not None:
                try:
                    available = self.keyd.available()
                    self._keyd_row.set_sensitive(available)
                    self._keyd_row.set_active(self.keyd.is_enabled())
                except Exception:
                    self._keyd_row.set_active(False)

            try:
                running = self.manager.helper_active()
                needed = self.manager.helper_needed()
            except Exception:
                running = False
                needed = False
            if running:
                self.helper_row.set_subtitle(
                    escape_markup(
                        "Running. It stops by itself when both extensions are "
                        "off and appearance sync is off."
                    )
                )
                self.helper_row.set_icon_name("emblem-ok-symbolic")
            elif needed:
                self.helper_row.set_subtitle(
                    escape_markup(
                        "Not running. Turn an extension off and on again to "
                        "restart it."
                    )
                )
                self.helper_row.set_icon_name("dialog-warning-symbolic")
            else:
                self.helper_row.set_subtitle(
                    escape_markup(
                        "Not running. Turn on an extension to start it."
                    )
                )
                self.helper_row.set_icon_name("dialog-information-symbolic")
        finally:
            self._updating = False
