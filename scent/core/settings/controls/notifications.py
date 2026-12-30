"""Registry definitions for the notifications capability page."""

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
        "notifications.show_banners",
        "Show Notification Banners",
        "Show notification banners when applications send alerts.",
        SCHEMA_NOTIFICATIONS,
        "show-banners",
        group="Banners",
    ),
    setting_control(
        "notifications.show_in_lock_screen",
        "Show Notifications on Lock Screen",
        "Display notification content while the screen is locked.",
        SCHEMA_NOTIFICATIONS,
        "show-in-lock-screen",
        group="Banners",
    ),

)
