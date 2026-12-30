// Scent Shell: top bar stats, menu bar, Dynamic Island, desktop widgets,
// dock, Control Center, and Spotlight. Scent manages this extension.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import Soup from 'gi://Soup';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {BlurFeature} from './effects/blur.js';
import {GlassFeature} from './effects/glass.js';
import {MagicLampFeature} from './effects/magic_lamp.js';
import {WobblyWindowsFeature} from './effects/wobbly_feature.js';
import {DesktopCubeFeature} from './effects/cube.js';

const HELPER_NAME = 'org.brisk.Scent.Helper';
const HELPER_PATH = '/org/brisk/Scent/Helper';
const HELPER_IFACE = 'org.brisk.Scent.Helper';
const REFRESH_SECONDS = 2;
const CONFIG_REFRESH_SECONDS = 5;
const CALL_TIMEOUT_MS = 1000;
const CLIPBOARD_TYPE = St.ClipboardType.CLIPBOARD;

const DEFAULT_CONFIG = {
    menu_bar: false,
    dynamic_island: false,
    desktop_widgets: false,
    dock: false,
    control_center: false,
    spotlight: false,
    clipboard_size: 25,
    memory_only: false,
    clear_on_lock: false,
    auto_light_dark: false,
    world_clocks: '',
    weather: false,
    weather_city: '',
    latitude: '',
    longitude: '',
    sun_widget: false,
    widget_gravity: false,
    blur: false,
    liquid_glass: false,
    magic_lamp: false,
    wobbly_windows: false,
    desktop_cube: false,
};

const FEATURE_KEYS = [
    'menu_bar',
    'dynamic_island',
    'desktop_widgets',
    'dock',
    'control_center',
    'spotlight',
    'blur',
    'liquid_glass',
    'magic_lamp',
    'wobbly_windows',
    'desktop_cube',
];
const WEATHER_REFRESH_SECONDS = 1200;

const STATS_ROWS = [
    ['cpu', 'Processor'],
    ['memory', 'Memory'],
    ['temperature', 'Temperature'],
    ['storage', 'Storage'],
    ['network', 'Network'],
    ['battery', 'Battery'],
];

function formatBytes(value) {
    if (value === null || value === undefined)
        return 'Unavailable';
    let size = Number(value);
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let unit = 0;
    while (Math.abs(size) >= 1024 && unit < units.length - 1) {
        size /= 1024;
        unit++;
    }
    return unit === 0
        ? `${size.toFixed(0)} ${units[unit]}`
        : `${size.toFixed(1)} ${units[unit]}`;
}

function formatPercent(value) {
    if (value === null || value === undefined)
        return '...';
    return `${Math.round(Number(value))}%`;
}

function formatRate(value) {
    if (value === null || value === undefined)
        return 'Measuring...';
    return `${formatBytes(value)}/s`;
}

function previewText(text) {
    const clean = String(text).replace(/\s+/g, ' ').trim();
    if (clean.length <= 55)
        return clean;
    return `${clean.slice(0, 52)}...`;
}

function parseConfig(text) {
    try {
        const raw = JSON.parse(text);
        const config = {...DEFAULT_CONFIG};
        for (const key of Object.keys(DEFAULT_CONFIG)) {
            if (raw && typeof raw[key] === typeof DEFAULT_CONFIG[key])
                config[key] = raw[key];
        }
        if (typeof config.world_clocks !== 'string')
            config.world_clocks = '';
        return config;
    } catch (e) {
        return {...DEFAULT_CONFIG};
    }
}

class HelperAccess {
    constructor() {
        this._destroyed = false;
        this._cancellable = new Gio.Cancellable();
        this._proxy = null;
    }

    ensureProxy(callback) {
        if (this._destroyed)
            return;
        if (this._proxy) {
            callback(this._proxy);
            return;
        }
        Gio.DBusProxy.new_for_bus(
            Gio.BusType.SESSION,
            Gio.DBusProxyFlags.NONE,
            null,
            HELPER_NAME,
            HELPER_PATH,
            HELPER_IFACE,
            this._cancellable,
            (source, result) => {
                if (this._destroyed)
                    return;
                let proxy = null;
                try {
                    proxy = Gio.DBusProxy.new_for_bus_finish(result);
                } catch (e) {
                    proxy = null;
                }
                this._proxy = proxy;
                callback(proxy);
            });
    }

    call(method, variant, callback, onError) {
        this.ensureProxy(proxy => {
            if (!proxy) {
                if (onError)
                    onError();
                return;
            }
            try {
                proxy.call(
                    method,
                    variant,
                    Gio.DBusCallFlags.NONE,
                    CALL_TIMEOUT_MS,
                    this._cancellable,
                    (p, result) => {
                        if (this._destroyed)
                            return;
                        try {
                            const reply = p.call_finish(result);
                            callback(reply ? reply.deep_unpack() : []);
                        } catch (e) {
                            if (onError)
                                onError();
                        }
                    });
            } catch (e) {
                if (onError)
                    onError();
            }
        });
    }

    getConfig(callback, onError) {
        this.call('GetConfig', null, values => {
            callback(parseConfig(values[0]));
        }, onError);
    }

    destroy() {
        this._destroyed = true;
        this._proxy = null;
        this._cancellable.cancel();
    }
}

// ---------------------------------------------------------------------------
// Top bar monitor
// ---------------------------------------------------------------------------

class ScentMonitorButton extends PanelMenu.Button {
    static {
        GObject.registerClass(this);
    }

    constructor(helper) {
        super(0.0, 'Scent Monitor');
        this._destroyed = false;
        this._helper = helper;
        this._timerId = 0;
        this._items = new Map();
        this._titles = new Map(STATS_ROWS);

        this.label = new St.Label({
            text: 'Scent',
            y_align: Clutter.ActorAlign.CENTER,
            style_class: 'scent-monitor-label',
        });
        this.add_child(this.label);

        this.menu.removeAll();
        for (const [key, title] of STATS_ROWS) {
            const item = new PopupMenu.PopupMenuItem(title, {
                reactive: false,
            });
            this.menu.addMenuItem(item);
            this._items.set(key, item);
        }
    }

    start() {
        this._refresh();
        this._timerId = GLib.timeout_add_seconds(
            GLib.PRIORITY_DEFAULT,
            REFRESH_SECONDS,
            () => {
                this._refresh();
                return GLib.SOURCE_CONTINUE;
            });
    }

    _setValue(key, value) {
        const item = this._items.get(key);
        if (item)
            item.label.text = `${this._titles.get(key)}: ${value}`;
    }

    _refresh() {
        if (this._destroyed)
            return;
        this._helper.call('GetStats', null, values => {
            this._apply(JSON.parse(values[0]));
        }, () => {
            this.label.text = 'Scent: helper off';
        });
    }

