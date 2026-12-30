"""Isolated tests for Scent's core modules."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from collections import defaultdict
from pathlib import Path
from unittest import mock

from gi.repository import Gio, GLib

from scent.core.transactions.css_engine import (
    CssEngine,
    CssSnapshot,
    extract_feature_css,
    parse_managed_css,
    remove_managed_block,
    render_managed_css,
    update_managed_features,
)
from scent.core.assets.manager import AssetManager
from scent.core.assets.catalog import AssetEntry, AssetFile, get_asset as real_get_asset
from scent.core.assets.download import download_file
from scent.core.errors import (
    AssetError,
    CssError,
    CssMarkerError,
    InvalidSettingError,
    LayoutError,
    RecoveryError,
    ScentError,
    ScentPausedError,
    SettingWriteError,
    SettingsUnavailableError,
    TransactionError,
    UnknownControlError,
    ValidationError,
)
from scent.core.assets.extensions import Extension, ExtensionManager
from scent.core.transactions.files import (
    FileSnapshot,
    file_resource_id,
    safe_extract_tar_xz,
    safe_extract_zip,
    sha256_file,
    verify_sha256,
)
from scent.core.settings.gsettings import (
    GioSettingsBackend,
    SCHEMA_INTERFACE,
    SCHEMA_MUTTER,
    SCHEMA_TOUCHPAD,
    SCHEMA_WM_PREF,
    SettingSpec,
    SettingState,
    SettingTarget,
    SettingsBackend,
    coerce_value,
)
from scent.core.settings.layout import (
    build_button_layout,
    parse_button_layout,
    preserve_window_specials,
    state_to_button_layout,
    window_button_state,
)
from scent.core.transactions.ledger import CSS_RESOURCE_ID, LedgerRecord, parse_target
from scent.core.diagnostics.compatibility import (
    FEDORA_INSTALL_COMMAND,
    SHELL_ONLY_FEATURES,
    collect_report,
    describe_extension,
    is_extension_installed,
)
from scent.core.integrations.appearance_sync import (
    current_color_scheme,
    desired_appearance_values,
)
from scent.core.shell.extras import collect_extras
from scent.core.assets.local import LocalAppleManager
from scent.core.shell.helper import (
    BUS_NAME,
    INTERFACE,
    INTROSPECTION_XML,
    OBJECT_PATH,
    ClipboardStore,
    HelperDaemon,
    stats_payload,
)
from scent.core.shell.config import ShellConfig, load_config, save_config
from scent.core.integrations.dconf import Dconf
from scent.core.integrations.gdm import GdmSystemPaths, GdmThemeManager
from scent.core.integrations.keyd import KeydShortcutsManager
from scent.core.shell.effects import EFFECTS, EffectManager, get_effect
from scent.core.integrations.terminal_profile import (
    LEGACY_PATH,
    PROFILE_DIR,
    PROFILE_UUID,
    PROFILES_PATH,
    TerminalProfileManager,
)
from scent.core.shell.monitor import (
    MonitorStats,
    collect as collect_monitor,
    format_bytes,
)
from scent.core.paths import AppPaths
from scent.core.shell.extensions import (
    HELPER_SERVICE_NAME,
    SHELL_ADDONS,
    ShellAddonManager,
    get_addon,
)
from scent.core.integrations.slideshow import SlideshowManager, pick_next
from scent.core.transactions.profiles import PROFILE_FORMAT, PROFILE_VERSION, ProfileManager
from scent.core.transactions.providers import (
    CSS_RESOURCE_ID as PROVIDER_CSS_RESOURCE_ID,
    CssProvider,
    GSettingsProvider,
    ResourceAction,
    css_snapshot_changed,
    expected_css_snapshot,
    resource_id_for_target,
    target_for_resource_id,
)
from scent.core.settings.registry import (
    CONTROLS,
    CSS_CONTROLS,
    CSS_SNIPPETS,
    SETTING_CONTROLS,
    choice_options,
    list_presets,
)
from scent.core.settings.search import (
    SearchIndex,
    damerau_levenshtein,
    is_subsequence,
    tokenize,
)
from scent.core.transactions.service import ControlService, TransactionResult
from scent.core.storage import atomic_write_json
from scent.core.diagnostics.updates import UpdateChecker, is_newer, parse_version


def target_id(control_id: str) -> str:
    control = CONTROLS[control_id]
    assert control.target is not None
    return control.target.identifier


def default_specs() -> dict[str, SettingSpec]:
    definitions = {
        "appearance.color_scheme": (
            "s",
            "prefer-dark",
            ("default", "prefer-dark", "prefer-light"),
        ),
        "appearance.accent_color": (
            "s",
            "blue",
            ("blue", "teal", "green", "yellow", "orange", "red", "pink", "purple", "slate"),
        ),
        "appearance.animations": ("b", True, None),
        "appearance.text_scale": ("d", 1.0, None),
        "topbar.show_weekday": ("b", False, None),
        "topbar.show_seconds": ("b", False, None),
        "topbar.clock_format": ("s", "24h", ("24h", "12h")),
        "topbar.show_battery_percentage": ("b", False, None),
        "windows.button_layout": ("s", "appmenu:close", None),
        "windows.double_click": (
            "s",
            "toggle-maximize",
            (
                "toggle-shade",
                "toggle-maximize",
                "toggle-maximize-horizontally",
                "toggle-maximize-vertically",
                "minimize",
                "none",
                "lower",
                "menu",
            ),
        ),
        "windows.focus_mode": ("s", "click", ("click", "sloppy", "mouse")),
        "windows.edge_tiling": ("b", True, None),
        "system.tap_to_click": ("b", True, None),
        "system.natural_scroll": ("b", True, None),
        "system.pointer_speed": ("d", 0.0, None),
        "system.dynamic_workspaces": ("b", True, None),
        "system.hot_corner": ("b", True, None),
    }
    backend = GioSettingsBackend()
    specs: dict[str, SettingSpec] = {}
    for control in SETTING_CONTROLS:
        assert control.target is not None
        if control.id in definitions:
            value_type, default, choices = definitions[control.id]
            minimum = None
            maximum = None
            if control.id == "appearance.text_scale":
                minimum, maximum = 0.5, 3.0
            elif control.id == "system.pointer_speed":
                minimum, maximum = -1.0, 1.0
            spec = SettingSpec(
                schema_id=control.target.schema_id,
                key=control.target.key,
                value_type=value_type,
                default=default,
                choices=choices,
                minimum=minimum,
                maximum=maximum,
            )
        else:
            spec = backend.describe(control.target.schema_id, control.target.key)
        specs[control.target.identifier] = spec
    return specs


class FakeBackend(SettingsBackend):
    def __init__(self, unavailable_controls=()):
        self.specs = default_specs()
        for control_id in unavailable_controls:
            self.specs.pop(target_id(control_id), None)
        self.values = {identifier: spec.default for identifier, spec in self.specs.items()}
        self.user_set: set[str] = set()
        self.fail_set_values: dict[str, set[object]] = defaultdict(set)
        self.fail_set_always: set[str] = set()
        self.fail_reset: set[str] = set()
        self.fail_restore: set[str] = set()
        self.callbacks: dict[str, list] = defaultdict(list)

    @staticmethod
    def _id(schema_id: str, key: str) -> str:
        return f"{schema_id}:{key}"

    def initialize(self, control_id: str, value: object, user_set: bool = True) -> None:
        identifier = target_id(control_id)
        self.specs[identifier]  # validates that the control is in the fake schema
        self.values[identifier] = self.validate(*identifier.split(":", 1), value)
        if user_set:
            self.user_set.add(identifier)
        else:
            self.user_set.discard(identifier)

    def describe(self, schema_id: str, key: str) -> SettingSpec:
        identifier = self._id(schema_id, key)
        try:
            return self.specs[identifier]
        except KeyError as exc:
            raise SettingsUnavailableError(
                f"GSettings key {identifier} is not installed"
            ) from exc

    def get(self, schema_id: str, key: str):
        return self.values[self._id(schema_id, key)]

    def set(self, schema_id: str, key: str, value) -> None:
        identifier = self._id(schema_id, key)
        normalized = self.validate(schema_id, key, value)
        if identifier in self.fail_set_always or any(
            normalized == failed for failed in self.fail_set_values[identifier]
        ):
            raise SettingWriteError(f"Simulated write failure for {identifier}")
        self.values[identifier] = normalized
        self.user_set.add(identifier)
        self._notify(schema_id, key)

    def reset(self, schema_id: str, key: str) -> None:
        identifier = self._id(schema_id, key)
        if identifier in self.fail_reset:
            raise SettingWriteError(f"Simulated reset failure for {identifier}")
        self.values[identifier] = self.describe(schema_id, key).default
        self.user_set.discard(identifier)
        self._notify(schema_id, key)

    def capture(self, schema_id: str, key: str) -> SettingState:
        identifier = self._id(schema_id, key)
        return SettingState(
            value=self.values[identifier], user_set=identifier in self.user_set
        )

    def restore(self, schema_id: str, key: str, state: SettingState) -> None:
        identifier = self._id(schema_id, key)
        if identifier in self.fail_restore:
            raise SettingWriteError(f"Simulated restore failure for {identifier}")
        if state.user_set:
            self.values[identifier] = self.validate(schema_id, key, state.value)
            self.user_set.add(identifier)
        else:
            self.values[identifier] = self.describe(schema_id, key).default
            self.user_set.discard(identifier)
        self._notify(schema_id, key)

    def connect_changed(self, schema_id: str, key: str, callback):
        identifier = self._id(schema_id, key)
        self.callbacks[identifier].append(callback)
        return len(self.callbacks[identifier])

    def _notify(self, schema_id: str, key: str) -> None:
        for callback in list(self.callbacks[self._id(schema_id, key)]):
            callback(None, key)


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def _fake_opener(data: bytes):
    def opener(_request, timeout=15):
        return _FakeResponse(data)

    return opener


def _write_tar_xz(path: Path, entries: dict[str, bytes]) -> None:
    with tarfile.open(path, "w:xz") as archive:
        for name, data in entries.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(data))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _test_entry(data: bytes = b"PNGDATA", **overrides) -> tuple[AssetEntry, bytes]:
    values = {
        "id": "test-wall",
        "name": "Test Wallpaper",
        "description": "Test",
        "category": "wallpaper",
        "kind": "file",
        "url": "https://example.test/wall.png",
        "sha256": _sha(data),
        "root": "assets",
        "target": "test-wall",
        "filename": "wall.png",
        "activate": {"background.picture_uri": "{file}"},
    }
    values.update(overrides)
    return AssetEntry(**values), data


def _fake_fetcher(data: bytes):
    def fetcher(_url, destination, expected_sha256=None):
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    return fetcher


class IsolatedServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = {
            "HOME": str(self.root / "home"),
            "SCENT_GTK4_CSS_PATH": str(self.root / "gtk-4.0" / "gtk.css"),
            "SCENT_PROFILES_DIR": str(self.root / "profiles"),
        }
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.paths = AppPaths.from_environment()
        self.backend = FakeBackend()
        self.service = ControlService(self.paths, self.backend)

    def write_user_css(self, text: str) -> None:
        self.paths.css_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.css_file.write_text(text, encoding="utf-8")

    def service_with(self, unavailable=()):
        backend = FakeBackend(unavailable)
        return backend, ControlService(self.paths, backend)


class FakeShellSettings:
    """In-memory stand-in for the two org.gnome.shell user keys."""

    def __init__(self, *, enabled=(), disable_user_extensions=False):
        self.enabled = list(enabled)
        self.disable_user_extensions = bool(disable_user_extensions)

    @staticmethod
    def _check(key, expected):
        if key != expected:
            raise AssertionError(f"unexpected key: {key}")

    def get_strv(self, key):
        self._check(key, "enabled-extensions")
        return list(self.enabled)

    def set_strv(self, key, value):
        self._check(key, "enabled-extensions")
        self.enabled = list(value)

    def get_boolean(self, key):
        self._check(key, "disable-user-extensions")
        return self.disable_user_extensions

    def set_boolean(self, key, value):
        self._check(key, "disable-user-extensions")
        self.disable_user_extensions = bool(value)


class FakeInvocation:
    def __init__(self):
        self.value = None
        self.error = None

    def return_value(self, variant):
        self.value = variant

    def return_dbus_error(self, name, message):
        self.error = (name, message)


class FakeDconf:
    """In-memory stand-in for the dconf command wrapper."""

    def __init__(self, values=None):
        self.values = dict(values or {})
        self.calls = []

    def read(self, path):
        return self.values.get(path)

    def write(self, path, value):
        self.calls.append(("write", path, value))
        self.values[path] = value

    def reset(self, path):
        self.calls.append(("reset", path))
        self.values.pop(path, None)

    def reset_dir(self, path):
        self.calls.append(("reset_dir", path))
        prefix = path if path.endswith("/") else path + "/"
        for key in list(self.values):
            if key.startswith(prefix):
                self.values.pop(key, None)


__all__ = [name for name in globals() if not name.startswith("__")]
