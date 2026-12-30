# Packaging and Release

## Versioning

- Current version: `0.0.1`.
- Keep ongoing changes under `## Unreleased` in `CHANGELOG.md`.
- Do not bump the version or prepare a release without an explicit request.
- Version strings must stay consistent across `pyproject.toml`,
  `scent/__init__.py`, and the `0.0.1` checks in `tests/verify.sh`.

## Build

```bash
uv build
```

This produces in `dist/`:

- `scent_desktop-0.0.1-py3-none-any.whl`
- `scent_desktop-0.0.1.tar.gz`

Without `uv`, standard setuptools build frontends can be used, for example:

```bash
python3 -m build
```

## Wheel contents

- Python package `scent/` including `core/`, `ui/`, and `ui/pages/`.
- Bundled CSS `scent/data/*.css`.
- Bundled extension trees and schemas under `scent/data/extensions/`.
- Console script `scent = scent.app:main`.
- Application desktop file installed under
  `share/applications/com.brisk.desktop.scent.desktop`.
- Scalable icon installed under
  `share/icons/hicolor/scalable/apps/com.brisk.desktop.scent.svg`.
- Package metadata and `GPL-3.0-only` license files.

The wheel does not install system GTK, Libadwaita, PyGObject, or
`glib-compile-schemas`; those remain system dependencies.

## Source distribution contents

`MANIFEST.in` includes:

- `README.md`, `CHANGELOG.md`, and `LICENSE`.
- `docs/*.md`.
- `data/`.
- `scent/data/` CSS, JSON, JavaScript, and schema XML.
- `tests/` Python and shell files.

## Installation

System runtime packages are required, for example:

```bash
# Fedora
sudo dnf install python3-gobject gtk4 libadwaita glib2 desktop-file-utils

# Ubuntu 24.04
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

Install the wheel or source checkout:

```bash
pip install --user dist/scent_desktop-0.0.1-py3-none-any.whl
# or from a checkout
pip install --user .
```

For an isolated tool environment that can still see system GTK bindings, use
a virtual environment with `--system-site-packages` or a pipx/uv tool
installation configured to allow system site packages.

## Uninstalling

1. Open Recovery and run **Revert Scent Changes** or **Reset to GNOME
   Defaults**.
2. Disable Scent Shell, Clipboard History, Terminal Profile, GDM theme, keyd
   shortcuts, and Slideshow from Scent if they are enabled.
3. Remove the Python package or virtual environment.
4. Optionally remove `~/.local/share/scent` and `~/.local/state/scent`.
5. Do not delete `~/.config/gtk-4.0/gtk.css` wholesale; it may contain
   non-Scent stylesheet content.

## Release checklist

- [ ] `python3 -m compileall -q scent tests`
- [ ] `python3 -m unittest discover -s tests -t .`
- [ ] `bash tests/verify.sh` passes
- [ ] Manual GUI/GNOME Shell checks completed on a test session
- [ ] `README.md`, `docs/`, and `CHANGELOG.md` match behavior
- [ ] Version and changelog release changes requested and applied explicitly
