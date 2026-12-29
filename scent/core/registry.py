"""Control and preset registry shared by the service, views, and profiles."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from scent.core.capabilities import ControlDefinition
from scent.core.errors import UnknownControlError
from scent.core.gsettings import (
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
    SettingTarget,
)

CSS_ROUNDED_CORNERS = """
window.background,
window.csd {
    border-radius: 16px;
}
headerbar {
    border-top-left-radius: 16px;
    border-top-right-radius: 16px;
}
"""

CSS_COMPACT_HEADERS = """
headerbar {
    min-height: 38px;
    padding-top: 2px;
    padding-bottom: 2px;
}
windowcontrols button {
    min-width: 22px;
    min-height: 22px;
    padding: 0;
}
"""

CSS_SUBTLE_BORDERS = """
window.csd {
    border: 1px solid alpha(currentColor, 0.12);
    box-shadow: 0 10px 30px alpha(black, 0.25);
}
"""

CSS_TRANSLUCENT_WINDOWS = """
window.background,
window.csd {
    background-color: alpha(@window_bg_color, 0.88);
}
"""


def _load_css_file(name: str) -> str:
    path = Path(__file__).resolve().parent.parent / "data" / name
    return path.read_text(encoding="utf-8")


CSS_TRAFFIC_LIGHTS = _load_css_file("traffic-lights-gtk4.css")
CSS_TRAFFIC_LIGHTS_GTK3 = _load_css_file("traffic-lights-gtk3.css")

CSS_SNIPPETS = {
    "rounded_corners": CSS_ROUNDED_CORNERS,
    "subtle_borders": CSS_SUBTLE_BORDERS,
    "compact_headers": CSS_COMPACT_HEADERS,
    "traffic_lights": CSS_TRAFFIC_LIGHTS,
    "traffic_lights_gtk3": CSS_TRAFFIC_LIGHTS_GTK3,
    "translucent_windows": CSS_TRANSLUCENT_WINDOWS,
}

CSS_GTK3_FEATURES = frozenset({"traffic_lights_gtk3"})
CSS_GTK4_RESOURCE = "css:gtk4"
CSS_GTK3_RESOURCE = "css:gtk3"


def css_resource_for_feature(feature: Optional[str]) -> str:
    return CSS_GTK3_RESOURCE if feature in CSS_GTK3_FEATURES else CSS_GTK4_RESOURCE


def css_control_ids_for_resource(resource_id: str) -> tuple[str, ...]:
    return tuple(
        control.id
        for control in CSS_CONTROLS
        if css_resource_for_feature(control.css_feature) == resource_id
    )

CHOICE_OPTIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "appearance.color_scheme": (
        ("default", "System Default"),
        ("prefer-dark", "Dark"),
        ("prefer-light", "Light"),
    ),
    "appearance.accent_color": (
        ("blue", "Blue"),
        ("teal", "Teal"),
        ("green", "Green"),
        ("yellow", "Yellow"),
        ("orange", "Orange"),
        ("red", "Red"),
        ("pink", "Pink"),
        ("purple", "Purple"),
        ("slate", "Slate"),
    ),
    "topbar.clock_format": (
        ("24h", "24-Hour (14:30)"),
        ("12h", "12-Hour AM/PM (2:30 PM)"),
    ),
    "windows.double_click": (
        ("toggle-maximize", "Toggle Maximize"),
        ("toggle-maximize-horizontally", "Toggle Maximize Horizontally"),
        ("toggle-maximize-vertically", "Toggle Maximize Vertically"),
        ("minimize", "Minimize"),
        ("toggle-shade", "Toggle Shade"),
        ("lower", "Lower Window"),
        ("menu", "Open Window Menu"),
        ("none", "No Action"),
    ),
    "windows.focus_mode": (
        ("click", "Click"),
        ("sloppy", "Sloppy"),
        ("mouse", "Mouse"),
    ),
    "appearance.font_antialiasing": (
        ("none", "None"),
        ("grayscale", "Grayscale"),
        ("rgba", "Subpixel (RGBA)"),
    ),
    "appearance.font_hinting": (
        ("none", "None"),
        ("slight", "Slight"),
        ("medium", "Medium"),
        ("full", "Full"),
    ),
    "input.mouse_accel_profile": (
        ("default", "System Default"),
        ("adaptive", "Adaptive"),
        ("flat", "Flat"),
    ),
    "background.picture_options": (
        ("none", "No Picture"),
        ("wallpaper", "Tiled Wallpaper"),
        ("centered", "Centered"),
        ("scaled", "Scaled"),
        ("stretched", "Stretched"),
        ("zoom", "Zoom"),
        ("spanned", "Spanned"),
    ),
    "background.color_shading": (
        ("solid", "Solid"),
        ("vertical", "Vertical Gradient"),
        ("horizontal", "Horizontal Gradient"),
    ),
    "background.lock_picture_options": (
        ("none", "No Picture"),
        ("wallpaper", "Tiled Wallpaper"),
        ("centered", "Centered"),
        ("scaled", "Scaled"),
        ("stretched", "Stretched"),
        ("zoom", "Zoom"),
        ("spanned", "Spanned"),
    ),
    "system.sleep_ac_type": (
        ("nothing", "Do Nothing"),
        ("blank", "Blank Screen"),
        ("suspend", "Suspend"),
        ("hibernate", "Hibernate"),
        ("shutdown", "Shut Down"),
        ("interactive", "Ask Me"),
        ("logout", "Log Out"),
    ),
    "system.sleep_battery_type": (
        ("nothing", "Do Nothing"),
        ("blank", "Blank Screen"),
        ("suspend", "Suspend"),
        ("hibernate", "Hibernate"),
        ("shutdown", "Shut Down"),
        ("interactive", "Ask Me"),
        ("logout", "Log Out"),
    ),
}


def _humanize_choice(value: Any) -> str:
    text = str(value).replace("-", " ").replace("_", " ").strip()
    return text[:1].upper() + text[1:] if text else str(value)


def choice_label(control_id: str, value: Any) -> str:
    for option, label in CHOICE_OPTIONS.get(control_id, ()):
        if option == value:
            return label
    return _humanize_choice(value)


def choice_options(
    control_id: str, supported_choices: Sequence[Any]
) -> tuple[tuple[Any, str], ...]:
    """Return available choices with stable labels, including schema additions."""
    seen: set[Any] = set()
    options: list[tuple[Any, str]] = []
    for option, label in CHOICE_OPTIONS.get(control_id, ()):
        if option in supported_choices and option not in seen:
            seen.add(option)
            options.append((option, label))
    for choice in supported_choices:
        if choice not in seen:
            seen.add(choice)
            options.append((choice, _humanize_choice(choice)))
    return tuple(options)


def _setting_control(
    control_id: str,
    label: str,
    description: str,
    schema_id: str,
    key: str,
    *,
    group: str,
    ui_kind: str = "auto",
    category: Optional[str] = None,
) -> ControlDefinition:
    category = category or control_id.split(".", 1)[0]
    return ControlDefinition(
        id=control_id,
        label=label,
        description=description,
        target=SettingTarget(schema_id, key),
        category=category,
        group=group,
        ui_kind=ui_kind,
    )


def _css_control(
    control_id: str,
    label: str,
    description: str,
    css_feature: str,
    *,
    group: str,
    category: Optional[str] = None,
) -> ControlDefinition:
    category = category or control_id.split(".", 1)[0]
    return ControlDefinition(
        id=control_id,
        label=label,
        description=description,
        css_feature=css_feature,
        category=category,
        group=group,
    )


SETTING_CONTROLS: tuple[ControlDefinition, ...] = (
    _setting_control(
        "windows.button_layout",
        "Window Button Layout",
        "Placement and visibility of titlebar window buttons.",
        SCHEMA_WM_PREF,
        "button-layout",
        group="Titlebar",
        ui_kind="window_buttons",
    ),
    _setting_control(
        "windows.titlebar_system_font",
        "Use System Font in Titlebars",
        "Render window titlebars using the desktop titlebar font.",
        SCHEMA_WM_PREF,
        "titlebar-uses-system-font",
        group="Titlebar",
    ),
    _setting_control(
        "windows.double_click",
        "Titlebar Double-Click",
        "Action performed when the titlebar is double-clicked.",
        SCHEMA_WM_PREF,
        "action-double-click-titlebar",
        group="Titlebar",
    ),
    _setting_control(
        "windows.raise_on_click",
        "Raise Windows on Click",
        "Bring a window to the front when its content is clicked.",
        SCHEMA_WM_PREF,
        "raise-on-click",
        group="Titlebar",
    ),
    _setting_control(
        "windows.focus_mode",
        "Focus Mode",
        "How windows receive keyboard focus.",
        SCHEMA_WM_PREF,
        "focus-mode",
        group="Window Focus",
    ),
    _setting_control(
        "windows.auto_raise",
        "Auto-Raise Focused Windows",
        "Raise windows automatically after the focus delay.",
        SCHEMA_WM_PREF,
        "auto-raise",
        group="Window Focus",
    ),
    _setting_control(
        "windows.auto_raise_delay",
        "Auto-Raise Delay",
        "Milliseconds to wait before raising a focused window.",
        SCHEMA_WM_PREF,
        "auto-raise-delay",
        group="Window Focus",
    ),
    _setting_control(
        "windows.edge_tiling",
        "Edge Snapping and Tiling",
        "Snap windows when they are dragged to screen edges.",
        SCHEMA_MUTTER,
        "edge-tiling",
        group="Window Behavior",
    ),
    _setting_control(
        "windows.center_new",
        "Center New Windows",
        "Place newly opened windows in the center of the workspace.",
        SCHEMA_MUTTER,
        "center-new-windows",
        group="Window Behavior",
    ),
    _setting_control(
        "windows.attach_modal_dialogs",
        "Attach Modal Dialogs",
        "Keep modal dialogs visually attached above their parent window.",
        SCHEMA_MUTTER,
        "attach-modal-dialogs",
        group="Window Behavior",
    ),
    _setting_control(
        "windows.resize_right_button",
        "Resize with Right Button",
        "Resize windows by dragging with the right mouse button.",
        SCHEMA_WM_PREF,
        "resize-with-right-button",
        group="Window Behavior",
    ),
    _setting_control(
        "system.dynamic_workspaces",
        "Dynamic Workspaces",
        "Create and remove empty workspaces on demand.",
        SCHEMA_MUTTER,
        "dynamic-workspaces",
        group="Workspaces",
        category="windows",
    ),
    _setting_control(
        "windows.num_workspaces",
        "Fixed Workspace Count",
        "Number of workspaces used when dynamic workspaces are off.",
        SCHEMA_WM_PREF,
        "num-workspaces",
        group="Workspaces",
    ),
    _setting_control(
        "windows.workspaces_primary",
        "Workspaces Only on Primary Display",
        "Show workspaces only on the primary monitor.",
        SCHEMA_MUTTER,
        "workspaces-only-on-primary",
        group="Workspaces",
    ),
    _setting_control(
        "topbar.show_weekday",
        "Show Weekday",
        "Show the current weekday in the top bar clock.",
        SCHEMA_INTERFACE,
        "clock-show-weekday",
        group="Clock and Calendar",
    ),
    _setting_control(
        "topbar.show_weekdate",
        "Show Week Number",
        "Show week numbers in the calendar.",
        SCHEMA_CALENDAR,
        "show-weekdate",
        group="Clock and Calendar",
    ),
    _setting_control(
        "topbar.show_seconds",
        "Show Seconds",
        "Show seconds in the top bar clock.",
        SCHEMA_INTERFACE,
        "clock-show-seconds",
        group="Clock and Calendar",
    ),
    _setting_control(
        "topbar.clock_format",
        "Time Format",
        "Use a 12-hour or 24-hour clock.",
        SCHEMA_INTERFACE,
        "clock-format",
        group="Clock and Calendar",
    ),
    _setting_control(
        "topbar.automatic_timezone",
        "Automatic Time Zone",
        "Update the time zone automatically when geolocation allows it.",
        SCHEMA_DATETIME,
        "automatic-timezone",
        group="Clock and Calendar",
    ),
    _setting_control(
        "topbar.show_battery_percentage",
        "Show Battery Percentage",
        "Always show the numeric battery percentage.",
        SCHEMA_INTERFACE,
        "show-battery-percentage",
        group="System Indicators",
    ),
    _setting_control(
        "appearance.color_scheme",
        "Color Scheme",
        "Choose light, dark, or the default color preference.",
        SCHEMA_INTERFACE,
        "color-scheme",
        group="Theme",
    ),
    _setting_control(
        "appearance.accent_color",
        "Accent Color",
        "Color used for selections, switches, and highlighted controls.",
        SCHEMA_INTERFACE,
        "accent-color",
        group="Theme",
    ),
    _setting_control(
        "appearance.gtk_theme",
        "GTK Theme",
        "Theme name used for GTK applications.",
        SCHEMA_INTERFACE,
        "gtk-theme",
        group="Theme",
    ),
    _setting_control(
        "appearance.icon_theme",
        "Icon Theme",
        "Icon theme name used for applications and the desktop.",
        SCHEMA_INTERFACE,
        "icon-theme",
        group="Theme",
    ),
    _setting_control(
        "appearance.font_name",
        "Interface Font",
        "Font used for interface text.",
        SCHEMA_INTERFACE,
        "font-name",
        group="Typography",
        ui_kind="font",
    ),
    _setting_control(
        "appearance.document_font_name",
        "Document Font",
        "Font used for documents and file content.",
        SCHEMA_INTERFACE,
        "document-font-name",
        group="Typography",
        ui_kind="font",
    ),
    _setting_control(
        "appearance.monospace_font_name",
        "Monospace Font",
        "Font used for code and fixed-width text.",
        SCHEMA_INTERFACE,
        "monospace-font-name",
        group="Typography",
        ui_kind="font",
    ),
    _setting_control(
        "appearance.titlebar_font",
        "Titlebar Font",
        "Window title font when titlebars do not use the system font.",
        SCHEMA_WM_PREF,
        "titlebar-font",
        group="Typography",
        ui_kind="font",
    ),
    _setting_control(
        "appearance.text_scale",
        "Text Scaling Factor",
        "Scale interface text up or down without changing resolution.",
        SCHEMA_INTERFACE,
        "text-scaling-factor",
        group="Typography",
    ),
    _setting_control(
        "appearance.cursor_theme",
        "Cursor Theme",
        "Cursor theme used for the pointer.",
        SCHEMA_INTERFACE,
        "cursor-theme",
        group="Cursor and Rendering",
    ),
    _setting_control(
        "appearance.cursor_size",
        "Cursor Size",
        "Size of the pointer cursor.",
        SCHEMA_INTERFACE,
        "cursor-size",
        group="Cursor and Rendering",
    ),
    _setting_control(
        "appearance.font_antialiasing",
        "Font Antialiasing",
        "Smoothing mode used when rendering text.",
        SCHEMA_INTERFACE,
        "font-antialiasing",
        group="Cursor and Rendering",
    ),
    _setting_control(
        "appearance.font_hinting",
        "Font Hinting",
        "Hinting strength used when rendering text.",
        SCHEMA_INTERFACE,
        "font-hinting",
        group="Cursor and Rendering",
    ),
    _setting_control(
        "appearance.cursor_blink",
        "Blink Text Cursor",
        "Blink the text insertion cursor.",
        SCHEMA_INTERFACE,
        "cursor-blink",
        group="Cursor and Rendering",
    ),
    _setting_control(
        "appearance.cursor_blink_time",
        "Cursor Blink Duration",
        "Milliseconds the cursor remains visible in each blink cycle.",
        SCHEMA_INTERFACE,
        "cursor-blink-time",
        group="Cursor and Rendering",
    ),
    _setting_control(
        "appearance.cursor_blink_timeout",
        "Cursor Stop Blinking After",
        "Seconds of inactivity before the cursor stops blinking.",
        SCHEMA_INTERFACE,
        "cursor-blink-timeout",
        group="Cursor and Rendering",
    ),
    _setting_control(
        "appearance.animations",
        "Desktop Animations",
        "Enable smooth interface and window transitions.",
        SCHEMA_INTERFACE,
        "enable-animations",
        group="Window Styling",
    ),
    _setting_control(
        "system.hot_corner",
        "Top-Left Hot Corner",
        "Trigger the Activities overview from the top-left corner.",
        SCHEMA_INTERFACE,
        "enable-hot-corners",
        group="Overview",
    ),
    _setting_control(
        "windows.auto_maximize",
        "Maximize New Windows",
        "Maximize new windows automatically when they fit on the screen.",
        SCHEMA_MUTTER,
        "auto-maximize",
        group="Window Behavior",
        category="windows",
    ),
    _setting_control(
        "windows.draggable_border_width",
        "Draggable Border Width",
        "Width in pixels of the invisible border around windows that can be dragged.",
        SCHEMA_MUTTER,
        "draggable-border-width",
        group="Window Behavior",
        category="windows",
    ),
    _setting_control(
        "system.always_show_log_out",
        "Always Show Log Out",
        "Always show the Log Out item in the system menu.",
        SCHEMA_SHELL,
        "always-show-log-out",
        group="Shell Menu",
    ),
    _setting_control(
        "system.idle_dim",
        "Dim Screen on Idle",
        "Dim the screen after a period of inactivity.",
        SCHEMA_POWER,
        "idle-dim",
        group="Power",
    ),
    _setting_control(
        "system.sleep_ac_timeout",
        "Sleep on AC After",
        "Seconds on AC power before the computer sleeps. 0 disables automatic sleep.",
        SCHEMA_POWER,
        "sleep-inactive-ac-timeout",
        group="Power",
    ),
    _setting_control(
        "system.sleep_battery_timeout",
        "Sleep on Battery After",
        "Seconds on battery power before the computer sleeps. 0 disables automatic sleep.",
        SCHEMA_POWER,
        "sleep-inactive-battery-timeout",
        group="Power",
    ),
    _setting_control(
        "system.sleep_ac_type",
        "Action on AC Idle",
        "Action to take when the AC idle timeout is reached.",
        SCHEMA_POWER,
        "sleep-inactive-ac-type",
        group="Power",
    ),
    _setting_control(
        "system.sleep_battery_type",
        "Action on Battery Idle",
        "Action to take when the battery idle timeout is reached.",
        SCHEMA_POWER,
        "sleep-inactive-battery-type",
        group="Power",
    ),
    _setting_control(
        "system.favorite_apps",
        "Dock Favorites",
        "Applications pinned to the native GNOME dash.",
        SCHEMA_SHELL,
        "favorite-apps",
        group="Favorites",
    ),
    _setting_control(
        "system.sound_theme",
        "Sound Theme",
        "Desktop sound theme name, for example macKali or freedesktop.",
        SCHEMA_SOUND,
        "theme-name",
        group="Sound",
    ),
    _setting_control(
        "system.tap_to_click",
        "Tap to Click",
        "Tap the touchpad with one finger to click.",
        SCHEMA_TOUCHPAD,
        "tap-to-click",
        group="Touchpad",
        category="input",
    ),
    _setting_control(
        "system.natural_scroll",
        "Natural Scrolling",
        "Move content in the direction of finger movement.",
        SCHEMA_TOUCHPAD,
        "natural-scroll",
        group="Touchpad",
        category="input",
    ),
    _setting_control(
        "system.pointer_speed",
        "Touchpad Pointer Speed",
        "Adjust touchpad pointer movement speed.",
        SCHEMA_TOUCHPAD,
        "speed",
        group="Touchpad",
        category="input",
    ),
    _setting_control(
        "input.disable_while_typing",
        "Disable Touchpad While Typing",
        "Ignore touchpad input briefly while typing.",
        SCHEMA_TOUCHPAD,
        "disable-while-typing",
        group="Touchpad",
    ),
    _setting_control(
        "input.two_finger_scroll",
        "Two-Finger Scrolling",
        "Scroll using a two-finger touchpad gesture.",
        SCHEMA_TOUCHPAD,
        "two-finger-scrolling-enabled",
        group="Touchpad",
    ),
    _setting_control(
        "input.edge_scroll",
        "Edge Scrolling",
        "Scroll by dragging along the touchpad edge.",
        SCHEMA_TOUCHPAD,
        "edge-scrolling-enabled",
        group="Touchpad",
    ),
    _setting_control(
        "input.mouse_natural_scroll",
        "Mouse Natural Scrolling",
        "Scroll content with the mouse wheel direction reversed.",
        SCHEMA_MOUSE,
        "natural-scroll",
        group="Mouse",
    ),
    _setting_control(
        "input.mouse_speed",
        "Mouse Pointer Speed",
        "Adjust mouse pointer movement speed.",
        SCHEMA_MOUSE,
        "speed",
        group="Mouse",
    ),
    _setting_control(
        "input.mouse_accel_profile",
        "Mouse Acceleration Profile",
        "Pointer acceleration mode for the mouse.",
        SCHEMA_MOUSE,
        "accel-profile",
        group="Mouse",
    ),
    _setting_control(
        "input.mouse_middle_emulation",
        "Middle-Click Emulation",
        "Emulate a middle click by pressing both mouse buttons.",
        SCHEMA_MOUSE,
        "middle-click-emulation",
        group="Mouse",
    ),
    _setting_control(
        "input.keyboard_repeat",
        "Key Repeat",
        "Repeat a key while it is held down.",
        SCHEMA_KEYBOARD,
        "repeat",
        group="Keyboard",
    ),
    _setting_control(
        "input.key_repeat_delay",
        "Key Repeat Delay",
        "Milliseconds before a held key starts repeating.",
        SCHEMA_KEYBOARD,
        "delay",
        group="Keyboard",
    ),
    _setting_control(
        "input.locate_pointer",
        "Locate Pointer",
        "Highlight the pointer when pressing Control.",
        SCHEMA_INTERFACE,
        "locate-pointer",
        group="Pointer",
    ),
    _setting_control(
        "background.picture_uri",
        "Background Image",
        "Path or URI of the desktop background image.",
        SCHEMA_BACKGROUND,
        "picture-uri",
        group="Wallpaper",
        ui_kind="path",
    ),
    _setting_control(
        "background.picture_uri_dark",
        "Dark Background Image",
        "Background image used while the dark style is active.",
        SCHEMA_BACKGROUND,
        "picture-uri-dark",
        group="Wallpaper",
        ui_kind="path",
    ),
    _setting_control(
        "background.picture_options",
        "Background Placement",
        "How the background image fits the screen.",
        SCHEMA_BACKGROUND,
        "picture-options",
        group="Wallpaper",
    ),
    _setting_control(
        "background.primary_color",
        "Background Primary Color",
        "First color used for solid or gradient backgrounds.",
        SCHEMA_BACKGROUND,
        "primary-color",
        group="Colors",
        ui_kind="color",
    ),
    _setting_control(
        "background.secondary_color",
        "Background Secondary Color",
        "Second color used for gradient backgrounds.",
        SCHEMA_BACKGROUND,
        "secondary-color",
        group="Colors",
        ui_kind="color",
    ),
    _setting_control(
        "background.color_shading",
        "Background Gradient",
        "Solid fill or gradient direction for background colors.",
        SCHEMA_BACKGROUND,
        "color-shading-type",
        group="Colors",
    ),
    _setting_control(
        "background.lock_enabled",
        "Lock Screen",
        "Require authentication after the screen locks.",
        SCHEMA_SCREENSAVER,
        "lock-enabled",
        group="Lock Screen",
    ),
    _setting_control(
        "background.lock_delay",
        "Screen Lock Delay",
        "Seconds of inactivity before the screen locks.",
        SCHEMA_SCREENSAVER,
        "lock-delay",
        group="Lock Screen",
    ),
    _setting_control(
        "background.screen_blank",
        "Blank Screen on Idle",
        "Turn the screen off after the idle delay. Off keeps the screen on.",
        SCHEMA_SCREENSAVER,
        "idle-activation-enabled",
        group="Lock Screen",
    ),
    _setting_control(
        "background.screen_blank_delay",
        "Screen Blank Delay",
        "Seconds of inactivity before the screen goes blank. 0 keeps the screen on.",
        SCHEMA_SESSION,
        "idle-delay",
        group="Lock Screen",
    ),
    _setting_control(
        "background.lock_picture_uri",
        "Lock Screen Image",
        "Path or URI of the background image shown on the lock screen.",
        SCHEMA_SCREENSAVER,
        "picture-uri",
        group="Lock Screen",
        ui_kind="path",
    ),
    _setting_control(
        "background.lock_picture_options",
        "Lock Screen Placement",
        "How the lock screen image fits the display.",
        SCHEMA_SCREENSAVER,
        "picture-options",
        group="Lock Screen",
    ),
    _setting_control(
        "background.lock_picture_opacity",
        "Lock Screen Image Opacity",
        "Opacity of the lock screen background image.",
        SCHEMA_SCREENSAVER,
        "picture-opacity",
        group="Lock Screen",
    ),
    _setting_control(
        "background.lock_show_full_name",
        "Show User Name on Lock Screen",
        "Show the account full name on the lock screen.",
        SCHEMA_SCREENSAVER,
        "show-full-name-in-top-bar",
        group="Lock Screen",
    ),
    _setting_control(
        "notifications.show_banners",
        "Show Notification Banners",
        "Show notification banners when applications send alerts.",
        SCHEMA_NOTIFICATIONS,
        "show-banners",
        group="Banners",
    ),
    _setting_control(
        "notifications.show_in_lock_screen",
        "Show Notifications on Lock Screen",
        "Display notification content while the screen is locked.",
        SCHEMA_NOTIFICATIONS,
        "show-in-lock-screen",
        group="Banners",
    ),
    _setting_control(
        "shortcuts.close_window",
        "Close Window",
        "Keyboard shortcut to close the focused window.",
        SCHEMA_WM_KEYBINDINGS,
        "close",
        group="Window Management",
        ui_kind="shortcut",
    ),
    _setting_control(
        "shortcuts.maximize",
        "Maximize Window",
        "Keyboard shortcut to maximize the focused window.",
        SCHEMA_WM_KEYBINDINGS,
        "maximize",
        group="Window Management",
        ui_kind="shortcut",
    ),
    _setting_control(
        "shortcuts.minimize",
        "Minimize Window",
        "Keyboard shortcut to minimize the focused window.",
        SCHEMA_WM_KEYBINDINGS,
        "minimize",
        group="Window Management",
        ui_kind="shortcut",
    ),
    _setting_control(
        "shortcuts.move_window",
        "Move Window",
        "Keyboard shortcut to move the focused window.",
        SCHEMA_WM_KEYBINDINGS,
        "begin-move",
        group="Window Management",
        ui_kind="shortcut",
    ),
    _setting_control(
        "shortcuts.resize_window",
        "Resize Window",
        "Keyboard shortcut to resize the focused window.",
        SCHEMA_WM_KEYBINDINGS,
        "begin-resize",
        group="Window Management",
        ui_kind="shortcut",
    ),
    _setting_control(
        "shortcuts.switch_windows",
        "Switch Windows",
        "Keyboard shortcut to cycle through open windows.",
        SCHEMA_WM_KEYBINDINGS,
        "switch-windows",
        group="Navigation",
        ui_kind="shortcut",
    ),
    _setting_control(
        "shortcuts.show_desktop",
        "Show Desktop",
        "Keyboard shortcut to show the desktop.",
        SCHEMA_WM_KEYBINDINGS,
        "show-desktop",
        group="Navigation",
        ui_kind="shortcut",
    ),
    _setting_control(
        "shortcuts.switch_workspaces",
        "Switch Workspaces",
        "Keyboard shortcut to switch between workspaces.",
        SCHEMA_WM_KEYBINDINGS,
        "switch-to-workspace-left",
        group="Navigation",
        ui_kind="shortcut",
    ),
)

CSS_CONTROLS: tuple[ControlDefinition, ...] = (
    _css_control(
        "appearance.rounded_corners",
        "Modern Rounded Corners",
        "Apply rounded corners to application windows.",
        "rounded_corners",
        group="Window Styling",
    ),
    _css_control(
        "appearance.subtle_borders",
        "Subtle Window Outlines",
        "Add a fine border and shadow to client-side decorated windows.",
        "subtle_borders",
        group="Window Styling",
    ),
    _css_control(
        "topbar.compact_headers",
        "Compact UI Padding",
        "Reduce padding in header bars for more usable space.",
        "compact_headers",
        group="Compact Styling",
    ),
    _css_control(
        "appearance.traffic_lights",
        "Traffic Light Window Controls",
        "Paint window buttons as macOS-style colored circles in GTK 4 apps.",
        "traffic_lights",
        group="Window Styling",
        category="customize",
    ),
    _css_control(
        "appearance.traffic_lights_gtk3",
        "Traffic Light Window Controls (GTK 3)",
        "Paint window buttons as macOS-style colored circles in GTK 3 apps, including GNOME Terminal.",
        "traffic_lights_gtk3",
        group="Window Styling",
        category="customize",
    ),
    _css_control(
        "appearance.translucent_windows",
        "Translucent Windows",
        "Make GTK 4 window backgrounds slightly transparent. Blur behind GNOME Shell panels needs a shell extension.",
        "translucent_windows",
        group="Window Styling",
    ),
)

CONTROLS: dict[str, ControlDefinition] = {
    control.id: control for control in (*SETTING_CONTROLS, *CSS_CONTROLS)
}
CONTROLS_BY_TARGET: dict[str, ControlDefinition] = {
    control.target.identifier: control
    for control in SETTING_CONTROLS
    if control.target is not None
}


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    icon: str
    description: str
    settings: Mapping[str, Any]
    reset_all: bool = False


PRESETS: dict[str, Preset] = {
    "macos": Preset(
        id="macos",
        name="macOS Cupertino",
        icon="emblem-favorite-symbolic",
        description=(
            "Left-sided traffic-light buttons, weekday clock, natural gestures, "
            "and teal accents."
        ),
        settings={
            "windows.button_layout": "close,minimize,maximize:",
            "windows.double_click": "toggle-maximize",
            "topbar.show_weekday": True,
            "topbar.show_seconds": False,
            "topbar.show_battery_percentage": True,
            "appearance.color_scheme": "prefer-dark",
            "appearance.accent_color": "teal",
            "appearance.animations": True,
            "system.tap_to_click": True,
            "system.natural_scroll": True,
            "windows.edge_tiling": True,
        },
    ),
    "windows11": Preset(
        id="windows11",
        name="Windows 11 Fluent",
        icon="view-grid-symbolic",
        description=(
            "Right-aligned window controls, blue accent, clean titlebars, "
            "and edge snapping."
        ),
        settings={
            "windows.button_layout": ":minimize,maximize,close",
            "windows.double_click": "toggle-maximize",
            "topbar.show_weekday": False,
            "topbar.show_seconds": False,
            "topbar.show_battery_percentage": True,
            "appearance.color_scheme": "prefer-dark",
            "appearance.accent_color": "blue",
            "appearance.animations": True,
            "system.tap_to_click": True,
            "system.natural_scroll": False,
            "windows.edge_tiling": True,
        },
    ),
    "minimalist": Preset(
        id="minimalist",
        name="Minimalist Snappy",
        icon="speedometer-symbolic",
        description=(
            "Zero distractions: close button only, instant window transitions, "
            "and a clean clock."
        ),
        settings={
            "windows.button_layout": ":close",
            "topbar.show_weekday": False,
            "topbar.show_seconds": False,
            "topbar.show_battery_percentage": False,
            "appearance.color_scheme": "prefer-dark",
            "appearance.accent_color": "slate",
            "appearance.animations": False,
            "windows.edge_tiling": True,
        },
    ),
    "gnome_default": Preset(
        id="gnome_default",
        name="Stock GNOME",
        icon="system-reboot-symbolic",
        description=(
            "Reset supported desktop settings to schema defaults and remove "
            "Scent-managed CSS."
        ),
        settings={},
        reset_all=True,
    ),
}


def get_control(control_id: str) -> ControlDefinition:
    try:
        return CONTROLS[control_id]
    except KeyError as exc:
        raise UnknownControlError(f"Unknown control: {control_id}") from exc


def setting_targets() -> tuple[SettingTarget, ...]:
    return tuple(
        control.target for control in SETTING_CONTROLS if control.target is not None
    )


def css_control_ids() -> tuple[str, ...]:
    return tuple(control.id for control in CSS_CONTROLS)


def render_css_for_values(values: Mapping[str, Any]) -> list[tuple[str, str]]:
    features: list[tuple[str, str]] = []
    for control in CSS_CONTROLS:
        feature = control.css_feature
        if feature is None:
            continue
        if values.get(control.id) is True:
            features.append((feature, CSS_SNIPPETS[feature]))
    return features


def validate_preset_settings(preset: Preset) -> tuple[tuple[str, Any], ...]:
    return tuple(preset.settings.items())


def preset_values(preset: Preset) -> dict[str, Any]:
    return dict(validate_preset_settings(preset))


def list_presets() -> Sequence[Preset]:
    return tuple(PRESETS.values())
