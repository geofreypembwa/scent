"""Isolated tests for Scent's core modules."""

from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import tarfile
import tempfile
import unittest
import zipfile
from collections import defaultdict
from pathlib import Path
from unittest import mock

from gi.repository import Gio

from scent.core.css_engine import (
    CssEngine,
    CssSnapshot,
    extract_feature_css,
    parse_managed_css,
    remove_managed_block,
    render_managed_css,
    update_managed_features,
)
from scent.core.assets import AssetManager
from scent.core.catalog import AssetEntry, AssetFile, get_asset as real_get_asset
from scent.core.download import download_file
from scent.core.errors import (
    AssetError,
    CssError,
    CssMarkerError,
    InvalidSettingError,
    LayoutError,
    RecoveryError,
    ScentPausedError,
    SettingWriteError,
    SettingsUnavailableError,
    TransactionError,
    UnknownControlError,
    ValidationError,
)
from scent.core.extensions import Extension, ExtensionManager
from scent.core.files import (
    FileSnapshot,
    file_resource_id,
    safe_extract_tar_xz,
    safe_extract_zip,
    sha256_file,
    verify_sha256,
)
from scent.core.gsettings import (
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
from scent.core.layout import (
    build_button_layout,
    parse_button_layout,
    preserve_window_specials,
    state_to_button_layout,
    window_button_state,
)
from scent.core.ledger import CSS_RESOURCE_ID, LedgerRecord, parse_target
from scent.core.monitor import collect as collect_monitor, format_bytes
from scent.core.paths import AppPaths
from scent.core.slideshow import SlideshowManager, pick_next
from scent.core.profiles import PROFILE_FORMAT, PROFILE_VERSION, ProfileManager
from scent.core.providers import (
    CSS_RESOURCE_ID as PROVIDER_CSS_RESOURCE_ID,
    CssProvider,
    GSettingsProvider,
    ResourceAction,
    css_snapshot_changed,
    expected_css_snapshot,
    resource_id_for_target,
    target_for_resource_id,
)
from scent.core.registry import (
    CONTROLS,
    CSS_CONTROLS,
    CSS_SNIPPETS,
    SETTING_CONTROLS,
    choice_options,
    list_presets,
)
from scent.core.search import (
    SearchIndex,
    damerau_levenshtein,
    is_subsequence,
    tokenize,
)
from scent.core.service import ControlService
from scent.core.storage import atomic_write_json
from scent.core.updates import UpdateChecker, is_newer, parse_version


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


class LayoutTests(unittest.TestCase):
    def test_parse_and_state_round_trip_preserve_specials(self):
        layout = "icon:minimize,maximize,close"
        parsed = parse_button_layout(layout)
        self.assertEqual(parsed.left, ("icon",))
        self.assertEqual(parsed.right, ("minimize", "maximize", "close"))

        state = window_button_state(layout)
        self.assertEqual(state.placement, "right")
        self.assertTrue(state.close)
        self.assertTrue(state.minimize)
        self.assertTrue(state.maximize)
        self.assertEqual(state.left_specials, ("icon",))
        self.assertEqual(state.right_specials, ())
        self.assertEqual(state_to_button_layout(state), layout)

    def test_parse_both_sides(self):
        layout = "close,minimize,maximize:appmenu,menu"
        state = window_button_state(layout)
        self.assertEqual(state.placement, "left")
        self.assertEqual(state.right_specials, ("appmenu", "menu"))
        self.assertEqual(state_to_button_layout(state), layout)

    def test_build_layout_and_specials(self):
        layout = build_button_layout(
            "left",
            show_close=True,
            show_minimize=False,
            show_maximize=True,
            left_specials=("icon",),
            right_specials=("appmenu",),
        )
        self.assertEqual(layout, "icon,close,maximize:appmenu")

    def test_preset_merge_keeps_current_special_tokens(self):
        merged = preserve_window_specials(
            ":minimize,maximize,close", "icon:minimize,maximize,close"
        )
        self.assertEqual(merged, "icon:minimize,maximize,close")
        self.assertIn("icon", merged)

    def test_invalid_placement_raises(self):
        with self.assertRaises(LayoutError):
            build_button_layout("middle", True, True, True)
        with self.assertRaises(LayoutError):
            parse_button_layout(None)  # type: ignore[arg-type]


class CssEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.css_path = root / "gtk.css"
        self.backup_path = root / "state" / "gtk4.css"
        self.engine = CssEngine(self.css_path, self.backup_path)

    def test_managed_functions_preserve_outside_content(self):
        original = "@import 'colors.css';\n\n.custom { color: red; }\n"

        updated, legacy = update_managed_features(
            original, {"rounded_corners": CSS_SNIPPETS["rounded_corners"]}
        )
        self.assertFalse(legacy)
        parsed = parse_managed_css(updated)
        self.assertEqual(parsed.before, original)
        self.assertEqual(parsed.after, "")
        self.assertIn("rounded_corners", extract_feature_css(parsed.managed))
        self.assertEqual(
            extract_feature_css(parsed.managed)["rounded_corners"],
            CSS_SNIPPETS["rounded_corners"].strip("\n"),
        )

        updated, _ = update_managed_features(
            updated,
            {
                "compact_headers": CSS_SNIPPETS["compact_headers"],
                "rounded_corners": None,
            },
        )
        parsed = parse_managed_css(updated)
        self.assertEqual(parsed.before, original)
        self.assertEqual(parsed.after, "")
        self.assertEqual(list(extract_feature_css(parsed.managed)), ["compact_headers"])

        updated, _ = update_managed_features(updated, {"compact_headers": None})
        self.assertEqual(updated, original)

    def test_existing_block_preserves_content_after_it(self):
        before = "@import 'colors.css';\n\n.custom {}\n"
        after = "\n.after { color: blue; }\n"
        existing = (
            before
            + render_managed_css(
                [("compact_headers", CSS_SNIPPETS["compact_headers"])]
            )
            + after
        )

        updated, legacy = update_managed_features(
            existing, {"rounded_corners": CSS_SNIPPETS["rounded_corners"]}
        )
        self.assertFalse(legacy)
        parsed = parse_managed_css(updated)
        self.assertEqual(parsed.before, before)
        self.assertEqual(parsed.after, after)
        self.assertEqual(
            set(extract_feature_css(parsed.managed)),
            {"compact_headers", "rounded_corners"},
        )

    def test_legacy_brisk_block_is_replaced(self):
        before = "@import 'colors.css';\n"
        after = "\n.user {}\n"
        legacy_text = (
            before
            + "# >>> BRISK managed settings >>>\n"
            + "/* brisk-feature: rounded_corners */\n"
            + ".old {}\n"
            + "# <<< BRISK managed settings <<<\n"
            + after
        )
        parsed = parse_managed_css(legacy_text)
        self.assertTrue(parsed.legacy)

        updated, legacy = update_managed_features(
            legacy_text, {"rounded_corners": CSS_SNIPPETS["rounded_corners"]}
        )
        self.assertTrue(legacy)
        self.assertNotIn("BRISK", updated)
        parsed = parse_managed_css(updated)
        self.assertFalse(parsed.legacy)
        self.assertEqual(parsed.before, before)
        self.assertEqual(parsed.after, after)

    def test_malformed_markers_are_rejected(self):
        malformed = [
            "# >>> Scent managed settings >>>\n.rule {}\n",
            ".rule {}\n# <<< Scent managed settings <<<\n",
            "# >>> Scent managed settings >>>\n# >>> Scent managed settings >>>\n"
            "# <<< Scent managed settings <<<\n",
            "# >>> Scent managed settings >>>\n"
            "# <<< BRISK managed settings <<<\n",
            "  # >>> Scent managed settings >>>\n# <<< Scent managed settings <<<\n",
        ]
        for text in malformed:
            with self.subTest(text=text), self.assertRaises(CssMarkerError):
                parse_managed_css(text)

    def test_engine_writes_backup_once_and_restores_snapshots(self):
        original = "@import 'colors.css';\n\n.user { color: red; }\n"
        self.css_path.write_text(original, encoding="utf-8")

        self.engine.update_features({"rounded_corners": CSS_SNIPPETS["rounded_corners"]})
        self.assertIn("rounded_corners", extract_feature_css(
            parse_managed_css(self.css_path.read_text(encoding="utf-8")).managed
        ))
        backup = self.engine.read_backup()
        self.assertIsNotNone(backup)
        self.assertEqual(backup["original_text"], original)
        self.assertTrue(backup["original_existed"])

        self.engine.update_features({"compact_headers": CSS_SNIPPETS["compact_headers"]})
        self.assertEqual(self.engine.read_backup()["original_text"], original)

        snapshot = CssSnapshot(exists=True, text=original)
        self.engine.restore(snapshot)
        self.assertEqual(self.css_path.read_text(encoding="utf-8"), original)

    def test_engine_handles_missing_file_without_creating_it_on_noop(self):
        self.engine.update_features({"rounded_corners": None})
        self.assertFalse(self.css_path.exists())
        self.assertFalse(self.backup_path.exists())

        self.engine.update_features({"rounded_corners": CSS_SNIPPETS["rounded_corners"]})
        self.assertTrue(self.css_path.exists())
        backup = self.engine.read_backup()
        self.assertFalse(backup["original_existed"])
        self.assertEqual(backup["original_text"], "")

        self.engine.update_features({"rounded_corners": None})
        self.assertTrue(self.css_path.exists())
        self.assertEqual(self.css_path.read_text(encoding="utf-8"), "")
        self.engine.restore(CssSnapshot(exists=False, text=""))
        self.assertFalse(self.css_path.exists())

    def test_engine_round_trips_file_without_trailing_newline(self):
        original = "@import 'colors.css';"
        self.css_path.write_text(original, encoding="utf-8")

        self.engine.update_features({"rounded_corners": CSS_SNIPPETS["rounded_corners"]})
        parsed = parse_managed_css(self.css_path.read_text(encoding="utf-8"))
        self.assertEqual(parsed.before, original)
        self.assertEqual(parsed.after, "")
        self.assertTrue(parsed.separator_newline)

        self.engine.update_features({"compact_headers": CSS_SNIPPETS["compact_headers"]})
        parsed = parse_managed_css(self.css_path.read_text(encoding="utf-8"))
        self.assertEqual(parsed.before, original)
        self.assertEqual(
            set(extract_feature_css(parsed.managed)),
            {"compact_headers", "rounded_corners"},
        )

        self.assertTrue(self.engine.remove_managed())
        self.assertEqual(self.css_path.read_text(encoding="utf-8"), original)

    def test_engine_does_not_touch_malformed_file(self):
        malformed = "# >>> Scent managed settings >>>\n.user {}\n"
        self.css_path.write_text(malformed, encoding="utf-8")
        with self.assertRaises(CssMarkerError):
            self.engine.update_features(
                {"rounded_corners": CSS_SNIPPETS["rounded_corners"]}
            )
        self.assertEqual(self.css_path.read_text(encoding="utf-8"), malformed)
        self.assertFalse(self.backup_path.exists())

    def test_feature_validation(self):
        with self.assertRaises(CssError):
            render_managed_css([("Bad Name", ".x {}")])
        with self.assertRaises(CssError):
            render_managed_css([("valid", "/* scent-feature: injected */")])
        with self.assertRaises(CssError):
            render_managed_css([("valid", ".a {}"), ("valid", ".b {}")])


class PathsTests(unittest.TestCase):
    def test_xdg_defaults_and_overrides(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "home"
            env = {"HOME": str(home)}
            with mock.patch.dict(os.environ, env, clear=True):
                paths = AppPaths.from_environment()
                self.assertEqual(paths.css_file, home / ".config" / "gtk-4.0" / "gtk.css")
                self.assertEqual(paths.profiles_dir, home / ".local" / "share" / "scent" / "profiles")
                self.assertEqual(paths.ledger_file, home / ".local" / "state" / "scent" / "ownership.json")
                self.assertFalse(home.exists())

            custom_data = Path(temp) / "data"
            custom_css = Path(temp) / "custom" / "gtk.css"
            custom_profiles = Path(temp) / "profiles"
            env = {
                "HOME": str(home),
                "XDG_CONFIG_HOME": "relative-config",
                "XDG_DATA_HOME": str(custom_data),
                "SCENT_GTK4_CSS_PATH": str(custom_css),
                "SCENT_PROFILES_DIR": str(custom_profiles),
            }
            with mock.patch.dict(os.environ, env, clear=True):
                paths = AppPaths.from_environment()
                self.assertEqual(paths.config_dir, home / ".config" / "scent")
                self.assertEqual(paths.data_dir, custom_data / "scent")
                self.assertEqual(paths.css_file, custom_css)
                self.assertEqual(paths.profiles_dir, custom_profiles)

            env["SCENT_GTK4_CSS_PATH"] = "relative/gtk.css"
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(
                Path, "cwd", return_value=Path("/work")
            ):
                paths = AppPaths.from_environment()
                self.assertEqual(paths.css_file, Path("/work/relative/gtk.css"))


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


class ServiceTests(IsolatedServiceTestCase):
    def test_setting_and_css_change_ledger_and_revert(self):
        original_css = "@import 'colors.css';\n\n.user { color: red; }\n"
        self.write_user_css(original_css)

        self.service.set_value("appearance.color_scheme", "default")
        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "default")
        self.service.set_value("appearance.rounded_corners", True)

        ledger = self.service.ledger.load()
        color_id = target_id("appearance.color_scheme")
        self.assertEqual(ledger.settings[color_id], SettingState("prefer-dark", False))
        self.assertIsNotNone(ledger.css)
        self.assertEqual(ledger.css.text, original_css)
        features = extract_feature_css(parse_managed_css(self.paths.css_file.read_text()).managed)
        self.assertIn("rounded_corners", features)
        self.assertEqual(parse_managed_css(self.paths.css_file.read_text()).before, original_css)
        self.assertTrue(self.paths.css_backup_file.exists())

        result = self.service.revert_owned()
        self.assertTrue(result.changed)
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark"
        )
        self.assertNotIn(color_id, self.backend.user_set)
        self.assertEqual(self.paths.css_file.read_text(encoding="utf-8"), original_css)
        self.assertTrue(self.service.ledger.load().is_empty())

    def test_first_touch_ledger_entry_is_not_overwritten(self):
        self.backend.initialize("appearance.color_scheme", "prefer-light", user_set=True)
        self.service.set_value("appearance.color_scheme", "default")
        self.service.set_value("appearance.color_scheme", "prefer-dark")

        ledger = self.service.ledger.load()
        self.assertEqual(
            ledger.settings[target_id("appearance.color_scheme")],
            SettingState("prefer-light", True),
        )
        self.service.revert_owned()
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-light"
        )
        self.assertIn(target_id("appearance.color_scheme"), self.backend.user_set)

    def test_invalid_values_write_nothing(self):
        css_before = "@import 'colors.css';\n"
        self.write_user_css(css_before)
        with self.assertRaises(InvalidSettingError):
            self.service.set_value("appearance.accent_color", "chartreuse")
        with self.assertRaises(InvalidSettingError):
            self.service.set_value("appearance.text_scale", 99.0)
        with self.assertRaises(ValidationError):
            self.service.set_value("appearance.rounded_corners", "yes")
        with self.assertRaises(UnknownControlError):
            self.service.set_value("appearance.not_real", True)

        self.assertEqual(self.paths.css_file.read_text(encoding="utf-8"), css_before)
        self.assertTrue(self.service.ledger.load().is_empty())
        self.assertFalse(self.service.has_pending_transaction())

    def test_partial_failure_rolls_back_settings_ledger_and_journal(self):
        accent_id = target_id("appearance.accent_color")
        self.backend.fail_set_values[accent_id].add("red")
        with self.assertRaises(SettingWriteError):
            self.service.apply_values(
                {
                    "appearance.color_scheme": "default",
                    "appearance.accent_color": "red",
                }
            )

        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark")
        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "accent-color"), "blue")
        self.assertNotIn(target_id("appearance.color_scheme"), self.backend.user_set)
        self.assertTrue(self.service.ledger.load().is_empty())
        self.assertFalse(self.service.has_pending_transaction())

    def test_css_failure_rolls_back_applied_settings(self):
        css_before = "@import 'colors.css';\n"
        self.write_user_css(css_before)
        with mock.patch.object(
            self.service.css_engine,
            "update_features",
            side_effect=CssError("simulated stylesheet failure"),
        ):
            with self.assertRaises(CssError):
                self.service.apply_values(
                    {
                        "appearance.color_scheme": "default",
                        "appearance.rounded_corners": True,
                    }
                )

        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark")
        self.assertEqual(self.paths.css_file.read_text(encoding="utf-8"), css_before)
        self.assertTrue(self.service.ledger.load().is_empty())
        self.assertFalse(self.service.has_pending_transaction())

    def test_failed_rollback_keeps_journal_and_can_recover(self):
        color_id = target_id("appearance.color_scheme")
        accent_id = target_id("appearance.accent_color")
        self.backend.fail_set_values[accent_id].add("red")
        self.backend.fail_restore.add(color_id)

        with self.assertRaises(TransactionError):
            self.service.apply_values(
                {
                    "appearance.color_scheme": "default",
                    "appearance.accent_color": "red",
                }
            )
        self.assertTrue(self.service.has_pending_transaction())

        with self.assertRaises(TransactionError):
            self.service.set_value("appearance.animations", False)

        self.backend.fail_restore.clear()
        self.assertTrue(self.service.recover_interrupted())
        self.assertFalse(self.service.has_pending_transaction())
        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark")
        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "accent-color"), "blue")
        self.assertTrue(self.service.ledger.load().is_empty())

    def test_unrecoverable_journal_raises_and_remains(self):
        color_id = target_id("appearance.color_scheme")
        self.backend.fail_restore.add(color_id)
        self.backend.fail_set_values[target_id("appearance.accent_color")].add("red")
        with self.assertRaises(TransactionError):
            self.service.apply_values(
                {
                    "appearance.color_scheme": "default",
                    "appearance.accent_color": "red",
                }
            )
        self.assertTrue(self.service.has_pending_transaction())
        with self.assertRaises(RecoveryError):
            self.service.recover_interrupted()
        self.assertTrue(self.service.has_pending_transaction())

    def test_apply_preset_preserves_special_button_tokens(self):
        self.backend.initialize(
            "windows.button_layout", "icon:minimize,maximize,close"
        )
        self.service.apply_preset("windows11")
        self.assertEqual(
            self.backend.get(SCHEMA_WM_PREF, "button-layout"),
            "icon:minimize,maximize,close",
        )
        self.service.apply_preset("macos")
        layout = self.backend.get(SCHEMA_WM_PREF, "button-layout")
        self.assertTrue(layout.startswith("icon,"))
        self.assertIn("close", layout)

    def test_reset_all_then_revert_restores_original_user_state_and_css(self):
        self.backend.initialize("appearance.color_scheme", "prefer-light", user_set=True)
        self.backend.initialize("appearance.accent_color", "purple", user_set=True)
        original_css = "@import 'colors.css';\n.after {}\n"
        before = "@import 'colors.css';\n"
        block = render_managed_css(
            [("rounded_corners", CSS_SNIPPETS["rounded_corners"])]
        )
        written = before + block + ".after {}\n"
        self.write_user_css(written)
        self.assertNotEqual(original_css, self.paths.css_file.read_text())

        self.service.reset_all()
        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark")
        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "accent-color"), "blue")
        self.assertEqual(self.paths.css_file.read_text(encoding="utf-8"), original_css)
        self.assertFalse(self.backend.user_set)

        self.service.revert_owned()
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-light"
        )
        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "accent-color"), "purple")
        self.assertIn(target_id("appearance.color_scheme"), self.backend.user_set)
        self.assertIn(target_id("appearance.accent_color"), self.backend.user_set)
        self.assertEqual(
            self.paths.css_file.read_text(encoding="utf-8"),
            written,
        )

    def test_capture_values_contains_all_registered_controls(self):
        values = self.service.capture_values()
        self.assertEqual(set(values), set(CONTROLS))
        for control_id in CONTROLS:
            if control_id in {control.id for control in CSS_CONTROLS}:
                self.assertIsInstance(values[control_id], bool)

    def test_capability_model_reports_missing_keys_and_dynamic_metadata(self):
        unavailable = "appearance.accent_color"
        backend = FakeBackend((unavailable,))
        service = ControlService(self.paths, backend)
        self.assertFalse(service.is_available(unavailable))
        self.assertIn("not installed", service.availability_reason(unavailable) or "")
        self.assertTrue(service.is_available("appearance.rounded_corners"))
        self.assertIsNone(service.availability_reason("appearance.rounded_corners"))
        with self.assertRaises(SettingsUnavailableError):
            service.get_value(unavailable)
        values = service.capture_values()
        self.assertNotIn(unavailable, values)
        self.assertIn("appearance.color_scheme", values)
        self.assertEqual(
            service.allowed_choices("appearance.color_scheme"),
            ("default", "prefer-dark", "prefer-light"),
        )
        self.assertEqual(
            choice_options(
                "appearance.color_scheme",
                service.allowed_choices("appearance.color_scheme") or (),
            )[0],
            ("default", "System Default"),
        )
        backend.specs[target_id("appearance.accent_color")] = default_specs()[
            target_id("appearance.accent_color")
        ]
        backend.specs[target_id("appearance.color_scheme")] = SettingSpec(
            schema_id=SCHEMA_INTERFACE,
            key="color-scheme",
            value_type="s",
            default="default",
            choices=("default", "solarized"),
        )
        service = ControlService(self.paths, backend)
        self.assertEqual(
            choice_options("appearance.color_scheme", ("default", "solarized")),
            (("default", "System Default"), ("solarized", "Solarized")),
        )
        self.assertEqual(service.number_bounds("appearance.text_scale"), (0.5, 3.0))
        self.assertIsNone(service.allowed_choices("windows.button_layout"))

    def test_preset_skips_unavailable_and_schema_invalid_values(self):
        backend = FakeBackend(("appearance.accent_color",))
        service = ControlService(self.paths, backend)
        result = service.apply_preset("macos")
        self.assertIn("appearance.accent_color", result.skipped_controls)
        self.assertNotIn("appearance.accent_color", result.changed_controls)
        self.assertIn("appearance.color_scheme", result.changed_controls)
        self.assertEqual(
            backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark"
        )
        self.assertNotIn(target_id("appearance.accent_color"), service.ledger.load().settings)

        backend, service = self.service_with()
        original = backend.specs[target_id("windows.double_click")]
        backend.specs[target_id("windows.double_click")] = SettingSpec(
            schema_id=original.schema_id,
            key=original.key,
            value_type=original.value_type,
            default=original.default,
            choices=("minimize",),
        )
        service = ControlService(self.paths, backend)
        result = service.apply_preset("macos")
        self.assertIn("windows.double_click", result.skipped_controls)
        self.assertNotIn("windows.double_click", result.changed_controls)
        self.assertIn("appearance.color_scheme", result.changed_controls)

    def test_reset_all_and_revert_skip_unavailable_records(self):
        backend = FakeBackend()
        backend.initialize("appearance.accent_color", "purple")
        backend.initialize("appearance.color_scheme", "prefer-light")
        accent_id = target_id("appearance.accent_color")
        color_id = target_id("appearance.color_scheme")
        backend.specs.pop(accent_id)
        service = ControlService(self.paths, backend)
        result = service.reset_all()
        self.assertIn("appearance.accent_color", result.skipped_controls)
        self.assertNotIn("appearance.accent_color", result.changed_controls)
        self.assertEqual(backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark")
        self.assertEqual(backend.get(SCHEMA_INTERFACE, "accent-color"), "purple")
        self.assertIn(accent_id, backend.user_set)

        css_before = "@import 'colors.css';\n"
        self.write_user_css(css_before)
        backend.specs[accent_id] = default_specs()[accent_id]
        service = ControlService(self.paths, backend)
        service.set_value("appearance.color_scheme", "default")
        service.set_value("appearance.accent_color", "red")
        service.set_value("appearance.rounded_corners", True)
        ledger_before = service.ledger.load()
        css_before_failure = self.paths.css_file.read_text(encoding="utf-8")
        backend.specs.pop(accent_id)
        with self.assertRaises(SettingsUnavailableError):
            service.revert_owned()
        self.assertEqual(backend.get(SCHEMA_INTERFACE, "color-scheme"), "default")
        self.assertEqual(backend.get(SCHEMA_INTERFACE, "accent-color"), "red")
        self.assertTrue(service.get_value("appearance.rounded_corners"))
        self.assertEqual(self.paths.css_file.read_text(encoding="utf-8"), css_before_failure)
        self.assertEqual(service.ledger.load(), ledger_before)
        self.assertFalse(service.has_pending_transaction())

    def test_restore_resources_and_reset_control_undo(self):
        original_css = "@import 'colors.css';\n"
        self.write_user_css(original_css)
        first = self.service.set_value("appearance.color_scheme", "default")
        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "default")
        self.assertIn(f"gsettings:{target_id('appearance.color_scheme')}", first.before_resources)
        self.service.restore_resources(first.before_resources)
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark"
        )

        reset = self.service.reset_control("appearance.color_scheme")
        self.assertEqual(
            reset.changed_controls, ("appearance.color_scheme",)
        )
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark"
        )

        self.service.set_value("appearance.rounded_corners", True)
        self.assertTrue(self.service.get_css_values()["appearance.rounded_corners"])
        css_reset = self.service.reset_control("appearance.rounded_corners")
        self.assertIn(PROVIDER_CSS_RESOURCE_ID, css_reset.before_resources)
        self.assertFalse(self.service.get_css_values()["appearance.rounded_corners"])
        self.assertEqual(self.paths.css_file.read_text(encoding="utf-8"), original_css)
        self.service.restore_resources(css_reset.before_resources)
        self.assertTrue(self.service.get_css_values()["appearance.rounded_corners"])

    def test_providers_capture_apply_verify_and_restore(self):
        target = CONTROLS["appearance.color_scheme"].target
        assert target is not None
        resource_id = resource_id_for_target(target)
        self.assertEqual(resource_id, f"gsettings:{target.identifier}")
        self.assertEqual(target_for_resource_id(resource_id), target)

        gsettings = GSettingsProvider(self.backend)
        pre = gsettings.capture(resource_id)
        gsettings.apply(
            ResourceAction(resource_id, "set", {"value": "default"})
        )
        gsettings.verify(resource_id, {"value": "default"})
        gsettings.restore(resource_id, pre)
        self.assertEqual(self.backend.get(target.schema_id, target.key), "prefer-dark")

        css = CssProvider(self.service.css_engine)
        pre_css = css.capture(CSS_RESOURCE_ID)
        action = ResourceAction(
            CSS_RESOURCE_ID,
            "update_features",
            {"features": {"rounded_corners": CSS_SNIPPETS["rounded_corners"]}},
        )
        expected = expected_css_snapshot(
            CssSnapshot.from_dict(pre_css), action
        )
        self.assertTrue(
            css_snapshot_changed(CssSnapshot.from_dict(pre_css), expected)
        )
        css.apply(action)
        css.verify(CSS_RESOURCE_ID, expected.to_dict())
        css.restore(CSS_RESOURCE_ID, pre_css)
        css.verify(CSS_RESOURCE_ID, pre_css)

    def test_ledger_v1_loads_as_resources_and_reverts(self):
        color_id = target_id("appearance.color_scheme")
        original_css = "body { color: black; }\n"
        self.backend.initialize("appearance.color_scheme", "default")
        self.write_user_css("/* current */\n")
        legacy = {
            "version": 1,
            "settings": {
                color_id: {"value": "prefer-light", "user_set": True}
            },
            "css": {"exists": True, "text": original_css},
        }
        self.paths.ledger_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.ledger_file.write_text(json.dumps(legacy), encoding="utf-8")

        record = self.service.ledger.load()
        self.assertEqual(
            set(record.resources),
            {f"gsettings:{color_id}", CSS_RESOURCE_ID},
        )
        self.assertEqual(
            record.setting_state(parse_target(color_id)),
            SettingState("prefer-light", True),
        )
        self.assertEqual(record.css, CssSnapshot(True, original_css))

        self.service.revert_owned()
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-light"
        )
        self.assertEqual(
            self.paths.css_file.read_text(encoding="utf-8"), original_css
        )
        self.assertTrue(self.service.ledger.load().is_empty())

    def test_journal_v1_recovers_and_restores_legacy_ledger(self):
        color_id = target_id("appearance.color_scheme")
        self.backend.initialize("appearance.color_scheme", "default")
        self.write_user_css("/* partial managed file */\n")
        journal = {
            "version": 1,
            "operation": "apply",
            "started_at": "2026-01-01T00:00:00+00:00",
            "settings": {
                color_id: {"value": "prefer-dark", "user_set": False}
            },
            "css": {"exists": False, "text": ""},
            "ledger_changed": True,
            "old_ledger": {
                "version": 1,
                "settings": {
                    color_id: {"value": "prefer-light", "user_set": True}
                },
                "css": None,
            },
        }
        self.paths.journal_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.journal_file.write_text(json.dumps(journal), encoding="utf-8")

        self.assertTrue(self.service.has_pending_transaction())
        self.assertTrue(self.service.recover_interrupted())
        self.assertFalse(self.service.has_pending_transaction())
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark"
        )
        self.assertNotIn(color_id, self.backend.user_set)
        self.assertFalse(self.paths.css_file.exists())
        ledger = self.service.ledger.load()
        self.assertEqual(
            ledger.setting_state(parse_target(color_id)),
            SettingState("prefer-light", True),
        )

    def test_resettable_status_checks_available_settings_and_css(self):
        self.assertFalse(self.service.has_resettable_changes())
        self.assertFalse(self.service.has_owned_changes())
        self.backend.initialize("appearance.color_scheme", "default")
        self.assertTrue(self.service.has_resettable_changes())
        self.service.set_value("appearance.rounded_corners", True)
        self.assertTrue(self.service.has_managed_css())
        self.assertTrue(self.service.has_owned_changes())
        with self.assertRaises(CssMarkerError):
            self.write_user_css("# >>> Scent managed settings >>>\n")
            self.service.has_managed_css()


