"""macOS-style GNOME Terminal profile. No root.

Scent adds one extra terminal profile named "Scent" and makes it the default.
It keeps the user's own profiles. Turning the switch off restores the old
default profile and removes only Scent's profile and keys.
"""

from __future__ import annotations

import ast
import json
from typing import Any, Mapping, Optional

from gi.repository import Gio

from scent.core.integrations.dconf import Dconf
from scent.core.errors import ScentError, StorageError
from scent.core.paths import AppPaths
from scent.core.storage import atomic_write_json

PROFILE_UUID = "b7c1e5a2-3f4d-4c8e-9a6b-5d2f1c0e8a37"
PROFILES_PATH = "/org/gnome/terminal/legacy/profiles:/"
PROFILE_DIR = f"{PROFILES_PATH}:{PROFILE_UUID}/"
LEGACY_PATH = "/org/gnome/terminal/legacy/"
PROFILE_NAME = "Scent"

_DARK_PALETTE = (
    "['#2c2d35', '#ff453a', '#30d158', '#ffd60a', '#0a84ff', '#bf5af2', "
    "'#64d2ff', '#e5e5ea', '#636366', '#ff6961', '#4cd964', '#ffe047', "
    "'#409cff', '#da8fff', '#70d7ff', '#ffffff']"
)
_LIGHT_PALETTE = (
    "['#1d1d1f', '#d70015', '#1b8a3a', '#a16207', '#0062cc', '#8944ab', "
    "'#0e7490', '#6e6e73', '#48484a', '#ff3b30', '#248a3d', '#b25000', "
    "'#007aff', '#af52de', '#0891b2', '#8e8e93']"
)

_COMMON_KEYS: tuple[tuple[str, str], ...] = (
    ("visible-name", "'Scent'"),
    ("use-theme-colors", "false"),
    ("use-system-font", "true"),
    ("cursor-shape", "'ibeam'"),
    ("scrollbar-policy", "'never'"),
    ("cursor-colors-set", "true"),
    ("bold-color-same-as-fg", "false"),
    ("use-transparent-background", "true"),
)

# Keys Scent does not own. They are saved and restored as they were.
_LEGACY_KEYS = (
    f"{LEGACY_PATH}default-show-menubar",
    f"{LEGACY_PATH}headerbar",
    f"{LEGACY_PATH}theme-variant",
)


def _palette_keys(dark: bool) -> tuple[tuple[str, str], ...]:
    if dark:
        return (
            ("background-color", "'#121318'"),
            ("foreground-color", "'#f5f5f7'"),
            ("bold-color", "'#ffffff'"),
            ("cursor-background-color", "'#0a84ff'"),
            ("cursor-foreground-color", "'#ffffff'"),
            ("background-transparency-percent", "12"),
            ("palette", _DARK_PALETTE),
        )
    return (
        ("background-color", "'#f7f7fa'"),
        ("foreground-color", "'#1d1d1f'"),
        ("bold-color", "'#000000'"),
        ("cursor-background-color", "'#007aff'"),
        ("cursor-foreground-color", "'#ffffff'"),
        ("background-transparency-percent", "8"),
        ("palette", _LIGHT_PALETTE),
    )


def _profile_keys(dark: bool) -> tuple[tuple[str, str], ...]:
    return _COMMON_KEYS + _palette_keys(dark)


def _parse_list(raw: Optional[str]) -> list[str]:
    if not raw:
        return []
    try:
        parsed = ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if isinstance(item, str)]


def _format_list(items: list[str]) -> str:
    return "[" + ", ".join(f"'{item}'" for item in items) + "]"


def _read_scheme_dark() -> bool:
    try:
        settings = Gio.Settings.new("org.gnome.desktop.interface")
        return str(settings.get_string("color-scheme")) == "prefer-dark"
    except Exception:
        return True


