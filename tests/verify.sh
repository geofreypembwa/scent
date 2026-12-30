#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

TMP_DIR=""
cleanup() {
    if [ -n "$TMP_DIR" ]; then
        rm -rf "$TMP_DIR"
    fi
}
trap cleanup EXIT

step() {
    printf '\n== %s ==\n' "$1"
}

step "Python compilation"
python3 -m compileall -q scent tests

step "Core unit tests"
python3 -m unittest discover -s tests -t .

step "Desktop entry validation"
desktop-file-validate data/com.brisk.desktop.scent.desktop

step "Scalable icon XML validation"
if command -v xmllint >/dev/null 2>&1; then
    xmllint --noout data/icons/hicolor/scalable/apps/com.brisk.desktop.scent.svg
else
    python3 - <<'PY'
from pathlib import Path
import xml.etree.ElementTree as ET

ET.parse(Path("data/icons/hicolor/scalable/apps/com.brisk.desktop.scent.svg"))
print("SVG parsed successfully")
PY
fi

if [ -n "${WAYLAND_DISPLAY:-}" ] || [ -n "${DISPLAY:-}" ]; then
    step "GUI smoke: simulated reduced capabilities"
    env GSETTINGS_BACKEND=memory python3 tests/gui_smoke.py

    step "GUI smoke: real Gio settings backend (read-only)"
    python3 tests/gui_smoke.py --real-backend
else
    step "GUI smoke skipped (no DISPLAY or WAYLAND_DISPLAY)"
fi

if ! command -v uv >/dev/null 2>&1; then
    step "Package build skipped (uv is not installed)"
    exit 0
fi

TMP_DIR="$(mktemp -d)"
DIST_DIR="$TMP_DIR/dist"
VENV_DIR="$TMP_DIR/venv"

step "Build wheel and source distribution"
uv build --out-dir "$DIST_DIR"

WHEEL="$(python3 - "$DIST_DIR" <<'PY'
from pathlib import Path
import sys

matches = sorted(Path(sys.argv[1]).glob("scent_desktop-0.0.1-*.whl"))
if len(matches) != 1:
    raise SystemExit(f"expected one 0.0.1 wheel, found {matches}")
print(matches[0])
PY
)"
SDIST="$(python3 - "$DIST_DIR" <<'PY'
from pathlib import Path
import sys

matches = sorted(Path(sys.argv[1]).glob("scent_desktop-0.0.1.tar.gz"))
if len(matches) != 1:
    raise SystemExit(f"expected one 0.0.1 sdist, found {matches}")
print(matches[0])
PY
)"

step "Inspect built artifacts"
python3 - "$WHEEL" "$SDIST" <<'PY'
from pathlib import Path
import sys
import tarfile
import zipfile

wheel = Path(sys.argv[1])
sdist = Path(sys.argv[2])

with zipfile.ZipFile(wheel) as archive:
    names = set(archive.namelist())
    assert "scent/app.py" in names, "wheel is missing scent.app"
    assert "scent/ui/window.py" in names, "wheel is missing the main window"
    assert (
        "scent/ui/pages/capability.py" in names
    ), "wheel is missing generated capability pages"
    assert "scent/ui/pages/profiles.py" in names, "wheel is missing profiles page"
    assert (
        "scent/core/settings/registry.py" in names
    ), "wheel is missing settings registry"
    assert (
        "scent/core/transactions/service.py" in names
    ), "wheel is missing transaction service"
    assert (
        "scent/data/extensions/scent-monitor@brisk.desktop/metadata.json"
        in names
    ), "wheel is missing the Scent Shell extension"
    assert (
        "scent_desktop-0.0.1.data/data/share/applications/"
        "com.brisk.desktop.scent.desktop" in names
    ), "wheel is missing the desktop entry"
    assert (
        "scent_desktop-0.0.1.data/data/share/icons/hicolor/scalable/apps/"
        "com.brisk.desktop.scent.svg" in names
    ), "wheel is missing the application icon"
    entry_points = archive.read(
        "scent_desktop-0.0.1.dist-info/entry_points.txt"
    ).decode("utf-8")
    assert "scent = scent.app:main" in entry_points, entry_points
    metadata = archive.read(
        "scent_desktop-0.0.1.dist-info/METADATA"
    ).decode("utf-8")
    assert "Version: 0.0.1" in metadata

