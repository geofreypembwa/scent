"""Shared options for Scent's own shell extensions and helper service.

The Scent window and the shell extensions both read and write this small
JSON document. It holds only switches and limits, never personal data.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping, Optional

from scent.core.errors import StorageError
from scent.core.storage import atomic_write_json

MIN_CLIPBOARD_SIZE = 1
MAX_CLIPBOARD_SIZE = 100
DEFAULT_CLIPBOARD_SIZE = 25


@dataclass(frozen=True)
class ShellConfig:
    """User options for Scent's shell extensions."""

    menu_bar: bool = False
    dynamic_island: bool = False
    desktop_widgets: bool = False
    dock: bool = False
    control_center: bool = False
    spotlight: bool = False
    clipboard_size: int = DEFAULT_CLIPBOARD_SIZE
    memory_only: bool = False
    clear_on_lock: bool = False
    auto_light_dark: bool = False
    world_clocks: str = ""
    weather: bool = False
    weather_city: str = ""
    latitude: str = ""
    longitude: str = ""
    sun_widget: bool = False
    widget_gravity: bool = False
    blur: bool = False
    liquid_glass: bool = False
    magic_lamp: bool = False
    wobbly_windows: bool = False
    desktop_cube: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: object) -> "ShellConfig":
        source: Mapping[str, Any] = data if isinstance(data, Mapping) else {}
        defaults = cls()

        def _bool(name: str) -> bool:
            value = source.get(name, getattr(defaults, name))
            return value if isinstance(value, bool) else getattr(defaults, name)

        raw_size = source.get("clipboard_size", defaults.clipboard_size)
        try:
            size = int(raw_size)
        except (TypeError, ValueError):
            size = defaults.clipboard_size
        size = max(MIN_CLIPBOARD_SIZE, min(MAX_CLIPBOARD_SIZE, size))
        raw_clocks = source.get("world_clocks", "")
        clocks = raw_clocks.strip()[:200] if isinstance(raw_clocks, str) else ""

        def _text(name: str, limit: int) -> str:
            raw = source.get(name, "")
            return raw.strip()[:limit] if isinstance(raw, str) else ""

        return cls(
            menu_bar=_bool("menu_bar"),
            dynamic_island=_bool("dynamic_island"),
            desktop_widgets=_bool("desktop_widgets"),
            dock=_bool("dock"),
            control_center=_bool("control_center"),
            spotlight=_bool("spotlight"),
            clipboard_size=size,
            memory_only=_bool("memory_only"),
            clear_on_lock=_bool("clear_on_lock"),
            auto_light_dark=_bool("auto_light_dark"),
            world_clocks=clocks,
            weather=_bool("weather"),
            weather_city=_text("weather_city", 80),
            latitude=_text("latitude", 24),
            longitude=_text("longitude", 24),
            sun_widget=_bool("sun_widget"),
            widget_gravity=_bool("widget_gravity"),
            blur=_bool("blur"),
            liquid_glass=_bool("liquid_glass"),
            magic_lamp=_bool("magic_lamp"),
            wobbly_windows=_bool("wobbly_windows"),
            desktop_cube=_bool("desktop_cube"),
        )

    def updated(self, changes: Mapping[str, Any]) -> "ShellConfig":
        merged = self.to_dict()
        for key, value in changes.items():
            if key in merged:
                merged[key] = value
        return ShellConfig.from_dict(merged)


def load_config(path: Path) -> ShellConfig:
    """Read the shell options. Missing or bad data gives safe defaults."""
    config_path = Path(path)
    if not config_path.exists():
        return ShellConfig()
    try:
        import json

        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return ShellConfig()
    return config_from_file_data(raw)


def save_config(path: Path, config: ShellConfig) -> None:
    try:
        atomic_write_json(
            path, {"version": 1, "config": config.to_dict()}, mode=0o600
        )
    except StorageError as exc:
        raise StorageError(f"Could not save shell options: {exc}") from exc


def config_from_file_data(data: object) -> ShellConfig:
    """Read options from the stored wrapper object (or a plain map)."""
    if isinstance(data, Mapping) and isinstance(data.get("config"), Mapping):
        return ShellConfig.from_dict(data["config"])
    return ShellConfig.from_dict(data)


def read_saved_config(path: Path) -> ShellConfig:
    """Read options from a stored wrapper object, with safe defaults."""
    config_path = Path(path)
    if not config_path.exists():
        return ShellConfig()
    try:
        import json

        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return ShellConfig()
    return config_from_file_data(raw)
