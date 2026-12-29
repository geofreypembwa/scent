"""Reader for live computer statistics without shell extensions or daemons.

This is the extension-free replacement for the Vitals top bar extension.
It reads Linux proc and sys files directly.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

PROC_ROOT = Path("/proc")
SYS_ROOT = Path("/sys")


@dataclass(frozen=True)
class RawSnapshot:
    cpu_total: int
    cpu_idle: int
    network_rx_bytes: int
    network_tx_bytes: int
    timestamp: float


@dataclass(frozen=True)
class MonitorStats:
    cpu_percent: Optional[float] = None
    memory_used: Optional[int] = None
    memory_total: Optional[int] = None
    temperature_c: Optional[float] = None
    storage_used: Optional[int] = None
    storage_total: Optional[int] = None
    network_rx_per_second: Optional[float] = None
    network_tx_per_second: Optional[float] = None
    battery_percent: Optional[int] = None
    battery_status: Optional[str] = None


def _read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _cpu_counters(proc_root: Path) -> Optional[tuple[int, int]]:
    text = _read_text(proc_root / "stat")
    if not text:
        return None
    for line in text.splitlines():
        if line.startswith("cpu "):
            parts = line.split()
            try:
                values = [int(part) for part in parts[1:]]
            except ValueError:
                return None
            if len(values) < 4:
                return None
            idle = values[3] + (values[4] if len(values) > 4 else 0)
            return sum(values), idle
    return None


def _network_counters(proc_root: Path) -> tuple[int, int]:
    text = _read_text(proc_root / "net" / "dev")
    if not text:
        return 0, 0
    rx_total = 0
    tx_total = 0
    for line in text.splitlines()[2:]:
        name, _, data = line.partition(":")
        if not name.strip() or name.strip() == "lo":
            continue
        parts = data.split()
        if len(parts) < 9:
            continue
        try:
            rx_total += int(parts[0])
            tx_total += int(parts[8])
        except ValueError:
            continue
    return rx_total, tx_total


def read_snapshot(
    proc_root: Path = PROC_ROOT,
    *,
    timestamp: Optional[float] = None,
) -> RawSnapshot:
    cpu = _cpu_counters(proc_root) or (0, 0)
    rx, tx = _network_counters(proc_root)
    return RawSnapshot(
        cpu_total=cpu[0],
        cpu_idle=cpu[1],
        network_rx_bytes=rx,
        network_tx_bytes=tx,
        timestamp=time.monotonic() if timestamp is None else timestamp,
    )


def _memory(proc_root: Path) -> tuple[Optional[int], Optional[int]]:
    text = _read_text(proc_root / "meminfo")
    if not text:
        return None, None
    values: dict[str, int] = {}
    for line in text.splitlines():
        name, _, rest = line.partition(":")
        parts = rest.split()
        if not parts:
            continue
        try:
            values[name.strip()] = int(parts[0]) * 1024
        except ValueError:
            continue
    total = values.get("MemTotal")
    available = values.get("MemAvailable")
    if available is None:
        available = values.get("MemFree")
        if available is not None:
            available += values.get("Buffers", 0) + values.get("Cached", 0)
    if total is None or available is None:
        return None, total
    return max(0, total - available), total


def _temperature(sys_root: Path) -> Optional[float]:
    readings: list[float] = []
    for pattern in (
        "class/thermal/thermal_zone*/temp",
        "class/hwmon/hwmon*/temp*_input",
    ):
        for path in sys_root.glob(pattern):
            text = _read_text(path)
            if not text:
                continue
            try:
                value = int(text.strip())
            except ValueError:
                continue
            celsius = value / 1000.0
            if 0.0 < celsius < 150.0:
                readings.append(celsius)
    return max(readings) if readings else None


def _storage(path: str = "/") -> tuple[Optional[int], Optional[int]]:
    try:
        info = os.statvfs(path)
    except OSError:
        return None, None
    total = info.f_blocks * info.f_frsize
    free = info.f_bavail * info.f_frsize
    return max(0, total - free), total


def _battery(sys_root: Path) -> tuple[Optional[int], Optional[str]]:
    power_supply = sys_root / "class" / "power_supply"
    try:
        entries = sorted(power_supply.iterdir())
    except OSError:
        return None, None
    for entry in entries:
        if not entry.name.upper().startswith("BAT"):
            continue
        capacity_text = _read_text(entry / "capacity")
        if not capacity_text:
            continue
        try:
            capacity = int(capacity_text.strip())
        except ValueError:
            continue
        status = _read_text(entry / "status")
        return max(0, min(100, capacity)), status.strip() if status else None
    return None, None


def collect(
    previous: Optional[RawSnapshot] = None,
    *,
    proc_root: Path = PROC_ROOT,
    sys_root: Path = SYS_ROOT,
    storage_path: str = "/",
) -> tuple[MonitorStats, RawSnapshot]:
    """Return readings and the snapshot needed for the next call."""
    snapshot = read_snapshot(proc_root)

    cpu_percent: Optional[float] = None
    if previous is not None and snapshot.cpu_total > previous.cpu_total:
        total_delta = snapshot.cpu_total - previous.cpu_total
        idle_delta = snapshot.cpu_idle - previous.cpu_idle
        cpu_percent = max(0.0, min(100.0, 100.0 * (1.0 - idle_delta / total_delta)))
    elif snapshot.cpu_total > 0:
        cpu_percent = max(
            0.0, min(100.0, 100.0 * (1.0 - snapshot.cpu_idle / snapshot.cpu_total))
        )

    rx_rate: Optional[float] = None
    tx_rate: Optional[float] = None
    if previous is not None:
        elapsed = snapshot.timestamp - previous.timestamp
        if elapsed > 0:
            rx_rate = max(
                0.0, (snapshot.network_rx_bytes - previous.network_rx_bytes) / elapsed
            )
            tx_rate = max(
                0.0, (snapshot.network_tx_bytes - previous.network_tx_bytes) / elapsed
            )

    memory_used, memory_total = _memory(proc_root)
    storage_used, storage_total = _storage(storage_path)
    battery_percent, battery_status = _battery(sys_root)

    stats = MonitorStats(
        cpu_percent=cpu_percent,
        memory_used=memory_used,
        memory_total=memory_total,
        temperature_c=_temperature(sys_root),
        storage_used=storage_used,
        storage_total=storage_total,
        network_rx_per_second=rx_rate,
        network_tx_per_second=tx_rate,
        battery_percent=battery_percent,
        battery_status=battery_status,
    )
    return stats, snapshot


def format_bytes(value: Optional[float]) -> str:
    if value is None:
        return "Unavailable"
    size = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size) < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"


def format_rate(value: Optional[float]) -> str:
    if value is None:
        return "Measuring..."
    return f"{format_bytes(value)}/s"
