// Scent Clipboard History: keeps copied text in the Scent helper and shows
// the list in a top bar menu.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

const HELPER_NAME = 'org.brisk.Scent.Helper';
const HELPER_PATH = '/org/brisk/Scent/Helper';
const HELPER_IFACE = 'org.brisk.Scent.Helper';
const CLIPBOARD_TYPE = St.ClipboardType.CLIPBOARD;
const PREVIEW_LENGTH = 55;
const CALL_TIMEOUT_MS = 1000;

function previewText(text) {
    const clean = String(text).replace(/\s+/g, ' ').trim();
    if (clean.length <= PREVIEW_LENGTH)
        return clean;
    return `${clean.slice(0, PREVIEW_LENGTH)}…`;
}

class ScentClipboardButton extends PanelMenu.Button {
    static {
        GObject.registerClass(this);
    }

    constructor() {
        super(0.0, 'Scent Clipboard');
        this._destroyed = false;
        this._proxy = null;
        this._cancellable = new Gio.Cancellable();
        this._lastText = null;
        this._selectionId = 0;
        this._clipboard = St.Clipboard.get_default();

        const metaDisplay = Shell.Global.get().get_display();
        this._selection = metaDisplay.get_selection();
        this._selectionId = this._selection.connect(
            'owner-changed',
            (_selection, selectionType) => {
                if (selectionType === Meta.SelectionType.SELECTION_CLIPBOARD)
                    this._readClipboard();
            });

        this.add_child(new St.Icon({
            icon_name: 'edit-paste-symbolic',
            style_class: 'system-status-icon',
        }));

        this._section = new PopupMenu.PopupMenuSection();
        this.menu.addMenuItem(this._section);
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._clearItem = new PopupMenu.PopupMenuItem('Clear History');
        this._clearItem.connect('activate', () => this._clearHistory());
        this.menu.addMenuItem(this._clearItem);

        this.menu.connect('open-state-changed', (_menu, isOpen) => {
            if (isOpen)
                this._refreshHistory();
        });

        this._setHistory([]);
        this._refreshHistory();
        this._readClipboard();
    }

    _ensureProxy() {
        if (this._proxy)
            return this._proxy;
        try {
            this._proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.NONE,
                null,
                HELPER_NAME,
                HELPER_PATH,
                HELPER_IFACE,
                null);
        } catch (e) {
            this._proxy = null;
        }
        return this._proxy;
    }

    _readClipboard() {
        if (this._destroyed)
            return;
        this._clipboard.get_content(
            CLIPBOARD_TYPE,
            'text/plain;charset=utf-8',
            (_clipboard, bytes) => {
                if (this._destroyed || !bytes || bytes.get_size() === 0)
                    return;
                let text;
                try {
                    text = new TextDecoder('utf-8').decode(bytes.get_data());
                } catch (e) {
                    return;
                }
                if (!text || !text.trim() || text === this._lastText)
                    return;
                this._lastText = text;
                this._addItem(text);
            });
    }

    _addItem(text) {
        const proxy = this._ensureProxy();
        if (!proxy)
            return;
        try {
            proxy.call(
                'AddClipboardItem',
                new GLib.Variant('(s)', [text]),
                Gio.DBusCallFlags.NONE,
                CALL_TIMEOUT_MS,
                this._cancellable,
                null);
        } catch (e) {
            return;
        }
        this._refreshHistory();
    }

    _refreshHistory() {
        if (this._destroyed)
            return;
        const proxy = this._ensureProxy();
        if (!proxy)
            return;
        try {
            proxy.call(
                'GetClipboardHistory',
                null,
                Gio.DBusCallFlags.NONE,
                CALL_TIMEOUT_MS,
                this._cancellable,
                (p, result) => {
                    if (this._destroyed)
                        return;
                    try {
                        const reply = p.call_finish(result);
                        const [payload] = reply.deep_unpack();
                        const items = JSON.parse(payload);
                        if (Array.isArray(items))
                            this._setHistory(items.map(String));
                    } catch (e) {
                        // Helper is not running: keep the last shown list.
                    }
                });
        } catch (e) {
            return;
        }
    }

    _setHistory(items) {
        this._section.removeAll();
        if (!items.length) {
            this._section.addMenuItem(
                new PopupMenu.PopupMenuItem('Clipboard history is empty', {
                    reactive: false,
                }));
            return;
        }
        for (const text of items) {
            const item = new PopupMenu.PopupMenuItem(previewText(text));
            item.connect('activate', () => this._copyItem(text));
            this._section.addMenuItem(item);
        }
    }

    _copyItem(text) {
        this._lastText = text;
        this._clipboard.set_text(CLIPBOARD_TYPE, text);
    }

    _clearHistory() {
        const proxy = this._ensureProxy();
        if (proxy) {
            try {
                proxy.call(
                    'ClearClipboardHistory',
                    null,
                    Gio.DBusCallFlags.NONE,
                    CALL_TIMEOUT_MS,
                    this._cancellable,
                    null);
            } catch (e) {
                // Ignore: the list still clears below.
            }
        }
        this._setHistory([]);
    }

    destroy() {
        this._destroyed = true;
        if (this._selectionId) {
            this._selection.disconnect(this._selectionId);
            this._selectionId = 0;
        }
        this._cancellable.cancel();
        super.destroy();
    }
}

let button = null;
let settings = null;
const CLIPBOARD_BINDING = 'toggle-clipboard';

export default class ScentClipboardExtension extends Extension {
    enable() {
        button = new ScentClipboardButton();
        Main.panel.addToStatusArea('scent-clipboard', button, 1, 'right');
        try {
            settings = this.getSettings();
            Main.wm.addKeybinding(
                CLIPBOARD_BINDING,
                settings,
                Meta.KeyBindingFlags.NONE,
                Shell.ActionMode.ALL,
                () => {
                    if (button)
                        button.menu.open();
                });
        } catch (e) {
            settings = null;
        }
    }

    disable() {
        if (settings) {
            try {
                Main.wm.removeKeybinding(CLIPBOARD_BINDING);
            } catch (e) {
                // Keybinding was not registered.
            }
            settings = null;
        }
        if (button) {
            button.destroy();
            button = null;
        }
    }
}