with tarfile.open(sdist) as archive:
    names = set(archive.getnames())
    prefix = "scent_desktop-0.0.1/"
    for required in (
        "pyproject.toml",
        "README.md",
        "CHANGELOG.md",
        "MANIFEST.in",
        "scent/__init__.py",
        "scent/core/settings/registry.py",
        "scent/core/transactions/service.py",
        "scent/core/workflows/presets.py",
        "scent/ui/window.py",
        "scent/ui/pages/capability.py",
        "docs/README.md",
        "docs/AGENTS.md",
        "docs/PROGRESS.md",
        "tests/support.py",
        "tests/test_service.py",
        "tests/gui_smoke.py",
        "tests/verify.sh",
        "data/com.brisk.desktop.scent.desktop",
        "data/icons/hicolor/scalable/apps/com.brisk.desktop.scent.svg",
    ):
        assert prefix + required in names, f"sdist is missing {required}"
print(f"Artifacts OK: {wheel.name}, {sdist.name}")
PY

step "Install wheel into a temporary environment"
python3 -m venv --system-site-packages "$VENV_DIR"
uv pip install --python "$VENV_DIR/bin/python" --no-deps "$WHEEL"
test -x "$VENV_DIR/bin/scent"

(
    cd "$TMP_DIR"
    env -u PYTHONPATH "$VENV_DIR/bin/python" - "$VENV_DIR" <<'PY'
from importlib.metadata import version
from pathlib import Path
import sys

import scent
import scent.app

assert scent.__version__ == "0.0.1"
assert version("scent-desktop") == "0.0.1"
assert callable(scent.app.main)
venv = Path(sys.argv[1])
desktop = venv / "share/applications/com.brisk.desktop.scent.desktop"
icon = venv / "share/icons/hicolor/scalable/apps/com.brisk.desktop.scent.svg"
assert desktop.is_file(), f"installed desktop entry missing: {desktop}"
assert icon.is_file(), f"installed icon missing: {icon}"
assert "Exec=scent" in desktop.read_text(encoding="utf-8")
print("Installed package imports and data files OK")
PY
)

if [ -n "${WAYLAND_DISPLAY:-}" ] || [ -n "${DISPLAY:-}" ]; then
    step "Installed scent entry point launches in isolated state"
    if command -v dbus-run-session >/dev/null 2>&1; then
        DBUS_RUN=(dbus-run-session --)
    else
        DBUS_RUN=()
    fi
    "${DBUS_RUN[@]}" env -u PYTHONPATH \
        -u SCENT_GTK4_CSS_PATH \
        -u SCENT_PROFILES_DIR \
        XDG_CONFIG_HOME="$TMP_DIR/xdg-config" \
        XDG_DATA_HOME="$TMP_DIR/xdg-data" \
        XDG_STATE_HOME="$TMP_DIR/xdg-state" \
        XDG_CACHE_HOME="$TMP_DIR/xdg-cache" \
        GSETTINGS_BACKEND=memory \
        GTK_A11Y=none \
        python3 - "$VENV_DIR/bin/scent" "$TMP_DIR" <<'PY'
from pathlib import Path
import os
import subprocess
import sys
import time

entry_point = sys.argv[1]
cwd = sys.argv[2]
environment = os.environ.copy()
process = subprocess.Popen(
    [entry_point],
    cwd=cwd,
    env=environment,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
)
time.sleep(1.5)
if process.poll() is not None:
    stdout, stderr = process.communicate()
    raise SystemExit(
        f"installed entry point exited early with {process.returncode}\n"
        f"stdout:\n{stdout}\nstderr:\n{stderr}"
    )
process.terminate()
try:
    stdout, stderr = process.communicate(timeout=8)
except subprocess.TimeoutExpired:
    process.kill()
    stdout, stderr = process.communicate()
if "Traceback (most recent call last)" in stderr or "Traceback (most recent call last)" in stdout:
    raise SystemExit(f"installed entry point raised an error:\n{stdout}\n{stderr}")
Path(cwd, "installed-entrypoint.stderr").write_text(stderr, encoding="utf-8")
print("Installed scent entry point stayed running and terminated cleanly")
PY
else
    step "Installed GUI entry point launch skipped (no display)"
fi

step "All verification checks passed"
