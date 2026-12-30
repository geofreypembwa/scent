"""Transaction service and pause/resume tests."""

from tests.support import *  # noqa: F401,F403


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

    def test_gtk3_traffic_lights_use_their_own_stylesheet(self):
        original_css = "@import 'colors.css';\n"
        self.paths.gtk3_css_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.gtk3_css_file.write_text(original_css, encoding="utf-8")

        self.service.set_value("appearance.traffic_lights_gtk3", True)
        self.assertFalse(self.paths.css_file.exists())
        gtk3_text = self.paths.gtk3_css_file.read_text(encoding="utf-8")
        self.assertIn("traffic_lights_gtk3", gtk3_text)
        self.assertTrue(
            self.service.get_css_values()["appearance.traffic_lights_gtk3"]
        )
        self.assertTrue(self.paths.gtk3_css_backup_file.exists())

        self.service.set_value("appearance.traffic_lights_gtk3", False)
        self.assertEqual(
            self.paths.gtk3_css_file.read_text(encoding="utf-8"), original_css
        )
        self.assertFalse(
            self.service.get_css_values()["appearance.traffic_lights_gtk3"]
        )

    def test_gtk3_css_is_reverted_with_owned_changes(self):
        original_css = "@import 'colors.css';\n"
        self.paths.gtk3_css_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.gtk3_css_file.write_text(original_css, encoding="utf-8")
        self.service.set_value("appearance.traffic_lights_gtk3", True)
        self.service.revert_owned()
        self.assertEqual(
            self.paths.gtk3_css_file.read_text(encoding="utf-8"), original_css
        )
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

    def test_mackali_preset_applies_assets_shell_and_terminal(self):
        from scent.core.workflows.presets import PresetApplier
        from scent.core.settings.registry import PRESETS

        preset = PRESETS["macos"]
        self.assertEqual(preset.name, "macKali")
        self.assertIn("wallpaper-alpine-meadow", preset.assets)
        self.assertEqual(preset.shell_addons, ("monitor",))
        self.assertTrue(preset.terminal_profile)

        class FakeAssets:
            def __init__(self):
                self.installed = []

            def is_installed(self, _asset_id):
                return False

            def install(self, asset_id):
                self.installed.append(asset_id)
                from scent.core.transactions.service import TransactionResult

                return TransactionResult()

        class FakeShell:
            def __init__(self):
                self.enabled = []
                self.allowed = True

            def user_extensions_allowed(self):
                return self.allowed

            def set_user_extensions_allowed(self, allowed):
                self.allowed = allowed

            def is_active(self, _addon_id):
                return False

            def enable(self, addon_id):
                self.enabled.append(addon_id)

            def disable(self, addon_id):
                self.enabled.remove(addon_id)

        class FakeTerminal:
            def __init__(self):
                self.enabled = False

            def is_enabled(self):
                return self.enabled

            def set_enabled(self, enabled):
                self.enabled = enabled

        assets = FakeAssets()
        shell = FakeShell()
        terminal = FakeTerminal()
        result = PresetApplier(
            self.service,
            assets=assets,
            shell_manager=shell,
            terminal=terminal,
        ).apply("macos")

        self.assertEqual(assets.installed, list(preset.assets))
        self.assertEqual(shell.enabled, ["monitor"])
        self.assertTrue(terminal.enabled)
        config = load_config(self.paths.shell_config_file)
        self.assertTrue(config.menu_bar)
        self.assertTrue(config.dynamic_island)
        self.assertTrue(config.desktop_widgets)
        self.assertTrue(config.dock)
        self.assertTrue(config.control_center)
        self.assertTrue(config.spotlight)
        self.assertTrue(config.magic_lamp)
        self.assertTrue(config.wobbly_windows)
        self.assertTrue(config.desktop_cube)
        self.assertEqual(
            config.world_clocks,
            "America/Los_Angeles,Asia/Tokyo,Australia/Sydney,Europe/Paris",
        )
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "color-scheme"), "prefer-dark"
        )
        self.assertTrue(result.changed_controls)
        self.assertEqual(result.skipped_controls, ())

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

    def test_preset_applier_skips_expected_errors_and_rolls_back_unexpected(self):
        from scent.core.workflows.presets import PresetApplier
        from scent.core.settings.registry import PRESETS

        class OfflineAssets:
            def is_installed(self, _asset_id):
                return False

            def install(self, _asset_id):
                raise AssetError("catalog unavailable")

        class WorkingShell:
            def __init__(self):
                self.enabled = []
                self.allowed = True

            def user_extensions_allowed(self):
                return self.allowed

            def set_user_extensions_allowed(self, allowed):
                self.allowed = allowed

            def is_active(self, addon_id):
                return addon_id in self.enabled

            def enable(self, addon_id):
                self.enabled.append(addon_id)

            def disable(self, addon_id):
                self.enabled.remove(addon_id)

        class OfflineTerminal:
            def is_enabled(self):
                return False

            def set_enabled(self, _enabled):
                raise ScentError("terminal unavailable")

        result = PresetApplier(
            self.service,
            assets=OfflineAssets(),
            shell_manager=WorkingShell(),
            terminal=OfflineTerminal(),
        ).apply("macos")
        self.assertIn("terminal-profile", result.skipped_controls)
        for asset_id in PRESETS["macos"].assets:
            self.assertIn(asset_id, result.skipped_controls)
        self.assertTrue(result.changed_controls)

        class TrackedAssets:
            def __init__(self):
                self.installed = []

            def is_installed(self, asset_id):
                return asset_id in self.installed

            def install(self, asset_id):
                self.installed.append(asset_id)
                return TransactionResult()

            def remove(self, asset_id):
                self.installed.remove(asset_id)
                return TransactionResult()

        class BrokenShell:
            def user_extensions_allowed(self):
                raise RuntimeError("unexpected shell failure")

        assets = TrackedAssets()
        before_layout = self.service.get_value("windows.button_layout")
        before_shell = self.paths.shell_config_file.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "unexpected shell failure"):
            PresetApplier(
                self.service,
                assets=assets,
                shell_manager=BrokenShell(),
            ).apply("macos")
        self.assertEqual(assets.installed, [])
        self.assertEqual(
            self.service.get_value("windows.button_layout"), before_layout
        )
        self.assertEqual(self.paths.shell_config_file.read_bytes(), before_shell)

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


class PauseResumeTests(IsolatedServiceTestCase):
    def test_pause_reverts_all_and_resume_reapplies_without_losing_ledger(self):
        entry, data = _test_entry()
        with mock.patch(
            "scent.core.assets.manager.get_asset", return_value=entry
        ), mock.patch("scent.core.assets.manager.CATALOG", (entry,)):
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
