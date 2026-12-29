"""GDM login screen wallpaper theme. Opt-in and needs admin rights once.

Scent builds a new GNOME Shell theme resource as the normal user from the
stock system resource and the current wallpaper. It then asks for admin rights
through `pkexec` once to back up the stock file, install the new one, and add
a small GDM dconf file for the login background. Turning the switch off puts
the stock file back and removes only the files Scent added.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence
from urllib.parse import unquote, urlparse

from gi.repository import Gio

from scent.core.errors import ScentError, StorageError
from scent.core.paths import AppPaths
from scent.core.storage import atomic_write_json

THEME_PREFIX = "/org/gnome/shell/theme/"
MARKER_NAME = "scent-login.txt"
REQUIRED_RESOURCES = (
    "gnome-shell-dark.css",
    "gnome-shell-light.css",
    "gnome-shell-high-contrast.css",
    MARKER_NAME,
)
CSS_MARKER = "/* Scent login screen theme */"
CSS_FILES = (
    "gnome-shell-dark.css",
    "gnome-shell-light.css",
    "gnome-shell-high-contrast.css",
)

_INSTALL_SCRIPT = """
set -e
target="$1"; backup="$2"; built="$3"; bg_src="$4"; bg_file="$5"
dconf_dir="$6"; dconf_file="$7"; dconf_src="$8"; gen="$9"
if ! gresource list "$target" 2>/dev/null | grep -qx "/org/gnome/shell/theme/scent-login.txt"; then
    cp -p "$target" "$backup"
fi
install -m 0644 "$built" "$target"
mkdir -p "$(dirname "$bg_file")" "$dconf_dir"
install -m 0644 "$bg_src" "$bg_file"
chmod 0755 "$(dirname "$bg_file")"
install -m 0644 "$dconf_src" "$dconf_file"
if [ -x "$gen" ]; then
    "$gen" || true
elif command -v dconf >/dev/null 2>&1; then
    dconf update || true
fi
"""

_REMOVE_SCRIPT = """
set -e
target="$1"; backup="$2"; bg_file="$3"; dconf_file="$4"; gen="$5"
if gresource list "$target" 2>/dev/null | grep -qx "/org/gnome/shell/theme/scent-login.txt"; then
    if [ -f "$backup" ]; then
        install -m 0644 "$backup" "$target"
        rm -f "$backup"
    fi
fi
rm -f "$dconf_file" "$bg_file"
rmdir "$(dirname "$bg_file")" 2>/dev/null || true
if [ -x "$gen" ]; then
    "$gen" || true
elif command -v dconf >/dev/null 2>&1; then
    dconf update || true
