"""Verified asset download, archive, install, and local import tests."""

from tests.support import *  # noqa: F401,F403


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
            "scent.core.assets.manager.get_asset", return_value=entry
        ), mock.patch("scent.core.assets.manager.CATALOG", (entry,)):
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
            "scent.core.assets.manager.get_asset", return_value=entry
        ), mock.patch("scent.core.assets.manager.CATALOG", (entry,)):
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
        from scent.core.assets.catalog import CATALOG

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
            "scent.core.assets.manager.get_asset", return_value=entry
        ), mock.patch("scent.core.assets.manager.CATALOG", (entry,)), mock.patch(
            "scent.core.assets.extensions.get_extension", return_value=extension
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


class LocalAppleTests(IsolatedServiceTestCase):
    def setUp(self):
        super().setUp()
        self.apple = self.root / "apple"
        (self.apple / "fonts").mkdir(parents=True)
        (self.apple / "fonts" / "SF-Pro-Text-Regular.otf").write_bytes(b"font")
        (self.apple / "icons" / "goldengate").mkdir(parents=True)
        (self.apple / "icons" / "goldengate" / "Finder.png").write_bytes(b"png")
        (self.apple / "icons" / "goldengate" / "Terminal.png").write_bytes(b"png")
        (self.apple / "sounds").mkdir(parents=True)
        (self.apple / "sounds" / "Tink.wav").write_bytes(b"wav")
        (self.apple / "wallpapers").mkdir(parents=True)
        (self.apple / "wallpapers" / "tahoe-claro.jpg").write_bytes(b"light")
        (self.apple / "wallpapers" / "tahoe-escuro.jpg").write_bytes(b"dark")
        self.manager = LocalAppleManager(self.service)
        self.manager.set_folder(self.apple)

    def test_lists_local_items(self):
        ids = {item.id for item in self.manager.available_items()}
        self.assertEqual(
            ids,
            {
                "local-apple-fonts",
                "local-apple-icons",
                "local-apple-sounds",
                "local-apple-wall-tahoe-claro",
                "local-apple-wall-tahoe-escuro",
            },
        )
        self.assertFalse(self.manager.is_installed("local-apple-fonts"))
        missing = LocalAppleManager(self.service)
        missing.set_folder(self.root / "no-apple-here")
        self.assertEqual(missing.available_items(), [])

    def test_enable_disable_fonts_icons_sounds(self):
        fonts = "local-apple-fonts"
        self.manager.set_enabled(fonts, True)
        self.assertTrue(self.manager.is_installed(fonts))
        self.assertTrue(
            (
                self.paths.fonts_dir
                / "apple"
                / "SF-Pro-Text-Regular.otf"
            ).is_file()
        )
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "font-name"),
            "SF Pro Text 11",
        )
        self.manager.set_enabled(fonts, False)
        self.assertFalse(self.manager.is_installed(fonts))
        self.assertNotEqual(
            self.backend.get(SCHEMA_INTERFACE, "font-name"),
            "SF Pro Text 11",
        )

        icons = "local-apple-icons"
        self.manager.set_enabled(icons, True)
        target = self.paths.icons_dir / "AppleLocal"
        self.assertTrue((target / "index.theme").is_file())
        self.assertTrue(
            (target / "512x512" / "apps" / "org.gnome.Nautilus.png").is_file()
        )
        self.assertEqual(
            self.backend.get(SCHEMA_INTERFACE, "icon-theme"), "AppleLocal"
        )
        self.manager.set_enabled(icons, False)
        self.assertFalse(target.exists())
        self.assertNotEqual(
            self.backend.get(SCHEMA_INTERFACE, "icon-theme"), "AppleLocal"
        )

        sounds = "local-apple-sounds"
        self.manager.set_enabled(sounds, True)
        sound_target = self.paths.sounds_dir / "AppleLocal"
        self.assertTrue((sound_target / "index.theme").is_file())
        self.assertTrue(
            (sound_target / "stereo" / "bell.wav").is_file()
        )
        self.assertEqual(
            self.backend.get("org.gnome.desktop.sound", "theme-name"),
            "AppleLocal",
        )
        self.manager.set_enabled(sounds, False)
        self.assertFalse(sound_target.exists())

    def test_wallpaper_switches_are_independent(self):
        light = "local-apple-wall-tahoe-claro"
        dark = "local-apple-wall-tahoe-escuro"
        self.manager.set_enabled(light, True)
        light_uri = self.backend.get(
            "org.gnome.desktop.background", "picture-uri"
        )
        self.assertIn("tahoe-claro.jpg", light_uri)
        self.assertTrue(self.manager.is_installed(light))
        self.assertFalse(self.manager.is_installed(dark))

        self.manager.set_enabled(dark, True)
        dark_values = self.service.get_css_values()
        self.assertEqual(dark_values, self.service.get_css_values())
        self.assertEqual(
            self.backend.get(
                "org.gnome.desktop.background", "picture-uri-dark"
            ).find("tahoe-escuro.jpg") >= 0,
            True,
        )
        self.manager.set_enabled(light, False)
        self.assertNotIn(
            "tahoe-claro.jpg",
            self.backend.get("org.gnome.desktop.background", "picture-uri"),
        )
        self.assertTrue(self.manager.is_installed(dark))
        self.manager.set_enabled(dark, False)
        self.assertFalse(self.manager.is_installed(dark))
