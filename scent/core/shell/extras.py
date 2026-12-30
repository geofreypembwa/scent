"""Small live indicators for the Scent Dynamic Island.

Reads only local state: network interface names, process names, and file
names in the user's folders. It uses no network requests and no root.
"""

from __future__ import annotations

import json
import os
import stat
import time
from pathlib import Path
from typing import Any, Optional

VPN_INTERFACES = ("tun0", "wg0", "tailscale0", "ppp0", "tun1")
LISTENER_NAMES = {
    "nc",
    "ncat",
    "netcat",
    "socat",
    "pwncat",
    "pwncat-cs",
    "msfconsole",
    "msfhandler",
    "rlwrap",
}
CALL_APPS = {
    "zoom",
    "teams",
    "teams-for-linux",
    "discord",
    "skype",
    "skypeforlinux",
    "signal-desktop",
    "telegram-desktop",
    "element-desktop",
    "wire-desktop",
    "webex",
}
MIC_APPS = {
    "arecord",
    "parecord",
    "obs",
    "audacity",
    "gnome-sound-recorder",
    "reaper",
    "ardour",
}
SCREENSHOT_WORDS = ("screenshot", "screen shot", "captura")
RECENT_SCREENSHOT_SECONDS = 30
MAX_DOWNLOAD_ENTRIES = 2000


def _process_names(proc_root: Path) -> set[str]:
    names: set[str] = set()
    if not proc_root.is_dir():
        return names
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return names
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            comm = (entry / "comm").read_text(
                encoding="utf-8", errors="ignore"
            ).strip()
        except OSError:
            continue
        if comm:
            names.add(comm.lower())
    return names


def _vpn_interfaces(sys_net: Path) -> list[str]:
    found: list[str] = []
    for name in VPN_INTERFACES:
        if (sys_net / name).exists():
            found.append(name)
    return found


def _count_downloads(home: Path) -> Optional[int]:
    downloads = Path(os.environ.get("XDG_DOWNLOAD_DIR") or home / "Downloads")
    if not downloads.is_dir():
        return None
    count = 0
    try:
        for entry in downloads.iterdir():
            try:
                if entry.is_file():
                    count += 1
            except OSError:
                continue
            if count >= MAX_DOWNLOAD_ENTRIES:
                break
    except OSError:
        return None
    return count


def _recent_screenshot(home: Path, now: float) -> Optional[dict[str, Any]]:
    pictures = Path(
        os.environ.get("XDG_PICTURES_DIR") or home / "Pictures"
    )
    if not pictures.is_dir():
        return None
    best: Optional[tuple[float, str]] = None
    roots = [pictures]
    screenshots = pictures / "Screenshots"
    if screenshots.is_dir():
        roots.insert(0, screenshots)
    for root in roots:
        try:
            entries = list(root.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                info = entry.lstat()
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            lower = entry.name.lower()
            if not any(word in lower for word in SCREENSHOT_WORDS):
                continue
            if now - info.st_mtime > RECENT_SCREENSHOT_SECONDS:
                continue
            if best is None or info.st_mtime > best[0]:
                best = (info.st_mtime, entry.name)
    if best is None:
        return None
    return {"name": best[1], "age": round(max(0.0, now - best[0]), 1)}


def collect_extras(
    *,
    home: Optional[Path] = None,
    proc_root: Path = Path("/proc"),
    sys_net: Path = Path("/sys/class/net"),
    now: Optional[float] = None,
) -> dict[str, Any]:
    home = home or Path.home()
    timestamp = time.time() if now is None else now
    processes = _process_names(proc_root)
    vpn = _vpn_interfaces(sys_net)
    listeners = sorted(processes & LISTENER_NAMES)
    calls = sorted(processes & CALL_APPS)
    recording = sorted(processes & MIC_APPS)
    return {
        "vpn": vpn,
        "listeners": listeners,
        "calls": calls,
        "recording": recording,
        "downloads": _count_downloads(home),
        "screenshot": _recent_screenshot(home, timestamp),
        "updated": round(timestamp, 1),
    }


def extras_payload(**kwargs: Any) -> str:
    return json.dumps(collect_extras(**kwargs))
