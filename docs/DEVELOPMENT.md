# Development

## Setup

Install Python 3.10+, PyGObject 3.46+, GTK 4.10+, Libadwaita 1.5+,
`desktop-file-validate`, and `glib-compile-schemas` using the system package
manager. Runtime package examples:

```bash
# Fedora
sudo dnf install python3-gobject gtk4 libadwaita glib2 desktop-file-utils

# Ubuntu 24.04
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

For a source checkout, run from the repository root:

```bash
python3 -m scent
```

Or install in a virtual environment that inherits system GTK/PyGObject:

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e .
.venv/bin/scent
```

## Common workflows

### Adding or changing a control

1. Define or update the control in `scent/core/settings/registry.py` using its
   schema/key or managed CSS feature and available choices/bounds.
2. Assign it to the correct capability page in
   `scent/core/settings/capabilities.py`.
3. Apply it through `ControlService` transactions; do not write GSettings or
   CSS directly from UI code.
4. Add tests in the matching test module under `tests/`.
5. Update `docs/FEATURES.md`, counts in `README.md` if changed, and
   `CHANGELOG.md`.

### Adding a preset

1. Define the preset values, assets, shell options, add-ons, and terminal
   settings in `scent/core/settings/registry.py`.
2. Verify expected unavailable items are skipped and unexpected failures roll
   back through `PresetApplier`.
3. Add tests in `tests/test_service.py`.

### Adding an asset

1. Add a pinned entry with fixed HTTPS URL and SHA-256 to the relevant catalog
   in `scent/core/assets/`.
2. Use normal file resources and ledger ownership; do not add uninstall logic
   outside the asset manager.
3. Add extraction/hash/path validation tests and a rollback test.

### Changing shell integration

- Shell configuration is shared through `scent/core/shell/config.py`.
- Scent-owned extensions live in `scent/data/extensions/`.
- Keep adapted effect notices intact and update
  `docs/THIRD_PARTY_NOTICES.md` when adding adapted code.
- Avoid adding third-party extension installation or startup network access.

### Changing UI

- Keep GTK work on the main thread and run blocking work through existing
  worker helpers.
- Put pages in `scent/ui/pages/`; shared widgets and dialogs belong in
  `scent/ui/common.py`.
- Pass fake/isolated services for GUI smoke coverage when practical.

## Running checks

```bash
python3 -m compileall -q scent tests
python3 -m unittest discover -s tests -t .
python3 tests/gui_smoke.py
bash tests/verify.sh
```

Follow `docs/AGENTS.md` for safety invariants, compatibility contracts, and
documentation discipline. Do not bump the `0.0.1` version or commit changes
unless requested.