class TypeCoercionTests(unittest.TestCase):
    def test_supported_numeric_list_and_pair_types(self):
        backend = GioSettingsBackend()
        cases = [
            ("i", 42, None, None),
            ("u", 7, 0, 10),
            ("x", -(2**40), None, None),
            ("t", 2**40, None, None),
            ("as", ["a", "b"], None, None),
            ("ai", (1, -2), None, None),
            ("au", [0, 5], None, None),
            ("ad", [1, 2.5], None, None),
            ("a(ss)", [["a", "b"]], None, None),
        ]
        for value_type, value, minimum, maximum in cases:
            with self.subTest(value_type=value_type):
                spec = SettingSpec(
                    "test", "value", value_type, None,
                    minimum=minimum, maximum=maximum,
                )
                normalized = coerce_value(spec, value)
                variant = backend._variant(spec, normalized)
                unpacked = variant.unpack()
                if value_type == "a(ss)":
                    self.assertEqual(unpacked, [("a", "b")])
                    self.assertEqual(normalized, [("a", "b")])
                else:
                    self.assertEqual(unpacked, normalized)

    def test_new_type_validation_errors(self):
        integer_spec = SettingSpec("test", "value", "u", 0, minimum=0, maximum=10)
        with self.assertRaises(InvalidSettingError):
            coerce_value(integer_spec, -1)
        with self.assertRaises(InvalidSettingError):
            coerce_value(integer_spec, True)
        with self.assertRaises(InvalidSettingError):
            coerce_value(integer_spec, 1.5)
        for value_type, value in (
            ("as", ["ok", 3]),
            ("ai", [1, True]),
            ("ad", [1.0, float("inf")]),
            ("a(ss)", [["only-one"]]),
            ("a(ss)", [["a", 2]]),
        ):
            with self.subTest(value_type=value_type, value=value):
                spec = SettingSpec("test", "value", value_type, None)
                with self.assertRaises(InvalidSettingError):
                    coerce_value(spec, value)
        extended = SettingSpec(
            "test", "value", "x", 0,
            minimum=-(2**63), maximum=2**63 - 1,
        )
        with self.assertRaises(InvalidSettingError):
            coerce_value(extended, 2**63)
        with self.assertRaises(InvalidSettingError):
            coerce_value(SettingSpec("test", "value", "d", 0.0), float("nan"))


