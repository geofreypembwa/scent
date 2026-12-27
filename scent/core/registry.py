"""Control and preset registry shared by the service, views, and profiles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from scent.core.errors import UnknownControlError
from scent.core.gsettings import (
    SCHEMA_INTERFACE,
    SCHEMA_MUTTER,
    SCHEMA_TOUCHPAD,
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

CSS_SNIPPETS = {
    "rounded_corners": CSS_ROUNDED_CORNERS,
    "subtle_borders": CSS_SUBTLE_BORDERS,
    "compact_headers": CSS_COMPACT_HEADERS,
}


@dataclass(frozen=True)
class ControlDefinition:
    id: str
    label: str
    description: str
    target: Optional[SettingTarget] = None
    css_feature: Optional[str] = None

    @property
    def is_setting(self) -> bool:
        return self.target is not None

    @property
    def is_css(self) -> bool:
        return self.css_feature is not None


SETTING_CONTROLS: tuple[ControlDefinition, ...] = (
    ControlDefinition(
        "appearance.color_scheme",
        "Color Scheme",
        "Choose light, dark, or the default color preference.",
        SettingTarget(SCHEMA_INTERFACE, "color-scheme"),
    ),
    ControlDefinition(
        "appearance.accent_color",
        "Accent Color",
        "Color used for selections, switches, and highlighted controls.",
        SettingTarget(SCHEMA_INTERFACE, "accent-color"),
    ),
    ControlDefinition(
        "appearance.animations",
        "Desktop Animations",
        "Enable smooth interface and window transitions.",
        SettingTarget(SCHEMA_INTERFACE, "enable-animations"),
    ),
    ControlDefinition(
        "appearance.text_scale",
        "Text Scaling Factor",
        "Scale interface text up or down without changing resolution.",
        SettingTarget(SCHEMA_INTERFACE, "text-scaling-factor"),
    ),
    ControlDefinition(
        "topbar.show_weekday",
        "Show Weekday",
        "Show the current weekday in the top bar clock.",
        SettingTarget(SCHEMA_INTERFACE, "clock-show-weekday"),
    ),
    ControlDefinition(
        "topbar.show_seconds",
        "Show Seconds",
        "Show seconds in the top bar clock.",
        SettingTarget(SCHEMA_INTERFACE, "clock-show-seconds"),
    ),
    ControlDefinition(
        "topbar.clock_format",
        "Time Format",
        "Use a 12-hour or 24-hour clock.",
        SettingTarget(SCHEMA_INTERFACE, "clock-format"),
    ),
    ControlDefinition(
        "topbar.show_battery_percentage",
        "Show Battery Percentage",
        "Always show the numeric battery percentage.",
        SettingTarget(SCHEMA_INTERFACE, "show-battery-percentage"),
    ),
    ControlDefinition(
        "windows.button_layout",
        "Window Button Layout",
        "Placement and visibility of titlebar window buttons.",
        SettingTarget(SCHEMA_WM_PREF, "button-layout"),
    ),
    ControlDefinition(
        "windows.double_click",
        "Titlebar Double-Click",
        "Action performed when the titlebar is double-clicked.",
        SettingTarget(SCHEMA_WM_PREF, "action-double-click-titlebar"),
    ),
    ControlDefinition(
        "windows.focus_mode",
        "Focus Mode",
        "How windows receive keyboard focus.",
        SettingTarget(SCHEMA_WM_PREF, "focus-mode"),
    ),
    ControlDefinition(
        "windows.edge_tiling",
        "Edge Snapping and Tiling",
        "Snap windows when they are dragged to screen edges.",
        SettingTarget(SCHEMA_MUTTER, "edge-tiling"),
    ),
    ControlDefinition(
        "system.tap_to_click",
        "Tap to Click",
        "Tap the touchpad with one finger to click.",
        SettingTarget(SCHEMA_TOUCHPAD, "tap-to-click"),
    ),
    ControlDefinition(
        "system.natural_scroll",
        "Natural Scrolling",
        "Move content in the direction of finger movement.",
        SettingTarget(SCHEMA_TOUCHPAD, "natural-scroll"),
    ),
    ControlDefinition(
        "system.pointer_speed",
        "Touchpad Pointer Speed",
        "Adjust touchpad pointer movement speed.",
        SettingTarget(SCHEMA_TOUCHPAD, "speed"),
    ),
    ControlDefinition(
        "system.dynamic_workspaces",
        "Dynamic Workspaces",
        "Create and remove empty workspaces on demand.",
        SettingTarget(SCHEMA_MUTTER, "dynamic-workspaces"),
    ),
    ControlDefinition(
        "system.hot_corner",
        "Top-Left Hot Corner",
        "Trigger the Activities overview from the top-left corner.",
        SettingTarget(SCHEMA_INTERFACE, "enable-hot-corners"),
    ),
)

CSS_CONTROLS: tuple[ControlDefinition, ...] = (
    ControlDefinition(
        "appearance.rounded_corners",
        "Modern Rounded Corners",
        "Apply rounded corners to application windows.",
        css_feature="rounded_corners",
    ),
    ControlDefinition(
        "appearance.subtle_borders",
        "Subtle Window Outlines",
        "Add a fine border and shadow to client-side decorated windows.",
        css_feature="subtle_borders",
    ),
    ControlDefinition(
        "topbar.compact_headers",
        "Compact UI Padding",
        "Reduce padding in header bars for more usable space.",
        css_feature="compact_headers",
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
