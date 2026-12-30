"""Import a local Apple resource folder as reversible Scent features.

The source folder is chosen by the user (for example ~/Downloads/apple).
Scent never downloads these files and never copies them into its own source
tree. Each switch installs one resource through the normal asset provider and
a second switch use changes only that resource.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from scent.core.errors import AssetError, ScentError, StorageError
from scent.core.transactions.files import validate_asset_id
from scent.core.settings.registry import get_control
from scent.core.transactions.service import ControlService, TransactionResult
from scent.core.storage import atomic_write_json

FONT_CONTROLS = {
    "appearance.font_name": "SF Pro Text 11",
    "appearance.document_font_name": "SF Pro Text 11",
    "appearance.monospace_font_name": "SF Mono 11",
    "appearance.titlebar_font": "SF Pro Display Bold 11",
}

ICON_THEME_NAME = "AppleLocal"
SOUND_THEME_NAME = "AppleLocal"
FONTS_ASSET_ID = "local-apple-fonts"
ICONS_ASSET_ID = "local-apple-icons"
SOUNDS_ASSET_ID = "local-apple-sounds"

# Copied from macKali's Golden Gate icon map (GPL-3.0-or-later).
ICON_MAP: dict[str, tuple[str, ...]] = {
    "Finder.png": ("org.gnome.Nautilus", "system-file-manager"),
    "Settings.png": ("org.gnome.Settings", "preferences-system", "gnome-control-center"),
    "Terminal.png": ("org.gnome.Terminal", "utilities-terminal", "org.gnome.Console"),
    "TextEdit.png": ("org.gnome.TextEditor", "text-editor"),
    "Calculator.png": ("org.gnome.Calculator", "accessories-calculator"),
    "Activity Monitor.png": (
        "org.gnome.SystemMonitor",
        "gnome-system-monitor",
        "utilities-system-monitor",
    ),
    "Disk Utility.png": ("org.gnome.DiskUtility", "gnome-disks"),
    "Preview.png": (
        "org.gnome.Loupe",
        "org.gnome.Papers",
        "org.gnome.Evince",
        "image-viewer",
    ),
    "QuickTime Player.png": ("org.gnome.Showtime", "org.gnome.Totem"),
    "Archive Utility.png": ("org.gnome.FileRoller", "file-roller"),
    "Calendar.png": ("org.gnome.Calendar",),
    "Clock.png": ("org.gnome.clocks",),
    "Contacts.png": ("org.gnome.Contacts",),
    "Maps.png": ("org.gnome.Maps",),
    "Weather.png": ("org.gnome.Weather",),
    "Music.png": ("org.gnome.Music",),
    "Photos.png": ("org.gnome.Photos",),
    "Screenshot.png": ("org.gnome.Screenshot",),
    "Font Book.png": ("org.gnome.font-viewer",),
    "Console.png": ("org.gnome.Logs",),
    "Notes.png": ("org.gnome.Notes",),
    "Reminders.png": ("org.gnome.Todo",),
    "Photo Booth.png": ("org.gnome.Snapshot",),
    "App Store.png": ("org.gnome.Software",),
    "Mail.png": ("org.mozilla.Thunderbird", "thunderbird", "org.gnome.Geary", "mail-client"),
    "Safari.png": ("org.gnome.Epiphany", "epiphany-browser"),
    "Voice Memos.png": ("org.gnome.SoundRecorder", "audio-recorder"),
    "Books.png": (
        "org.gnome.Books",
        "calibre-gui",
        "com.github.johnfactotum.Foliate",
    ),
    "Dictionary.png": ("org.gnome.Dictionary", "accessories-dictionary"),
    "Time Machine.png": ("org.gnome.DejaDup", "timeshift"),
    "Tips.png": ("org.gnome.Tour", "yelp", "org.gnome.Yelp", "help-browser"),
    "Keychain Access.png": ("org.gnome.seahorse.Application", "seahorse"),
    "Passwords.png": (
        "org.keepassxc.KeePassXC",
        "keepassxc",
        "bitwarden",
    ),
    "Screen Sharing.png": ("org.gnome.Connections", "remmina"),
    "Print Center.png": ("system-config-printer", "org.gnome.Settings-printers"),
    "Audio MIDI Setup.png": (
        "org.pulseaudio.pavucontrol",
        "pavucontrol",
        "multimedia-volume-control",
    ),
    "folder default.png": ("folder", "folder-blue"),
}

SOUND_MAP: tuple[tuple[str, str], ...] = (
    ("bell", "Tink.wav"),
    ("bell-window-system", "Tink.wav"),
    ("dialog-information", "Tink.wav"),
    ("dialog-warning", "Funk.wav"),
    ("dialog-error", "Basso.wav"),
    ("dialog-question", "Pop.wav"),
    ("complete", "Glass.wav"),
    ("trash-empty", "empty_trash.wav"),
    ("screen-capture", "Screen_Capture.wav"),
    ("camera-shutter", "Screen_Capture.wav"),
    ("device-added", "Volume_Mount.wav"),
    ("device-removed", "Volume_Unmount.wav"),
    ("audio-volume-change", "Media_Keys.wav"),
    ("message-new-instant", "ReceivedMessage.wav"),
    ("message-new-email", "new-mail.wav"),
    ("message-sent-email", "mail-sent.wav"),
)

WALLPAPER_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
DARK_WORDS = ("dark", "escuro", "night")
LIGHT_WORDS = ("light", "claro", "day")


@dataclass(frozen=True)
class LocalItem:
    id: str
    name: str
    description: str
    kind: str
    asset_id: str
    root: str
    target: str


def _merge_results(*results: TransactionResult) -> TransactionResult:
    changed: list[str] = []
    before: dict[str, dict[str, Any]] = {}
    for result in results:
        for control_id in result.changed_controls:
            if control_id not in changed:
                changed.append(control_id)
        for resource_id, snapshot in result.before_resources.items():
            before.setdefault(resource_id, dict(snapshot))
    return TransactionResult(changed_controls=tuple(changed), before_resources=before)


def _slug(text: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return value or "item"


def _wallpaper_title(stem: str) -> str:
    return " ".join(part.capitalize() for part in re.split(r"[-_\s]+", stem) if part)


def _run_quiet(command: list[str]) -> None:
    if shutil.which(command[0]) is None:
        return
    try:
        subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        pass


class LocalAppleManager:
    """Installs and removes resources from one user-chosen local folder."""

    def __init__(
        self,
        service: ControlService,
        *,
        state_file: Optional[Path] = None,
    ) -> None:
        self.service = service
        self.paths = service.paths
        self.state_file = state_file or self.paths.local_assets_file

    def _load_state(self) -> dict[str, Any]:
        if not self.state_file.exists():
            return {}
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise StorageError(f"Could not read local asset state: {exc}") from exc
        return raw if isinstance(raw, dict) else {}

    def _save_state(self, state: dict[str, Any]) -> None:
        try:
            atomic_write_json(self.state_file, {"version": 1, **state}, mode=0o600)
        except StorageError as exc:
            raise StorageError(f"Could not save local asset state: {exc}") from exc

    def folder(self) -> Path:
        try:
            saved = self._load_state().get("folder")
        except Exception:
            saved = None
        if isinstance(saved, str) and saved.strip():
            return Path(saved).expanduser()
        downloads = Path.home() / "Downloads" / "apple"
        if downloads.is_dir():
            return downloads
        return self.paths.data_dir / "apple"

    def set_folder(self, folder: str | Path) -> Path:
        path = Path(str(folder).strip() or "~").expanduser()
        state = self._load_state()
        state["folder"] = str(path)
        self._save_state(state)
        return path

    def _font_sources(self, folder: Path) -> list[Path]:
        root = folder / "fonts"
        if not root.is_dir():
            return []
        return sorted(
            path
            for path in root.iterdir()
            if path.is_file() and path.suffix.lower() in (".otf", ".ttf")
        )

    def _icon_sources(self, folder: Path) -> dict[str, Path]:
        root = folder / "icons"
        found: dict[str, Path] = {}
        if not root.is_dir():
            return found
        for sub in ("goldengate", "tahoe-macosicons"):
            base = root / sub
            if not base.is_dir():
                continue
            for path in sorted(base.iterdir()):
                if path.is_file() and path.suffix.lower() == ".png":
                    found.setdefault(path.name, path)
        return found

    def _sound_sources(self, folder: Path) -> dict[str, Path]:
        root = folder / "sounds"
        if not root.is_dir():
            return {}
        return {
            path.name: path
            for path in sorted(root.iterdir())
            if path.is_file() and path.suffix.lower() == ".wav"
        }

    def _wallpaper_sources(self, folder: Path) -> list[Path]:
        root = folder / "wallpapers"
        if not root.is_dir():
            return []
        return sorted(
            path
            for path in root.iterdir()
            if path.is_file() and path.suffix.lower() in WALLPAPER_SUFFIXES
        )

    def available_items(self) -> list[LocalItem]:
        folder = self.folder()
        if not folder.is_dir():
            return []
        items: list[LocalItem] = []
        if self._font_sources(folder):
            items.append(
                LocalItem(
                    id="local-apple-fonts",
                    name="SF Pro and SF Mono Fonts",
                    description=(
                        "Import the local Apple font files and set SF Pro Text, "
                        "SF Pro Display, and SF Mono."
                    ),
                    kind="fonts",
                    asset_id=FONTS_ASSET_ID,
                    root="fonts",
                    target="apple",
                )
            )
        icon_sources = self._icon_sources(folder)
        if any(name in icon_sources for name in ICON_MAP):
            items.append(
                LocalItem(
                    id="local-apple-icons",
                    name="Apple App Icons",
                    description=(
                        "Build a local AppleLocal icon theme from the mapped app "
                        "icons and select it for GTK apps."
                    ),
                    kind="icons",
                    asset_id=ICONS_ASSET_ID,
                    root="icons",
                    target=ICON_THEME_NAME,
                )
            )
        sound_sources = self._sound_sources(folder)
        if any(name in sound_sources for _, name in SOUND_MAP):
            items.append(
                LocalItem(
                    id="local-apple-sounds",
                    name="Apple Sound Theme",
                    description=(
                        "Build a local AppleLocal sound theme from the Apple "
                        "alert sounds and select it."
                    ),
                    kind="sounds",
                    asset_id=SOUNDS_ASSET_ID,
                    root="sounds",
                    target=SOUND_THEME_NAME,
                )
            )
        for source in self._wallpaper_sources(folder):
            slug = _slug(source.stem)
            asset_id = validate_asset_id(f"local-apple-wall-{slug}")
            dark = any(word in source.stem.lower() for word in DARK_WORDS)
            light = any(word in source.stem.lower() for word in LIGHT_WORDS)
            mode = (
                "dark wallpaper"
                if dark and not light
                else "light wallpaper"
                if light and not dark
                else "wallpaper for light and dark mode"
            )
            items.append(
                LocalItem(
                    id=asset_id,
                    name=f"Apple {_wallpaper_title(source.stem)}",
                    description=f"Import the local {source.name} {mode}.",
                    kind="wallpaper",
                    asset_id=asset_id,
                    root="assets",
                    target=f"local-apple-{slug}",
                )
            )
        return items

    def get_item(self, item_id: str) -> Optional[LocalItem]:
        for item in self.available_items():
            if item.id == item_id:
                return item
        return None

    def _target_dir(self, item: LocalItem) -> Path:
        info = self.service.asset_locations._load().get(item.asset_id)
        if info is None:
            roots = {
                "assets": self.paths.assets_dir,
                "fonts": self.paths.fonts_dir,
                "icons": self.paths.icons_dir,
                "sounds": self.paths.sounds_dir,
            }
            return roots[item.root] / item.target
        return self.service.asset_locations.resolve(item.asset_id)

    def is_installed(self, item_id: str) -> bool:
        item = self.get_item(item_id)
        if item is None:
            return False
        target = self._target_dir(item)
        if item.kind == "fonts":
            return target.is_dir() and any(target.iterdir())
        if item.kind == "icons":
            return (target / "index.theme").is_file()
        if item.kind == "sounds":
            return (target / "index.theme").is_file()
        if item.kind == "wallpaper":
            source = self._wallpaper_for_item(item)
            return source is not None and (target / source.name).is_file()
        return False

    def _wallpaper_for_item(self, item: LocalItem) -> Optional[Path]:
        folder = self.folder()
        for source in self._wallpaper_sources(folder):
            if validate_asset_id(f"local-apple-wall-{_slug(source.stem)}") == item.asset_id:
                return source
        return None

    def _stage(self, item: LocalItem, work: Path) -> Path:
        folder = self.folder()
        staging = work / "stage"
        staging.mkdir(parents=True, exist_ok=True)
        if item.kind == "fonts":
            for source in self._font_sources(folder):
                shutil.copyfile(source, staging / source.name)
            return staging
        if item.kind == "icons":
            apps = staging / "512x512" / "apps"
            places = staging / "512x512" / "places"
            apps.mkdir(parents=True, exist_ok=True)
            places.mkdir(parents=True, exist_ok=True)
            sources = self._icon_sources(folder)
            for source_name, icon_names in ICON_MAP.items():
                source = sources.get(source_name)
                if source is None:
                    continue
                for icon_name in icon_names:
                    destination = (
                        places / f"{icon_name}.png"
                        if source_name == "folder default.png"
                        else apps / f"{icon_name}.png"
                    )
                    shutil.copyfile(source, destination)
            (staging / "index.theme").write_text(
                "[Icon Theme]\n"
                f"Name={ICON_THEME_NAME}\n"
                "Comment=Apple app icons imported by Scent from a local folder\n"
                "Inherits=Adwaita,hicolor\n"
                "Directories=512x512/apps,512x512/places\n"
                "\n"
                "[512x512/apps]\n"
                "Size=512\n"
                "Type=Threshold\n"
                "\n"
                "[512x512/places]\n"
                "Size=512\n"
                "Type=Threshold\n",
                encoding="utf-8",
            )
            return staging
        if item.kind == "sounds":
            stereo = staging / "stereo"
            stereo.mkdir(parents=True, exist_ok=True)
            sources = self._sound_sources(folder)
            copied = False
            for event_name, source_name in SOUND_MAP:
                source = sources.get(source_name)
                if source is None:
                    continue
                shutil.copyfile(source, stereo / f"{event_name}.wav")
                copied = True
            if not copied:
                raise AssetError("The Apple sounds folder has no mapped sound files")
            (staging / "index.theme").write_text(
                "[Sound Theme]\n"
                f"Name={SOUND_THEME_NAME}\n"
                "Comment=Apple alert sounds imported by Scent from a local folder\n"
                "Inherits=freedesktop\n"
                "Directories=stereo\n"
                "\n"
                "[stereo]\n"
                "OutputProfile=stereo\n",
                encoding="utf-8",
            )
            return staging
        if item.kind == "wallpaper":
            source = self._wallpaper_for_item(item)
            if source is None:
                raise AssetError("The Apple wallpaper file is missing")
            shutil.copyfile(source, staging / source.name)
            return staging
        raise AssetError(f"Unsupported local item kind: {item.kind!r}")

    def _activation_values(self, item: LocalItem) -> dict[str, str]:
        if item.kind == "fonts":
            values: dict[str, str] = {}
            for control_id, value in FONT_CONTROLS.items():
                try:
                    if self.service.is_available(control_id):
                        values[control_id] = value
                except Exception:
                    continue
            return values
        if item.kind == "icons":
            return {"appearance.icon_theme": ICON_THEME_NAME}
        if item.kind == "sounds":
            return {"system.sound_theme": SOUND_THEME_NAME}
        if item.kind == "wallpaper":
            source = self._wallpaper_for_item(item)
            if source is None:
                return {}
            target = self._target_dir(item) / source.name
            if not target.is_file():
                return {}
            uri = target.resolve().as_uri()
            dark = any(word in source.stem.lower() for word in DARK_WORDS)
            light = any(word in source.stem.lower() for word in LIGHT_WORDS)
            values = {}
            if dark and not light:
                values["background.picture_uri_dark"] = uri
            elif light and not dark:
                values["background.picture_uri"] = uri
            else:
                values["background.picture_uri"] = uri
                values["background.picture_uri_dark"] = uri
            return values
        return {}

    def _activate(self, item: LocalItem) -> TransactionResult:
        values = self._activation_values(item)
        if not values:
            return TransactionResult()
        pending: dict[str, str] = {}
        for control_id, value in values.items():
            try:
                current = self.service.get_value(control_id)
            except ScentError:
                continue
            if current != value:
                pending[control_id] = value
        if not pending:
            return TransactionResult()
        return self.service.apply_values(pending)

    def _deactivate(self, item: LocalItem) -> TransactionResult:
        values = self._activation_values(item)
        if not values:
            return TransactionResult()
        ledger = self.service.ledger.load().resources
        snapshots: dict[str, dict[str, Any]] = {}
        for control_id, expected in values.items():
            try:
                current = self.service.get_value(control_id)
            except ScentError:
                continue
            if current != expected:
                continue
            control = get_control(control_id)
            if control.target is None:
                continue
            resource_id = f"gsettings:{control.target.identifier}"
            snapshot = ledger.get(resource_id)
            if snapshot is not None:
                snapshots[resource_id] = dict(snapshot)
        if not snapshots:
            return TransactionResult()
        return self.service.restore_resources(snapshots)

    def set_enabled(self, item_id: str, enabled: bool) -> TransactionResult:
        item = self.get_item(item_id)
        if item is None:
            raise ScentError("The local Apple resource is not in the chosen folder")
        if enabled:
            return self._enable(item)
        return self._disable(item)

    def _enable(self, item: LocalItem) -> TransactionResult:
        results: list[TransactionResult] = []
        if not self.is_installed(item.id):
            downloads = self.paths.downloads_dir
            downloads.mkdir(mode=0o700, parents=True, exist_ok=True)
            work = Path(tempfile.mkdtemp(prefix=f"{item.id}-", dir=downloads))
            try:
                source = self._stage(item, work)
                self.service.asset_locations.register(
                    item.asset_id, item.root, item.target
                )
                results.append(self.service.install_asset(item.id, source))
            finally:
                shutil.rmtree(work, ignore_errors=True)
            target = self._target_dir(item)
            if item.kind == "fonts":
                _run_quiet(["fc-cache", "-f", str(target)])
            elif item.kind == "icons":
                _run_quiet(["gtk-update-icon-cache", "-f", "-t", str(target)])
        try:
            results.append(self._activate(item))
        except Exception:
            if self.is_installed(item.id):
                try:
                    self.service.remove_asset(item.id)
                except Exception:
                    pass
            raise
        return _merge_results(*results)

    def _disable(self, item: LocalItem) -> TransactionResult:
        if not self.is_installed(item.id):
            return TransactionResult()
        results: list[TransactionResult] = []
        results.append(self._deactivate(item))
        results.append(self.service.remove_asset(item.id))
        return _merge_results(*results)