    _apply(stats) {
        this.label.text = `CPU ${formatPercent(stats.cpu)}  RAM ${formatPercent(stats.memory_percent)}`;

        this._setValue('cpu', formatPercent(stats.cpu));
        if (stats.memory_used === null || stats.memory_used === undefined) {
            this._setValue('memory', 'Unavailable');
        } else {
            this._setValue(
                'memory',
                `${formatBytes(stats.memory_used)} of ${formatBytes(stats.memory_total)} (${formatPercent(stats.memory_percent)})`);
        }
        if (stats.temperature === null || stats.temperature === undefined)
            this._setValue('temperature', 'No sensor found');
        else
            this._setValue('temperature', `${Number(stats.temperature).toFixed(1)} °C`);
        if (stats.storage_used === null || stats.storage_used === undefined) {
            this._setValue('storage', 'Unavailable');
        } else {
            this._setValue(
                'storage',
                `${formatBytes(stats.storage_used)} of ${formatBytes(stats.storage_total)} (${formatPercent(stats.storage_percent)})`);
        }
        this._setValue('network', `Down ${formatRate(stats.down)}  Up ${formatRate(stats.up)}`);
        if (stats.battery_percent === null || stats.battery_percent === undefined) {
            this._setValue('battery', 'No battery found');
        } else {
            const status = stats.battery_status ? ` (${stats.battery_status})` : '';
            this._setValue('battery', `${stats.battery_percent}%${status}`);
        }
    }

    destroy() {
        this._destroyed = true;
        if (this._timerId) {
            GLib.source_remove(this._timerId);
            this._timerId = 0;
        }
        super.destroy();
    }
}

// ---------------------------------------------------------------------------
// Menu bar: Scent logo menu, app name, hide Activities
// ---------------------------------------------------------------------------

class MenuBarFeature {
    constructor() {
        this._destroyed = false;
        this._activities = Main.panel.statusArea.activities ?? null;
        this._activitiesWasVisible = true;
        this._logo = null;
        this._appButton = null;
        this._focusId = 0;

        try {
            if (this._activities && this._activities.container) {
                this._activitiesWasVisible = this._activities.container.visible;
                this._activities.container.hide();
            }
        } catch (e) {
            // Keep Activities as is when the shell does not allow this.
        }

        this._logo = new PanelMenu.Button(0.0, 'Scent Menu');
        this._logo.add_child(new St.Icon({
            icon_name: 'application-menu-symbolic',
            style_class: 'system-status-icon',
        }));
        const logoMenu = this._logo.menu;
        logoMenu.removeAll();
        logoMenu.addMenuItem(this._action('Open Scent Settings', () => {
            GLib.spawn_command_line_async('scent');
        }));
        logoMenu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        logoMenu.addMenuItem(this._action('Lock Screen', () => {
            Gio.DBus.session.call(
                'org.gnome.ScreenSaver',
                '/org/gnome/ScreenSaver',
                'org.gnome.ScreenSaver',
                'Lock',
                null,
                null,
                Gio.DBusCallFlags.NONE,
                -1,
                null,
                null);
        }));
        logoMenu.addMenuItem(this._action('Log Out', () => {
            GLib.spawn_command_line_async('gnome-session-quit --logout --no-prompt');
        }));
        logoMenu.addMenuItem(this._action('Sleep', () => {
            GLib.spawn_command_line_async('systemctl suspend');
        }));
        logoMenu.addMenuItem(this._action('Restart', () => {
            GLib.spawn_command_line_async('gnome-session-quit --reboot --no-prompt');
        }));
        logoMenu.addMenuItem(this._action('Shut Down', () => {
            GLib.spawn_command_line_async('gnome-session-quit --power-off --no-prompt');
        }));
        Main.panel.addToStatusArea('scent-menu', this._logo, 0, 'left');

        this._appButton = new PanelMenu.Button(0.0, 'Scent Focused App');
        this._appButton.add_child(new St.Label({
            text: '',
            y_align: Clutter.ActorAlign.CENTER,
            style_class: 'scent-app-label',
        }));
        this._appButton.menu.removeAll();
        Main.panel.addToStatusArea('scent-app', this._appButton, 1, 'left');
        this._appLabel = this._appButton.get_first_child();

        this._focusId = global.display.connect('notify::focus-window', () => {
            this._updateAppName();
        });
        this._updateAppName();
    }

    _action(label, callback) {
        const item = new PopupMenu.PopupMenuItem(label);
        item.connect('activate', callback);
        return item;
    }

    _updateAppName() {
        if (this._destroyed || !this._appLabel)
            return;
        let name = '';
        try {
            const win = global.display.focus_window;
            if (win) {
                const tracker = Shell.WindowTracker.get_default();
                const app = tracker.get_window_app(win);
                name = app ? app.get_name() : (win.get_title() ?? '');
            }
        } catch (e) {
            name = '';
        }
        this._appLabel.text = name ? previewText(name) : '';
        this._appButton.visible = Boolean(name);
    }

    destroy() {
        this._destroyed = true;
        try {
            if (this._focusId)
                global.display.disconnect(this._focusId);
        } catch (e) {
            // Ignore.
        }
        this._focusId = 0;
        for (const button of [this._logo, this._appButton]) {
            if (!button)
                continue;
            try {
                button.destroy();
            } catch (e) {
                // Ignore.
            }
        }
        this._logo = null;
        this._appButton = null;
        try {
            if (this._activities && this._activities.container && this._activitiesWasVisible)
                this._activities.container.show();
        } catch (e) {
            // Ignore.
        }
    }
}

// ---------------------------------------------------------------------------
// Dynamic Island: clock, media, stats, clipboard, quick note, timer
// ---------------------------------------------------------------------------

function mprisPlayerNames() {
    return new Promise(resolve => {
        Gio.DBus.session.call(
            'org.freedesktop.DBus',
            '/org/freedesktop/DBus',
            'org.freedesktop.DBus',
            'ListNames',
            null,
            null,
            Gio.DBusCallFlags.NONE,
            1000,
            null,
            (source, result) => {
                try {
                    const reply = source.call_finish(result);
                    const [names] = reply.deep_unpack();
                    resolve(names.filter(name => name.startsWith('org.mpris.MediaPlayer2.')));
                } catch (e) {
                    resolve([]);
                }
            });
    });
}

class DynamicIslandButton extends PanelMenu.Button {
    static {
        GObject.registerClass(this);
    }

