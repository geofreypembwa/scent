"""Live system monitor page. Extension-free replacement for Vitals."""

from __future__ import annotations

from typing import Optional

from gi.repository import Adw, GLib, Gtk

from scent.core.shell.monitor import (
    MonitorStats,
    RawSnapshot,
    collect,
    format_bytes,
    format_rate,
)


class MonitorView(Adw.PreferencesPage):
    """Shows live CPU, memory, temperature, storage, network, and battery."""

    def __init__(self) -> None:
        super().__init__()
        self.set_title("Monitor")
        self.set_icon_name("utilities-system-monitor-symbolic")
        self._snapshot: Optional[RawSnapshot] = None
        self._timer_id: Optional[int] = None
        self._rows: dict[str, Adw.ActionRow] = {}

        group = Adw.PreferencesGroup()
        group.set_title("Live System Readings")
        group.set_description(
            "Shows live stats inside Scent. This replaces the Vitals top bar "
            "extension without a shell extension or background service."
        )
        self.add(group)

        entries = (
            ("cpu", "Processor", "Total CPU load"),
            ("memory", "Memory", "RAM in use"),
            ("temperature", "Temperature", "Highest sensor temperature"),
            ("storage", "Storage", "Disk use on /"),
            ("network", "Network", "Current transfer speed"),
            ("battery", "Battery", "Charge level and state"),
        )
        for key, title, subtitle in entries:
            row = Adw.ActionRow()
            row.set_title(title)
            row.set_subtitle(subtitle)
            group.add(row)
            self._rows[key] = row

        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)
        self.connect("destroy", self._on_unmap)

    def _on_map(self, *_args) -> None:
        self._tick()
        if self._timer_id is None:
            self._timer_id = GLib.timeout_add_seconds(1, self._on_timeout)

    def _on_unmap(self, *_args) -> None:
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

    def _on_timeout(self) -> bool:
        self._tick()
        return True

    def _tick(self) -> None:
        try:
            stats, snapshot = collect(self._snapshot)
        except Exception as exc:
            stats = None
            error = str(exc)
            self._snapshot = None
        else:
            self._snapshot = snapshot
            error = ""
        if stats is None:
            for row in self._rows.values():
                row.set_subtitle(f"Unavailable: {error}")
            return
        self._apply_stats(stats)

    def _apply_stats(self, stats: MonitorStats) -> None:
        cpu = self._rows["cpu"]
        if stats.cpu_percent is None:
            cpu.set_subtitle("Measuring...")
        else:
            cpu.set_subtitle(f"{stats.cpu_percent:.0f} %")

        memory = self._rows["memory"]
        if stats.memory_used is None or stats.memory_total is None:
            memory.set_subtitle("Unavailable")
        else:
            percent = (
                100.0 * stats.memory_used / stats.memory_total
                if stats.memory_total
                else 0.0
            )
            memory.set_subtitle(
                f"{format_bytes(stats.memory_used)} of "
                f"{format_bytes(stats.memory_total)} ({percent:.0f} %)"
            )

        temperature = self._rows["temperature"]
        if stats.temperature_c is None:
            temperature.set_subtitle("No sensor found")
        else:
            temperature.set_subtitle(f"{stats.temperature_c:.1f} °C")

        storage = self._rows["storage"]
        if stats.storage_used is None or stats.storage_total is None:
            storage.set_subtitle("Unavailable")
        else:
            percent = (
                100.0 * stats.storage_used / stats.storage_total
                if stats.storage_total
                else 0.0
            )
            storage.set_subtitle(
                f"{format_bytes(stats.storage_used)} of "
                f"{format_bytes(stats.storage_total)} ({percent:.0f} %)"
            )

        network = self._rows["network"]
        network.set_subtitle(
            f"Down {format_rate(stats.network_rx_per_second)}  "
            f"Up {format_rate(stats.network_tx_per_second)}"
        )

        battery = self._rows["battery"]
        if stats.battery_percent is None:
            battery.set_subtitle("No battery found")
        else:
            status = f" ({stats.battery_status})" if stats.battery_status else ""
            battery.set_subtitle(f"{stats.battery_percent} %{status}")

    def reload(self) -> None:
        self._tick()
