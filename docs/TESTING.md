# Testing and Verification

## Automated unit tests

The core test suite uses an isolated fake settings backend and temporary XDG
paths. It must never modify the developer's desktop settings, stylesheets, or
home data.

```bash
python3 -m compileall -q scent tests
python3 -m unittest discover -s tests -t .
```

Current observed result: **115 tests pass** via
`python3 -m unittest discover -s tests -t .`.

Test modules:

| File | Coverage |
| --- | --- |
| `tests/support.py` | Fake backend/specs, isolated `ControlService` harness, shared fixtures and helpers |
| `tests/test_settings.py` | Layout handling, CSS engine/rendering, capabilities, search |
| `tests/test_service.py` | Transactions, presets, pause/resume, profiles, recovery, extension and skip/rollback behavior |
| `tests/test_profiles.py` | Profile import/export/validation and version compatibility |
| `tests/test_assets.py` | Catalogs, hashes, downloads, archives, local imports, asset manager |
| `tests/test_diagnostics.py` | Compatibility and update checks |
| `tests/test_shell.py` | Shell options, add-on management, helper and extras |
| `tests/test_integrations.py` | dconf, terminal profile, GDM, keyd, slideshow, appearance sync |

Add tests for happy paths, validation failures, unavailable capabilities, and
rollback/idempotency whenever behavior changes.

## GUI smoke tests

GUI checks are display-gated and use isolated temporary paths.

```bash
python3 tests/gui_smoke.py
python3 tests/gui_smoke.py --real-backend
```

- The first mode simulates reduced capabilities using the fake backend.
- `--real-backend` reads the installed Gio settings backend only; it does not
  write desktop configuration.

## Full verification script

```bash
bash tests/verify.sh
```

The script runs:

1. Python compilation for `scent` and `tests`.
2. Core unit tests.
3. Desktop entry validation with `desktop-file-validate`.
4. Scalable icon XML validation with `xmllint` or Python's XML parser.
5. Both GUI smoke modes when `DISPLAY` or `WAYLAND_DISPLAY` is available.
6. When `uv` is installed: build wheel/sdist for version `0.0.1`, inspect
   wheel/sdist contents, install the wheel into a temporary venv, import the
   package, and launch the installed entry point in isolated state (with an
   isolated D-Bus session when `dbus-run-session` is available) when a display
   is available.

Commands requiring GTK, Libadwaita, PyGObject, `desktop-file-validate`, or
`glib-compile-schemas` need those system tools installed first.

## Applying the tests to a real session

After verifying a release in a disposable user session, check:

- Enabled extensions survive logout/login on Wayland.
- Shell Blur, Liquid Glass, Magic Lamp, Wobbly Windows, and Desktop Cube each
  toggle independently.
- Dynamic Island, desktop widgets, dock, Control Center, Spotlight, clipboard,
  and helper service work after a Shell restart or relogin.
- GDM and keyd switches run only their fixed commands and can be toggled back.
- Revert Scent Changes and Reset to GNOME Defaults preserve unrelated
  GSettings and stylesheet content.
