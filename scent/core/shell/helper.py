"""Scent helper service: live stats and clipboard history for Scent's extensions.

This is a user-level process with no root. It starts only while at least one
of Scent's own GNOME Shell extensions is on, and it stops when they are off.
The extensions talk to it on the session D-Bus.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Optional, Sequence

from gi.repository import Gio, GLib

from scent.core.integrations.appearance_sync import (
    current_color_scheme,
    desired_appearance_values,
)
from scent.core.errors import StorageError
from scent.core.shell.extras import collect_extras
from scent.core.settings.gsettings import GioSettingsBackend
from scent.core.shell.monitor import MonitorStats, collect
from scent.core.paths import AppPaths
from scent.core.transactions.service import ControlService
from scent.core.integrations.terminal_profile import TerminalProfileManager
from scent.core.shell.config import (
    DEFAULT_CLIPBOARD_SIZE,
    MAX_CLIPBOARD_SIZE,
    MIN_CLIPBOARD_SIZE,
    ShellConfig,
    read_saved_config,
    save_config,
)
from scent.core.storage import atomic_write_json

BUS_NAME = "org.brisk.Scent.Helper"
OBJECT_PATH = "/org/brisk/Scent/Helper"
INTERFACE = "org.brisk.Scent.Helper"

MAX_CLIPBOARD_ITEMS = 25
MAX_CLIPBOARD_TEXT = 20000
STATS_INTERVAL_SECONDS = 2

INTROSPECTION_XML = f"""<node>
  <interface name="{INTERFACE}">
    <method name="GetStats">
      <arg type="s" direction="out"/>
    </method>
    <method name="GetClipboardHistory">
      <arg type="s" direction="out"/>
    </method>
    <method name="AddClipboardItem">
      <arg type="s" direction="in"/>
    </method>
    <method name="ClearClipboardHistory"/>
    <method name="GetConfig">
      <arg type="s" direction="out"/>
    </method>
    <method name="SetConfig">
      <arg type="s" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="GetExtras">
      <arg type="s" direction="out"/>
    </method>
  </interface>
