# Scent

Scent is a native GNOME desktop customization application built with GTK 4,
Libadwaita, and Python. It changes supported GSettings keys and a bounded block
in your GTK 4 stylesheet without installing JavaScript extensions.

## Features

- One-click presets for common desktop layouts, plus a Stock GNOME reset.
- Window button placement and visibility while keeping special layout tokens
  such as `icon`, `appmenu`, and `menu`.
- Window focus, titlebar double-click, edge tiling, and touchpad controls.
- Top bar clock, battery percentage, and compact header styling.
- Color scheme, accent color, animations, text scaling, rounded corners, and
  window outlines.
- Versioned `.scent` profiles for saving and restoring supported settings.
- Transaction rollback, first-touch ownership records, and startup recovery for
  interrupted changes.

## Safety and reversal

Scent preserves all content outside its managed block in
`~/.config/gtk-4.0/gtk.css` and writes a one-time backup of the original
stylesheet before its first modification. A transaction that fails partway
through restores the settings and stylesheet captured before it started.

## Running Scent

From the project root:

```bash
python3 main.py
```

Or as a module:

```bash
python3 -m scent
```

After installing the package, launch the `scent` command or the desktop entry.

## Running Tests

The test suite uses an isolated fake settings backend and temporary XDG paths.

```bash
python3 -m unittest discover -s tests -t . -v
```

The tests do not change desktop settings or your GTK stylesheet.
