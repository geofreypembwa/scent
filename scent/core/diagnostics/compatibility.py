"""Read-only compatibility diagnostics for Scent.

This module only reads system state: the GNOME Shell version, the runtime
libraries, enabled GNOME Shell extensions, extension folders, and which
registered controls are available. It never writes settings, changes
extensions, or asks for root.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Sequence

from gi.repository import Gio

from scent.core.settings.registry import CONTROLS
from scent.core.transactions.service import ControlService

FEDORA_INSTALL_COMMAND = "sudo dnf install python3-gobject gtk4 libadwaita"

# (title, reason) for desktop parts that Scent cannot change without a shell
# extension.
SHELL_ONLY_FEATURES: tuple[tuple[str, str], ...] = (
    (
        "Top bar visibility and layout",
        "Hide Top Bar, Top Bar Organizer, and parts of Just Perfection change "
        "GNOME Shell itself.",
    ),
    (
        "Dock layout and autohide",
        "Scent Shell has a simple centred dock. Dash to Dock adds "
        "autohide, side positions, and more options.",
    ),
    (
        "Full application menu",
        "Scent Shell has a small logo menu. ArcMenu adds a complete app "
        "menu.",
    ),
    (
        "Shell blur and Liquid Glass",
        "Blur my Shell blurs the overview, panel, dash, and lock screen.",
    ),
    (
        "Lock screen clock style",
        "Lock Screen Studio and Customize Clock on Lock Screen style the "
        "clock inside GNOME Shell.",
    ),
    (
        "Touchpad gesture actions",
        "Touchpad Gesture Customization adds actions to multi-finger gestures.",
    ),
    (
        "Clipboard images and rich formats",
        "Scent's own Clipboard History extension keeps texts only. It is on "
        "the Shell Add-ons page.",
    ),
    (
        "Automatic tiling layouts",
        "O-tiling arranges windows by drag and layout rules.",
    ),
    (
        "Top bar system indicator",
        "Live stats, the Dynamic Island, menu bar, widgets, dock, Control "
        "Center, and Spotlight come from Scent's own Scent Shell extension "
        "on the Shell Add-ons page.",
    ),
)

# Known overlaps between enabled shell extensions and Scent features.
# kind is "conflict", "warning", or "info".
EXTENSION_NOTES: dict[str, tuple[str, str]] = {
    "caffeine@patapon.info": (
        "conflict",
        "Both Caffeine and Scent control screen blank, idle dim, and sleep. "
        "Turn one off if they disagree.",
    ),
    "azwallpaper@azwallpaper.gitlab.com": (
        "conflict",
        "Wallpaper Slideshow and Scent's slideshow both rotate the wallpaper. "
        "Turn one off to avoid fights.",
    ),
    "blur-my-shell@aunetx": (
        "warning",
        "Both Blur my Shell and Scent's translucent windows change app "
        "opacity. Text can become hard to read.",
    ),
    "just-perfection-desktop@just-perfection": (
        "warning",
        "Just Perfection also changes top bar and overview settings. The last "
        "change wins.",
    ),
    "lockscreen-studio@pedro.projects": (
        "warning",
        "Lock Screen Studio and Scent's lock screen image and text controls "
        "both change the lock screen. The last change wins.",
    ),
    "CustomizeClockOnLockScreen@pratap.fastmail.fm": (
        "info",
        "Scent cannot style the lock screen clock. Keep this extension for "
        "that if you want it.",
    ),
    "Vitals@CoreCoding.com": (
        "conflict",
        "Scent Shell can replace this with top bar stats. Turn one off if "
        "both run.",
    ),
    "dash-to-dock@micxgx.gmail.com": (
        "warning",
        "Scent Shell can show a bottom dock. Turn one off if both docks "
        "appear.",
    ),
    "hidetopbar@mathieu.bidon.ca": (
        "info",
        "Scent cannot hide the top bar. Keep this extension for that.",
    ),
    "arcmenu@arcmenu.com": (
        "info",
        "Scent Shell has a small logo menu. ArcMenu adds more options.",
    ),
    "macos-control-center@keyunge.dev": (
        "warning",
        "Scent Shell can show a Control Center. Two panels can overlap.",
    ),
    "glidedock@bquangthien25.github.io": (
        "warning",
        "Scent Shell can show a bottom dock. Turn one off if both docks "
        "appear.",
    ),
    "touchpad-gesture-customization@coooolapps.com": (
        "info",
        "Scent covers native touchpad settings only, not gesture actions.",
    ),
    "clipboard-indicator@tudmotu.com": (
        "conflict",
        "Scent's Clipboard History extension can replace this. Turn one off "
        "if both run.",
    ),
    "scent-monitor@brisk.desktop": (
        "info",
        "Scent's own Scent Shell extension. Manage it on the Shell Add-ons "
        "page.",
    ),
    "scent-clipboard@brisk.desktop": (
        "info",
        "Scent's own clipboard history. Manage it on the Shell Add-ons page.",
    ),
    "o-tiling@oliwebd.github.com": (
        "info",
        "Scent covers edge tiling and tiling shortcuts, not automatic layouts.",
    ),
}


@dataclass(frozen=True)
class ShellExtension:
    id: str
    installed: bool
    kind: str  # "conflict", "warning", "info", or "stale"
    note: str


@dataclass(frozen=True)
class UnavailableControl:
    id: str
    label: str
    reason: str


@dataclass(frozen=True)
class CompatibilityReport:
    gnome_version: str
    libraries: tuple[tuple[str, str], ...]
    extensions: tuple[ShellExtension, ...]
    extensions_error: Optional[str]
    available_controls: int
    total_controls: int
    unavailable: tuple[UnavailableControl, ...]
    shell_only: tuple[tuple[str, str], ...]


def gnome_shell_version() -> str:
    """Return the running GNOME Shell version, or "Unknown"."""
    try:
        result = subprocess.run(
            ["gnome-shell", "--version"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "Unknown"
    text = (result.stdout or result.stderr or "").strip()
    if not text:
        return "Unknown"
    first_line = text.splitlines()[0].strip()
    if first_line.lower().startswith("gnome shell"):
        first_line = first_line[len("gnome shell") :].strip()
    return first_line or "Unknown"


def runtime_libraries() -> tuple[tuple[str, str], ...]:
    """Return the versions of the libraries Scent needs at runtime."""
    items: list[tuple[str, str]] = []
    try:
        import gi

        items.append(("PyGObject", str(gi.__version__)))
    except Exception:
        items.append(("PyGObject", "Missing"))
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk

        items.append(
            ("GTK", f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}")
        )
    except Exception:
        items.append(("GTK", "Missing"))
    try:
        import gi

        gi.require_version("Adw", "1")
        from gi.repository import Adw

        items.append(
            (
                "Libadwaita",
                f"{Adw.get_major_version()}.{Adw.get_minor_version()}",
            )
        )
    except Exception:
        items.append(("Libadwaita", "Missing"))
    return tuple(items)


def _extension_search_dirs() -> list[Path]:
    home = Path.home()
    data_home = os.environ.get("XDG_DATA_HOME") or str(home / ".local" / "share")
    dirs = [Path(data_home) / "gnome-shell" / "extensions"]
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    for raw in data_dirs.split(":"):
        if raw:
            dirs.append(Path(raw) / "gnome-shell" / "extensions")
    return dirs


def is_extension_installed(
    extension_id: str, search_dirs: Optional[Sequence[Path]] = None
) -> bool:
    """Check whether an extension folder with metadata.json exists."""
    if not extension_id or "/" in extension_id or "\\" in extension_id:
        return False
    if extension_id in (".", ".."):
        return False
    dirs = search_dirs if search_dirs is not None else _extension_search_dirs()
    for base in dirs:
        try:
            if (Path(base) / extension_id / "metadata.json").is_file():
                return True
        except OSError:
            continue
    return False


def enabled_extension_ids(settings: Optional[Gio.Settings] = None) -> tuple[str, ...]:
    """Read the shell extension list. This is a read-only lookup."""
    if settings is None:
        settings = Gio.Settings.new("org.gnome.shell")
    return tuple(str(item) for item in settings.get_strv("enabled-extensions"))


def describe_extension(extension_id: str, installed: bool) -> ShellExtension:
    if not installed:
        return ShellExtension(
            extension_id,
            False,
            "stale",
            "Enabled in GNOME settings, but its folder is not installed. "
            "You can remove this stale entry.",
        )
    kind, note = EXTENSION_NOTES.get(
        extension_id, ("info", "Scent does not replace this extension.")
    )
    return ShellExtension(extension_id, True, kind, note)


def collect_report(
    service: ControlService,
    *,
    version_func: Callable[[], str] = gnome_shell_version,
    extension_ids_func: Callable[[], Sequence[str]] = enabled_extension_ids,
    installed_func: Callable[[str], bool] = is_extension_installed,
) -> CompatibilityReport:
    """Collect read-only compatibility data without changing anything."""
    try:
        version = version_func() or "Unknown"
    except Exception:
        version = "Unknown"

    libraries = runtime_libraries()

    extensions: list[ShellExtension] = []
    extensions_error: Optional[str] = None
    try:
        raw_ids = list(extension_ids_func())
    except Exception as exc:
        extensions_error = str(exc)
    else:
        seen: set[str] = set()
        for extension_id in raw_ids:
            extension_id = str(extension_id)
            if extension_id in seen:
                continue
            seen.add(extension_id)
            try:
                installed = bool(installed_func(extension_id))
            except Exception:
                installed = False
            extensions.append(describe_extension(extension_id, installed))

    available = 0
    unavailable: list[UnavailableControl] = []
    for control in CONTROLS.values():
        try:
            ok = service.is_available(control.id)
        except Exception:
            ok = False
        if ok:
            available += 1
            continue
        try:
            reason = (
                service.availability_reason(control.id)
                or "Not available on this GNOME version"
            )
        except Exception:
            reason = "Not available on this GNOME version"
        unavailable.append(
            UnavailableControl(control.id, control.label, str(reason))
        )

    return CompatibilityReport(
        gnome_version=version,
        libraries=libraries,
        extensions=tuple(extensions),
        extensions_error=extensions_error,
        available_controls=available,
        total_controls=len(CONTROLS),
        unavailable=tuple(unavailable),
        shell_only=SHELL_ONLY_FEATURES,
    )
