"""Folder wallpaper slideshow with a user systemd timer.

This is the extension-free replacement for the Wallpaper Slideshow (azwallpaper)
extension. No process stays running. A user timer starts Scent for one short
run at the chosen interval and then stops.
"""

from __future__ import annotations

import json
import random
import shlex
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from gi.repository import Gio

from scent.core.errors import StorageError, ValidationError
from scent.core.paths import AppPaths
from scent.core.storage import atomic_write_json

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
SERVICE_NAME = "scent-wallpaper.service"
TIMER_NAME = "scent-wallpaper.timer"
SCHEMA_BACKGROUND = "org.gnome.desktop.background"


@dataclass(frozen=True)
class SlideshowConfig:
    enabled: bool = False
    folder: str = ""
    interval_minutes: int = 60
    last: str = ""
    previous_picture_uri: Optional[str] = None
    previous_picture_uri_dark: Optional[str] = None


def list_wallpapers(folder: str | Path) -> list[Path]:
    root = Path(folder).expanduser()
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return []
    return [
        entry
        for entry in entries
        if entry.is_file() and entry.suffix.lower() in IMAGE_SUFFIXES
    ]


def pick_next(
    folder: str | Path,
    current_name: Optional[str] = None,
    rng: Optional[random.Random] = None,
) -> Optional[Path]:
    wallpapers = list_wallpapers(folder)
    if not wallpapers:
        return None
    if current_name:
        remaining = [item for item in wallpapers if item.name != current_name]
        if remaining:
            wallpapers = remaining
    chooser = rng or random
    return chooser.choice(wallpapers)


def path_to_uri(path: Path) -> str:
    return path.resolve().as_uri()


def set_background_uri(uri: str) -> None:
    settings = Gio.Settings.new(SCHEMA_BACKGROUND)
    settings.set_value("picture-uri", Gio.Variant("s", uri))
    try:
        settings.set_value("picture-uri-dark", Gio.Variant("s", uri))
    except Exception:
        pass


def _current_background_uris() -> tuple[Optional[str], Optional[str]]:
    try:
        settings = Gio.Settings.new(SCHEMA_BACKGROUND)
        current = settings.get_value("picture-uri").unpack()
        try:
            dark = settings.get_value("picture-uri-dark").unpack()
        except Exception:
            dark = None
        return str(current), str(dark) if dark is not None else None
    except Exception:
        return None, None


def _local_name(uri: Optional[str]) -> str:
    if not uri:
        return ""
    try:
        return Path(Gio.File.new_for_uri(uri).get_path() or "").name
    except Exception:
        return ""


