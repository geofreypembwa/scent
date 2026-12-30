# Third-Party Notices

Scent is licensed under `GPL-3.0-only`. See `LICENSE` for the full license
text.

## Adapted GNOME Shell effect code

The following files under
`scent/data/extensions/scent-monitor@brisk.desktop/effects/` contain adapted
third-party code. Their original copyright and license notices are retained
in the source files.

### Compiz-alike effects

- Files: `magic_lamp.js`, `wobbly.js`, `wobbly_model.js`,
  `wobbly_feature.js`, `resize.js`.
- Upstream projects: Compiz-alike-magic-lamp-effect and
  Compiz-windows-effect for GNOME Shell.
- Copyright: Mauro Pepe.
- License: GPL-3.0-or-later.
- Adaptation: integrated into Scent Shell as in-process effects controlled by
  Scent's `shell-config.json`.

### Desktop Cube

- Files: `cube.js`, `cube_utils.js`, `cube_draggesture.js`,
  `cube_skybox.js`.
- Upstream project: Desktop Cube for GNOME Shell.
- Copyright: Simon Schneegans.
- License: GPL-3.0-or-later (SPDX notices retained).
- Adaptation: integrated into Scent Shell as an in-process workspace effect
  with simple default settings.

## Scent-owned effect code

`blur.js` and `glass.js` are Scent-owned implementations and are distributed
under the repository's GPL-3.0-only license.

## External assets

Scent does not bundle Apple resources. Users may import files from a local
folder for personal use; those files remain subject to their own upstream
terms.

Downloadable appearance assets (themes, cursors, icons, fonts, sounds, and
wallpapers listed in the pinned catalogs) are fetched from upstream HTTPS
sources only when the user enables the corresponding item and are subject to
their upstream licenses. Scent records and verifies hashes for these
downloads but does not redistribute the asset files in its source package.
