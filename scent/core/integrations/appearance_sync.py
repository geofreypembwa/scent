"""Keep installed macKali appearance assets in step with the light/dark mode.

This never downloads files. It only selects assets that are already installed.
The helper service calls it when the user turns on Auto Light/Dark Sync.
"""

from __future__ import annotations

from typing import Optional

from gi.repository import Gio

from scent.core.transactions.file_provider import AssetLocations
from scent.core.paths import AppPaths

SCHEMA_INTERFACE = "org.gnome.desktop.interface"

_THEMES = {
    True: (
        ("theme-mactahoe-dark", "MacTahoe-Dark"),
        ("theme-whitesur-dark", "WhiteSur-Dark"),
    ),
    False: (
        ("theme-mactahoe-light", "MacTahoe-Light"),
        ("theme-whitesur-light", "WhiteSur-Light"),
    ),
}


def current_color_scheme(settings: Optional[Gio.Settings] = None) -> str:
    """Return prefer-dark, prefer-light, or default."""
    try:
        source = settings or Gio.Settings.new(SCHEMA_INTERFACE)
        value = str(source.get_string("color-scheme"))
    except Exception:
        return "default"
    if value not in ("prefer-dark", "prefer-light", "default"):
        return "default"
    return value


def is_dark_scheme(scheme: str) -> bool:
    return scheme == "prefer-dark"


def desired_appearance_values(
    scheme: str, paths: AppPaths
) -> dict[str, str]:
    """Return controls for installed assets that match the color scheme."""
    locations = AssetLocations(paths)
    dark = is_dark_scheme(scheme)
    values: dict[str, str] = {}

    for asset_id, theme_name in _THEMES[dark]:
        target = locations.resolve(asset_id)
        if target.is_dir():
            values["appearance.gtk_theme"] = theme_name
            break

    light_asset = locations.resolve("wallpaper-macos-light") / "wallpaper.png"
    dark_asset = locations.resolve("wallpaper-macos-dark") / "wallpaper.png"
    if light_asset.is_file():
        values["background.picture_uri"] = light_asset.resolve().as_uri()
    if dark_asset.is_file():
        values["background.picture_uri_dark"] = dark_asset.resolve().as_uri()

    return values
