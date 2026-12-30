"""GNOME Shell add-on, helper, and effect integration tests."""

from tests.support import *  # noqa: F401,F403


class ShellAddonTests(IsolatedServiceTestCase):
    def make_manager(self, settings, calls, active=False):
        return ShellAddonManager(
            self.paths,
            shell_settings=settings,
            runner=lambda args: calls.append(tuple(args)) or True,
            active_check=lambda: active,
        )

    def test_addons_are_known(self):
        self.assertEqual(
            {addon.id for addon in SHELL_ADDONS}, {"monitor", "clipboard"}
        )
        monitor = get_addon("monitor")
        self.assertEqual(monitor.uuid, "scent-monitor@brisk.desktop")
        source = (
            Path(__file__).resolve().parents[1]
            / "scent"
            / "data"
            / "extensions"
            / monitor.uuid
        )
        self.assertTrue((source / "metadata.json").is_file())
        self.assertTrue((source / "extension.js").is_file())
        for addon in SHELL_ADDONS:
            folder = source.parent / addon.uuid
            metadata = json.loads(
                (folder / "metadata.json").read_text(encoding="utf-8")
            )
            self.assertEqual(metadata["uuid"], addon.uuid)
            script = (folder / "extension.js").read_text(encoding="utf-8")
            self.assertIn("org.brisk.Scent.Helper", script)

    def test_enable_and_disable_addons_and_helper(self):
        settings = FakeShellSettings(enabled=["other@example.com"])
        calls: list[tuple[str, ...]] = []
        manager = self.make_manager(settings, calls)
        monitor = get_addon("monitor")
        clipboard = get_addon("clipboard")

        self.assertTrue(manager.user_extensions_allowed())
        self.assertFalse(manager.helper_needed())

        manager.enable("monitor")
        target = self.paths.gnome_extensions_dir / monitor.uuid
        self.assertTrue((target / "extension.js").is_file())
        self.assertTrue((target / "stylesheet.css").is_file())
        self.assertTrue(
            (target / "schemas" / "gschemas.compiled").is_file()
        )
        metadata = json.loads(
            (target / "metadata.json").read_text(encoding="utf-8")
        )
        self.assertEqual(metadata["uuid"], monitor.uuid)
        self.assertEqual(
            settings.enabled, ["other@example.com", monitor.uuid]
        )
        self.assertTrue(manager.is_installed("monitor"))
        self.assertTrue(manager.is_enabled("monitor"))
        self.assertTrue(manager.helper_needed())
        unit = self.paths.systemd_user_dir / HELPER_SERVICE_NAME
        self.assertTrue(unit.is_file())
        text = unit.read_text(encoding="utf-8")
        self.assertIn("scent.core.shell.helper", text)
        self.assertIn("WantedBy=default.target", text)
        self.assertIn(("daemon-reload",), calls)
        self.assertIn(("enable", "--now", HELPER_SERVICE_NAME), calls)

        manager.enable("clipboard")
        self.assertTrue(manager.is_installed("clipboard"))
        self.assertEqual(
            settings.enabled,
            ["other@example.com", monitor.uuid, clipboard.uuid],
        )

        manager.disable("monitor")
        self.assertFalse(target.exists())
        self.assertFalse(manager.is_installed("monitor"))
        self.assertFalse(manager.is_enabled("monitor"))
        self.assertEqual(
            settings.enabled, ["other@example.com", clipboard.uuid]
        )
        self.assertTrue(manager.helper_needed())
        self.assertNotIn(("disable", "--now", HELPER_SERVICE_NAME), calls)

        manager.disable("clipboard")
        self.assertFalse(
            (self.paths.gnome_extensions_dir / clipboard.uuid).exists()
        )
        self.assertEqual(settings.enabled, ["other@example.com"])
        self.assertFalse(manager.helper_needed())
        self.assertFalse(unit.exists())
        self.assertIn(("disable", "--now", HELPER_SERVICE_NAME), calls)

    def test_enable_twice_keeps_one_entry(self):
        settings = FakeShellSettings()
        calls: list[tuple[str, ...]] = []
        manager = self.make_manager(settings, calls)
        monitor = get_addon("monitor")
        manager.enable("monitor")
        manager.enable("monitor")
        self.assertEqual(settings.enabled, [monitor.uuid])

    def test_shell_config_roundtrip_and_helper_need(self):
        settings = FakeShellSettings()
        calls: list[tuple[str, ...]] = []
        manager = self.make_manager(settings, calls)
        config = manager.load_config()
        self.assertEqual(config.clipboard_size, 25)
        self.assertFalse(config.menu_bar)
        saved = manager.update_config(
            {"menu_bar": True, "clipboard_size": 5, "auto_light_dark": True}
        )
        self.assertTrue(saved.menu_bar)
        self.assertEqual(saved.clipboard_size, 5)
        self.assertTrue(saved.auto_light_dark)
        self.assertTrue(load_config(self.paths.shell_config_file).menu_bar)
        self.assertTrue(manager.helper_needed())
        manager.update_config({"auto_light_dark": False})
        self.assertFalse(manager.helper_needed())
        clamped = ShellConfig.from_dict({"clipboard_size": 999})
        self.assertEqual(clamped.clipboard_size, 100)

    def test_user_extensions_switch(self):
        settings = FakeShellSettings(disable_user_extensions=True)
        manager = self.make_manager(settings, [])
        self.assertFalse(manager.user_extensions_allowed())
        manager.set_user_extensions_allowed(True)
        self.assertTrue(manager.user_extensions_allowed())
        self.assertFalse(settings.disable_user_extensions)
        manager.set_user_extensions_allowed(False)
        self.assertFalse(manager.user_extensions_allowed())
        self.assertTrue(settings.disable_user_extensions)

    def test_clipboard_store_limits_dedupes_and_is_private(self):
        store = ClipboardStore(
            self.paths.clipboard_file, max_items=3, max_text=10
        )
        self.assertEqual(store.load(), [])
        self.assertEqual(store.add("alpha"), ["alpha"])
        self.assertEqual(store.add("beta"), ["beta", "alpha"])
        self.assertEqual(store.add("alpha"), ["alpha", "beta"])
        self.assertEqual(store.add("   "), ["alpha", "beta"])
        self.assertEqual(store.add("gamma"), ["gamma", "alpha", "beta"])
        self.assertEqual(
            store.add("abcdefghijklmno"), ["abcdefghij", "gamma", "alpha"]
        )
        mode = stat.S_IMODE(self.paths.clipboard_file.stat().st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(store.clear(), [])
        self.assertEqual(
            ClipboardStore(self.paths.clipboard_file).load(), []
        )

    def test_stats_payload_has_top_bar_fields(self):
        stats = MonitorStats(
            cpu_percent=12.34,
            memory_used=100,
            memory_total=400,
            temperature_c=45.0,
            storage_used=50,
            storage_total=200,
            network_rx_per_second=1024.0,
            network_tx_per_second=None,
            battery_percent=75,
            battery_status="Discharging",
        )
        payload = json.loads(stats_payload(stats))
        self.assertEqual(payload["cpu"], 12.3)
        self.assertEqual(payload["memory_percent"], 25.0)
        self.assertEqual(payload["storage_percent"], 25.0)
        self.assertEqual(payload["temperature"], 45.0)
        self.assertEqual(payload["down"], 1024.0)
        self.assertIsNone(payload["up"])
        self.assertEqual(payload["battery_percent"], 75)
        self.assertEqual(payload["battery_status"], "Discharging")
        self.assertIn("updated", payload)

    def test_daemon_methods_use_clipboard_store_and_stats(self):
        daemon = HelperDaemon(self.paths)
        invocation = FakeInvocation()
        daemon._on_method_call(
            None,
            None,
            None,
            None,
            "AddClipboardItem",
            GLib.Variant("(s)", ("hello",)),
            invocation,
        )
        self.assertIsNone(invocation.error)

        invocation = FakeInvocation()
        daemon._on_method_call(
            None, None, None, None, "GetClipboardHistory", None, invocation
        )
        self.assertEqual(
            json.loads(invocation.value.unpack()[0]), ["hello"]
        )

        invocation = FakeInvocation()
        daemon._on_method_call(
            None, None, None, None, "ClearClipboardHistory", None, invocation
        )
        self.assertIsNone(invocation.error)
        self.assertEqual(daemon.clipboard.load(), [])

        invocation = FakeInvocation()
        daemon._on_method_call(
            None, None, None, None, "GetStats", None, invocation
        )
        payload = json.loads(invocation.value.unpack()[0])
        self.assertIn("cpu", payload)
        self.assertIn("updated", payload)

        invocation = FakeInvocation()
        daemon._on_method_call(
            None, None, None, None, "Missing", None, invocation
        )
        self.assertIsNotNone(invocation.error)

    def test_clipboard_memory_only_removes_file(self):
        store = ClipboardStore(
            self.paths.clipboard_file, max_items=5, memory_only=False
        )
        store.add("one")
        self.assertTrue(self.paths.clipboard_file.exists())
        store.set_options(max_items=2, memory_only=True)
        self.assertFalse(self.paths.clipboard_file.exists())
        store.add("two")
        store.add("three")
        self.assertEqual(store.load(), ["three", "two"])
        self.assertFalse(self.paths.clipboard_file.exists())
        store.set_options(max_items=5, memory_only=False)
        self.assertTrue(self.paths.clipboard_file.exists())
        self.assertEqual(
            ClipboardStore(self.paths.clipboard_file).load(),
            ["three", "two"],
        )

    def test_daemon_config_and_clear_on_lock(self):
        daemon = HelperDaemon(self.paths)
        invocation = FakeInvocation()
        payload = json.dumps(
            {"clipboard_size": 2, "memory_only": True, "clear_on_lock": True}
        )
        daemon._on_method_call(
            None,
            None,
            None,
            None,
            "SetConfig",
            GLib.Variant("(s)", (payload,)),
            invocation,
        )
        self.assertIsNone(invocation.error)
        saved = load_config(self.paths.shell_config_file)
        self.assertEqual(saved.clipboard_size, 2)
        self.assertTrue(saved.memory_only)
        self.assertTrue(saved.clear_on_lock)

        for text in ("one", "two", "three"):
            daemon.clipboard.add(text)
        self.assertEqual(daemon.clipboard.load(), ["three", "two"])
        self.assertFalse(self.paths.clipboard_file.exists())

        daemon._on_lock_changed(
            None, None, None, None, None, GLib.Variant("(b)", (True,))
        )
        self.assertEqual(daemon.clipboard.load(), [])

        daemon.clipboard.add("kept")
        daemon._on_lock_changed(
            None, None, None, None, None, GLib.Variant("(b)", (True,))
        )
        self.assertEqual(daemon.clipboard.load(), [])

        invocation = FakeInvocation()
        daemon._on_method_call(
            None, None, None, None, "GetConfig", None, invocation
        )
        config = json.loads(invocation.value.unpack()[0])
        self.assertEqual(config["clipboard_size"], 2)
        self.assertTrue(config["memory_only"])

    def test_appearance_sync_uses_only_installed_assets(self):
        self.assertEqual(
            desired_appearance_values("prefer-dark", self.paths), {}
        )
        self.paths.assets_dir.mkdir(parents=True, exist_ok=True)
        light = self.paths.assets_dir / "wallpaper-macos-light"
        dark = self.paths.assets_dir / "wallpaper-macos-dark"
        light.mkdir()
        dark.mkdir()
        (light / "wallpaper.png").write_bytes(b"light")
        (dark / "wallpaper.png").write_bytes(b"dark")
        self.service.asset_locations.register(
            "theme-mactahoe-dark", "themes", "MacTahoe-Dark"
        )
        (self.paths.themes_dir / "MacTahoe-Dark").mkdir(parents=True)

        dark_values = desired_appearance_values("prefer-dark", self.paths)
        self.assertEqual(dark_values["appearance.gtk_theme"], "MacTahoe-Dark")
        self.assertTrue(
            dark_values["background.picture_uri"].endswith("wallpaper.png")
        )
        self.assertNotIn("appearance.gtk_theme", desired_appearance_values(
            "prefer-light", self.paths
        ))
        self.assertIn(
            "background.picture_uri_dark", dark_values
        )

    def test_extras_read_local_state_only(self):
        home = self.root / "home"
        downloads = home / "Downloads"
        shots = home / "Pictures" / "Screenshots"
        downloads.mkdir(parents=True)
        shots.mkdir(parents=True)
        (downloads / "one.txt").write_text("one", encoding="utf-8")
        (downloads / "two.txt").write_text("two", encoding="utf-8")
        shot = shots / "Screenshot from 2026.png"
        shot.write_bytes(b"png")
        now = shot.stat().st_mtime + 5
        proc = self.root / "proc"
        (proc / "101").mkdir(parents=True)
        (proc / "101" / "comm").write_text("nc\n", encoding="utf-8")
        (proc / "102").mkdir(parents=True)
        (proc / "102" / "comm").write_text("zoom\n", encoding="utf-8")
        (proc / "103").mkdir(parents=True)
        (proc / "103" / "comm").write_text("arecord\n", encoding="utf-8")
        sys_net = self.root / "sysnet"
        (sys_net / "tun0").mkdir(parents=True)
        extras = collect_extras(
            home=home,
            proc_root=proc,
            sys_net=sys_net,
            now=now,
        )
        self.assertEqual(extras["vpn"], ["tun0"])
        self.assertEqual(extras["listeners"], ["nc"])
        self.assertEqual(extras["calls"], ["zoom"])
        self.assertEqual(extras["recording"], ["arecord"])
        self.assertEqual(extras["downloads"], 2)
        self.assertEqual(extras["screenshot"]["name"], shot.name)
        empty = collect_extras(
            home=self.root / "empty-home",
            proc_root=self.root / "missing-proc",
            sys_net=self.root / "missing-net",
            now=now,
        )
        self.assertEqual(empty["vpn"], [])
        self.assertEqual(empty["listeners"], [])
        self.assertIsNone(empty["downloads"])
        self.assertIsNone(empty["screenshot"])

    def test_daemon_get_extras_method(self):
        daemon = HelperDaemon(self.paths)
        invocation = FakeInvocation()
        daemon._on_method_call(
            None, None, None, None, "GetExtras", None, invocation
        )
        self.assertIsNone(invocation.error)
        payload = json.loads(invocation.value.unpack()[0])
        self.assertIn("vpn", payload)
        self.assertIn("listeners", payload)
        self.assertIn("updated", payload)

    def test_dbus_introspection_matches_constants(self):
        self.assertEqual(BUS_NAME, "org.brisk.Scent.Helper")
        self.assertEqual(OBJECT_PATH, "/org/brisk/Scent/Helper")
        node = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION_XML)
        interface = node.interfaces[0]
        self.assertEqual(interface.name, INTERFACE)
        methods = {method.name for method in interface.methods}
        self.assertEqual(
            methods,
            {
                "GetStats",
                "GetClipboardHistory",
                "AddClipboardItem",
                "ClearClipboardHistory",
                "GetConfig",
                "SetConfig",
                "GetExtras",
            },
        )