    constructor(helper) {
        super(0.0, 'Scent Dynamic Island');
        this._destroyed = false;
        this._helper = helper;
        this._timerId = 0;
        this._mediaProxy = null;
        this._mediaName = '';
        this._stats = null;
        this._extras = null;
        this._extraItems = new Map();
        this._islandTimer = 0;
        this._islandRemaining = 0;

        this.add_style_class_name('scent-island');
        this.clockLabel = new St.Label({
            text: '--:--',
            y_align: Clutter.ActorAlign.CENTER,
            style_class: 'scent-island-label',
        });
        this.add_child(this.clockLabel);

        this.menu.removeAll();
        this._mediaItem = new PopupMenu.PopupMenuItem('Nothing is playing', {
            reactive: false,
        });
        this.menu.addMenuItem(this._mediaItem);
        this._playItem = new PopupMenu.PopupMenuItem('Play / Pause');
        this._playItem.connect('activate', () => this._togglePlayback());
        this.menu.addMenuItem(this._playItem);
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._statsItems = new Map();
        for (const key of ['cpu', 'memory', 'battery']) {
            const item = new PopupMenu.PopupMenuItem('', {reactive: false});
            this.menu.addMenuItem(item);
            this._statsItems.set(key, item);
        }
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        for (const [key, label] of [
            ['vpn', 'VPN'],
            ['listeners', 'Listeners'],
            ['calls', 'Call or microphone'],
            ['downloads', 'Downloads'],
            ['screenshot', 'Screenshot'],
        ]) {
            const item = new PopupMenu.PopupMenuItem(label, {reactive: false});
            item.visible = false;
            this.menu.addMenuItem(item);
            this._extraItems.set(key, item);
        }

        const noteItem = new PopupMenu.PopupMenuItem('Quick Note');
        noteItem.reactive = false;
        this._noteEntry = new St.Entry({
            hint_text: 'Type a note and press Enter',
            can_focus: true,
            style_class: 'scent-island-note',
        });
        this._noteEntry.clutter_text.connect('activate', () => {
            this._saveNote();
        });
        noteItem.add_child(this._noteEntry);
        this.menu.addMenuItem(noteItem);

        this._timerItem = new PopupMenu.PopupMenuItem('Start 5 minute timer');
        this._timerItem.connect('activate', () => this._toggleTimer());
        this.menu.addMenuItem(this._timerItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._clipboardSection = new PopupMenu.PopupMenuSection();
        this.menu.addMenuItem(this._clipboardSection);
    }

    start() {
        this._dateMenu = Main.panel.statusArea.dateMenu ?? null;
        if (this._dateMenu?.container)
            this._dateMenu.container.hide();
        this._tick();
        this._timerId = GLib.timeout_add_seconds(
            GLib.PRIORITY_DEFAULT,
            REFRESH_SECONDS,
            () => {
                this._tick();
                return GLib.SOURCE_CONTINUE;
            });
    }

    _tick() {
        if (this._destroyed)
            return;
        const now = new Date();
        const hh = String(now.getHours()).padStart(2, '0');
        const mm = String(now.getMinutes()).padStart(2, '0');
        let text = `${hh}:${mm}`;
        if (this._islandRemaining > 0) {
            const min = Math.floor(this._islandRemaining / 60);
            const sec = String(this._islandRemaining % 60).padStart(2, '0');
            text += `  ⏱ ${min}:${sec}`;
        } else if (this._mediaTitle) {
            text += `  ♪ ${previewText(this._mediaTitle)}`;
        } else if (this._stats) {
            text += `  CPU ${formatPercent(this._stats.cpu)}`;
        }
        text += `  ${this._extraBadges()}`;
        this.clockLabel.text = text.trimEnd();

        this._helper.call('GetStats', null, values => {
            this._stats = JSON.parse(values[0]);
            this._applyStats();
        }, () => {
            this._stats = null;
        });
        this._refreshExtras();
        this._refreshMedia();
        this._refreshClipboard();
    }

    _extraBadges() {
        const extras = this._extras;
        if (!extras)
            return '';
        const badges = [];
        if (extras.vpn && extras.vpn.length)
            badges.push('VPN');
        if (extras.listeners && extras.listeners.length)
            badges.push(`Listeners ${extras.listeners.length}`);
        if (extras.calls && extras.calls.length)
            badges.push('Call');
        if (extras.recording && extras.recording.length)
            badges.push('Mic');
        if (extras.screenshot)
            badges.push('Screenshot');
        return badges.length ? `  ${badges.join(' · ')}` : '';
    }

    _refreshExtras() {
        if (this._destroyed)
            return;
        this._helper.call('GetExtras', null, values => {
            try {
                this._extras = JSON.parse(values[0]);
            } catch (e) {
                this._extras = null;
            }
            this._applyExtras();
        }, () => {
            this._extras = null;
            this._applyExtras();
        });
    }

    _applyExtras() {
        const extras = this._extras || {};
        const labels = {
            vpn: extras.vpn && extras.vpn.length
                ? `VPN: ${extras.vpn.join(', ')}`
                : '',
            listeners: extras.listeners && extras.listeners.length
                ? `Listener: ${extras.listeners.join(', ')}`
                : '',
            calls: extras.calls && extras.calls.length
                ? `Call app: ${extras.calls.join(', ')}`
                : '',
            downloads: extras.downloads !== null && extras.downloads !== undefined
                ? `Downloads folder: ${extras.downloads} files`
                : '',
            screenshot: extras.screenshot
                ? `New screenshot: ${previewText(extras.screenshot.name)}`
                : '',
        };
        for (const [key, text] of Object.entries(labels)) {
            const item = this._extraItems.get(key);
            if (!item)
                continue;
            item.label.text = text;
            item.visible = Boolean(text) && key !== 'downloads';
        }
        const downloadsItem = this._extraItems.get('downloads');
        if (downloadsItem && labels.downloads)
            downloadsItem.visible = true;
    }

    _applyStats() {
        const stats = this._stats;
        if (!stats)
            return;
        const rows = {
            cpu: `CPU: ${formatPercent(stats.cpu)}`,
            memory: `Memory: ${formatPercent(stats.memory_percent)}`,
            battery: stats.battery_percent === null || stats.battery_percent === undefined
                ? 'Battery: No battery found'
                : `Battery: ${stats.battery_percent}%`,
        };
        for (const [key, label] of Object.entries(rows)) {
            const item = this._statsItems.get(key);
            if (item)
                item.label.text = label;
        }
    }

    _refreshMedia() {
        if (this._destroyed)
            return;
        mprisPlayerNames().then(names => {
            if (this._destroyed)
                return;
            if (!names.length) {
                this._mediaProxy = null;
                this._mediaName = '';
                this._mediaTitle = '';
                this._mediaItem.label.text = 'Nothing is playing';
                this._playItem.visible = false;
                return;
            }
            const name = names[0];
            if (this._mediaProxy && this._mediaName === name) {
                this._readMedia();
                return;
            }
            this._mediaName = name;
            this._mediaProxy = null;
            Gio.DBusProxy.new_for_bus(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.NONE,
                null,
                name,
                '/org/mpris/MediaPlayer2',
                'org.mpris.MediaPlayer2.Player',
                null,
                (source, result) => {
                    if (this._destroyed)
                        return;
                    try {
                        this._mediaProxy = Gio.DBusProxy.new_for_bus_finish(result);
                    } catch (e) {
                        this._mediaProxy = null;
                        return;
                    }
                    this._readMedia();
                });
        });
    }

    _readMedia() {
        const proxy = this._mediaProxy;
        if (!proxy)
            return;
        let title = '';
        let artist = '';
        try {
            const metadata = proxy.get_cached_property('Metadata');
            if (metadata) {
                const data = metadata.recursiveUnpack();
                title = Array.isArray(data['xesam:title'])
                    ? String(data['xesam:title'][0])
                    : String(data['xesam:title'] ?? '');
                const artists = data['xesam:artist'];
                artist = Array.isArray(artists) ? artists.join(', ') : String(artists ?? '');
            }
            const status = proxy.get_cached_property('PlaybackStatus');
            const state = status ? status.unpack() : 'Stopped';
            this._mediaTitle = title ? (artist ? `${title} — ${artist}` : title) : '';
            this._mediaItem.label.text = this._mediaTitle || 'Nothing is playing';
            this._playItem.visible = true;
            this._playItem.label.text = state === 'Playing' ? 'Pause' : 'Play';
        } catch (e) {
            this._mediaTitle = '';
            this._mediaItem.label.text = 'Nothing is playing';
        }
    }

    _togglePlayback() {
        if (!this._mediaProxy)
            return;
        try {
            this._mediaProxy.call(
                'PlayPause',
                null,
                Gio.DBusCallFlags.NONE,
                CALL_TIMEOUT_MS,
                null,
                null);
        } catch (e) {
            // Ignore.
        }
    }

    _refreshClipboard() {
        if (this._destroyed)
            return;
        this._helper.call('GetClipboardHistory', null, values => {
            try {
                const items = JSON.parse(values[0]);
                if (Array.isArray(items))
                    this._setClipboard(items.map(String).slice(0, 5));
            } catch (e) {
                // Ignore.
            }
        }, () => {
            this._setClipboard([]);
        });
    }

    _setClipboard(items) {
        this._clipboardSection.removeAll();
        if (!items.length) {
            this._clipboardSection.addMenuItem(
                new PopupMenu.PopupMenuItem('Clipboard history is empty', {
                    reactive: false,
                }));
            return;
        }
        for (const text of items) {
            const item = new PopupMenu.PopupMenuItem(previewText(text));
            item.connect('activate', () => {
                St.Clipboard.get_default().set_text(CLIPBOARD_TYPE, text);
            });
            this._clipboardSection.addMenuItem(item);
        }
    }

    _saveNote() {
        const text = this._noteEntry.get_text().trim();
        if (!text)
            return;
        St.Clipboard.get_default().set_text(CLIPBOARD_TYPE, text);
        this._helper.call(
            'AddClipboardItem',
            new GLib.Variant('(s)', [text]),
            () => {
                this._refreshClipboard();
            });
        this._noteEntry.set_text('');
    }

    _toggleTimer() {
        if (this._islandTimer) {
            GLib.source_remove(this._islandTimer);
            this._islandTimer = 0;
            this._islandRemaining = 0;
            this._timerItem.label.text = 'Start 5 minute timer';
            return;
        }
        this._islandRemaining = 5 * 60;
        this._timerItem.label.text = 'Cancel timer';
        this._islandTimer = GLib.timeout_add_seconds(
            GLib.PRIORITY_DEFAULT,
            1,
            () => {
                if (this._destroyed) {
                    this._islandTimer = 0;
                    return GLib.SOURCE_REMOVE;
                }
                this._islandRemaining = Math.max(0, this._islandRemaining - 1);
                if (this._islandRemaining === 0) {
                    this._islandTimer = 0;
                    this._timerItem.label.text = 'Start 5 minute timer';
                    Main.notify('Scent timer', 'Time is up.');
                    return GLib.SOURCE_REMOVE;
                }
                return GLib.SOURCE_CONTINUE;
            });
    }

    destroy() {
        this._destroyed = true;
        if (this._dateMenu?.container)
            this._dateMenu.container.show();
        this._dateMenu = null;
        if (this._timerId) {
            GLib.source_remove(this._timerId);
            this._timerId = 0;
        }
        if (this._islandTimer) {
            GLib.source_remove(this._islandTimer);
            this._islandTimer = 0;
        }
        this._mediaProxy = null;
        super.destroy();
    }
}

// ---------------------------------------------------------------------------
// Desktop clock and calendar widget
// ---------------------------------------------------------------------------

const WEATHER_TEXT = {
    0: 'Clear',
    1: 'Mainly clear',
    2: 'Partly cloudy',
    3: 'Cloudy',
    45: 'Fog',
    48: 'Fog',
    51: 'Drizzle',
    53: 'Drizzle',
    55: 'Drizzle',
    56: 'Freezing drizzle',
    57: 'Freezing drizzle',
    61: 'Rain',
    63: 'Rain',
    65: 'Heavy rain',
    66: 'Freezing rain',
    67: 'Freezing rain',
    71: 'Snow',
    73: 'Snow',
    75: 'Heavy snow',
    77: 'Snow',
    80: 'Showers',
    81: 'Showers',
    82: 'Heavy showers',
    85: 'Snow showers',
    86: 'Snow showers',
    95: 'Thunderstorm',
    96: 'Thunderstorm',
    99: 'Thunderstorm',
};

function weatherText(code) {
    return WEATHER_TEXT[Number(code)] ?? 'Weather';
}

function formatClockMinutes(minutes) {
    const wrapped = ((Math.round(minutes) % 1440) + 1440) % 1440;
    return `${String(Math.floor(wrapped / 60)).padStart(2, '0')}:${String(wrapped % 60).padStart(2, '0')}`;
}

// Local sunrise and sunset from latitude and longitude. No network.
function sunTimes(date, latitude, longitude) {
    const rad = Math.PI / 180;
    const yearStart = new Date(date.getFullYear(), 0, 0);
    const dayOfYear = Math.floor((date.getTime() - yearStart.getTime()) / 86400000);
    const decl = -23.44 * Math.cos(rad * (360 / 365) * (dayOfYear + 10));
    const latRad = latitude * rad;
    const cosH = (Math.sin(-0.833 * rad) - Math.sin(latRad) * Math.sin(decl * rad)) /
        (Math.cos(latRad) * Math.cos(decl * rad));
    if (cosH < -1)
        return {polar: 'day'};
    if (cosH > 1)
        return {polar: 'night'};
    const hourAngle = Math.acos(cosH) / rad;
    const b = rad * (360 / 365) * (dayOfYear - 81);
    const eqtime = 9.87 * Math.sin(2 * b) - 7.53 * Math.cos(b) - 1.5 * Math.sin(b);
    const solarNoonUTC = 720 - 4 * longitude - eqtime;
    const offset = -date.getTimezoneOffset();
    return {
        sunrise: solarNoonUTC - 4 * hourAngle + offset,
        sunset: solarNoonUTC + 4 * hourAngle + offset,
    };
}

async function soupGetJson(session, url, cancellable) {
    const message = Soup.Message.new('GET', url);
    if (!message)
        throw new Error('Bad request URL');
    const bytes = await session.send_and_read_async(
        message, GLib.PRIORITY_DEFAULT, cancellable);
    if (message.get_status() !== Soup.Status.OK)
        throw new Error(`HTTP ${message.get_status()}`);
    const data = bytes.get_data();
    const text = new TextDecoder('utf-8').decode(data);
    return JSON.parse(text);
}

function calendarText(date) {
    const year = date.getFullYear();
    const month = date.getMonth();
    const today = date.getDate();
    const first = new Date(year, month, 1);
    const days = new Date(year, month + 1, 0).getDate();
    const startDay = first.getDay(); // 0 = Sunday
    const lines = ['Su Mo Tu We Th Fr Sa'];
    let line = '   '.repeat(startDay);
    for (let day = 1; day <= days; day++) {
        const padded = String(day).padStart(2, ' ');
        const cell = (day === today)
            ? `<span color="#ff3b30" font_weight="bold">${padded}</span>`
            : padded;
        line += cell + ' ';
        if ((startDay + day) % 7 === 0) {
            lines.push(line.trimEnd());
            line = '';
        }
    }
    if (line.trim())
        lines.push(line.trimEnd());
    return lines.join('\n');
}

class DesktopWidgetsFeature {
    constructor(config = {}) {
        this._destroyed = false;
        this._config = {...DEFAULT_CONFIG, ...(config || {})};
        this._worldClocks = this._parseWorldClocks(this._config.world_clocks);
        this._actor = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            style_class: 'scent-widget',
            reactive: false,
        });
        this._time = new St.Label({style_class: 'scent-widget-time'});
        this._date = new St.Label({style_class: 'scent-widget-date'});
        this._world = new St.Label({style_class: 'scent-widget-date'});
        this._weather = new St.Label({style_class: 'scent-widget-date'});
        this._sun = new St.Label({style_class: 'scent-widget-date'});
        this._calendar = new St.Label({style_class: 'scent-widget-calendar', use_markup: true});
        this._gravityLabel = new St.Label({
            text: '↓ Gravity',
            style_class: 'scent-widget-date',
        });
        this._weather.visible = false;
        this._sun.visible = false;
        this._gravityLabel.visible = false;
        this._actor.add_child(this._time);
        this._actor.add_child(this._date);
        this._actor.add_child(this._world);
        this._actor.add_child(this._weather);
        this._actor.add_child(this._sun);
        this._actor.add_child(this._calendar);
        this._actor.add_child(this._gravityLabel);

