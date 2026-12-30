"""Registry definitions for the topbar capability page."""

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
        "topbar.show_weekday",
        "Show Weekday",
        "Show the current weekday in the top bar clock.",
        SCHEMA_INTERFACE,
        "clock-show-weekday",
        group="Clock and Calendar",
    ),
    setting_control(
        "topbar.show_date",
        "Show Date",
        "Show the current date in the top bar clock.",
        SCHEMA_INTERFACE,
        "clock-show-date",
        group="Clock and Calendar",
    ),
    setting_control(
        "topbar.show_weekdate",
        "Show Week Number",
        "Show week numbers in the calendar.",
        SCHEMA_CALENDAR,
        "show-weekdate",
        group="Clock and Calendar",
    ),
    setting_control(
        "topbar.show_seconds",
        "Show Seconds",
        "Show seconds in the top bar clock.",
        SCHEMA_INTERFACE,
        "clock-show-seconds",
        group="Clock and Calendar",
    ),
    setting_control(
        "topbar.clock_format",
        "Time Format",
        "Use a 12-hour or 24-hour clock.",
        SCHEMA_INTERFACE,
        "clock-format",
        group="Clock and Calendar",
    ),
    setting_control(
        "topbar.automatic_timezone",
        "Automatic Time Zone",
        "Update the time zone automatically when geolocation allows it.",
        SCHEMA_DATETIME,
        "automatic-timezone",
        group="Clock and Calendar",
    ),
    setting_control(
        "topbar.show_battery_percentage",
        "Show Battery Percentage",
        "Always show the numeric battery percentage.",
        SCHEMA_INTERFACE,
        "show-battery-percentage",
        group="System Indicators",
    ),

)