class TerminalProfileManager:
    """Adds and removes Scent's GNOME Terminal profile."""

    def __init__(
        self,
        paths: AppPaths,
        *,
        dconf: Optional[Dconf] = None,
        dark_check: Optional[Any] = None,
    ) -> None:
        self.paths = paths
        self.dconf = dconf or Dconf()
        self._dark_check = dark_check or _read_scheme_dark
        self.state_file = paths.state_dir / "terminal-profile.json"
        self._scheme: Optional[bool] = None

    def _load_state(self) -> Optional[dict[str, Any]]:
        if not self.state_file.exists():
            return None
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise StorageError(
                f"Could not read terminal profile state: {exc}"
            ) from exc
        return raw if isinstance(raw, dict) else None

    def _save_state(self, previous: Mapping[str, Optional[str]]) -> None:
        try:
            atomic_write_json(
                self.state_file,
                {
                    "version": 1,
                    "enabled": True,
                    "profile_uuid": PROFILE_UUID,
                    "prev": dict(previous),
                },
                mode=0o600,
            )
        except StorageError as exc:
            raise StorageError(
                f"Could not save terminal profile state: {exc}"
            ) from exc

    def is_enabled(self) -> bool:
        try:
            state = self._load_state()
        except StorageError:
            return False
        return bool(state and state.get("enabled"))

    def _write_keys(self, keys: tuple[tuple[str, str], ...]) -> None:
        for key, value in keys:
            self.dconf.write(f"{PROFILE_DIR}{key}", value)

    def enable(self) -> None:
        if self.is_enabled():
            return
        dark = bool(self._dark_check())
        paths = [f"{PROFILE_DIR}{key}" for key, _value in _profile_keys(dark)]
        paths.extend(_LEGACY_KEYS)
        paths.append(f"{LEGACY_PATH}default-show-menubar")
        paths.append(f"{PROFILES_PATH}default")
        paths.append(f"{PROFILES_PATH}list")
        previous: dict[str, Optional[str]] = {}
        for path in paths:
            try:
                previous[path] = self.dconf.read(path)
            except Exception:
                previous[path] = None
        try:
            self._write_keys(_profile_keys(dark))
            self.dconf.write(f"{LEGACY_PATH}default-show-menubar", "false")
            self.dconf.write(f"{LEGACY_PATH}headerbar", "true")
            self.dconf.write(
                f"{LEGACY_PATH}theme-variant",
                "'dark'" if dark else "'light'",
            )
            items = _parse_list(
                self.dconf.read(f"{PROFILES_PATH}list")
            )
            if PROFILE_UUID not in items:
                items.append(PROFILE_UUID)
            self.dconf.write(f"{PROFILES_PATH}list", _format_list(items))
            self.dconf.write(
                f"{PROFILES_PATH}default", f"'{PROFILE_UUID}'"
            )
        except Exception as exc:
            self._restore(previous, include_default=True)
            raise ScentError(f"Could not install the terminal profile: {exc}") from exc
        self._save_state(previous)
        self._scheme = dark

    def _restore(
        self,
        previous: Mapping[str, Optional[str]],
        *,
        include_default: bool = False,
    ) -> None:
        for path, value in previous.items():
            if path == f"{PROFILES_PATH}default" and not include_default:
                continue
            if path in (
                f"{PROFILES_PATH}default",
                f"{PROFILES_PATH}list",
                f"{LEGACY_PATH}default-show-menubar",
                f"{LEGACY_PATH}headerbar",
                f"{LEGACY_PATH}theme-variant",
            ) or path.startswith(f"{PROFILE_DIR}"):
                self._restore_key(path, value)
        try:
            self.dconf.reset_dir(PROFILE_DIR)
        except Exception:
            pass
        # Scent's profile UUID must not stay in the list.
        list_path = f"{PROFILES_PATH}list"
        try:
            items = _parse_list(self.dconf.read(list_path))
            if PROFILE_UUID in items:
                items = [item for item in items if item != PROFILE_UUID]
                if items:
                    self.dconf.write(list_path, _format_list(items))
                else:
                    self.dconf.reset(list_path)
        except Exception:
            pass

    def _restore_key(self, path: str, value: Optional[str]) -> None:
        try:
            if value is None:
                self.dconf.reset(path)
            else:
                self.dconf.write(path, value)
        except Exception:
            pass

    def disable(self) -> None:
        state = self._load_state()
        if state is None:
            return
        previous = state.get("prev")
        if isinstance(previous, dict):
            # The old default comes back only when Scent's profile is still
            # the default. A default the user chose later stays.
            default_path = f"{PROFILES_PATH}default"
            try:
                current = self.dconf.read(default_path)
            except Exception:
                current = None
            if current == f"'{PROFILE_UUID}'":
                self._restore_key(default_path, previous.get(default_path))
        # Other keys are restored only when they still hold Scent's value.
        dark = self._scheme if self._scheme is not None else bool(
            self._dark_check()
        )
        current_expected = {
            f"{PROFILE_DIR}{key}": value for key, value in _profile_keys(dark)
        }
        current_expected[f"{LEGACY_PATH}default-show-menubar"] = "false"
        current_expected[f"{LEGACY_PATH}headerbar"] = "true"
        current_expected[f"{LEGACY_PATH}theme-variant"] = (
            "'dark'" if dark else "'light'"
        )
        if isinstance(previous, dict):
            for path, expected in current_expected.items():
                try:
                    actual = self.dconf.read(path)
                except Exception:
                    continue
                if actual == expected:
                    self._restore_key(path, previous.get(path))
        self._restore(previous if isinstance(previous, dict) else {})
        try:
            self.state_file.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(
                f"Could not remove terminal profile state: {exc}"
            ) from exc
        self._scheme = None

    def refresh(self, scheme: str) -> None:
        """Follow a light/dark change while the profile is enabled."""
        dark = scheme == "prefer-dark"
        if self._scheme is None:
            self._scheme = bool(self._dark_check())
        if dark == self._scheme or not self.is_enabled():
            if not self.is_enabled():
                self._scheme = dark
            return
        try:
            self._write_keys(_palette_keys(dark))
            self.dconf.write(
                f"{LEGACY_PATH}theme-variant",
                "'dark'" if dark else "'light'",
            )
        except Exception:
            return
        self._scheme = dark
        state = self._load_state()
        if isinstance(state, dict) and isinstance(state.get("prev"), dict):
            try:
                self._save_state(state["prev"])
            except StorageError:
                pass

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.enable()
        else:
            self.disable()
