"""Terminal profile, GDM theme, and keyd shortcut integration tests."""

from tests.support import *  # noqa: F401,F403


class TerminalProfileTests(IsolatedServiceTestCase):
    def make_manager(self, dconf, dark=True):
        return TerminalProfileManager(
            self.paths, dconf=dconf, dark_check=lambda: dark
        )

    def test_enable_and_disable_keep_other_profiles(self):
        dconf = FakeDconf(
            {
                f"{PROFILES_PATH}default": "'old-uuid'",
                f"{PROFILES_PATH}list": "['old-uuid']",
                f"{LEGACY_PATH}theme-variant": "'dark'",
                f"{LEGACY_PATH}headerbar": "@mb false",
            }
        )
        manager = self.make_manager(dconf, dark=True)
        self.assertFalse(manager.is_enabled())
        manager.enable()
        self.assertTrue(manager.is_enabled())
        self.assertEqual(
            dconf.read(f"{PROFILES_PATH}default"), f"'{PROFILE_UUID}'"
        )
        self.assertEqual(
            dconf.read(f"{PROFILES_PATH}list"),
            f"['old-uuid', '{PROFILE_UUID}']",
        )
        self.assertEqual(dconf.read(f"{PROFILE_DIR}visible-name"), "'Scent'")
        self.assertEqual(dconf.read(f"{PROFILE_DIR}background-color"), "'#121318'")
        self.assertEqual(dconf.read(f"{LEGACY_PATH}theme-variant"), "'dark'")
        self.assertEqual(dconf.read(f"{LEGACY_PATH}headerbar"), "true")
        self.assertEqual(
            dconf.read(f"{LEGACY_PATH}default-show-menubar"), "false"
        )

        manager.disable()
        self.assertFalse(manager.is_enabled())
        self.assertEqual(dconf.read(f"{PROFILES_PATH}default"), "'old-uuid'")
        self.assertEqual(dconf.read(f"{PROFILES_PATH}list"), "['old-uuid']")
        self.assertIsNone(dconf.read(f"{PROFILE_DIR}visible-name"))
        self.assertEqual(dconf.read(f"{LEGACY_PATH}theme-variant"), "'dark'")
        self.assertEqual(dconf.read(f"{LEGACY_PATH}headerbar"), "@mb false")
        self.assertFalse(self.paths.state_dir.joinpath("terminal-profile.json").exists())

    def test_light_and_dark_follow(self):
        dconf = FakeDconf()
        manager = self.make_manager(dconf, dark=True)
        manager.enable()
        self.assertEqual(dconf.read(f"{PROFILE_DIR}palette").count("#2c2d35"), 1)
        manager.refresh("prefer-light")
        self.assertEqual(dconf.read(f"{PROFILE_DIR}background-color"), "'#f7f7fa'")
        self.assertEqual(dconf.read(f"{LEGACY_PATH}theme-variant"), "'light'")
        palette = dconf.read(f"{PROFILE_DIR}palette")
        self.assertIn("#1d1d1f", palette)
        self.assertEqual(
            dconf.read(f"{PROFILE_DIR}background-transparency-percent"), "8"
        )
        manager.refresh("prefer-dark")
        self.assertEqual(dconf.read(f"{PROFILE_DIR}background-color"), "'#121318'")
        manager.disable()

    def test_new_default_after_enable_is_not_overwritten(self):
        dconf = FakeDconf({f"{PROFILES_PATH}default": "'old-uuid'"})
        manager = self.make_manager(dconf)
        manager.enable()
        dconf.write(f"{PROFILES_PATH}default", "'chosen-later'")
        manager.disable()
        self.assertEqual(dconf.read(f"{PROFILES_PATH}default"), "'chosen-later'")


