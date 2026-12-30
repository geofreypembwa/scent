"""Registry definitions for the shortcuts capability page."""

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
        "shortcuts.close_window",
        "Close Window",
        "Keyboard shortcut to close the focused window.",
        SCHEMA_WM_KEYBINDINGS,
        "close",
        group="Window Management",
        ui_kind="shortcut",
    ),
    setting_control(
        "shortcuts.maximize",
        "Maximize Window",
        "Keyboard shortcut to maximize the focused window.",
        SCHEMA_WM_KEYBINDINGS,
        "maximize",
        group="Window Management",
        ui_kind="shortcut",
    ),
    setting_control(
        "shortcuts.minimize",
        "Minimize Window",
        "Keyboard shortcut to minimize the focused window.",
        SCHEMA_WM_KEYBINDINGS,
        "minimize",
        group="Window Management",
        ui_kind="shortcut",
    ),
    setting_control(
        "shortcuts.move_window",
        "Move Window",
        "Keyboard shortcut to move the focused window.",
        SCHEMA_WM_KEYBINDINGS,
        "begin-move",
        group="Window Management",
        ui_kind="shortcut",
    ),
    setting_control(
        "shortcuts.resize_window",
        "Resize Window",
        "Keyboard shortcut to resize the focused window.",
        SCHEMA_WM_KEYBINDINGS,
        "begin-resize",
        group="Window Management",
        ui_kind="shortcut",
    ),
    setting_control(
        "shortcuts.switch_windows",
        "Switch Windows",
        "Keyboard shortcut to cycle through open windows.",
        SCHEMA_WM_KEYBINDINGS,
        "switch-windows",
        group="Navigation",
        ui_kind="shortcut",
    ),
    setting_control(
        "shortcuts.show_desktop",
        "Show Desktop",
        "Keyboard shortcut to show the desktop.",
        SCHEMA_WM_KEYBINDINGS,
        "show-desktop",
        group="Navigation",
        ui_kind="shortcut",
    ),
    setting_control(
        "shortcuts.switch_workspaces",
        "Switch Workspaces",
        "Keyboard shortcut to switch between workspaces.",
        SCHEMA_WM_KEYBINDINGS,
        "switch-to-workspace-left",
        group="Navigation",
        ui_kind="shortcut",
    ),

)