fi
"""


@dataclass(frozen=True)
class GdmSystemPaths:
    gresource: Path = Path("/usr/share/gnome-shell/gnome-shell-theme.gresource")
    backup: Path = Path(
        "/usr/share/gnome-shell/gnome-shell-theme.gresource.scent-orig"
    )
    bg_file: Path = Path("/usr/share/backgrounds/scent/login-wallpaper.png")
    dconf_dir: Path = Path("/etc/dconf/db/gdm.d")
    dconf_file: Path = Path("/etc/dconf/db/gdm.d/99-scent-wallpaper")
    generate_config: Path = Path("/usr/share/gdm/generate-config")


def default_system_paths() -> GdmSystemPaths:
    if Path("/usr/share/gdm/dconf").is_dir():
        return GdmSystemPaths(
            dconf_dir=Path("/usr/share/gdm/dconf"),
            dconf_file=Path("/usr/share/gdm/dconf/99-scent-wallpaper"),
        )
    return GdmSystemPaths()


def _run(command: Sequence[str], *, binary: bool = False) -> Any:
    try:
        result = subprocess.run(
            list(command),
            capture_output=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ScentError(f"{command[0]} failed: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ScentError(
            f"{command[0]} failed: {detail or result.returncode}"
        )
    return result.stdout if binary else result.stdout.decode("utf-8", "replace")


def _run_privileged(command: Sequence[str]) -> bool:
    try:
        result = subprocess.run(
            list(command),
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def convert_to_png(source: Path, destination: Path) -> None:
    """Write a PNG copy of an image with GdkPixbuf."""
    try:
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf

        pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(source))
        if pixbuf is None:
            raise ScentError(f"Could not read the image: {source}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        pixbuf.savev(str(destination), "png", [], [])
        return
    except ScentError:
        raise
    except Exception as exc:
        if source.suffix.lower() == ".png":
            shutil.copyfile(source, destination)
            return
        raise ScentError(
            f"Could not convert {source.name} to PNG: {exc}"
        ) from exc


def _current_wallpaper() -> Optional[Path]:
    try:
        scheme_settings = Gio.Settings.new("org.gnome.desktop.interface")
        dark = str(scheme_settings.get_string("color-scheme")) == "prefer-dark"
        background = Gio.Settings.new("org.gnome.desktop.background")
        key = "picture-uri-dark" if dark else "picture-uri"
        uri = str(background.get_string(key)) or str(
            background.get_string("picture-uri")
        )
    except Exception:
        return None
    if not uri.startswith("file://"):
        return None
    path = Path(unquote(urlparse(uri).path))
    return path if path.is_file() else None


class GdmThemeManager:
    """Builds, installs, and removes Scent's GDM login screen theme."""

    def __init__(
        self,
        paths: AppPaths,
        *,
        system: Optional[GdmSystemPaths] = None,
        runner: Optional[Callable[[Sequence[str]], bool]] = None,
        wallpaper_getter: Optional[Callable[[], Optional[Path]]] = None,
    ) -> None:
        self.paths = paths
        self.system = system or default_system_paths()
        self._runner = runner or _run_privileged
        self._wallpaper_getter = wallpaper_getter or _current_wallpaper
        self.state_file = paths.state_dir / "gdm-theme.json"

    def _load_state(self) -> Optional[dict[str, Any]]:
        if not self.state_file.exists():
            return None
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise StorageError(f"Could not read GDM theme state: {exc}") from exc
        return raw if isinstance(raw, dict) else None

    def gdm_present(self) -> bool:
        if shutil.which("gdm") or Path("/usr/sbin/gdm").exists():
            return True
        return self.system.gresource.exists()

    def available(self) -> bool:
        return (
            self.gdm_present()
            and shutil.which("pkexec") is not None
            and shutil.which("gresource") is not None
            and shutil.which("glib-compile-resources") is not None
        )

    def _has_marker(self, target: Path) -> bool:
        if not target.is_file():
            return False
        try:
            listing = _run(["gresource", "list", str(target)])
        except ScentError:
            return False
        return f"{THEME_PREFIX}{MARKER_NAME}" in listing.splitlines()

    def is_installed(self) -> bool:
        try:
            if self._load_state() is not None:
                return True
        except StorageError:
            pass
        return self._has_marker(self.system.gresource)

    def _stock_source(self) -> Path:
        target = self.system.gresource
        if self._has_marker(target):
            if self.system.backup.is_file() and not self._has_marker(
                self.system.backup
            ):
                return self.system.backup
            raise ScentError(
                "The stock login theme backup is missing. Reinstall the "
                "gnome-shell package to restore it."
            )
        if not target.is_file():
            raise ScentError("The GNOME Shell theme resource was not found")
        return target

    def build(self, output: Path, wallpaper: Optional[Path] = None) -> Path:
        """Build the login theme resource as the normal user."""
        if shutil.which("gresource") is None or shutil.which(
            "glib-compile-resources"
        ) is None:
            raise ScentError("gresource and glib-compile-resources are needed")
        wallpaper = wallpaper or self._wallpaper_getter()
        if wallpaper is None or not Path(wallpaper).is_file():
            raise ScentError(
                "Scent found no readable wallpaper for the login screen. "
                "Set a wallpaper first."
            )
        stock = self._stock_source()
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="scent-gdm-") as temp:
            work = Path(temp) / "theme"
            work.mkdir()
            listing = _run(["gresource", "list", str(stock)])
            entries: list[str] = []
            for line in listing.splitlines():
                if not line.startswith(THEME_PREFIX):
                    continue
                relative = line[len(THEME_PREFIX) :]
                if not relative:
                    continue
                parts = relative.split("/")
                if ".." in parts or relative.startswith("/"):
                    continue
                destination = work / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                data = _run(
                    ["gresource", "extract", str(stock), line], binary=True
                )
                destination.write_bytes(data)
                entries.append(relative)
            if not (work / "gnome-shell-dark.css").is_file():
                raise ScentError(
                    "The stock GNOME Shell theme resource has an unexpected layout"
                )
            for name in CSS_FILES:
                css_path = work / name
                if not css_path.is_file():
                    continue
                text = css_path.read_text(encoding="utf-8")
                if CSS_MARKER not in text:
                    css_path.write_text(
                        f"{text.rstrip()}\n\n{CSS_MARKER}\n", encoding="utf-8"
                    )
            (work / MARKER_NAME).write_text(
                "Scent login screen theme\n", encoding="utf-8"
            )
            if MARKER_NAME not in entries:
                entries.append(MARKER_NAME)
            entries = sorted(set(entries))
            xml = [
                '<?xml version="1.0" encoding="UTF-8"?>',
                "<gresources>",
                f'  <gresource prefix="{THEME_PREFIX.rstrip("/")}">',
            ]
            for relative in entries:
                xml.append(f"    <file>{relative}</file>")
            xml.extend(["  </gresource>", "</gresources>", ""])
            xml_path = Path(temp) / "theme.gresource.xml"
            xml_path.write_text("\n".join(xml), encoding="utf-8")
            _run(
                [
                    "glib-compile-resources",
                    f"--sourcedir={work}",
                    f"--target={output}",
                    str(xml_path),
                ]
            )
        check = _run(["gresource", "list", str(output)])
        lines = set(check.splitlines())
        for name in REQUIRED_RESOURCES:
            if f"{THEME_PREFIX}{name}" not in lines:
                raise ScentError(
                    f"The built login theme is missing {name}; Scent installed nothing"
                )
        dark_css = _run(
            [
                "gresource",
                "extract",
                str(output),
                f"{THEME_PREFIX}gnome-shell-dark.css",
            ]
        )
        if CSS_MARKER not in dark_css:
            raise ScentError(
                "The built login theme has no Scent marker; Scent installed nothing"
            )
        return output

    def _dconf_snippet(self) -> str:
        bg_uri = self.system.bg_file.as_uri()
        return (
            "[org/gnome/desktop/background]\n"
            f"picture-uri='{bg_uri}'\n"
            f"picture-uri-dark='{bg_uri}'\n"
            "picture-options='zoom'\n"
            "\n"
            "[org/gnome/desktop/screensaver]\n"
            f"picture-uri='{bg_uri}'\n"
            "picture-options='zoom'\n"
        )

    def _run_pkexec(self, script: str, args: list[str]) -> bool:
        pkexec = shutil.which("pkexec")
        if pkexec is None:
            raise ScentError(
                "pkexec is not available. Scent cannot ask for administrator "
                "rights on this system."
            )
        return bool(self._runner([pkexec, "sh", "-c", script, "_", *args]))

    def install(self, wallpaper: Optional[Path] = None) -> None:
        if not self.available():
            raise ScentError(
                "The login screen theme needs GDM, pkexec, gresource, and "
                "glib-compile-resources."
            )
        system = self.system
        with tempfile.TemporaryDirectory(prefix="scent-gdm-install-") as temp:
            work = Path(temp)
            built = work / "gnome-shell-theme.gresource"
            self.build(built, wallpaper)
            bg_png = work / "login-wallpaper.png"
            convert_to_png(
                Path(wallpaper or self._wallpaper_getter() or ""), bg_png
            )
            dconf_snippet = work / "99-scent-wallpaper"
            dconf_snippet.write_text(self._dconf_snippet(), encoding="utf-8")
            ok = self._run_pkexec(
                _INSTALL_SCRIPT,
                [
                    str(system.gresource),
                    str(system.backup),
                    str(built),
                    str(bg_png),
                    str(system.bg_file),
                    str(system.dconf_dir),
                    str(system.dconf_file),
                    str(dconf_snippet),
                    str(system.generate_config),
                ],
            )
        if not ok:
            raise ScentError(
                "The administrator sign-in was cancelled or failed. "
                "The login screen did not change."
            )
        try:
            atomic_write_json(
                self.state_file,
                {"version": 1, "installed": True},
                mode=0o600,
            )
        except StorageError as exc:
            raise StorageError(f"Could not save GDM theme state: {exc}") from exc

    def revert(self) -> None:
        if not self.available():
            raise ScentError(
                "The login screen theme needs GDM, pkexec, gresource, and "
                "glib-compile-resources."
            )
        system = self.system
        ok = self._run_pkexec(
            _REMOVE_SCRIPT,
            [
                str(system.gresource),
                str(system.backup),
                str(system.bg_file),
                str(system.dconf_file),
                str(system.generate_config),
            ],
        )
        if not ok:
            raise ScentError(
                "The administrator sign-in was cancelled or failed. "
                "The login screen did not change."
            )
        try:
            self.state_file.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"Could not remove GDM theme state: {exc}") from exc

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.install()
        else:
            self.revert()