def _systemctl_user(args: Sequence[str]) -> bool:
    try:
        result = subprocess.run(
            ["systemctl", "--user", *args],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


class SlideshowManager:
    """Enable, disable, and advance the folder slideshow."""

    def __init__(
        self,
        paths: AppPaths,
        *,
        runner: Optional[Callable[[Sequence[str]], bool]] = None,
        apply_uri: Optional[Callable[[str], None]] = None,
    ):
        self.paths = paths
        self.config_file = paths.slideshow_file
        self.unit_dir = paths.systemd_user_dir
        self._runner = runner or _systemctl_user
        self._apply_uri = apply_uri or set_background_uri

    def load(self) -> SlideshowConfig:
        if not self.config_file.exists():
            return SlideshowConfig()
        try:
            raw = json.loads(self.config_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise StorageError(f"Could not read slideshow settings: {exc}") from exc
        if not isinstance(raw, dict):
            raise StorageError("Slideshow settings file is invalid")
        try:
            return SlideshowConfig(
                enabled=bool(raw.get("enabled", False)),
                folder=str(raw.get("folder", "")),
                interval_minutes=max(1, int(raw.get("interval_minutes", 60))),
                last=str(raw.get("last", "")),
                previous_picture_uri=(
                    str(raw["previous_picture_uri"])
                    if raw.get("previous_picture_uri") is not None
                    else None
                ),
                previous_picture_uri_dark=(
                    str(raw["previous_picture_uri_dark"])
                    if raw.get("previous_picture_uri_dark") is not None
                    else None
                ),
            )
        except (TypeError, ValueError) as exc:
            raise StorageError("Slideshow settings file is invalid") from exc

    def save(self, config: SlideshowConfig) -> None:
        normalize = lambda value: value or None  # noqa: E731
        data: dict[str, Any] = asdict(config)
        data["version"] = 1
        data["previous_picture_uri"] = normalize(config.previous_picture_uri)
        data["previous_picture_uri_dark"] = normalize(
            config.previous_picture_uri_dark
        )
        try:
            atomic_write_json(self.config_file, data, mode=0o600)
        except StorageError as exc:
            raise StorageError(f"Could not save slideshow settings: {exc}") from exc

    def is_enabled(self) -> bool:
        try:
            config = self.load()
        except StorageError:
            return False
        return bool(
            config.enabled
            and (self.unit_dir / SERVICE_NAME).exists()
            and (self.unit_dir / TIMER_NAME).exists()
        )

    def _validate_folder(self, folder: str) -> Path:
        root = Path(folder).expanduser()
        if not root.is_dir():
            raise ValidationError(f"Wallpaper folder does not exist: {root}")
        if not list_wallpapers(root):
            raise ValidationError(
                f"Wallpaper folder has no image files: {root}"
            )
        return root

    def _service_text(self) -> str:
        python = shlex.quote(sys.executable)
        package_root = Path(__file__).resolve().parents[3]
        return (
            "[Unit]\n"
            "Description=Scent wallpaper slideshow\n\n"
            "[Service]\n"
            "Type=oneshot\n"
            f"Environment={shlex.quote('PYTHONPATH=' + str(package_root))}\n"
            f"ExecStart={python} -m scent.core.integrations.slideshow --next\n"
        )

    def _timer_text(self, minutes: int) -> str:
        return (
            "[Unit]\n"
            "Description=Scent wallpaper slideshow timer\n\n"
            "[Timer]\n"
            f"OnActiveSec={minutes}min\n"
            f"OnUnitActiveSec={minutes}min\n"
            "AccuracySec=1min\n"
            f"Unit={SERVICE_NAME}\n\n"
            "[Install]\n"
            "WantedBy=timers.target\n"
        )

    def _write_units(self, minutes: int) -> None:
        try:
            self.unit_dir.mkdir(parents=True, exist_ok=True)
            (self.unit_dir / SERVICE_NAME).write_text(
                self._service_text(), encoding="utf-8"
            )
            (self.unit_dir / TIMER_NAME).write_text(
                self._timer_text(minutes), encoding="utf-8"
            )
        except OSError as exc:
            raise StorageError(f"Could not write slideshow timer: {exc}") from exc

    def _remove_units(self) -> None:
        for name in (SERVICE_NAME, TIMER_NAME):
            try:
                (self.unit_dir / name).unlink(missing_ok=True)
            except OSError as exc:
                raise StorageError(f"Could not remove slideshow timer: {exc}") from exc

    def update_options(self, folder: str, interval_minutes: int) -> SlideshowConfig:
        config = self.load()
        updated = SlideshowConfig(
            enabled=config.enabled,
            folder=str(Path(folder).expanduser()),
            interval_minutes=max(1, int(interval_minutes)),
            last=config.last,
            previous_picture_uri=config.previous_picture_uri,
            previous_picture_uri_dark=config.previous_picture_uri_dark,
        )
        self.save(updated)
        return updated

    def enable(self, folder: str, interval_minutes: int) -> None:
        root = self._validate_folder(folder)
        minutes = max(1, int(interval_minutes))
        previous = self.load()
        if previous.enabled and previous.previous_picture_uri is not None:
            old_uri = previous.previous_picture_uri
            old_dark = previous.previous_picture_uri_dark
        else:
            old_uri, old_dark = _current_background_uris()
        config = SlideshowConfig(
            enabled=True,
            folder=str(root),
            interval_minutes=minutes,
            last=previous.last,
            previous_picture_uri=old_uri,
            previous_picture_uri_dark=old_dark,
        )
        self.save(config)
        self._write_units(minutes)
        self._runner(["daemon-reload"])
        self._runner(["enable", "--now", TIMER_NAME])
        self.advance()

    def disable(self) -> None:
        config = self.load()
        self._runner(["disable", "--now", TIMER_NAME])
        self._remove_units()
        self._runner(["daemon-reload"])
        if config.enabled and config.previous_picture_uri:
            try:
                self._apply_uri(config.previous_picture_uri)
            except Exception:
                pass
        updated = SlideshowConfig(
            enabled=False,
            folder=config.folder,
            interval_minutes=config.interval_minutes,
            last=config.last,
        )
        self.save(updated)

    def advance(self) -> Optional[Path]:
        config = self.load()
        if not config.folder:
            return None
        current_name = config.last or _local_name(_current_background_uris()[0])
        next_image = pick_next(config.folder, current_name)
        if next_image is None:
            return None
        self._apply_uri(path_to_uri(next_image))
        self.save(
            SlideshowConfig(
                enabled=config.enabled,
                folder=config.folder,
                interval_minutes=config.interval_minutes,
                last=next_image.name,
                previous_picture_uri=config.previous_picture_uri,
                previous_picture_uri_dark=config.previous_picture_uri_dark,
            )
        )
        return next_image


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--next" not in args:
        print("Usage: python3 -m scent.core.integrations.slideshow --next")
        return 2
    manager = SlideshowManager(AppPaths.from_environment())
    manager.advance()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