        this._weatherSeq = 0;
        this._weatherTimerId = 0;
        this._weatherCancellable = null;
        this._weatherData = null;
        this._weatherCoords = null;
        this._weatherError = '';
        this._weatherLoading = false;
        this._weatherPlaceName = '';
        this._gravityTimerId = 0;
        this._gravityActive = false;
        this._gx = 0;
        this._gy = 0;
        this._gvy = 0;
        this._gFloor = 0;
        this._gLast = 0;

        const background = Main.layoutManager._backgroundGroup
            ?? Main.layoutManager.uiGroup;
        background.add_child(this._actor);
        this._monitorsId = Main.layoutManager.connect('monitors-changed', () => {
            if (this._gravityActive) {
                if (this._gravityTimerId) {
                    GLib.source_remove(this._gravityTimerId);
                    this._gravityTimerId = 0;
                }
                this._startGravity();
            } else {
                this._place();
            }
        });
        this._timerId = GLib.timeout_add_seconds(
            GLib.PRIORITY_DEFAULT,
            30,
            () => {
                this._update();
                return GLib.SOURCE_CONTINUE;
            });
        this._update();
        this._place();
        this.setConfig(this._config);
    }

    _place() {
        if (this._destroyed)
            return;
        if (this._gravityActive)
            return;
        try {
            const monitor = Main.layoutManager.primaryMonitor;
            if (!monitor)
                return;
            const [, naturalWidth] = this._actor.get_preferred_width(-1);
            const [, naturalHeight] = this._actor.get_preferred_height(naturalWidth);
            this._actor.set_position(
                monitor.x + 28,
                monitor.y + 48);
        } catch (e) {
            // Keep the last position.
        }
    }

    _parseWorldClocks(value) {
        return String(value || '')
            .split(',')
            .map(zone => zone.trim())
            .filter(Boolean)
            .slice(0, 4);
    }

    setWorldClocks(value) {
        this._worldClocks = this._parseWorldClocks(value);
        this._update();
        this._place();
    }

    setConfig(config) {
        if (this._destroyed || !config)
            return;
        const previous = this._config;
        this._config = {...DEFAULT_CONFIG, ...config};
        this._worldClocks = this._parseWorldClocks(this._config.world_clocks);
        const locationChanged = previous.weather !== this._config.weather ||
            previous.weather_city !== this._config.weather_city ||
            previous.latitude !== this._config.latitude ||
            previous.longitude !== this._config.longitude;
        if (!this._config.weather) {
            this._stopWeather();
            this._weatherData = null;
            this._weatherError = '';
            this._weatherCoords = null;
            this._weatherLoading = false;
        } else if (locationChanged || (!this._weatherData && !this._weatherError && !this._weatherLoading)) {
            this._refreshWeather();
            this._ensureWeatherTimer();
        }
        this._applyGravity();
        this._updateWeatherLabel();
        this._updateSunLabel();
        this._update();
        if (!this._gravityActive)
            this._place();
    }

    _ensureWeatherTimer() {
        if (this._weatherTimerId)
            return;
        this._weatherTimerId = GLib.timeout_add_seconds(
            GLib.PRIORITY_DEFAULT,
            WEATHER_REFRESH_SECONDS,
            () => {
                if (this._destroyed || !this._config.weather) {
                    this._weatherTimerId = 0;
                    return GLib.SOURCE_REMOVE;
                }
                this._refreshWeather();
                return GLib.SOURCE_CONTINUE;
            });
    }

    _stopWeather() {
        this._weatherSeq++;
        if (this._weatherTimerId) {
            GLib.source_remove(this._weatherTimerId);
            this._weatherTimerId = 0;
        }
        if (this._weatherCancellable) {
            try {
                this._weatherCancellable.cancel();
            } catch (e) {
                // Ignore.
            }
            this._weatherCancellable = null;
        }
    }

    async _refreshWeather() {
        if (this._destroyed || !this._config.weather)
            return;
        const city = String(this._config.weather_city || '').trim();
        let lat = Number.parseFloat(this._config.latitude);
        let lon = Number.parseFloat(this._config.longitude);
        const hasManual = Number.isFinite(lat) && Number.isFinite(lon);
        const seq = ++this._weatherSeq;
        if (this._weatherCancellable) {
            try {
                this._weatherCancellable.cancel();
            } catch (e) {
                // Ignore.
            }
        }
        this._weatherCancellable = new Gio.Cancellable();
        const cancellable = this._weatherCancellable;
        if (!city && !hasManual) {
            this._weatherData = null;
            this._weatherLoading = false;
            this._weatherError = 'Weather: set a city or latitude and longitude in Scent';
            this._updateWeatherLabel();
            return;
        }
        this._weatherLoading = true;
        this._weatherError = '';
        this._updateWeatherLabel();
        const session = new Soup.Session({timeout: 15, idle_timeout: 15});
        try {
            let placeName = '';
            if (city) {
                const geoUrl = 'https://geocoding-api.open-meteo.com/v1/search?' +
                    `name=${encodeURIComponent(city)}&count=1&language=en&format=json`;
                const geo = await soupGetJson(session, geoUrl, cancellable);
                if (seq !== this._weatherSeq || this._destroyed || cancellable.is_cancelled())
                    return;
                const place = geo?.results?.[0];
                if (!place)
                    throw new Error(`City not found: ${city}`);
                lat = Number(place.latitude);
                lon = Number(place.longitude);
                placeName = String(place.name || city);
                this._weatherCoords = {latitude: lat, longitude: lon};
            } else {
                placeName = `${lat.toFixed(2)}, ${lon.toFixed(2)}`;
                this._weatherCoords = {latitude: lat, longitude: lon};
            }
            const url = 'https://api.open-meteo.com/v1/forecast?' +
                `latitude=${lat}&longitude=${lon}` +
                '&current=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min&timezone=auto&forecast_days=1';
            const weather = await soupGetJson(session, url, cancellable);
            if (seq !== this._weatherSeq || this._destroyed || cancellable.is_cancelled())
                return;
            const temp = weather?.current?.temperature_2m;
            if (temp === undefined || temp === null)
                throw new Error('No weather data');
            this._weatherData = {
                temp: Math.round(Number(temp)),
                code: Number(weather.current.weather_code ?? 0),
                place: placeName,
                high: (weather?.daily?.temperature_2m_max?.[0] !== undefined)
                    ? Math.round(Number(weather.daily.temperature_2m_max[0])) : null,
                low: (weather?.daily?.temperature_2m_min?.[0] !== undefined)
                    ? Math.round(Number(weather.daily.temperature_2m_min[0])) : null,
            };
            this._weatherError = '';
        } catch (e) {
            if (seq !== this._weatherSeq || this._destroyed)
                return;
            this._weatherData = null;
            this._weatherError = 'Weather unavailable';
        } finally {
            if (seq === this._weatherSeq) {
                this._weatherLoading = false;
                this._weatherCancellable = null;
                this._updateWeatherLabel();
                this._updateSunLabel();
            }
        }
    }

    _updateWeatherLabel() {
        const show = Boolean(this._config.weather);
        this._weather.visible = show;
        if (!show)
            return;
        if (this._weatherError) {
            this._weather.text = this._weatherError;
            return;
        }
        if (!this._weatherData) {
            this._weather.text = 'Weather: loading...';
            return;
        }
        const data = this._weatherData;
        const range = (data.high !== null && data.low !== null)
            ? ` · H ${data.high}° L ${data.low}°`
            : '';
        this._weather.text = `${weatherText(data.code)} ${data.temp}°C${range} · ${data.place}`;
    }

    _updateSunLabel() {
        const show = Boolean(this._config.sun_widget);
        this._sun.visible = show;
        if (!show)
            return;
        let lat = Number.parseFloat(this._config.latitude);
        let lon = Number.parseFloat(this._config.longitude);
        if ((!Number.isFinite(lat) || !Number.isFinite(lon)) && this._weatherCoords) {
            lat = this._weatherCoords.latitude;
            lon = this._weatherCoords.longitude;
        }
        if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
            this._sun.text = 'Sunrise/Sunset: set latitude and longitude in Scent';
            return;
        }
        const result = sunTimes(new Date(), lat, lon);
        if (result.polar === 'day') {
            this._sun.text = 'Sun does not set today';
            return;
        }
        if (result.polar === 'night') {
            this._sun.text = 'Sun does not rise today';
            return;
        }
        this._sun.text = `Sunset ${formatClockMinutes(result.sunset)} · Sunrise ${formatClockMinutes(result.sunrise)}`;
    }

    _applyGravity() {
        const enabled = Boolean(this._config.widget_gravity);
        this._gravityActive = enabled;
        this._gravityLabel.visible = enabled;
        if (enabled) {
            if (!this._gravityTimerId)
                this._startGravity();
        } else {
            if (this._gravityTimerId) {
                GLib.source_remove(this._gravityTimerId);
                this._gravityTimerId = 0;
            }
            this._place();
        }
    }

    _startGravity() {
        try {
            const monitor = Main.layoutManager.primaryMonitor;
            if (!monitor)
                return;
            const [, width] = this._actor.get_preferred_width(-1);
            const [, height] = this._actor.get_preferred_height(width);
            this._gx = monitor.x + monitor.width - width - 28;
            this._gy = monitor.y + 48;
            this._gvy = 0;
            this._gFloor = monitor.y + monitor.height - height - 28;
            this._gLast = GLib.get_monotonic_time();
            this._actor.set_position(this._gx, this._gy);
            this._gravityTimerId = GLib.timeout_add(
                GLib.PRIORITY_DEFAULT,
                33,
                () => {
                    if (this._destroyed) {
                        this._gravityTimerId = 0;
                        return GLib.SOURCE_REMOVE;
                    }
                    const now = GLib.get_monotonic_time();
                    const dt = Math.min(0.1, Math.max(0.001, (now - this._gLast) / 1000000));
                    this._gLast = now;
                    this._gvy += 2200 * dt;
                    this._gy += this._gvy * dt;
                    if (this._gy >= this._gFloor) {
                        this._gy = this._gFloor;
                        this._gvy = -this._gvy * 0.45;
                        if (Math.abs(this._gvy) < 60) {
                            this._gvy = 0;
                            this._gravityTimerId = 0;
                            this._actor.set_position(this._gx, this._gFloor);
                            return GLib.SOURCE_REMOVE;
                        }
                    }
                    this._actor.set_position(this._gx, this._gy);
                    return GLib.SOURCE_CONTINUE;
                });
        } catch (e) {
            this._gravityTimerId = 0;
        }
    }

    _update() {
        const now = new Date();
        const hh = String(now.getHours()).padStart(2, '0');
        const mm = String(now.getMinutes()).padStart(2, '0');
        this._time.text = `${hh}:${mm}`;
        this._date.text = now.toLocaleDateString(undefined, {
            weekday: 'long',
            year: 'numeric',
            month: 'long',
            day: 'numeric',
        });
        const clocks = [];
        for (const zone of this._worldClocks) {
            try {
                const text = new Intl.DateTimeFormat(undefined, {
                    hour: '2-digit',
                    minute: '2-digit',
                    timeZone: zone,
                }).format(now);
                clocks.push(`${zone} ${text}`);
            } catch (e) {
                // Skip an unknown time zone name.
            }
        }
        this._world.text = clocks.join('   ');
        this._world.visible = clocks.length > 0;
        this._calendar.text = calendarText(now);
        this._updateSunLabel();
    }

    destroy() {
        this._destroyed = true;
        this._stopWeather();
        if (this._timerId) {
            GLib.source_remove(this._timerId);
            this._timerId = 0;
        }
        if (this._gravityTimerId) {
            GLib.source_remove(this._gravityTimerId);
            this._gravityTimerId = 0;
        }
        if (this._monitorsId) {
            try {
                Main.layoutManager.disconnect(this._monitorsId);
            } catch (e) {
                // Ignore.
            }
            this._monitorsId = 0;
        }
        try {
            this._actor.destroy();
        } catch (e) {
            // Ignore.
        }
    }
}

