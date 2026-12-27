"""Isolated tests for Scent's core modules."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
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
from scent.core.errors import (
    CssError,
    CssMarkerError,
    InvalidSettingError,
    LayoutError,
    RecoveryError,
    SettingWriteError,
    TransactionError,
    UnknownControlError,
    ValidationError,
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
from scent.core.ledger import parse_target
from scent.core.paths import AppPaths
from scent.core.profiles import PROFILE_FORMAT, PROFILE_VERSION, ProfileManager
from scent.core.registry import (
    CONTROLS,
    CSS_CONTROLS,
    CSS_SNIPPETS,
    SETTING_CONTROLS,
    list_presets,
)
from scent.core.service import ControlService
from scent.core.storage import atomic_write_json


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
    specs: dict[str, SettingSpec] = {}
    for control_id, (value_type, default, choices) in definitions.items():
        control = CONTROLS[control_id]
        assert control.target is not None
        minimum = None
        maximum = None
        if control_id == "appearance.text_scale":
            minimum, maximum = 0.5, 3.0
        elif control_id == "system.pointer_speed":
            minimum, maximum = -1.0, 1.0
        specs[target_id(control_id)] = SettingSpec(
            schema_id=control.target.schema_id,
            key=control.target.key,
            value_type=value_type,
            default=default,
            choices=choices,
            minimum=minimum,
            maximum=maximum,
        )
    return specs


class FakeBackend(SettingsBackend):
    def __init__(self):
        self.specs = default_specs()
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
        return self.specs[self._id(schema_id, key)]

    def get(self, schema_id: str, key: str):
        return self.values[self._id(schema_id, key)]

    def set(self, schema_id: str, key: str, value) -> None:
        identifier = self._id(schema_id, key)
        normalized = self.validate(schema_id, key, value)
        if identifier in self.fail_set_always or normalized in self.fail_set_values[identifier]:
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
            set(document["settings"]), {control.id for control in SETTING_CONTROLS}
        )
        self.assertEqual(
            set(document["css"]), {control.id for control in CSS_CONTROLS}
        )
        self.assertTrue(document["css"]["appearance.rounded_corners"])
        self.assertEqual(document["settings"]["appearance.color_scheme"], "prefer-light")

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
            "settings": {},
            "css": {},
        }
        bad_documents = [
            {**base, "format": "brisk-profile"},
            {**base, "version": 1},
            {**base, "name": ""},
            {**base, "settings": {"appearance.unknown": True}},
            {**base, "settings": {"appearance.rounded_corners": True}},
            {**base, "css": {"appearance.rounded_corners": "yes"}},
            {**base, "settings": {"appearance.text_scale": "large"}},
            {**base, "settings": {"windows.button_layout": 12}},
            {**base, "settings": []},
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
                "settings": {
                    "appearance.color_scheme": "default",
                    "appearance.accent_color": "not-a-color",
                },
                "css": {"appearance.rounded_corners": True},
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


if __name__ == "__main__":
    unittest.main()
