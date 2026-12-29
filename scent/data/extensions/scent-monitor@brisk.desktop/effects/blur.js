// Scent Shell: blur effect owned by Scent.
// Blurs the top bar with a blurred clone of the desktop background and gives
// Scent Shell surfaces a frosted look. No extra extension and no download.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const BLUR_RADIUS = 24;

export class BlurFeature {
    constructor() {
        this._destroyed = false;
        this._clone = null;
        this._blur = null;
        this._panelId = 0;
        this._monitorsId = 0;
        this._initId = 0;
        this._tries = 0;

        try {
            Main.layoutManager.uiGroup.add_style_class_name('scent-frosted');
        } catch (e) {
            // Keep going without the style class.
        }
        // The panel and the background group may not exist yet while the
        // extension starts. Try again for a few seconds until both exist.
        this._initId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 200, () => {
            this._tries++;
            this._addPanelBlur();
            if (this._clone || this._tries >= 50) {
                this._initId = 0;
                return GLib.SOURCE_REMOVE;
            }
            return GLib.SOURCE_CONTINUE;
        });
        try {
            this._monitorsId = Main.layoutManager.connect('monitors-changed', () => {
                this._removePanelBlur();
                this._addPanelBlur();
            });
        } catch (e) {
            this._monitorsId = 0;
        }
    }

    _addPanelBlur() {
        if (this._destroyed || this._clone)
            return;
        if (!Shell.BlurEffect)
            return;
        try {
            const background = Main.layoutManager._backgroundGroup;
            const panel = Main.panel;
            if (!background || !panel)
                return;
            const clone = new Clutter.Clone({
                source: background,
                reactive: false,
                name: 'scent-blur-clone',
            });
            const blur = new Shell.BlurEffect({
                mode: Shell.BlurMode.ACTOR,
                radius: BLUR_RADIUS,
                brightness: 0.92,
            });
            clone.add_effect(blur);
            const parent = background.get_parent();
            if (parent) {
                parent.insert_child_above(clone, background);
            } else {
                Main.layoutManager.uiGroup.insert_child_above(clone, null);
            }
            this._clone = clone;
            this._blur = blur;
            this._panelId = panel.connect('notify::allocation', () => {
                this._syncGeometry();
            });
            this._syncGeometry();
        } catch (e) {
            this._removePanelBlur();
            logError(e, 'Scent Shell: could not add the top bar blur');
        }
    }

    _syncGeometry() {
        if (this._destroyed || !this._clone)
            return;
        try {
            const panel = Main.panel;
            const monitor = Main.layoutManager.primaryMonitor;
            if (!panel || !monitor)
                return;
            const [px, py] = panel.get_transformed_position();
            const x = Math.round(px);
            const y = Math.round(py);
            const width = Math.max(1, Math.round(panel.width) || monitor.width);
            const height = Math.max(32, Math.round(panel.height) || 32);
            this._clone.set_position(x, y);
            this._clone.set_size(width, height);
            if (this._blur)
                this._blur.radius = Math.min(BLUR_RADIUS, Math.max(8, height));
        } catch (e) {
            // Keep the last size.
        }
    }

    _removePanelBlur() {
        if (this._panelId && Main.panel) {
            try {
                Main.panel.disconnect(this._panelId);
            } catch (e) {
                // Ignore.
            }
        }
        this._panelId = 0;
        if (this._clone) {
            try {
                this._clone.destroy();
            } catch (e) {
                // Ignore.
            }
        }
        this._clone = null;
        this._blur = null;
    }

    destroy() {
        this._destroyed = true;
        if (this._initId) {
            GLib.source_remove(this._initId);
            this._initId = 0;
        }
        this._removePanelBlur();
        if (this._monitorsId) {
            try {
                Main.layoutManager.disconnect(this._monitorsId);
            } catch (e) {
                // Ignore.
            }
        }
        this._monitorsId = 0;
        try {
            Main.layoutManager.uiGroup.remove_style_class_name('scent-frosted');
        } catch (e) {
            // Ignore.
        }
    }
}
