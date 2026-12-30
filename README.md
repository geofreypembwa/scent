# Scent

Scent is a native GTK 4 and Libadwaita desktop customization suite for GNOME.
It combines one-click presets, 92 schema-driven controls, reversible assets,
Scent Shell effects and extensions, diagnostics, profiles, and recovery in a
single application.

Current version: `0.0.1` (ongoing work is tracked under `Unreleased`).
License: `GPL-3.0-only`.

## Highlights

- **Presets**: macKali, Windows 11 Fluent, Minimalist Snappy, and Stock GNOME.
  Presets cover pinned assets, settings, managed CSS, Scent Shell options and
  effects, Scent Shell extensions, and the Scent terminal profile. Unexpected
  failures roll back completed work.
- **92 registered controls**: 86 native GSettings controls and 6 managed CSS
  controls, rendered from shared metadata into Windows, Top Bar, Appearance,
  System, Input, Background, Notifications, and Shortcuts pages.
- **Customize**: pinned GTK themes, cursors, wallpapers, Inter font, macKali
  sound theme, GTK 4 and GTK 3 traffic-light buttons, auto light/dark sync,
  wallpaper slideshow, and local-only Apple resource imports.
- **Monitor and diagnostics**: live CPU, memory, temperature, storage,
  network, and battery readings; read-only compatibility reporting for schema
  gaps and GNOME Shell extensions; manual-only update checks.
- **Scent Shell**: a bundled GNOME Shell extension with menu bar, Dynamic
  Island, desktop widgets (clock/calendar, world clocks, opt-in weather, local
  sunset/sunrise, gravity), dock, Control Center, Spotlight, and five built-in
  effects: Shell Blur, Liquid Glass, Magic Lamp, Wobbly Windows, and Desktop
  Cube.
- **Clipboard History**: a second bundled extension with history sizes 1–100,
  `Super+Shift+V`, memory-only mode, and clear on lock. Scent Helper provides
  stats, clipboard, options, and indicators on the session D-Bus.
- **Desktop extras**: GNOME Terminal profile, opt-in GDM login screen theme,
  and opt-in Super-as-Command shortcuts through keyd.
- **Safe reversal**: transactional writes, a crash-recovery journal,
  first-touch ownership ledger, marked CSS blocks with backups, in-session
  undo, pause/resume, per-control restore, Revert Scent Changes, and Reset to
  GNOME Defaults.
- **Profiles**: private `.scent` files using format version 4, with version 2
  and 3 documents still readable.
- **Search and review**: global ranked search across controls, a live Review
  Changes dialog, and capability detection that disables unavailable controls
  with reasons.

## Safety and privacy

- Scent preserves all content outside its marked CSS blocks and does not use
  `dconf reset -f`.
- Asset downloads use fixed HTTPS URLs, size limits, pinned SHA-256 hashes,
  and safe archive extraction. Local Apple files are only read from the folder
  you choose.
- No outbound requests happen by default. Network access occurs only for
  user-requested asset downloads, manual update checks, and the explicitly
  enabled Weather widget.
- Root access is limited to one fixed `pkexec` command per opt-in GDM theme or
  keyd shortcut action. No password is stored and no root daemon runs.
- Scent manages only its own two bundled GNOME Shell extensions and never
  edits third-party extensions.

See [docs/SAFETY.md](docs/SAFETY.md) and
[docs/SHELL_EXTENSIONS.md](docs/SHELL_EXTENSIONS.md).

## Compatibility

- GNOME 48 through GNOME 51.
- Python 3.10+, PyGObject 3.46+, GTK 4.10+, Libadwaita 1.5+.
- Validated against GNOME Shell 51.2 on Fedora 45 and a simulated reduced
  capability set.

Missing schemas or keys leave affected controls disabled with a reason.
Managed GTK CSS does not restyle GNOME Shell itself, and GNOME Shell
extensions are only partly replaceable with native settings. See
[docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## Install and run

Install system GTK, Libadwaita, PyGObject, and schema tools first:

```bash
# Fedora
sudo dnf install python3-gobject gtk4 libadwaita glib2 desktop-file-utils

# Ubuntu 24.04
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

Run from a checkout:

```bash
python3 -m scent
```

Install from a checkout or built wheel:

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install .
.venv/bin/scent
```

Build packages with `uv build`. See [docs/PACKAGING.md](docs/PACKAGING.md) for
package contents, installation details, and uninstall steps.

## Verify

```bash
python3 -m compileall -q scent tests
python3 -m unittest discover -s tests -t .
python3 tests/gui_smoke.py
bash tests/verify.sh
```

Core tests use a fake settings backend and temporary XDG paths. GUI smoke
tests are display-gated. See [docs/TESTING.md](docs/TESTING.md).

## Documentation

- [docs/README.md](docs/README.md): documentation index
- [docs/AGENTS.md](docs/AGENTS.md): repository rules for contributors/agents
- [docs/PROGRESS.md](docs/PROGRESS.md): current status and next steps
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): package layout and data flows
- [docs/FEATURES.md](docs/FEATURES.md): complete feature inventory
- [docs/SAFETY.md](docs/SAFETY.md): transactions, rollback, and boundaries
- [docs/SHELL_EXTENSIONS.md](docs/SHELL_EXTENSIONS.md): Shell add-ons and effects
- [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md): GNOME support and replacements
- [docs/TESTING.md](docs/TESTING.md): tests and verification
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md): setup and change workflows
- [docs/PACKAGING.md](docs/PACKAGING.md): build and release steps
- [docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md): adapted code notices

## License

Scent is free software licensed under the GNU General Public License, version
3 only (`GPL-3.0-only`). See [LICENSE](LICENSE).