class ShellEffectTests(IsolatedServiceTestCase):
    def test_effect_definitions_are_built_into_scent(self):
        self.assertEqual(
            {effect.id for effect in EFFECTS},
            {
                "blur",
                "liquid_glass",
                "magic_lamp",
                "wobbly_windows",
                "desktop_cube",
            },
        )
        for effect in EFFECTS:
            self.assertTrue(effect.name)
            self.assertTrue(effect.description)
            self.assertTrue(effect.icon)
            self.assertRegex(effect.id, r"^[a-z_]+$")
        self.assertEqual(get_effect("magic_lamp").id, "magic_lamp")
        with self.assertRaises(Exception):
            get_effect("missing_effect")

    def test_effect_switches_write_only_shell_options(self):
        manager = EffectManager(self.paths)
        self.assertEqual(manager.enabled_effects(), ())
        self.assertFalse(manager.is_enabled("blur"))
        self.assertFalse(manager.is_enabled("desktop_cube"))

        manager.set_enabled("blur", True)
        self.assertTrue(manager.is_enabled("blur"))
        self.assertFalse(manager.is_enabled("liquid_glass"))
        manager.set_enabled("wobbly_windows", True)
        self.assertEqual(
            manager.enabled_effects(), ("blur", "wobbly_windows")
        )
        config = load_config(self.paths.shell_config_file)
        self.assertTrue(config.blur)
        self.assertTrue(config.wobbly_windows)
        self.assertFalse(config.magic_lamp)

        manager.set_enabled("blur", False)
        self.assertFalse(manager.is_enabled("blur"))
        self.assertEqual(manager.enabled_effects(), ("wobbly_windows",))

        # The old download manager state file is never created.
        self.assertFalse(
            self.paths.state_dir.joinpath("shell-effects.json").exists()
        )
        self.assertFalse(
            (self.paths.gnome_extensions_dir / "blur-my-shell@aunetx").exists()
        )
        self.assertFalse(
            (self.paths.gnome_extensions_dir / "desktop-cube@schneegans.github.com").exists()
        )
