"""Scent's own small GNOME Shell extensions and their user helper service.

Scent writes its bundled extension files into the user extension folder and
turns them on or off with the user key `enabled-extensions`. No root, no
downloads, and no daemon outside the user's own systemd session. Turning an
extension off removes its files again.
"""

from __future__ import annotations

import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Sequence

from gi.repository import Gio

from scent.core.errors import ScentError
from scent.core.paths import AppPaths
from scent.core.shell.config import ShellConfig, load_config, save_config

SHELL_SCHEMA = "org.gnome.shell"
ENABLED_KEY = "enabled-extensions"
DISABLE_USER_KEY = "disable-user-extensions"
HELPER_SERVICE_NAME = "scent-helper.service"
ALLOW_COMMAND = "gsettings set org.gnome.shell disable-user-extensions false"


@dataclass(frozen=True)
class ShellAddon:
    id: str
    uuid: str
    name: str
    description: str
    icon: str


SHELL_ADDONS: tuple[ShellAddon, ...] = (
    ShellAddon(
        id="monitor",
        uuid="scent-monitor@brisk.desktop",
        name="Scent Shell (Top Bar)",
        description=(
            "Show live readings in the top bar and run the Scent Shell "
            "options: menu bar, Dynamic Island, widgets, dock, Control "
            "Center, and Spotlight. Needs the Scent helper service."
        ),
        icon="utilities-system-monitor-symbolic",
    ),
    ShellAddon(
        id="clipboard",
        uuid="scent-clipboard@brisk.desktop",
        name="Clipboard History",
        description=(
            "Keep copied texts, up to the size you set. Press Super+Shift+V "
            "or click the top bar icon to open the list. Needs the Scent "
            "helper service."
        ),
        icon="edit-paste-symbolic",
    ),
)

_BY_ID = {addon.id: addon for addon in SHELL_ADDONS}


def get_addon(addon_id: str) -> ShellAddon:
    try:
        return _BY_ID[addon_id]
    except KeyError as exc:
        raise ScentError(f"Unknown shell add-on: {addon_id}") from exc


def extension_source_dir(addon: ShellAddon) -> Path:
    return (
        Path(__file__).resolve().parents[2]
        / "data"
        / "extensions"
        / addon.uuid
    )


