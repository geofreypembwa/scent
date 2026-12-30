"""Updates, extension replacement diagnostics, and compatibility report tests."""

from tests.support import *  # noqa: F401,F403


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
                "scent.core.integrations.slideshow._current_background_uris",
                return_value=("file:///old.jpg", "file:///old-dark.jpg"),
            ):
                manager.enable(str(folder), 15)
            self.assertTrue(manager.is_enabled())
            self.assertTrue((paths.systemd_user_dir / "scent-wallpaper.timer").exists())
            self.assertIn("15min", (paths.systemd_user_dir / "scent-wallpaper.timer").read_text())
            service_text = (paths.systemd_user_dir / "scent-wallpaper.service").read_text()
            self.assertIn("-m scent.core.integrations.slideshow --next", service_text)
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


class DiagnosticsTests(IsolatedServiceTestCase):
    def test_report_is_read_only_and_lists_unavailable_controls(self):
        _backend, service = self.service_with(unavailable=("appearance.accent_color",))
        report = collect_report(
            service,
            version_func=lambda: "51.2",
            extension_ids_func=lambda: ["caffeine@patapon.info", "gone@example.com"],
            installed_func=lambda ext_id: ext_id == "caffeine@patapon.info",
        )
        self.assertEqual(report.gnome_version, "51.2")
        self.assertEqual(report.total_controls, len(CONTROLS))
        self.assertEqual(report.available_controls, len(CONTROLS) - 1)
        self.assertEqual(
            [entry.id for entry in report.unavailable],
            ["appearance.accent_color"],
        )
        self.assertTrue(report.unavailable[0].reason)
        self.assertFalse(service.has_owned_changes())

        by_id = {entry.id: entry for entry in report.extensions}
        self.assertEqual(set(by_id), {"caffeine@patapon.info", "gone@example.com"})
        self.assertTrue(by_id["caffeine@patapon.info"].installed)
        self.assertEqual(by_id["caffeine@patapon.info"].kind, "conflict")
        self.assertFalse(by_id["gone@example.com"].installed)
        self.assertEqual(by_id["gone@example.com"].kind, "stale")
        self.assertTrue(by_id["gone@example.com"].note)
        self.assertTrue(report.shell_only)
        self.assertEqual(report.shell_only, SHELL_ONLY_FEATURES)
        self.assertIn("sudo dnf install", FEDORA_INSTALL_COMMAND)

    def test_report_reports_extension_read_error(self):
        def _broken():
            raise RuntimeError("schema unavailable")

        report = collect_report(
            self.service,
            version_func=_broken,
            extension_ids_func=_broken,
            installed_func=lambda _ext_id: False,
        )
        self.assertEqual(report.gnome_version, "Unknown")
        self.assertIn("schema unavailable", report.extensions_error or "")
        self.assertEqual(report.extensions, ())
        self.assertTrue(all(name for name, _version in report.libraries))

    def test_extension_install_check_uses_metadata_file(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            good = root / "caffeine@patapon.info"
            good.mkdir()
            (good / "metadata.json").write_text("{\"uuid\": \"caffeine\"}")
            missing = root / "gone@example.com"
            missing.mkdir()
            self.assertTrue(
                is_extension_installed("caffeine@patapon.info", search_dirs=[root])
            )
            self.assertFalse(
                is_extension_installed("gone@example.com", search_dirs=[root])
            )
            self.assertFalse(
                is_extension_installed("../bad", search_dirs=[root])
            )

        unknown = describe_extension("other@example.com", installed=True)
        self.assertEqual(unknown.kind, "info")
        self.assertIn("does not replace", unknown.note)