class ProfileTests(IsolatedServiceTestCase):
    def setUp(self):
        super().setUp()
        self.manager = ProfileManager(self.service, self.paths.profiles_dir)

    def test_profile_save_list_and_restore_round_trip(self):
        self.backend.initialize("appearance.color_scheme", "prefer-light")
        self.write_user_css("@import 'colors.css';\n")
        self.service.set_value("appearance.rounded_corners", True)
        saved = self.manager.save_profile("My Custom Desktop", "Test profile")

        self.assertIsNotNone(saved.path)
        self.assertEqual(saved.path.name, "my-custom-desktop.scent")
        document = json.loads(saved.path.read_text(encoding="utf-8"))
        self.assertEqual(document["format"], PROFILE_FORMAT)
        self.assertEqual(document["version"], PROFILE_VERSION)
        self.assertEqual(
            set(document["values"]),
            {control.id for control in (*SETTING_CONTROLS, *CSS_CONTROLS)},
        )
        self.assertEqual(document["assets"], [])
        self.assertTrue(document["values"]["appearance.rounded_corners"])
        self.assertEqual(
            document["values"]["appearance.color_scheme"], "prefer-light"
        )

        self.service.set_value("appearance.color_scheme", "default")
        self.service.set_value("appearance.rounded_corners", False)
        self.assertNotEqual(
            self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-light"
        )
        self.assertFalse(self.service.get_value("appearance.rounded_corners"))

        listed = self.manager.list_saved_profiles()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0].name, "My Custom Desktop")
        result = self.manager.apply_profile(listed[0])
        self.assertTrue(result.changed)
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-light"
        )
        self.assertTrue(self.service.get_value("appearance.rounded_corners"))

    def test_profile_name_is_sanitized_to_stay_inside_profiles_dir(self):
        saved = self.manager.save_profile("../../Outside Name!!", "")
        self.assertIsNotNone(saved.path)
        self.assertEqual(saved.path.parent, self.paths.profiles_dir)
        self.assertEqual(saved.path.name, "outside-name.scent")

    def test_profile_validation_rejects_bad_documents(self):
        base = {
            "format": PROFILE_FORMAT,
            "version": PROFILE_VERSION,
            "name": "Bad",
            "description": "",
            "values": {},
            "assets": [],
        }
        bad_documents = [
            {**base, "format": "brisk-profile"},
            {**base, "version": 1},
            {**base, "name": ""},
            {**base, "values": {"appearance.unknown": True}},
            {**base, "values": {"appearance.rounded_corners": "yes"}},
            {**base, "values": {"appearance.text_scale": "large"}},
            {**base, "values": {"windows.button_layout": 12}},
            {**base, "values": []},
            {**base, "assets": "not-a-list"},
            {**base, "assets": [123]},
        ]
        for index, document in enumerate(bad_documents):
            path = self.paths.profiles_dir / f"bad-{index}.scent"
            atomic_write_json(path, document)
            with self.subTest(index=index), self.assertRaises(ValidationError):
                self.manager.load_profile(path)

        self.assertEqual(self.manager.list_saved_profiles(), ())

    def test_profile_restore_validates_before_any_write(self):
        self.write_user_css("@import 'colors.css';\n")
        path = self.paths.profiles_dir / "bad.scent"
        atomic_write_json(
            path,
            {
                "format": PROFILE_FORMAT,
                "version": PROFILE_VERSION,
                "name": "Bad",
                "description": "",
                "values": {
                    "appearance.color_scheme": "default",
                    "appearance.accent_color": "not-a-color",
                    "appearance.rounded_corners": True,
                },
                "assets": [],
            },
        )
        with self.assertRaises(ValidationError):
            self.manager.restore_profile(path)
        self.assertEqual(self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark")
        self.assertEqual(
            self.paths.css_file.read_text(encoding="utf-8"),
            "@import 'colors.css';\n",
        )
        self.assertTrue(self.service.ledger.load().is_empty())

    def test_profile_with_unavailable_fields_is_skipped_on_load_and_apply(self):
        self.backend.initialize("appearance.color_scheme", "prefer-light")
        saved = self.manager.save_profile("Portable")
        backend = FakeBackend(("appearance.accent_color",))
        service = ControlService(self.paths, backend)
        manager = ProfileManager(service, self.paths.profiles_dir)
        profile = manager.load_profile(saved.path)
        self.assertEqual(profile.skipped, ("appearance.accent_color",))
        self.assertNotIn("appearance.accent_color", profile.values)
        self.assertIn("appearance.rounded_corners", profile.values)
        self.assertIn("appearance.color_scheme", profile.values)
        result = manager.apply_profile(profile)
        self.assertEqual(result.skipped_controls, ("appearance.accent_color",))
        self.assertIn("appearance.color_scheme", result.changed_controls)
        self.assertIn("appearance.rounded_corners", result.changed_controls)
        self.assertEqual(
            backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-light"
        )
        self.assertNotIn(target_id("appearance.accent_color"), backend.values)

    def test_profile_overwrite_requires_explicit_confirmation(self):
        self.backend.initialize("appearance.color_scheme", "prefer-light")
        first = self.manager.save_profile("Work", overwrite=False)
        assert first.path is not None
        mode = stat.S_IMODE(first.path.stat().st_mode)
        self.assertEqual(mode, 0o600)
        self.backend.initialize("appearance.color_scheme", "default")
        with self.assertRaises(ValidationError):
            self.manager.save_profile("Work", overwrite=False)
        loaded = self.manager.load_profile(first.path)
        self.assertEqual(loaded.values["appearance.color_scheme"], "prefer-light")
        self.manager.save_profile("Work", overwrite=True)
        loaded = self.manager.load_profile(first.path)
        self.assertEqual(loaded.values["appearance.color_scheme"], "default")

    def test_profile_export_preserves_unavailable_values_and_private_permissions(self):
        self.backend.initialize("appearance.color_scheme", "prefer-light")
        saved = self.manager.save_profile("Portable")
        assert saved.path is not None
        backend = FakeBackend(("appearance.accent_color",))
        service = ControlService(self.paths, backend)
        manager = ProfileManager(service, self.paths.profiles_dir)
        profile = manager.load_profile(saved.path)
        self.assertIn("appearance.accent_color", profile.skipped)
        export_dir = self.root / "exports"
        export_dir.mkdir()
        destination = export_dir / "portable.scent"
        manager.export_profile(profile, destination)
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o600)
        document = json.loads(destination.read_text(encoding="utf-8"))
        self.assertEqual(document["values"]["appearance.accent_color"], "blue")
        self.assertEqual(document["values"]["appearance.color_scheme"], "prefer-light")

        with self.assertRaises(ValidationError):
            manager.export_profile(profile, destination, overwrite=False)
        self.backend.initialize("appearance.color_scheme", "default")
        self.manager.save_profile("Portable", overwrite=True)
        with self.assertRaises(ValidationError):
            self.manager.export_profile(profile, destination)
        self.assertEqual(
            json.loads(destination.read_text(encoding="utf-8"))["values"][
                "appearance.color_scheme"
            ],
            "prefer-light",
        )
        updated = self.manager.load_profile(saved.path)
        manager.export_profile(updated, destination, overwrite=True)
        self.assertEqual(
            json.loads(destination.read_text(encoding="utf-8"))["values"][
                "appearance.color_scheme"
            ],
            "default",
        )
        with self.assertRaises(ValidationError):
            manager.export_profile(updated, export_dir / "wrong.json")
        symlink = export_dir / "link.scent"
        symlink.symlink_to(destination)
        with self.assertRaises(ValidationError):
            manager.export_profile(updated, symlink, overwrite=True)

    def test_profile_import_collision_and_unavailable_preservation(self):
        source_dir = self.root / "imports"
        source_dir.mkdir()

        def document(name: str, color: str) -> dict:
            return {
                "format": PROFILE_FORMAT,
                "version": PROFILE_VERSION,
                "name": name,
                "description": "Imported",
                "created_at": "2026-01-01T00:00:00+00:00",
                "values": {
                    "appearance.color_scheme": color,
                    "appearance.accent_color": "red",
                    "appearance.rounded_corners": True,
                },
                "assets": [],
            }

        source = source_dir / "first.scent"
        atomic_write_json(source, document("Imported", "prefer-light"))
        imported = self.manager.import_profile(source)
        self.assertIsNotNone(imported.path)
        assert imported.path is not None
        self.assertEqual(imported.path.parent, self.paths.profiles_dir)
        self.assertEqual(stat.S_IMODE(imported.path.stat().st_mode), 0o600)
        self.assertEqual(imported.values["appearance.color_scheme"], "prefer-light")
        self.assertEqual(
            json.loads(imported.path.read_text(encoding="utf-8"))["name"], "Imported"
        )

        conflicting = source_dir / "second.scent"
        atomic_write_json(conflicting, document("Imported", "default"))
        with self.assertRaises(ValidationError):
            self.manager.import_profile(conflicting, overwrite=False)
        self.assertEqual(
            self.manager.load_profile(imported.path).values[
                "appearance.color_scheme"
            ],
            "prefer-light",
        )

        backend = FakeBackend(("appearance.accent_color",))
        service = ControlService(self.paths, backend)
        manager = ProfileManager(service, self.paths.profiles_dir)
        skipped = manager.import_profile(conflicting, overwrite=True)
        self.assertEqual(skipped.skipped, ("appearance.accent_color",))
        self.assertIn("appearance.color_scheme", skipped.values)
        self.assertNotIn("appearance.accent_color", skipped.values)
        raw = json.loads(conflicting.read_text(encoding="utf-8"))
        self.assertEqual(raw["values"]["appearance.accent_color"], "red")
        raw["name"] = "From Limited"
        limited_source = source_dir / "limited.scent"
        atomic_write_json(limited_source, raw)
        exported = manager.import_profile(limited_source)
        assert exported.path is not None
        stored = json.loads(exported.path.read_text(encoding="utf-8"))
        self.assertEqual(stored["values"]["appearance.accent_color"], "red")

    def test_profile_delete_and_reads_stay_inside_profiles_dir(self):
        saved = self.manager.save_profile("Disposable")
        assert saved.path is not None
        self.manager.delete_profile(saved)
        self.assertFalse(saved.path.exists())

        source_dir = self.root / "outside"
        source_dir.mkdir()
        outside = source_dir / "outside.scent"
        atomic_write_json(
            outside,
            {
                "format": PROFILE_FORMAT,
                "version": PROFILE_VERSION,
                "name": "Outside",
                "description": "",
                "values": {},
                "assets": [],
            },
        )
        with self.assertRaises(ValidationError):
            self.manager.load_profile(outside)
        with self.assertRaises(ValidationError):
            self.manager.delete_profile(outside)
        self.assertTrue(outside.exists())

        link = self.paths.profiles_dir / "linked.scent"
        link.symlink_to(outside)
        with self.assertRaises(ValidationError):
            self.manager.delete_profile(link)
        self.assertTrue(outside.exists())
        self.assertTrue(link.is_symlink())
        with self.assertRaises(ValidationError):
            self.manager.import_profile(source_dir / "missing.scent")

    def test_profile_import_rejects_malformed_and_unknown_documents(self):
        source_dir = self.root / "bad-imports"
        source_dir.mkdir()
        malformed = source_dir / "malformed.scent"
        malformed.write_text("{not json", encoding="utf-8")
        unknown = source_dir / "unknown.scent"
        atomic_write_json(
            unknown,
            {
                "format": PROFILE_FORMAT,
                "version": PROFILE_VERSION,
                "name": "Unknown",
                "description": "",
                "values": {"appearance.not_real": True},
                "assets": [],
            },
        )
        for source in (malformed, unknown):
            with self.subTest(source=source):
                with self.assertRaises(ValidationError):
                    self.manager.import_profile(source)
        self.assertEqual(self.manager.list_saved_profiles(), ())

    def test_profile_v2_documents_load_and_are_saved_as_v3(self):
        path = self.paths.profiles_dir / "legacy.scent"
        atomic_write_json(
            path,
            {
                "format": PROFILE_FORMAT,
                "version": 2,
                "name": "Legacy",
                "description": "Version two",
                "settings": {"appearance.color_scheme": "prefer-light"},
                "css": {"appearance.rounded_corners": True},
            },
        )
        loaded = self.manager.load_profile(path)
        self.assertEqual(loaded.values["appearance.color_scheme"], "prefer-light")
        self.assertTrue(loaded.values["appearance.rounded_corners"])
        self.assertEqual(loaded.assets, ())

        saved = self.manager.save_profile("Migrated", overwrite=True)
        assert saved.path is not None
        document = json.loads(saved.path.read_text(encoding="utf-8"))
        self.assertEqual(document["version"], PROFILE_VERSION)
        self.assertNotIn("settings", document)
        self.assertNotIn("css", document)
        self.assertIn("values", document)


class RealSchemaReadOnlyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Gio.SettingsSchemaSource.get_default()
        if source is None:
            raise unittest.SkipTest("GSettings schema source is unavailable")
        for control in SETTING_CONTROLS:
            assert control.target is not None
            if source.lookup(control.target.schema_id, True) is None:
                raise unittest.SkipTest(f"{control.target.schema_id} is not installed")
        cls.backend = GioSettingsBackend(source)

    def test_all_registered_schemas_and_keys_introspect(self):
        for control in SETTING_CONTROLS:
            assert control.target is not None
            spec = self.backend.describe(control.target.schema_id, control.target.key)
            self.assertEqual(spec.value_type, self.backend.describe(
                control.target.schema_id, control.target.key
            ).value_type)

    def test_known_ui_choices_are_accepted_by_real_schema(self):
        choices = {
            "appearance.color_scheme": ["prefer-dark", "default", "prefer-light"],
            "appearance.accent_color": [
                "teal", "blue", "green", "yellow", "orange", "red", "pink", "purple", "slate"
            ],
            "topbar.clock_format": ["24h", "12h"],
            "windows.double_click": ["toggle-maximize", "minimize", "toggle-shade", "none"],
            "windows.focus_mode": ["click", "sloppy", "mouse"],
        }
        for control_id, values in choices.items():
            control = CONTROLS[control_id]
            assert control.target is not None
            for value in values:
                with self.subTest(control=control_id, value=value):
                    self.assertEqual(
                        self.backend.validate(
                            control.target.schema_id, control.target.key, value
                        ),
                        value,
                    )

    def test_coerce_rejects_wrong_types_and_out_of_range_values(self):
        spec = SettingSpec(
            schema_id="test",
            key="value",
            value_type="d",
            default=1.0,
            minimum=0.5,
            maximum=2.0,
        )
        self.assertEqual(coerce_value(spec, 1), 1.0)
        with self.assertRaises(InvalidSettingError):
            coerce_value(spec, float("nan"))
        with self.assertRaises(InvalidSettingError):
            coerce_value(spec, 3.0)
        bool_spec = SettingSpec("test", "flag", "b", False)
        with self.assertRaises(InvalidSettingError):
            coerce_value(bool_spec, 1)
        self.assertEqual(parse_target("schema:key"), SettingTarget("schema", "key"))
        with self.assertRaises(ValidationError):
            parse_target("invalid")

    def test_presets_have_registered_controls(self):
        for preset in list_presets():
            if preset.reset_all:
                self.assertEqual(dict(preset.settings), {})
                continue
            for control_id in preset.settings:
                self.assertIn(control_id, CONTROLS)
                self.assertIsNotNone(CONTROLS[control_id].target)