// ---------------------------------------------------------------------------
// Dock
// ---------------------------------------------------------------------------

class DockFeature {
    constructor() {
        this._destroyed = false;
        this._settings = new Gio.Settings({schema_id: 'org.gnome.shell'});
        this._appsId = this._settings.connect('changed::favorite-apps', () => {
            this._rebuild();
        });
        this._actor = new St.BoxLayout({
            style_class: 'scent-dock',
            reactive: true,
        });
        Main.layoutManager.addTopChrome(this._actor);
        this._monitorsId = Main.layoutManager.connect('monitors-changed', () => {
            this._place();
        });
        this._rebuild();
    }

    _rebuild() {
        if (this._destroyed)
            return;
        this._actor.destroy_all_children();
        const appSystem = Shell.AppSystem.get_default();
        const favourites = this._settings.get_strv('favorite-apps');
        for (const id of favourites) {
            const app = appSystem.lookup_app(id);
            if (!app)
                continue;
            const button = new St.Button({
                style_class: 'scent-dock-item',
                reactive: true,
                track_hover: true,
            });
            try {
                button.set_child(app.create_icon_texture(48));
            } catch (e) {
                button.set_child(new St.Icon({
                    icon_name: 'application-x-executable',
                    icon_size: 48,
                }));
            }
            button.connect('clicked', () => {
                try {
                    app.open_new_window(-1);
                } catch (e) {
                    // Ignore.
                }
            });
            button.connect('notify::hover', () => {
                const scale = button.hover ? 1.22 : 1.0;
                button.ease({
                    scale_x: scale,
                    scale_y: scale,
                    duration: 120,
                    mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                });
            });
            this._actor.add_child(button);
        }
        this._place();
    }