def _systemctl_user(args: Sequence[str]) -> bool:
    try:
        result = subprocess.run(
            ["systemctl", "--user", *args],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def _helper_is_active() -> bool:
    try:
        result = subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", HELPER_SERVICE_NAME],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


class ShellAddonManager:
    """Installs, enables, disables, and removes Scent's own shell extensions."""

    def __init__(
        self,
        paths: AppPaths,
        *,
        shell_settings: Optional[object] = None,
        runner: Optional[Callable[[Sequence[str]], bool]] = None,
        active_check: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.paths = paths
        self._settings = shell_settings
        self._runner = runner or _systemctl_user
        self._active_check = active_check or _helper_is_active

    def _shell_settings(self):
        if self._settings is None:
            self._settings = Gio.Settings.new(SHELL_SCHEMA)
        return self._settings

    def extension_dir(self, addon: ShellAddon) -> Path:
        return self.paths.gnome_extensions_dir / addon.uuid

    def is_installed(self, addon_id: str) -> bool:
        addon = get_addon(addon_id)
        return (self.extension_dir(addon) / "metadata.json").is_file()

    def is_enabled(self, addon_id: str) -> bool:
        addon = get_addon(addon_id)
        enabled = self._shell_settings().get_strv(ENABLED_KEY)
        return addon.uuid in list(enabled)

    def is_active(self, addon_id: str) -> bool:
        return self.is_installed(addon_id) and self.is_enabled(addon_id)

    def user_extensions_allowed(self) -> bool:
        return not bool(self._shell_settings().get_boolean(DISABLE_USER_KEY))

    def set_user_extensions_allowed(self, allowed: bool) -> None:
        self._shell_settings().set_boolean(DISABLE_USER_KEY, not allowed)

    def helper_needed(self) -> bool:
        if any(self.is_active(addon.id) for addon in SHELL_ADDONS):
            return True
        try:
            return self.load_config().auto_light_dark
        except Exception:
            return False

    def start_helper_if_needed(self) -> None:
        if self.helper_needed() and not self.helper_active():
            self._start_helper()

    def stop_helper_if_unneeded(self) -> None:
        if not self.helper_needed() and self.helper_active():
            self._stop_helper()

    def helper_active(self) -> bool:
        return bool(self._active_check())

    def load_config(self) -> ShellConfig:
        return load_config(self.paths.shell_config_file)

    def save_config(self, config: ShellConfig) -> None:
        save_config(self.paths.shell_config_file, config)

    def update_config(self, changes: dict[str, object]) -> ShellConfig:
        config = self.load_config().updated(changes)
        self.save_config(config)
        return config

    def _install_files(self, addon: ShellAddon) -> None:
        source = extension_source_dir(addon)
        metadata = source / "metadata.json"
        script = source / "extension.js"
        if not metadata.is_file() or not script.is_file():
            raise ScentError(f"Scent extension files are missing for {addon.name}")
        files: dict[str, bytes] = {}
        try:
            for path in sorted(source.rglob("*")):
                if path.is_file():
                    relative = path.relative_to(source).as_posix()
                    files[relative] = path.read_bytes()
        except OSError as exc:
            raise ScentError(
                f"Could not read Scent extension files for {addon.name}: {exc}"
            ) from exc
        target = self.extension_dir(addon)
        try:
            target.mkdir(parents=True, exist_ok=True)
            for name, data in files.items():
                destination = target / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
        except OSError as exc:
            shutil.rmtree(target, ignore_errors=True)
            raise ScentError(
                f"Could not install {addon.name}: {exc}"
            ) from exc
        self._compile_schemas(target)

    @staticmethod
    def _compile_schemas(target: Path) -> None:
        schema_dir = target / "schemas"
        if not schema_dir.is_dir():
            return
        if not any(schema_dir.glob("*.gschema.xml")):
            return
        compiler = shutil.which("glib-compile-schemas")
        if compiler is None:
            return
        try:
            subprocess.run(
                [compiler, "--strict", str(schema_dir)],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    def _helper_unit_text(self) -> str:
        python = shlex.quote(sys.executable)
        package_root = Path(__file__).resolve().parents[3]
        return (
            "[Unit]\n"
            "Description=Scent helper (shell extensions, stats, clipboard, and light/dark sync)\n"
            "\n"
            "[Service]\n"
            "Type=simple\n"
            f"Environment={shlex.quote('PYTHONPATH=' + str(package_root))}\n"
            f"ExecStart={python} -m scent.core.shell.helper\n"
            "Restart=on-failure\n"
            "RestartSec=2\n"
            "\n"
            "[Install]\n"
            "WantedBy=default.target\n"
        )

    def _helper_unit_file(self) -> Path:
        return self.paths.systemd_user_dir / HELPER_SERVICE_NAME

    def _write_helper_unit(self) -> None:
        unit = self._helper_unit_file()
        try:
            unit.parent.mkdir(parents=True, exist_ok=True)
            unit.write_text(self._helper_unit_text(), encoding="utf-8")
        except OSError as exc:
            raise ScentError(
                f"Could not write the Scent helper service: {exc}"
            ) from exc

    def _remove_helper_unit(self) -> None:
        try:
            self._helper_unit_file().unlink(missing_ok=True)
        except OSError as exc:
            raise ScentError(
                f"Could not remove the Scent helper service: {exc}"
            ) from exc

    def _start_helper(self) -> None:
        self._write_helper_unit()
        self._runner(["daemon-reload"])
        if not self._runner(["enable", "--now", HELPER_SERVICE_NAME]):
            raise ScentError("Could not start the Scent helper service")

    def _stop_helper(self) -> None:
        self._runner(["disable", "--now", HELPER_SERVICE_NAME])
        self._remove_helper_unit()
        self._runner(["daemon-reload"])

    def enable(self, addon_id: str) -> None:
        addon = get_addon(addon_id)
        self._install_files(addon)
        settings = self._shell_settings()
        enabled = list(settings.get_strv(ENABLED_KEY))
        if addon.uuid not in enabled:
            enabled.append(addon.uuid)
            settings.set_strv(ENABLED_KEY, enabled)
        self._start_helper()

    def disable(self, addon_id: str) -> None:
        addon = get_addon(addon_id)
        settings = self._shell_settings()
        enabled = list(settings.get_strv(ENABLED_KEY))
        if addon.uuid in enabled:
            settings.set_strv(
                ENABLED_KEY, [item for item in enabled if item != addon.uuid]
            )
        target = self.extension_dir(addon)
        if target.exists():
            try:
                shutil.rmtree(target)
            except OSError as exc:
                raise ScentError(
                    f"Could not remove {addon.name}: {exc}"
                ) from exc
        if not self.helper_needed():
            self._stop_helper()