class FileAssetTests(IsolatedServiceTestCase):
    def make_source(self, files: dict[str, tuple[bytes, int]]) -> Path:
        source = self.root / "source"
        if source.exists():
            import shutil

            shutil.rmtree(source)
        source.mkdir(parents=True)
        for relative, (data, mode) in files.items():
            target = source / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            os.chmod(target, mode)
        return source

    def test_install_remove_and_revert_first_touch_asset(self):
        existing = self.paths.assets_dir / "demo-theme"
        existing.mkdir(parents=True)
        (existing / "old.txt").write_bytes(b"original")

        source = self.make_source(
            {
                "gtk-4.0/gtk.css": (b"window { color: red; }\n", 0o644),
                "bin/tool": (b"#!/bin/sh\n", 0o755),
            }
        )
        result = self.service.install_asset("demo-theme", source)
        self.assertTrue(result.changed)
        asset = self.paths.assets_dir / "demo-theme"
        self.assertEqual((asset / "gtk-4.0" / "gtk.css").read_bytes(), b"window { color: red; }\n")
        self.assertEqual(stat.S_IMODE((asset / "bin" / "tool").stat().st_mode), 0o755)
        self.assertFalse((asset / "old.txt").exists())
        self.assertEqual(
            stat.S_IMODE((asset / "gtk-4.0" / "gtk.css").stat().st_mode), 0o644
        )
        ledger = self.service.ledger.load()
        self.assertIn("file:demo-theme", ledger.resources)

        self.service.remove_asset("demo-theme")
        self.assertFalse(asset.exists())
        self.service.revert_owned()
        self.assertEqual((asset / "old.txt").read_bytes(), b"original")
        self.assertFalse((asset / "gtk-4.0").exists())
        self.assertTrue(self.service.ledger.load().is_empty())

    def test_install_creates_and_revert_removes_new_asset(self):
        source = self.make_source({"theme/index.theme": (b"[Desktop Entry]\n", 0o644)})
        self.service.install_asset("new-theme", source)
        asset = self.paths.assets_dir / "new-theme"
        self.assertTrue((asset / "theme" / "index.theme").is_file())
        self.service.revert_owned()
        self.assertFalse(asset.exists())

    def test_failed_install_restores_previous_asset_and_clears_journal(self):
        existing = self.paths.assets_dir / "demo"
        existing.mkdir(parents=True)
        (existing / "keep.txt").write_bytes(b"keep")
        source = self.make_source({"new.txt": (b"new", 0o644)})
        os.symlink("/etc/passwd", source / "link")
        with self.assertRaises(AssetError):
            self.service.install_asset("demo", source)
        self.assertEqual((existing / "keep.txt").read_bytes(), b"keep")
        self.assertFalse((existing / "new.txt").exists())
        self.assertFalse(self.paths.journal_file.exists())
        self.assertTrue(self.service.ledger.load().is_empty())

    def test_interrupted_install_is_recovered_from_journal(self):
        asset = self.paths.assets_dir / "demo"
        asset.mkdir(parents=True)
        (asset / "stale.txt").write_bytes(b"stale")
        atomic_write_json(
            self.paths.journal_file,
            {
                "version": 2,
                "operation": "install-asset",
                "resources": {
                    "file:demo": {"exists": False, "entries": []},
                },
                "ledger_changed": True,
                "old_ledger": {"version": 2, "resources": {}},
            },
        )
        self.assertTrue(self.service.recover_interrupted())
        self.assertFalse(asset.exists())
        self.assertFalse(self.paths.journal_file.exists())

    def test_invalid_asset_id_and_ledger_entry_are_rejected(self):
        with self.assertRaises(AssetError):
            self.service.install_asset("../escape", self.root)
        with self.assertRaises(AssetError):
            file_resource_id("Bad Id")
        from scent.core.errors import StorageError

        with self.assertRaises(StorageError):
            LedgerRecord.from_dict(
                {
                    "version": 2,
                    "resources": {
                        "file:demo": {
                            "exists": True,
                            "entries": [
                                {
                                    "path": "../escape",
                                    "kind": "file",
                                    "mode": 0o644,
                                    "sha256": "0" * 64,
                                }
                            ],
                        }
                    },
                }
            )

    def make_zip(self, entries: dict[str, bytes]) -> Path:
        archive = self.root / "asset.zip"
        if archive.exists():
            archive.unlink()
        with zipfile.ZipFile(archive, "w") as handle:
            for name, data in entries.items():
                handle.writestr(name, data)
        return archive

    def test_safe_extract_verifies_hash_and_extracts_files(self):
        archive = self.make_zip(
            {
                "theme/index.theme": b"theme",
                "theme/sub/file.css": b"css",
            }
        )
        digest = sha256_file(archive)
        self.assertEqual(verify_sha256(archive, digest), digest)
        dest = self.root / "extracted"
        safe_extract_zip(archive, dest, expected_sha256=digest)
        self.assertEqual((dest / "theme" / "index.theme").read_bytes(), b"theme")
        self.assertEqual((dest / "theme" / "sub" / "file.css").read_bytes(), b"css")
        with self.assertRaises(AssetError):
            verify_sha256(archive, "0" * 64)

    def test_safe_extract_rejects_bad_hashes_paths_and_links(self):
        archive = self.make_zip({"ok.txt": b"ok"})
        dest = self.root / "out"
        with self.assertRaises(AssetError):
            safe_extract_zip(archive, dest, expected_sha256="1" * 64)
        self.assertFalse(dest.exists())

        traversal = self.make_zip({"../evil.txt": b"evil"})
        with self.assertRaises(AssetError):
            safe_extract_zip(traversal, dest)
        absolute = self.make_zip({"/tmp/evil.txt": b"evil"})
        with self.assertRaises(AssetError):
            safe_extract_zip(absolute, dest)

        linked = self.root / "linked.zip"
        with zipfile.ZipFile(linked, "w") as handle:
            info = zipfile.ZipInfo("link")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            handle.writestr(info, "/etc/passwd")
        with self.assertRaises(AssetError):
            safe_extract_zip(linked, dest)

        large = self.make_zip({"big.bin": b"0123456789"})
        with self.assertRaises(AssetError):
            safe_extract_zip(large, dest, max_bytes=5)
        self.assertFalse(dest.exists())

    def test_file_snapshot_round_trip_rejects_missing_content(self):
        snapshot = FileSnapshot.from_dict(
            {
                "exists": True,
                "entries": [
                    {"path": "dir", "kind": "dir", "mode": 0o755},
                    {
                        "path": "dir/file",
                        "kind": "file",
                        "mode": 0o644,
                        "sha256": "a" * 64,
                    },
                ],
            }
        )
        self.assertEqual(FileSnapshot.from_dict(snapshot.to_dict()), snapshot)
        with self.assertRaises(AssetError):
            FileSnapshot.from_dict(
                {
                    "exists": True,
                    "entries": [
                        {"path": "bad", "kind": "link", "mode": 0o777}
                    ],
                }
            )
        with self.assertRaises(AssetError):
            FileSnapshot.from_dict({"exists": False, "entries": [{"path": "x", "kind": "dir", "mode": 0o755}]})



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


