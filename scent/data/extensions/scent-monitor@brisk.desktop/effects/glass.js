// Scent Shell: Liquid Glass look owned by Scent.
// Adds glass tint, gradient, and bright edges to the top bar and Scent Shell
// surfaces with stylesheet classes. No extra extension and no download.

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const GROUP_CLASS = 'scent-glass';
const PANEL_CLASS = 'scent-glass-panel';

export class GlassFeature {
    constructor() {
        this._destroyed = false;
        try {
            Main.layoutManager.uiGroup.add_style_class_name(GROUP_CLASS);
        } catch (e) {
            // Ignore.
        }
        try {
            Main.panel.add_style_class_name(PANEL_CLASS);
        } catch (e) {
            // Ignore.
        }
    }

    destroy() {
        this._destroyed = true;
        try {
            Main.layoutManager.uiGroup.remove_style_class_name(GROUP_CLASS);
        } catch (e) {
            // Ignore.
        }
        try {
            Main.panel.remove_style_class_name(PANEL_CLASS);
        } catch (e) {
            // Ignore.
        }
    }
}
