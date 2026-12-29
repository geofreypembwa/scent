"""Super as Command (keyd) shortcuts. Opt-in and needs admin rights once.

Scent asks the system for admin rights through `pkexec` only when the user
turns the switch on or off. The change is one extra keyd file:
/etc/keyd/scent-cmd.conf. Turning it off removes only that file.
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from scent.core.errors import ScentError, StorageError
from scent.core.paths import AppPaths
from scent.core.storage import atomic_write_json

KEYD_DIR = Path("/etc/keyd")
CONF_NAME = "scent-cmd.conf"
KEYD_SCAN = (
    "keyd keyd.rvaiya /usr/bin/keyd /usr/bin/keyd.rvaiya "
    "/usr/local/bin/keyd /usr/local/bin/keyd.rvaiya"
)

CONFIG_TEXT = """# Scent Cmd Shortcuts (managed by Scent)
# Tap Super for GNOME Overview; hold Super as macOS Cmd (Cmd+C, Cmd+V, Cmd+W,
# Cmd+T, Cmd+Q, Cmd+Tab, Cmd+Space). Physical Ctrl stays Ctrl so Ctrl+C and
# Ctrl+Z keep working in terminals.

[ids]
*

[main]
leftmeta = overload(scent_cmd, leftmeta)
rightmeta = overload(scent_cmd, rightmeta)

[scent_cmd:C]
space = A-space
q = A-f4
tab = A-tab
left = home
right = end
up = C-home
down = C-end
backspace = C-backspace

# Keep Super+Shift+V for the Scent Clipboard history while physical
# Ctrl+Shift+V stays untouched for terminal paste.
[scent_cmd+shift]
v = M-S-v
"""

_INSTALL_SCRIPT = f"""
set -e
conf_dir="$1"
conf_file="$2"
conf_src="$3"
find_keyd() {{
    for c in {KEYD_SCAN}; do
        if command -v "$c" >/dev/null 2>&1 || [ -x "$c" ]; then return 0; fi
    done
    return 1
}}
if ! find_keyd; then
    if command -v dnf >/dev/null 2>&1; then
        dnf install -y -q keyd
    elif command -v apt-get >/dev/null 2>&1; then
        DEBIAN_FRONTEND=noninteractive apt-get update -qq
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq keyd
    elif command -v pacman >/dev/null 2>&1; then
        pacman -Sy --noconfirm keyd
    else
        echo "No supported package manager found. Install keyd first." >&2
        exit 3
    fi
fi
mkdir -p "$conf_dir"
install -m 0644 "$conf_src" "$conf_file"
systemctl enable --now keyd >/dev/null 2>&1 || true
keyd_cmd=""
for c in {KEYD_SCAN}; do
    if command -v "$c" >/dev/null 2>&1 || [ -x "$c" ]; then keyd_cmd="$c"; break; fi
done
if [ -n "$keyd_cmd" ]; then
    "$keyd_cmd" reload >/dev/null 2>&1 || systemctl restart keyd >/dev/null 2>&1 || true
else
    systemctl restart keyd >/dev/null 2>&1 || true
fi
"""

_REMOVE_SCRIPT = f"""
set -e
conf_dir="$1"
conf_file="$2"
rm -f "$conf_file"
if ls "$conf_dir"/*.conf >/dev/null 2>&1; then
    keyd_cmd=""
    for c in {KEYD_SCAN}; do
        if command -v "$c" >/dev/null 2>&1 || [ -x "$c" ]; then keyd_cmd="$c"; break; fi
    done
    if [ -n "$keyd_cmd" ]; then
        "$keyd_cmd" reload >/dev/null 2>&1 || systemctl restart keyd >/dev/null 2>&1 || true
    else
        systemctl restart keyd >/dev/null 2>&1 || true
    fi
else
    systemctl disable --now keyd >/dev/null 2>&1 || true
fi
"""


def _run_privileged(command: Sequence[str]) -> bool:
    try:
        result = subprocess.run(
            list(command),
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


class KeydShortcutsManager:
    """Writes and removes Scent's keyd Command shortcuts."""

    def __init__(
        self,
        paths: AppPaths,
        *,
        runner: Optional[Callable[[Sequence[str]], bool]] = None,
        keyd_dir: Path = KEYD_DIR,
    ) -> None:
        self.paths = paths
        self._runner = runner or _run_privileged
        self.keyd_dir = Path(keyd_dir)
        self.state_file = paths.state_dir / "keyd-shortcuts.json"

    @property
    def conf_file(self) -> Path:
        return self.keyd_dir / CONF_NAME

    def pkexec(self) -> Optional[str]:
        return shutil.which("pkexec")

    def available(self) -> bool:
        return bool(self.pkexec())

    def is_enabled(self) -> bool:
        return self.state_file.exists()

    def _run_pkexec(self, script: str, args: list[str]) -> bool:
        pkexec = self.pkexec()
        if pkexec is None:
            raise ScentError(
                "pkexec is not available. Scent cannot ask for administrator "
                "rights on this system."
            )
        command = [pkexec, "sh", "-c", script, "_", *args]
        return bool(self._runner(command))

    def enable(self) -> None:
        if self.is_enabled():
            return
        work = self.paths.state_dir
        work.mkdir(parents=True, exist_ok=True)
        source = work / "scent-keyd-source.conf"
        try:
            source.write_text(CONFIG_TEXT, encoding="utf-8")
        except OSError as exc:
            raise ScentError(f"Could not write keyd config: {exc}") from exc
        try:
            ok = self._run_pkexec(
                _INSTALL_SCRIPT,
                [str(self.keyd_dir), str(self.conf_file), str(source)],
            )
        finally:
            try:
                source.unlink(missing_ok=True)
            except OSError:
                pass
        if not ok:
            raise ScentError(
                "The administrator sign-in was cancelled or failed. "
                "Install keyd first if the system has no keyd package."
            )
        try:
            atomic_write_json(
                self.state_file,
                {"version": 1, "enabled": True, "conf": str(self.conf_file)},
                mode=0o600,
            )
        except StorageError as exc:
            raise StorageError(f"Could not save keyd state: {exc}") from exc

    def disable(self) -> None:
        if not self.is_enabled():
            return
        ok = self._run_pkexec(
            _REMOVE_SCRIPT, [str(self.keyd_dir), str(self.conf_file)]
        )
        if not ok:
            raise ScentError(
                "The administrator sign-in was cancelled or failed. "
                "The keyd shortcuts are still on."
            )
        try:
            self.state_file.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"Could not remove keyd state: {exc}") from exc

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.enable()
        else:
            self.disable()
