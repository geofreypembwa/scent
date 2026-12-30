"""Built-in desktop presets."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    icon: str
    description: str
    settings: Mapping[str, Any]
    reset_all: bool = False
    assets: tuple[str, ...] = ()
    shell_options: Mapping[str, Any] = field(default_factory=dict)
    shell_addons: tuple[str, ...] = ()
    terminal_profile: bool = False


PRESETS: dict[str, Preset] = {
    "macos": Preset(
        id="macos",
        name="macKali",
        icon="emblem-favorite-symbolic",
        description=(
            "The macKali v2 desktop from the GitHub picture: MacTahoe dark "
            "theme, Alpine Meadow wallpaper, traffic lights, Dynamic Island, "
            "desktop widgets, bottom dock, Control Center, Spotlight, "
            "Magic Lamp, Wobbly Windows, and Desktop Cube. Downloads the "
            "pinned macKali items when applied."
        ),
        settings={
            "windows.button_layout": "close,minimize,maximize:",
            "windows.double_click": "toggle-maximize",
            "topbar.show_weekday": True,
            "topbar.show_date": True,
            "topbar.clock_format": "24h",
            "topbar.show_seconds": False,
            "topbar.show_battery_percentage": True,
            "appearance.color_scheme": "prefer-dark",
            "appearance.accent_color": "blue",
            "appearance.gtk_theme": "MacTahoe-Dark",
            "appearance.cursor_theme": "MacTahoe-cursors",
            "appearance.animations": True,
            "appearance.traffic_lights": True,
            "appearance.traffic_lights_gtk3": True,
            "appearance.rounded_corners": True,
            "background.picture_options": "zoom",
            "system.sound_theme": "macKali",
            "system.tap_to_click": True,
            "system.natural_scroll": True,
            "windows.edge_tiling": True,
        },
        assets=(
            "theme-mactahoe-dark",
            "cursors-mactahoe",
            "sound-mackali",
            "wallpaper-alpine-meadow",
        ),
        shell_options={
            "menu_bar": True,
            "dynamic_island": True,
            "desktop_widgets": True,
            "dock": True,
            "control_center": True,
            "spotlight": True,
            "weather": True,
            "weather_city": "Dar es Salaam",
            "latitude": "-6.7924",
            "longitude": "39.2083",
            "sun_widget": True,
            "widget_gravity": False,
            "world_clocks": (
                "America/Los_Angeles,Asia/Tokyo,Australia/Sydney,Europe/Paris"
            ),
            "blur": True,
            "liquid_glass": True,
            "magic_lamp": True,
            "wobbly_windows": True,
            "desktop_cube": True,
            "auto_light_dark": False,
        },
        shell_addons=("monitor",),
        terminal_profile=True,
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