class DownloadAndArchiveTests(unittest.TestCase):
    def test_download_verifies_hash_and_leaves_no_file_on_mismatch(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            payload = b"verified payload"
            good = root / "good.bin"
            download_file(
                "https://example.test/good.bin",
                good,
                expected_sha256=_sha(payload),
                opener=_fake_opener(payload),
            )
            self.assertEqual(good.read_bytes(), payload)
            self.assertEqual(stat.S_IMODE(good.stat().st_mode), 0o600)

            bad = root / "bad.bin"
            with self.assertRaises(AssetError):
                download_file(
                    "https://example.test/bad.bin",
                    bad,
                    expected_sha256=_sha(b"other"),
                    opener=_fake_opener(payload),
                )
            self.assertFalse(bad.exists())
            self.assertEqual(list(root.glob(".bad.bin.*")), [])
            with self.assertRaises(AssetError):
                download_file(
                    "http://example.test/plain.bin",
                    root / "plain.bin",
                    expected_sha256=_sha(payload),
                    opener=_fake_opener(payload),
                )

    def test_tar_xz_extract_checks_hash_and_rejects_links(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            archive = root / "asset.tar.xz"
            _write_tar_xz(archive, {"Demo/index.theme": b"[Theme]\n"})
            dest = root / "out"
            safe_extract_tar_xz(archive, dest, expected_sha256=sha256_file(archive))
            self.assertEqual((dest / "Demo" / "index.theme").read_bytes(), b"[Theme]\n")
            with self.assertRaises(AssetError):
                safe_extract_tar_xz(
                    archive, root / "bad-hash", expected_sha256="0" * 64
                )
            self.assertFalse((root / "bad-hash").exists())

            linked = root / "linked.tar.xz"
            with tarfile.open(linked, "w:xz") as tar:
                info = tarfile.TarInfo("evil")
                info.type = tarfile.SYMTYPE
                info.linkname = "/etc/passwd"
                tar.addfile(info)
            with self.assertRaises(AssetError):
                safe_extract_tar_xz(linked, root / "linked-out")
            self.assertFalse((root / "linked-out").exists())

            internal = root / "internal.tar.xz"
            with tarfile.open(internal, "w:xz") as tar:
                data = b"theme data"
                info = tarfile.TarInfo("Theme/base.xml")
                info.size = len(data)
                info.mode = 0o644
                tar.addfile(info, io.BytesIO(data))
                link = tarfile.TarInfo("Theme/copy.xml")
                link.type = tarfile.SYMTYPE
                link.linkname = "base.xml"
                tar.addfile(link)
            out = root / "internal-out"
            safe_extract_tar_xz(internal, out)
            copied = out / "Theme" / "copy.xml"
            self.assertEqual(copied.read_bytes(), b"theme data")
            self.assertFalse(copied.is_symlink())


class AssetStoreTests(IsolatedServiceTestCase):
    def test_asset_install_activates_and_hash_failure_changes_nothing(self):
        entry, data = _test_entry()
        with mock.patch(
            "scent.core.assets.get_asset", return_value=entry
        ), mock.patch("scent.core.assets.CATALOG", (entry,)):
            assets = AssetManager(
                self.service, fetcher=_fake_fetcher(data)
            )
            self.assertFalse(assets.is_installed("test-wall"))
            result = assets.install("test-wall")
            self.assertTrue(result.changed)
            installed = self.paths.assets_dir / "test-wall" / "wall.png"
            self.assertEqual(installed.read_bytes(), data)
            self.assertEqual(
                self.service.get_value("background.picture_uri"),
                installed.resolve().as_uri(),
            )
            self.assertEqual(assets.installed_ids(), ("test-wall",))

            assets.remove("test-wall")
            self.assertFalse(installed.exists())
            self.service.revert_owned()
            self.assertFalse((self.paths.assets_dir / "test-wall").exists())

            bad = AssetManager(
                self.service, fetcher=_fake_fetcher(b"different bytes")
            )
            with self.assertRaises(AssetError):
                bad.install("test-wall")
            self.assertFalse((self.paths.assets_dir / "test-wall").exists())
            self.assertTrue(self.service.ledger.load().is_empty())

    def test_multi_file_asset_installs_verifies_and_removes(self):
        files = {
            "index.theme": b"[Sound Theme]\nName=Test\n",
            "stereo/bell.wav": b"RIFF-test-bell",
        }
        entry = AssetEntry(
            id="test-sound",
            name="Test Sound Theme",
            description="Test",
            category="sounds",
            kind="files",
            url="",
            sha256="",
            root="sounds",
            target="TestSound",
            activate={"system.sound_theme": "TestSound"},
            files=tuple(
                AssetFile(
                    path=name,
                    url=f"https://example.test/sound/{name}",
                    sha256=_sha(data),
                    size=len(data),
                )
                for name, data in files.items()
            )
            + (
                AssetFile(
                    path="alias.theme",
                    url="https://example.test/sound/index.theme",
                    sha256=_sha(files["index.theme"]),
                    size=len(files["index.theme"]),
                ),
            ),
        )

        def fetcher(url, destination, expected_sha256=None):
            relative = url.split("/sound/", 1)[1]
            target = Path(destination)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(files[relative])
            return target

        with mock.patch(
            "scent.core.assets.get_asset", return_value=entry
        ), mock.patch("scent.core.assets.CATALOG", (entry,)):
            assets = AssetManager(self.service, fetcher=fetcher)
            self.assertFalse(assets.is_installed("test-sound"))
            result = assets.install("test-sound")
            self.assertTrue(result.changed)
            installed = self.paths.sounds_dir / "TestSound"
            self.assertEqual((installed / "index.theme").read_bytes(), files["index.theme"])
            self.assertEqual(
                (installed / "stereo" / "bell.wav").read_bytes(),
                files["stereo/bell.wav"],
            )
            self.assertEqual(
                (installed / "alias.theme").read_bytes(), files["index.theme"]
            )
            self.assertEqual(
                self.service.get_value("system.sound_theme"), "TestSound"
            )
            self.assertTrue(assets.is_installed("test-sound"))

            assets.remove("test-sound")
            self.assertFalse(installed.exists())
            self.assertFalse(assets.is_installed("test-sound"))
            self.assertEqual(
                self.service.get_value("system.sound_theme"), "freedesktop"
            )

            def bad_fetcher(url, destination, expected_sha256=None):
                relative = url.split("/sound/", 1)[1]
                target = Path(destination)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"wrong" if relative.endswith("bell.wav") else files[relative])
                return target

            bad = AssetManager(self.service, fetcher=bad_fetcher)
            with self.assertRaises(AssetError):
                bad.install("test-sound")
            self.assertFalse(installed.exists())
            self.assertFalse(assets.is_installed("test-sound"))

    def test_sound_theme_asset_is_registered(self):
        entry = real_get_asset("sound-mackali")
        self.assertEqual(entry.kind, "files")
        self.assertEqual(entry.root, "sounds")
        self.assertEqual(entry.activate, {"system.sound_theme": "macKali"})
        paths = {item.path for item in entry.files}
        self.assertIn("index.theme", paths)
        self.assertIn("stereo/bell.wav", paths)

    def test_cursor_theme_asset_is_registered(self):
        entry = real_get_asset("cursors-whitesur")
        self.assertEqual(entry.kind, "files")
        self.assertEqual(entry.root, "icons")
        self.assertEqual(entry.target, "WhiteSur-cursors")
        self.assertEqual(
            entry.activate, {"appearance.cursor_theme": "WhiteSur-cursors"}
        )
        items = {item.path: item for item in entry.files}
        self.assertEqual(len(items), len(entry.files))
        self.assertIn("index.theme", items)
        self.assertIn("cursors/default", items)
        self.assertEqual(
            items["cursors/arrow"].url, items["cursors/default"].url
        )
        self.assertEqual(
            items["cursors/arrow"].sha256, items["cursors/default"].sha256
        )
        self.assertTrue(
            all(len(item.sha256) == 64 for item in entry.files)
        )
        self.assertEqual(
            entry.size, sum(item.size for item in entry.files)
        )

    def test_mactahoe_theme_assets_are_registered(self):
        dark = real_get_asset("theme-mactahoe-dark")
        light = real_get_asset("theme-mactahoe-light")
        self.assertEqual(dark.kind, "tar.xz")
        self.assertEqual(dark.root, "themes")
        self.assertEqual(dark.target, "MacTahoe-Dark")
        self.assertEqual(dark.activate, {"appearance.gtk_theme": "MacTahoe-Dark"})
        self.assertEqual(light.target, "MacTahoe-Light")
        self.assertEqual(len(dark.sha256), 64)
        self.assertEqual(len(light.sha256), 64)
        self.assertNotEqual(dark.sha256, light.sha256)
        self.assertTrue(dark.url.startswith("https://"))
        self.assertTrue(light.url.startswith("https://"))

    def test_mactahoe_cursor_assets_are_registered(self):
        for asset_id, target in (
            ("cursors-mactahoe", "MacTahoe-cursors"),
            ("cursors-mactahoe-dark", "MacTahoe-dark-cursors"),
        ):
            entry = real_get_asset(asset_id)
            self.assertEqual(entry.kind, "files")
            self.assertEqual(entry.root, "icons")
            self.assertEqual(entry.target, target)
            self.assertEqual(
                entry.activate, {"appearance.cursor_theme": target}
            )
            items = {item.path: item for item in entry.files}
            self.assertEqual(len(items), len(entry.files))
            self.assertIn("index.theme", items)
            self.assertIn("cursors/default", items)
            self.assertTrue(
                all(len(item.sha256) == 64 for item in entry.files)
            )
            self.assertEqual(
                entry.size, sum(item.size for item in entry.files)
            )

    def test_asset_catalog_ids_and_urls_are_unique(self):
        from scent.core.catalog import CATALOG

        ids = [entry.id for entry in CATALOG]
        self.assertEqual(len(ids), len(set(ids)))
        for entry in CATALOG:
            if entry.kind == "files":
                self.assertTrue(entry.files)
                for item in entry.files:
                    self.assertTrue(item.url.startswith("https://"))
            else:
                self.assertTrue(entry.url.startswith("https://"))
                self.assertEqual(len(entry.sha256), 64)

    def test_extension_asset_on_off_reverts_only_itself(self):
        entry, data = _test_entry()
        extension = Extension(
            id="test-ext",
            name="Test Extension",
            description="Test",
            icon="test",
            kind="asset",
            asset_id="test-wall",
        )
        before_uri = self.service.get_value("background.picture_uri")
        with mock.patch(
            "scent.core.assets.get_asset", return_value=entry
        ), mock.patch("scent.core.assets.CATALOG", (entry,)), mock.patch(
            "scent.core.extensions.get_extension", return_value=extension
        ):
            assets = AssetManager(
                self.service, fetcher=_fake_fetcher(data)
            )
            extensions = ExtensionManager(self.service, assets)
            self.service.set_value("appearance.animations", False)
            extensions.set_enabled("test-ext", True)
            self.assertTrue(extensions.is_enabled("test-ext"))
            self.assertEqual(
                self.service.get_value("background.picture_uri"),
                (self.paths.assets_dir / "test-wall" / "wall.png")
                .resolve()
                .as_uri(),
            )
            extensions.set_enabled("test-ext", False)
            self.assertFalse(extensions.is_enabled("test-ext"))
            self.assertEqual(
                self.service.get_value("background.picture_uri"), before_uri
            )
            self.assertFalse(
                (self.paths.assets_dir / "test-wall").exists()
            )
            self.assertFalse(self.service.get_value("appearance.animations"))

    def test_traffic_lights_extension_round_trip(self):
        manager = ExtensionManager(self.service, AssetManager(self.service))
        self.assertFalse(manager.is_enabled("traffic-lights"))
        manager.set_enabled("traffic-lights", True)
        self.assertTrue(self.service.get_css_values()["appearance.traffic_lights"])
        self.assertIn("traffic_lights", CSS_SNIPPETS)
        manager.set_enabled("traffic-lights", False)
        self.assertFalse(self.service.get_css_values()["appearance.traffic_lights"])


class SearchEngineTests(unittest.TestCase):
    def setUp(self):
        self.index = SearchIndex()
        self.index.add(
            "island",
            "Dynamic Island",
            page="Dynamic Island",
            group="Dynamic Island",
            keywords=("notch", "pill", "status"),
        )
        self.index.add(
            "widgets",
            "Desktop Widgets",
            page="Widgets",
            group="Desktop Widgets",
            keywords=("clock", "weather", "calendar"),
        )
        self.index.add(
            "glass",
            "Glass notifications",
            page="Menu Bar",
            group="Control Center",
            keywords=("blur", "banner", "popup"),
        )
        self.index.add(
            "traffic",
            "Traffic lights",
            page="Appearance",
            group="Look",
            keywords=("window buttons", "red yellow green"),
        )
        self.index.add(
            "dock",
            "Magnify on hover",
            page="Dock",
            group="Dock",
            keywords=("zoom", "scale", "glidedock"),
        )
        self.index.add(
            "keyboard",
            "Super as Command",
            page="Keyboard",
            group="Keyboard Shortcuts",
            keywords=("cmd", "command", "keyd"),
        )
        self.index.add(
            "general",
            "macKali",
            page="General",
            group="macKali",
            keywords=("pause", "disable", "turn off", "toggle"),
        )

    def test_tokenize(self):
        self.assertEqual(tokenize("Focus Mode"), ["focus", "mode"])
        self.assertEqual(tokenize("  pads-on-tap  "), ["pads", "on", "tap"])
        self.assertEqual(tokenize("!!!"), [])

    def test_exact_and_prefix_ranking(self):
        hits = self.index.search("isl")
        self.assertTrue(hits)
        self.assertEqual(hits[0].title, "Dynamic Island")

    def test_multi_token_ranks_best_match_first(self):
        hits = self.index.search("glass notif")
        self.assertTrue(hits)
        self.assertEqual(hits[0].title, "Glass notifications")

    def test_damerau_levenshtein(self):
        self.assertEqual(damerau_levenshtein("islnad", "island"), 1)
        self.assertEqual(damerau_levenshtein("widgte", "widget"), 1)
        self.assertEqual(damerau_levenshtein("", "abc"), 3)
        self.assertEqual(damerau_levenshtein("abc", ""), 3)
        self.assertTrue(is_subsequence("dck", "dock"))
        self.assertFalse(is_subsequence("dkc", "dock"))

    def test_typo_tolerance(self):
        self.assertEqual(self.index.search("islnad")[0].title, "Dynamic Island")
        self.assertEqual(self.index.search("widgte")[0].title, "Desktop Widgets")
        self.assertEqual(self.index.search("traffc")[0].title, "Traffic lights")
        self.assertEqual(self.index.search("keyborad")[0].title, "Super as Command")

    def test_alias_and_subsequence(self):
        self.assertEqual(self.index.search("pause")[0].title, "macKali")
        self.assertEqual(self.index.search("cmd")[0].title, "Super as Command")
        self.assertTrue(any(hit.title == "Magnify on hover" for hit in self.index.search("dck")))
        self.assertEqual(self.index.search("   "), [])

    def test_unknown_query_returns_nothing(self):
        self.assertEqual(self.index.search("zzzzqqqq"), [])


class PauseResumeTests(IsolatedServiceTestCase):
    def test_pause_reverts_all_and_resume_reapplies_without_losing_ledger(self):
        entry, data = _test_entry()
        with mock.patch(
            "scent.core.assets.get_asset", return_value=entry
        ), mock.patch("scent.core.assets.CATALOG", (entry,)):
            assets = AssetManager(
                self.service, fetcher=_fake_fetcher(data)
            )
            self.service.set_value("appearance.animations", False)
            self.service.set_value("appearance.traffic_lights", True)
            assets.install("test-wall")
            ledger_before = self.service.ledger.load().resources

            self.service.pause()
            self.assertTrue(self.service.is_paused())
            self.assertTrue(self.service.get_value("appearance.animations"))
            self.assertFalse(
                self.service.get_css_values()["appearance.traffic_lights"]
            )
            self.assertFalse(
                (self.paths.assets_dir / "test-wall").exists()
            )
            self.assertEqual(self.service.ledger.load().resources, ledger_before)
            with self.assertRaises(ScentPausedError):
                self.service.set_value("appearance.animations", False)

            self.service.resume()
            self.assertFalse(self.service.is_paused())
            self.assertFalse(self.service.get_value("appearance.animations"))
            self.assertTrue(
                self.service.get_css_values()["appearance.traffic_lights"]
            )
            self.assertTrue(
                (self.paths.assets_dir / "test-wall" / "wall.png").is_file()
            )

            self.service.revert_owned()
            self.assertTrue(self.service.get_value("appearance.animations"))
            self.assertFalse(
                (self.paths.assets_dir / "test-wall").exists()
            )


class ProfileV4Tests(IsolatedServiceTestCase):
    def test_profile_v4_saves_assets_and_extensions_and_restores_them(self):
        entry, data = _test_entry()

        def fake_get_asset(asset_id):
            if asset_id == entry.id:
                return entry
            return real_get_asset(asset_id)

        with mock.patch(
            "scent.core.assets.get_asset", side_effect=fake_get_asset
        ), mock.patch("scent.core.assets.CATALOG", (entry,)):
            assets = AssetManager(
                self.service, fetcher=_fake_fetcher(data)
            )
            extensions = ExtensionManager(self.service, assets)
            manager = ProfileManager(
                self.service,
                self.paths.profiles_dir,
                assets=assets,
                extensions=extensions,
            )
            extensions.set_enabled("traffic-lights", True)
            assets.install("test-wall")
            saved = manager.save_profile("Full", "with assets")
            data_doc = json.loads(saved.path.read_text(encoding="utf-8"))
            self.assertEqual(data_doc["version"], 4)
            self.assertIn("test-wall", data_doc["assets"])
            self.assertIn("traffic-lights", data_doc["extensions"])

            extensions.set_enabled("traffic-lights", False)
            assets.remove("test-wall")
            loaded = manager.load_profile(saved.path)
            self.assertEqual(loaded.assets, ("test-wall",))
            self.assertEqual(loaded.extensions, ("traffic-lights",))
            manager.apply_profile(loaded)
            self.assertTrue(extensions.is_enabled("traffic-lights"))
            self.assertTrue(assets.is_installed("test-wall"))

    def test_profile_v3_still_loads_and_saves_as_v4(self):
        manager = ProfileManager(self.service, self.paths.profiles_dir)
        self.paths.profiles_dir.mkdir(parents=True, exist_ok=True)
        v3 = self.paths.profiles_dir / "legacy.scent"
        v3.write_text(
            json.dumps(
                {
                    "format": PROFILE_FORMAT,
                    "version": 3,
                    "name": "Legacy",
                    "values": {"appearance.animations": False},
                    "assets": [],
                }
            ),
            encoding="utf-8",
        )
        loaded = manager.load_profile(v3)
        self.assertEqual(loaded.extensions, ())
        self.assertEqual(loaded.values["appearance.animations"], False)
        saved = manager.save_profile("Legacy", overwrite=True)
        saved_doc = json.loads(saved.path.read_text(encoding="utf-8"))
        self.assertEqual(saved_doc["version"], PROFILE_VERSION)
        self.assertEqual(PROFILE_VERSION, 4)


class UpdateTests(unittest.TestCase):
    def test_version_compare_and_manual_check(self):
        self.assertEqual(parse_version("v1.2.3"), (1, 2, 3))
        self.assertTrue(is_newer("1.10.0", "1.9.0"))
        self.assertFalse(is_newer("0.1.0", "0.1.0"))
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            env = {
                "HOME": str(root / "home"),
                "SCENT_GTK4_CSS_PATH": str(root / "gtk.css"),
                "SCENT_PROFILES_DIR": str(root / "profiles"),
            }
            with mock.patch.dict(os.environ, env, clear=True):
                paths = AppPaths.from_environment()
            manifest = json.dumps(
                {"version": "1.2.0", "url": "https://example.test/scent"}
            ).encode("utf-8")
            checker = UpdateChecker(
                paths,
                current_version="1.0.0",
                manifest_url="https://example.test/update.json",
                opener=_fake_opener(manifest),
            )
            info = checker.check()
            self.assertTrue(info.newer)
            self.assertEqual(info.latest, "1.2.0")
            self.assertFalse(checker.notify_enabled())
            checker.set_notify_enabled(True)
            self.assertTrue(checker.notify_enabled())

            broken = UpdateChecker(
                paths,
                current_version="1.0.0",
                manifest_url="https://example.test/update.json",
                opener=_fake_opener(b"not json"),
            )
            with self.assertRaises(AssetError):
                broken.check()


class ExtensionReplacementTests(unittest.TestCase):
    def test_caffeine_and_lock_screen_controls_are_registered(self):
        expected = {
            "system.idle_dim",
            "system.sleep_ac_timeout",
            "system.sleep_battery_timeout",
            "system.sleep_ac_type",
            "system.sleep_battery_type",
            "background.screen_blank",
            "background.screen_blank_delay",
            "background.lock_picture_uri",
            "background.lock_picture_options",
            "background.lock_picture_opacity",
            "background.lock_show_full_name",
            "system.always_show_log_out",
            "windows.auto_maximize",
            "windows.draggable_border_width",
            "appearance.translucent_windows",
        }
        for control_id in expected:
            self.assertIn(control_id, CONTROLS)
        self.assertTrue(CONTROLS["appearance.translucent_windows"].is_css)

    def test_monitor_collects_live_stats(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            proc = root / "proc"
            sys_dir = root / "sys"
            (proc / "net").mkdir(parents=True)
            (proc / "stat").write_text(
                "cpu  100 0 100 800 0 0 0 0 0 0\n",
                encoding="utf-8",
            )
            (proc / "meminfo").write_text(
                "MemTotal: 1000 kB\nMemAvailable: 400 kB\n",
                encoding="utf-8",
            )
            (proc / "net" / "dev").write_text(
                "Inter-| Receive | Transmit\n"
                " face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n"
                "  lo: 999 0 0 0 0 0 0 0 999 0 0 0 0 0 0 0\n"
                " eth0: 1000 0 0 0 0 0 0 0 2000 0 0 0 0 0 0 0\n",
                encoding="utf-8",
            )
            thermal = sys_dir / "class" / "thermal" / "thermal_zone0"
            thermal.mkdir(parents=True)
            (thermal / "temp").write_text("45000\n", encoding="utf-8")
            battery = sys_dir / "class" / "power_supply" / "BAT0"
            battery.mkdir(parents=True)
            (battery / "capacity").write_text("75\n", encoding="utf-8")
            (battery / "status").write_text("Discharging\n", encoding="utf-8")

            stats, snapshot = collect_monitor(
                proc_root=proc, sys_root=sys_dir, storage_path=str(root)
            )
            self.assertEqual(round(stats.cpu_percent or 0), 20)
            self.assertEqual(stats.memory_used, 600 * 1024)
            self.assertEqual(stats.memory_total, 1000 * 1024)
            self.assertEqual(stats.temperature_c, 45.0)
            self.assertEqual(stats.battery_percent, 75)
            self.assertEqual(stats.battery_status, "Discharging")
            self.assertIsNotNone(stats.storage_total)
            self.assertEqual(snapshot.network_rx_bytes, 1000)

            (proc / "stat").write_text(
                "cpu  150 0 150 900 0 0 0 0 0 0\n", encoding="utf-8"
            )
            (proc / "net" / "dev").write_text(
                "Inter-| Receive | Transmit\n"
                " face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n"
                " eth0: 3000 0 0 0 0 0 0 0 4000 0 0 0 0 0 0 0\n",
                encoding="utf-8",
            )
            stats2, _snapshot2 = collect_monitor(
                snapshot, proc_root=proc, sys_root=sys_dir, storage_path=str(root)
            )
            self.assertEqual(round(stats2.cpu_percent or 0), 50)
            self.assertEqual(format_bytes(600 * 1024), "600.0 KB")

    def test_slideshow_enable_advance_and_disable_restores_wallpaper(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            env = {
                "HOME": str(root / "home"),
                "SCENT_GTK4_CSS_PATH": str(root / "gtk.css"),
                "SCENT_PROFILES_DIR": str(root / "profiles"),
                "XDG_CONFIG_HOME": str(root / "config"),
                "XDG_DATA_HOME": str(root / "data"),
                "XDG_STATE_HOME": str(root / "state"),
            }
            with mock.patch.dict(os.environ, env, clear=True):
                paths = AppPaths.from_environment()
            folder = root / "walls"
            folder.mkdir()
            (folder / "a.jpg").write_bytes(b"a")
            (folder / "b.png").write_bytes(b"b")
            runner_calls: list[tuple[str, ...]] = []
            applied: list[str] = []
            manager = SlideshowManager(
                paths,
                runner=lambda args: runner_calls.append(tuple(args)) or True,
                apply_uri=applied.append,
            )
            with mock.patch(
                "scent.core.slideshow._current_background_uris",
                return_value=("file:///old.jpg", "file:///old-dark.jpg"),
            ):
                manager.enable(str(folder), 15)
            self.assertTrue(manager.is_enabled())
            self.assertTrue((paths.systemd_user_dir / "scent-wallpaper.timer").exists())
            self.assertIn("15min", (paths.systemd_user_dir / "scent-wallpaper.timer").read_text())
            self.assertTrue(any("enable" in call for call in runner_calls))
            self.assertEqual(len(applied), 1)
            self.assertTrue(applied[0].endswith(("a.jpg", "b.png")))

            chosen = pick_next(folder, current_name="a.jpg")
            self.assertIsNotNone(chosen)
            self.assertEqual(chosen.name, "b.png")
            self.assertEqual(len([p for p in folder.iterdir() if p.suffix in {".jpg", ".png"}]), 2)

            config = manager.load()
            self.assertEqual(config.previous_picture_uri, "file:///old.jpg")
            self.assertEqual(config.interval_minutes, 15)

            manager.disable()
            self.assertFalse(manager.is_enabled())
            self.assertFalse((paths.systemd_user_dir / "scent-wallpaper.timer").exists())
            self.assertFalse((paths.systemd_user_dir / "scent-wallpaper.service").exists())
            self.assertEqual(applied[-1], "file:///old.jpg")

            with self.assertRaises(ValidationError):
                manager.enable(str(root / "missing"), 10)


if __name__ == "__main__":
    unittest.main()
