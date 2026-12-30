"""Human-readable choice labels for enumerated controls."""

from __future__ import annotations

from typing import Any, Sequence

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