</node>"""


class ClipboardStore:
    """Text-only clipboard history stored in one private JSON file.

    In memory-only mode the list never goes to disk, and an old history file
    is removed.
    """

    def __init__(
        self,
        path: Path,
        *,
        max_items: int = MAX_CLIPBOARD_ITEMS,
        max_text: int = MAX_CLIPBOARD_TEXT,
        memory_only: bool = False,
    ) -> None:
        self.path = Path(path)
        self.max_items = max(1, int(max_items))
        self.max_text = max(1, int(max_text))
        self.memory_only = bool(memory_only)
        self._memory_items: list[str] = []

    def _read_file(self) -> list[str]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise StorageError(f"Could not read clipboard history: {exc}") from exc
        items = raw.get("items") if isinstance(raw, dict) else None
        if not isinstance(items, list):
            raise StorageError("Clipboard history file is invalid")
        return [str(item) for item in items if isinstance(item, str)]

    def load(self) -> list[str]:
        if self.memory_only:
            return list(self._memory_items)
        return self._read_file()

    def _remove_file(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass

    def _save(self, items: list[str]) -> None:
        self._memory_items = list(items)
        if self.memory_only:
            self._remove_file()
            return
        try:
            atomic_write_json(
                self.path, {"version": 1, "items": items}, mode=0o600
            )
        except StorageError as exc:
            raise StorageError(
                f"Could not save clipboard history: {exc}"
            ) from exc

    def add(self, text: str) -> list[str]:
        value = str(text)[: self.max_text]
        if not value.strip():
            return self.load()
        try:
            items = self.load()
        except StorageError:
            items = []
        items = [value] + [item for item in items if item != value]
        items = items[: self.max_items]
        self._save(items)
        return items

    def clear(self) -> list[str]:
        self._save([])
        return []

    def set_options(self, *, max_items: int, memory_only: bool) -> None:
        current = self.load()
        self.max_items = max(1, int(max_items))
        self.memory_only = bool(memory_only)
        if self.memory_only:
            self._memory_items = current[: self.max_items]
            self._remove_file()
            return
        items = current[: self.max_items]
        self._memory_items = list(items)
        if items or self.path.exists():
            self._save(items)


def _percent(used: Optional[int], total: Optional[int]) -> Optional[float]:
    if used is None or total is None or total <= 0:
        return None
    return round(100.0 * used / total, 1)


def stats_payload(stats: MonitorStats) -> str:
    """Turn one reading into the JSON text that the top bar shows."""
    payload: dict[str, Any] = {
        "cpu": (
            round(stats.cpu_percent, 1)
            if stats.cpu_percent is not None
            else None
        ),
        "memory_percent": _percent(stats.memory_used, stats.memory_total),
        "memory_used": stats.memory_used,
        "memory_total": stats.memory_total,
        "temperature": (
            round(stats.temperature_c, 1)
            if stats.temperature_c is not None
            else None
        ),
        "storage_percent": _percent(stats.storage_used, stats.storage_total),
        "storage_used": stats.storage_used,
        "storage_total": stats.storage_total,
        "down": (
            round(stats.network_rx_per_second, 1)
            if stats.network_rx_per_second is not None
            else None
        ),
        "up": (
            round(stats.network_tx_per_second, 1)
            if stats.network_tx_per_second is not None
            else None
        ),
        "battery_percent": stats.battery_percent,
        "battery_status": stats.battery_status,
        "updated": round(time.time(), 1),
    }
    return json.dumps(payload)


class HelperDaemon:
    """Serves stats, clipboard history, and options on the session D-Bus."""

    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        self.config = read_saved_config(paths.shell_config_file)
        self.clipboard = ClipboardStore(
            paths.clipboard_file,
            max_items=self.config.clipboard_size,
            memory_only=self.config.memory_only,
        )
        self._snapshot = None
        self._stats_json = stats_payload(MonitorStats())
        self._extras_json = json.dumps(collect_extras())
        self._connection: Optional[Gio.DBusConnection] = None
        self._registration_id = 0
        self._bus_id = 0
        self._timer_id = 0
        self._lock_subscription = 0
        self._scheme: Optional[str] = None
        self._service: Optional[ControlService] = None
        self._loop = GLib.MainLoop()

    def _reload_config(self) -> None:
        config = read_saved_config(self.paths.shell_config_file)
        if config == self.config:
            return
        self.config = config
        self.clipboard.set_options(
            max_items=config.clipboard_size,
            memory_only=config.memory_only,
        )
        if config.auto_light_dark:
            self._scheme = None

    def _maybe_sync_appearance(self) -> None:
        if not self.config.auto_light_dark:
            self._scheme = None
            return
        scheme = current_color_scheme()
        if scheme == self._scheme:
            return
        self._scheme = scheme
        values = desired_appearance_values(scheme, self.paths)
        try:
            TerminalProfileManager(self.paths).refresh(scheme)
        except Exception:
            pass
        if not values:
            return
        try:
            if self._service is None:
                self._service = ControlService(
                    self.paths, GioSettingsBackend()
                )
            self._service.apply_values(values)
        except Exception:
            pass

    def _tick(self) -> bool:
        try:
            self._reload_config()
            stats, self._snapshot = collect(self._snapshot)
            self._stats_json = stats_payload(stats)
            self._extras_json = json.dumps(collect_extras())
            self._maybe_sync_appearance()
        except Exception:
            pass
        return True

    def apply_config(self, changes: dict[str, Any]) -> ShellConfig:
        config = self.config.updated(changes)
        save_config(self.paths.shell_config_file, config)
        self.config = config
        self.clipboard.set_options(
            max_items=config.clipboard_size,
            memory_only=config.memory_only,
        )
        if config.auto_light_dark:
            self._scheme = None
        return config

    def _on_lock_changed(
        self,
        _connection: Any,
        _sender_name: Any,
        _object_path: Any,
        _interface_name: Any,
        _signal_name: Any,
        parameters: GLib.Variant,
    ) -> None:
        try:
            (active,) = parameters.unpack()
        except Exception:
            return
        if active and self.config.clear_on_lock:
            try:
                self.clipboard.clear()
            except Exception:
                pass

    def _on_method_call(
        self,
        connection: Any,
        sender: Any,
        object_path: Any,
        interface_name: Any,
        method_name: str,
        parameters: GLib.Variant,
        invocation: Gio.DBusMethodInvocation,
    ) -> None:
        try:
            if method_name == "GetStats":
                invocation.return_value(GLib.Variant("(s)", (self._stats_json,)))
            elif method_name == "GetClipboardHistory":
                items = self.clipboard.load()
                invocation.return_value(
                    GLib.Variant("(s)", (json.dumps(items),))
                )
            elif method_name == "AddClipboardItem":
                (text,) = parameters.unpack()
                self.clipboard.add(str(text))
                invocation.return_value(None)
            elif method_name == "ClearClipboardHistory":
                self.clipboard.clear()
                invocation.return_value(None)
            elif method_name == "GetConfig":
                payload = json.dumps(self.config.to_dict())
                invocation.return_value(GLib.Variant("(s)", (payload,)))
            elif method_name == "GetExtras":
                invocation.return_value(
                    GLib.Variant("(s)", (self._extras_json,))
                )
            elif method_name == "SetConfig":
                (raw,) = parameters.unpack()
                data = json.loads(str(raw))
                if not isinstance(data, dict):
                    raise ValueError("config must be an object")
                config = self.apply_config(data)
                invocation.return_value(
                    GLib.Variant("(s)", (json.dumps(config.to_dict()),))
                )
            else:
                invocation.return_dbus_error(
                    "org.brisk.Scent.Helper.UnknownMethod", method_name
                )
        except Exception as exc:
            invocation.return_dbus_error("org.brisk.Scent.Helper.Error", str(exc))

    def _on_bus_acquired(
        self, connection: Gio.DBusConnection, _name: str
    ) -> None:
        try:
            node = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION_XML)
            self._registration_id = connection.register_object(
                OBJECT_PATH,
                node.interfaces[0],
                self._on_method_call,
                None,
                None,
            )
            self._lock_subscription = connection.signal_subscribe(
                "org.gnome.ScreenSaver",
                "org.gnome.ScreenSaver",
                "ActiveChanged",
                "/org/gnome/ScreenSaver",
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_lock_changed,
            )
        except Exception:
            self._loop.quit()
            return
        self._connection = connection

    def _on_name_lost(self, _connection: Any, _name: str) -> None:
        self._loop.quit()

    def start(self) -> int:
        self._tick()
        self._timer_id = GLib.timeout_add_seconds(
            STATS_INTERVAL_SECONDS, self._tick
        )
        self._bus_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            BUS_NAME,
            Gio.BusNameOwnerFlags.NONE,
            self._on_bus_acquired,
            None,
            self._on_name_lost,
        )
        try:
            self._loop.run()
        finally:
            if self._timer_id:
                GLib.source_remove(self._timer_id)
            if self._connection is not None:
                if self._lock_subscription:
                    try:
                        self._connection.signal_unsubscribe(
                            self._lock_subscription
                        )
                    except Exception:
                        pass
                if self._registration_id:
                    try:
                        self._connection.unregister_object(
                            self._registration_id
                        )
                    except Exception:
                        pass
            if self._bus_id:
                Gio.bus_unown_name(self._bus_id)
        return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    GLib.set_prgname("scent-helper")
    paths = AppPaths.from_environment()
    return HelperDaemon(paths).start()


if __name__ == "__main__":
    raise SystemExit(main())