    _place() {
        try {
            const monitor = Main.layoutManager.primaryMonitor;
            if (!monitor)
                return;
            const [, naturalWidth] = this._actor.get_preferred_width(-1);
            const [, naturalHeight] = this._actor.get_preferred_height(naturalWidth);
            this._actor.set_position(
                monitor.x + Math.round((monitor.width - naturalWidth) / 2),
                monitor.y + monitor.height - naturalHeight - 12);
        } catch (e) {
            // Keep the last position.
        }
    }

    destroy() {
        this._destroyed = true;
        if (this._settings && this._appsId) {
            try {
                this._settings.disconnect(this._appsId);
            } catch (e) {
                // Ignore.
            }
        }
        this._appsId = 0;
        if (this._monitorsId) {
            try {
                Main.layoutManager.disconnect(this._monitorsId);
            } catch (e) {
                // Ignore.
            }
        }
        this._monitorsId = 0;
        try {
            Main.layoutManager.removeTopChrome(this._actor);
        } catch (e) {
            // Ignore.
        }
        try {
            this._actor.destroy();
        } catch (e) {
            // Ignore.
        }
    }
}

// ---------------------------------------------------------------------------
// Control Center
// ---------------------------------------------------------------------------

class ControlCenterButton extends PanelMenu.Button {
    static {
        GObject.registerClass(this);
    }

