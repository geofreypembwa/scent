"""Settings, CSS, layout, coercion, paths, and search tests."""

from tests.support import *  # noqa: F401,F403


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
                control = CONTROLS[control_id]
                self.assertTrue(control.target is not None or control.is_css)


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