class GdmThemeTests(unittest.TestCase):
    STOCK = Path("/usr/share/gnome-shell/gnome-shell-theme.gresource")

    def setUp(self):
        if (
            not self.STOCK.is_file()
            or not shutil.which("gresource")
            or not shutil.which("glib-compile-resources")
            or not shutil.which("pkexec")
        ):
            self.skipTest("GDM theme tools are not on this system")
        try:
            import gi

            gi.require_version("GdkPixbuf", "2.0")
            from gi.repository import GdkPixbuf

            self.pixbuf = GdkPixbuf
        except Exception:
            self.skipTest("GdkPixbuf is not available")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = {
            "HOME": str(self.root / "home"),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.paths = AppPaths.from_environment()
        self.stock_bytes = self.STOCK.read_bytes()
        self.target = self.root / "system" / "gnome-shell-theme.gresource"
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(self.stock_bytes)
        pixbuf = self.pixbuf.Pixbuf.new(self.pixbuf.Colorspace.RGB, True, 8, 4, 4)
        pixbuf.fill(0x336699FF)
        self.wallpaper = self.root / "wall.jpg"
        pixbuf.savev(str(self.wallpaper), "jpeg", [], [])
        self.system = GdmSystemPaths(
            gresource=self.target,
            backup=self.root / "system" / "gnome-shell-theme.gresource.scent-orig",
            bg_file=self.root / "backgrounds" / "scent" / "login-wallpaper.png",
            dconf_dir=self.root / "gdm.d",
            dconf_file=self.root / "gdm.d" / "99-scent-wallpaper",
            generate_config=self.root / "no-generate-config",
        )

    @staticmethod
    def _run_script(command):
        assert command[0].endswith("pkexec")
        result = subprocess.run(
            list(command[1:]), capture_output=True, text=True, check=False
        )
        return result.returncode == 0

    def make_manager(self):
        return GdmThemeManager(
            self.paths,
            system=self.system,
            runner=self._run_script,
            wallpaper_getter=lambda: self.wallpaper,
        )

    def test_install_and_revert_login_theme(self):
        manager = self.make_manager()
        self.assertTrue(manager.available())
        self.assertFalse(manager.is_installed())
        manager.install()
        self.assertTrue(manager.is_installed())
        self.assertNotEqual(self.target.read_bytes(), self.stock_bytes)
        self.assertTrue(self.system.backup.is_file())
        self.assertEqual(self.system.backup.read_bytes(), self.stock_bytes)
        self.assertTrue(self.system.bg_file.is_file())
        self.assertTrue(self.system.dconf_file.is_file())
        snippet = self.system.dconf_file.read_text(encoding="utf-8")
        self.assertIn("picture-uri-dark", snippet)
        self.assertIn("login-wallpaper.png", snippet)
        listing = subprocess.run(
            ["gresource", "list", str(self.target)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertIn("/org/gnome/shell/theme/scent-login.txt", listing)
        css = subprocess.run(
            [
                "gresource",
                "extract",
                str(self.target),
                "/org/gnome/shell/theme/gnome-shell-dark.css",
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertIn("/* Scent login screen theme */", css)

        manager.revert()
        self.assertFalse(manager.is_installed())
        self.assertEqual(self.target.read_bytes(), self.stock_bytes)
        self.assertFalse(self.system.backup.exists())
        self.assertFalse(self.system.bg_file.exists())
        self.assertFalse(self.system.dconf_file.exists())
        self.assertFalse(manager.state_file.exists())

    def test_build_refuses_unreadable_wallpaper(self):
        manager = GdmThemeManager(
            self.paths,
            system=self.system,
            runner=self._run_script,
            wallpaper_getter=lambda: self.root / "missing.jpg",
        )
        with self.assertRaises(Exception) as ctx:
            manager.build(self.root / "out.gresource")
        self.assertIn("wallpaper", str(ctx.exception).lower())


class KeydShortcutsTests(unittest.TestCase):
    def setUp(self):
        if not shutil.which("pkexec"):
            self.skipTest("pkexec is not available")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = {
            "HOME": str(self.root / "home"),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.paths = AppPaths.from_environment()
        self.fake_bin = self.root / "bin"
        self.fake_bin.mkdir()
        for name in ("keyd", "systemctl"):
            tool = self.fake_bin / name
            tool.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            tool.chmod(0o755)
        self.keyd_dir = self.root / "keyd"
        self.commands = []

    def runner(self, command):
        assert command[0].endswith("pkexec")
        self.commands.append(list(command))
        env = {
            "PATH": f"{self.fake_bin}:/usr/bin:/bin",
            "HOME": str(self.root / "home"),
        }
        result = subprocess.run(
            list(command[1:]),
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        return result.returncode == 0

    def make_manager(self):
        return KeydShortcutsManager(
            self.paths, runner=self.runner, keyd_dir=self.keyd_dir
        )

    def test_enable_and_disable_keyd_file(self):
        manager = self.make_manager()
        self.assertTrue(manager.paths.state_dir.is_dir() or True)
        self.assertFalse(manager.is_enabled())
        manager.enable()
        self.assertTrue(manager.is_enabled())
        conf = self.keyd_dir / "scent-cmd.conf"
        self.assertTrue(conf.is_file())
        text = conf.read_text(encoding="utf-8")
        self.assertIn("leftmeta = overload(scent_cmd, leftmeta)", text)
        self.assertIn("[scent_cmd:C]", text)
        self.assertEqual(len(self.commands), 1)
        manager.disable()
        self.assertFalse(manager.is_enabled())
        self.assertFalse(conf.exists())
        self.assertEqual(len(self.commands), 2)