    constructor() {
        super(0.0, 'Scent Control Center');
        this.add_child(new St.Icon({
            icon_name: 'emblem-system-symbolic',
            style_class: 'system-status-icon',
        }));
        this.menu.removeAll();

        this._nightLight = new Gio.Settings({
            schema_id: 'org.gnome.settings-daemon.plugins.color',
        });
        this._notifications = new Gio.Settings({
            schema_id: 'org.gnome.desktop.notifications',
        });
        this._interface = new Gio.Settings({
            schema_id: 'org.gnome.desktop.interface',
        });

        this._wifiItem = new PopupMenu.PopupMenuItem('Wi-Fi');
        this._wifiItem.connect('activate', () => this._toggleWifi());
        this.menu.addMenuItem(this._wifiItem);

        this._nightItem = new PopupMenu.PopupSwitchMenuItem('Night Light', false);
        this._nightItem.connect('toggled', (_item, state) => {
            this._nightLight.set_boolean('night-light-enabled', state);
        });
        this.menu.addMenuItem(this._nightItem);

        this._darkItem = new PopupMenu.PopupSwitchMenuItem('Dark Style', false);
        this._darkItem.connect('toggled', (_item, state) => {
            this._interface.set_string(
                'color-scheme', state ? 'prefer-dark' : 'prefer-light');
        });
        this.menu.addMenuItem(this._darkItem);

        this._dndItem = new PopupMenu.PopupSwitchMenuItem('Do Not Disturb', false);
        this._dndItem.connect('toggled', (_item, state) => {
            this._notifications.set_boolean('show-banners', !state);
        });
        this.menu.addMenuItem(this._dndItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._addAction('Lock Screen', () => {
            Gio.DBus.session.call(
                'org.gnome.ScreenSaver',
                '/org/gnome/ScreenSaver',
                'org.gnome.ScreenSaver',
                'Lock',
                null,
                null,
                Gio.DBusCallFlags.NONE,
                -1,
                null,
                null);
        });
        this._addAction('Scent Settings', () => {
            GLib.spawn_command_line_async('scent');
        });
        this._addAction('GNOME Settings', () => {
            GLib.spawn_command_line_async('gnome-control-center');
        });

        this._sync();
        this._syncId = GLib.timeout_add_seconds(
            GLib.PRIORITY_DEFAULT, 3, () => {
                this._sync();
                return GLib.SOURCE_CONTINUE;
            });
    }

    _addAction(label, callback) {
        const item = new PopupMenu.PopupMenuItem(label);
        item.connect('activate', callback);
        this.menu.addMenuItem(item);
    }

    _sync() {
        try {
            this._nightItem.setToggleState(
                this._nightLight.get_boolean('night-light-enabled'));
            this._darkItem.setToggleState(
                this._interface.get_string('color-scheme') === 'prefer-dark');
            this._dndItem.setToggleState(
                !this._notifications.get_boolean('show-banners'));
        } catch (e) {
            // Ignore settings that are not present.
        }
    }

    _toggleWifi() {
        const nm = 'org.freedesktop.NetworkManager';
        const bus = Gio.DBus.session;
        bus.call(
            nm,
            '/org/freedesktop/NetworkManager',
            'org.freedesktop.DBus.Properties',
            'Get',
            new GLib.Variant('(ss)', [nm, 'WirelessEnabled']),
            null,
            Gio.DBusCallFlags.NONE,
            1000,
            null,
            (source, result) => {
                try {
                    const reply = source.call_finish(result);
                    const value = reply.deep_unpack()[0];
                    const current = value.unpack ? value.unpack() : Boolean(value);
                    bus.call(
                        nm,
                        '/org/freedesktop/NetworkManager',
                        'org.freedesktop.DBus.Properties',
                        'Set',
                        new GLib.Variant('(ssv)', [
                            nm,
                            'WirelessEnabled',
                            new GLib.Variant('b', !current),
                        ]),
                        null,
                        Gio.DBusCallFlags.NONE,
                        1000,
                        null,
                        null);
                } catch (e) {
                    // NetworkManager is not available.
                }
            });
    }

    destroy() {
        if (this._syncId) {
            GLib.source_remove(this._syncId);
            this._syncId = 0;
        }
        super.destroy();
    }
}

// ---------------------------------------------------------------------------
// Spotlight
// ---------------------------------------------------------------------------

class SpotlightFeature {
    constructor() {
        this._destroyed = false;
        this._visible = false;
        this._overlay = new St.Widget({
            style_class: 'scent-spotlight-backdrop',
            reactive: true,
            visible: false,
        });
        this._box = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            style_class: 'scent-spotlight-box',
        });
        this._entry = new St.Entry({
            hint_text: 'Search apps...',
            can_focus: true,
            style_class: 'scent-spotlight-entry',
        });
        this._results = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            style_class: 'scent-spotlight-results',
        });
        this._box.add_child(this._entry);
        this._box.add_child(this._results);
        this._overlay.add_child(this._box);
        Main.layoutManager.addTopChrome(this._overlay);

        this._entry.clutter_text.connect('text-changed', () => {
            this._updateResults();
        });
        this._entry.clutter_text.connect('key-press-event', (_actor, event) => {
            const key = event.get_key_symbol();
            if (key === Clutter.KEY_Escape) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            if (key === Clutter.KEY_Return || key === Clutter.KEY_KP_Enter) {
                this._launchFirst();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this._overlay.connect('button-press-event', () => {
            this.close();
            return Clutter.EVENT_PROPAGATE;
        });
        this._monitorsId = Main.layoutManager.connect('monitors-changed', () => {
            this._place();
        });
        this._place();
    }

    _place() {
        try {
            const monitor = Main.layoutManager.primaryMonitor;
            if (!monitor)
                return;
            this._overlay.set_position(monitor.x, monitor.y);
            this._overlay.set_size(monitor.width, monitor.height);
            const [, width] = this._box.get_preferred_width(-1);
            this._box.set_position(
                Math.round((monitor.width - width) / 2),
                Math.round(monitor.height * 0.18));
        } catch (e) {
            // Ignore.
        }
    }

    toggle() {
        if (this._visible)
            this.close();
        else
            this.open();
    }

    open() {
        this._visible = true;
        this._overlay.visible = true;
        this._entry.set_text('');
        this._updateResults();
        try {
            global.stage.set_key_focus(this._entry.clutter_text);
        } catch (e) {
            // Ignore.
        }
    }

    close() {
        this._visible = false;
        this._overlay.visible = false;
    }

    _allApps() {
        const system = Shell.AppSystem.get_default();
        const apps = [];
        for (const item of system.get_installed()) {
            if (typeof item === 'string') {
                const app = system.lookup_app(item);
                if (app)
                    apps.push(app);
                continue;
            }
            if (item && typeof item.get_name === 'function' &&
                typeof item.open_new_window === 'function') {
                apps.push(item);
                continue;
            }
            if (item && typeof item.get_id === 'function') {
                const app = system.lookup_app(item.get_id());
                if (app)
                    apps.push(app);
            }
        }
        return apps;
    }

    _updateResults() {
        this._results.destroy_all_children();
        const query = this._entry.get_text().trim().toLowerCase();
        this._apps = [];
        if (!query)
            return;
        const matches = this._allApps()
            .filter(app => app.get_name().toLowerCase().includes(query))
            .slice(0, 8);
        this._apps = matches;
        for (const app of matches) {
            const label = new St.Label({
                text: app.get_name(),
                style_class: 'scent-spotlight-result',
            });
            const row = new St.Button({
                child: label,
                reactive: true,
                style_class: 'scent-spotlight-result',
            });
            row.connect('clicked', () => {
                this._launch(app);
            });
            this._results.add_child(row);
        }
    }

    _launchFirst() {
        if (this._apps && this._apps.length)
            this._launch(this._apps[0]);
    }

    _launch(app) {
        this.close();
        try {
            app.open_new_window(-1);
        } catch (e) {
            try {
                app.activate();
            } catch (err) {
                // Ignore.
            }
        }
    }

    destroy() {
        this._destroyed = true;
        if (this._monitorsId) {
            try {
                Main.layoutManager.disconnect(this._monitorsId);
            } catch (e) {
                // Ignore.
            }
            this._monitorsId = 0;
        }
        try {
            Main.layoutManager.removeTopChrome(this._overlay);
        } catch (e) {
            // Ignore.
        }
        try {
            this._overlay.destroy();
        } catch (e) {
            // Ignore.
        }
    }
}

// ---------------------------------------------------------------------------
// Extension entry point
// ---------------------------------------------------------------------------

const SPOTLIGHT_BINDING = 'toggle-spotlight';

export default class ScentShellExtension extends Extension {
    enable() {
        this._helper = new HelperAccess();
        this._config = {...DEFAULT_CONFIG};
        this._features = {};
        this._featureErrors = {};
        this._destroyed = false;
        this._settings = null;

        this._monitor = new ScentMonitorButton(this._helper);
        Main.panel.addToStatusArea('scent-monitor', this._monitor, 0, 'right');
        this._monitor.start();

        this._configTimer = GLib.timeout_add_seconds(
            GLib.PRIORITY_DEFAULT,
            CONFIG_REFRESH_SECONDS,
            () => {
                this._loadConfig();
                return GLib.SOURCE_CONTINUE;
            });
        this._loadConfig();

        try {
            this._settings = this.getSettings();
            Main.wm.addKeybinding(
                SPOTLIGHT_BINDING,
                this._settings,
                Meta.KeyBindingFlags.NONE,
                Shell.ActionMode.ALL,
                () => {
                    if (this._features.spotlight)
                        this._features.spotlight.toggle();
                    else
                        this._ensureFeature('spotlight', true);
                });
        } catch (e) {
            this._settings = null;
        }
    }

    _loadConfig() {
        if (this._destroyed)
            return;
        this._helper.getConfig(config => {
            if (this._destroyed)
                return;
            this._config = config;
            this._applyConfig();
        }, () => {
            // Helper is not running: keep the current feature set.
        });
    }

    _applyConfig() {
        for (const key of FEATURE_KEYS)
            this._ensureFeature(key, Boolean(this._config[key]));
        const widgets = this._features.desktop_widgets;
        if (widgets && widgets.setConfig)
            widgets.setConfig(this._config);
        else if (widgets && widgets.setWorldClocks)
            widgets.setWorldClocks(this._config.world_clocks);
    }

    _ensureFeature(name, enabled) {
        const existing = this._features[name];
        if (enabled && !existing) {
            let feature = null;
            try {
                if (name === 'menu_bar')
                    feature = new MenuBarFeature();
                else if (name === 'dynamic_island') {
                    feature = new DynamicIslandButton(this._helper);
                    Main.panel.addToStatusArea('scent-island', feature, 0, 'center');
                    feature.start();
                } else if (name === 'desktop_widgets')
                    feature = new DesktopWidgetsFeature(this._config);
                else if (name === 'dock')
                    feature = new DockFeature();
                else if (name === 'control_center') {
                    feature = new ControlCenterButton();
                    Main.panel.addToStatusArea('scent-control-center', feature, 0, 'right');
                } else if (name === 'spotlight')
                    feature = new SpotlightFeature();
                else if (name === 'blur')
                    feature = new BlurFeature();
                else if (name === 'liquid_glass')
                    feature = new GlassFeature();
                else if (name === 'magic_lamp')
                    feature = new MagicLampFeature();
                else if (name === 'wobbly_windows')
                    feature = new WobblyWindowsFeature();
                else if (name === 'desktop_cube')
                    feature = new DesktopCubeFeature();
            } catch (e) {
                feature = null;
                this._featureErrors[name] = String(e);
                logError(e, `Scent Shell: could not build feature ${name}`);
            }
            this._features[name] = feature;
        } else if (!enabled && existing) {
            this._features[name] = null;
            try {
                existing.destroy();
            } catch (e) {
                // Ignore.
            }
        }
    }

    disable() {
        this._destroyed = true;
        if (this._configTimer) {
            GLib.source_remove(this._configTimer);
            this._configTimer = 0;
        }
        if (this._settings) {
            try {
                Main.wm.removeKeybinding(SPOTLIGHT_BINDING);
            } catch (e) {
                // Ignore.
            }
            this._settings = null;
        }
        for (const feature of Object.values(this._features)) {
            if (feature) {
                try {
                    feature.destroy();
                } catch (e) {
                    // Ignore.
                }
            }
        }
        this._features = {};
        this._featureErrors = {};
        if (this._monitor) {
            try {
                this._monitor.destroy();
            } catch (e) {
                // Ignore.
            }
            this._monitor = null;
        }
        if (this._helper) {
            this._helper.destroy();
            this._helper = null;
        }
    }
}
