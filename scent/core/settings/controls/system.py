"""Registry definitions for the system capability page."""

from __future__ import annotations

from scent.core.settings.control_builders import setting_control
from scent.core.settings.gsettings import (
    SCHEMA_BACKGROUND,
    SCHEMA_CALENDAR,
    SCHEMA_DATETIME,
    SCHEMA_INTERFACE,
    SCHEMA_KEYBOARD,
    SCHEMA_MOUSE,
    SCHEMA_MUTTER,
    SCHEMA_NOTIFICATIONS,
    SCHEMA_POWER,
    SCHEMA_SCREENSAVER,
    SCHEMA_SESSION,
    SCHEMA_SHELL,
    SCHEMA_SOUND,
    SCHEMA_TOUCHPAD,
    SCHEMA_WM_KEYBINDINGS,
    SCHEMA_WM_PREF,

)

CONTROLS = (
    setting_control(
        "system.hot_corner",
        "Top-Left Hot Corner",
        "Trigger the Activities overview from the top-left corner.",
        SCHEMA_INTERFACE,
        "enable-hot-corners",
        group="Overview",
    ),
    setting_control(
        "system.always_show_log_out",
        "Always Show Log Out",
        "Always show the Log Out item in the system menu.",
        SCHEMA_SHELL,
        "always-show-log-out",
        group="Shell Menu",
    ),
    setting_control(
        "system.idle_dim",
        "Dim Screen on Idle",
        "Dim the screen after a period of inactivity.",
        SCHEMA_POWER,
        "idle-dim",
        group="Power",
    ),
    setting_control(
        "system.sleep_ac_timeout",
        "Sleep on AC After",
        "Seconds on AC power before the computer sleeps. 0 disables automatic sleep.",
        SCHEMA_POWER,
        "sleep-inactive-ac-timeout",
        group="Power",
    ),
    setting_control(
        "system.sleep_battery_timeout",
        "Sleep on Battery After",
        "Seconds on battery power before the computer sleeps. 0 disables automatic sleep.",
        SCHEMA_POWER,
        "sleep-inactive-battery-timeout",
        group="Power",
    ),
    setting_control(
        "system.sleep_ac_type",
        "Action on AC Idle",
        "Action to take when the AC idle timeout is reached.",
        SCHEMA_POWER,
        "sleep-inactive-ac-type",
        group="Power",
    ),
    setting_control(
        "system.sleep_battery_type",
        "Action on Battery Idle",
        "Action to take when the battery idle timeout is reached.",
        SCHEMA_POWER,
        "sleep-inactive-battery-type",
        group="Power",
    ),
    setting_control(
        "system.favorite_apps",
        "Dock Favorites",
        "Applications pinned to the native GNOME dash.",
        SCHEMA_SHELL,
        "favorite-apps",
        group="Favorites",
    ),
    setting_control(
        "system.sound_theme",
        "Sound Theme",
        "Desktop sound theme name, for example macKali or freedesktop.",
        SCHEMA_SOUND,
        "theme-name",
        group="Sound",
    ),

)
