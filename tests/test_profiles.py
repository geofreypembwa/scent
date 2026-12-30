"""Profile save, restore, migration, and import/export tests."""

from tests.support import *  # noqa: F401,F403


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


class ProfileV4Tests(IsolatedServiceTestCase):
    def test_profile_v4_saves_assets_and_extensions_and_restores_them(self):
        entry, data = _test_entry()

        def fake_get_asset(asset_id):
            if asset_id == entry.id:
                return entry
            return real_get_asset(asset_id)

        with mock.patch(
            "scent.core.assets.manager.get_asset", side_effect=fake_get_asset
        ), mock.patch("scent.core.assets.manager.CATALOG", (entry,)):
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
