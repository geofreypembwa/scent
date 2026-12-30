#!/usr/bin/env python3
"""Display-gated GUI smoke test for Scent's pages and profile actions."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("GTK_A11Y", "none")

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk

from scent.core.settings.gsettings import SettingSpec
from scent.core.paths import AppPaths
from scent.ui.common import confirm_action
from scent.ui.window import ScentWindow
from tests.support import FakeBackend, target_id


def has_display() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))


def pump(seconds: float = 0.05) -> None:
    context = GLib.MainContext.default()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        while context.pending():
            context.iteration(False)
        time.sleep(0.005)


def isolate_environment(root: Path) -> None:
    os.environ["XDG_CONFIG_HOME"] = str(root / "config")
    os.environ["XDG_DATA_HOME"] = str(root / "data")
    os.environ["XDG_STATE_HOME"] = str(root / "state")
    os.environ["XDG_CACHE_HOME"] = str(root / "cache")
    for key in (
        "SCENT_GTK4_CSS_PATH",
        "SCENT_GTK3_CSS_PATH",
        "SCENT_PROFILES_DIR",
    ):
        os.environ.pop(key, None)


def fake_backend() -> FakeBackend:
    backend = FakeBackend(
        unavailable_controls=("appearance.accent_color", "system.pointer_speed")
    )
    identifier = target_id("windows.double_click")
    spec = backend.specs[identifier]
    assert spec.choices is not None
    backend.specs[identifier] = SettingSpec(
        schema_id=spec.schema_id,
        key=spec.key,
        value_type=spec.value_type,
        default=spec.default,
        choices=tuple(choice for choice in spec.choices if choice != "menu"),
        minimum=spec.minimum,
        maximum=spec.maximum,
    )
    scale_id = target_id("appearance.text_scale")
    scale_spec = backend.specs[scale_id]
    backend.specs[scale_id] = SettingSpec(
        schema_id=scale_spec.schema_id,
        key=scale_spec.key,
        value_type=scale_spec.value_type,
        default=scale_spec.default,
        choices=scale_spec.choices,
        minimum=0.75,
        maximum=2.0,
    )
    return backend


def run_fake_backend_smoke(root: Path) -> None:
    backend = fake_backend()
    window = ScentWindow(
        backend=backend,
        paths=AppPaths.from_environment(),
        recover=False,
    )
    window.present()
    pump()

    pages = window.stack.get_pages()
    assert [
        pages.get_item(index).get_name() for index in range(pages.get_n_items())
    ] == [
        "presets",
        "customize",
        "windows",
        "topbar",
        "appearance",
        "system",
        "input",
        "background",
        "notifications",
        "shortcuts",
        "monitor",
        "shell-addons",
        "compatibility",
        "profiles",
        "recovery",
        "updates",
        "search",
    ]
    assert window.sidebar.get_stack() is window.stack
    assert window.sidebar.get_mapped()
    assert window.stack.get_visible_child_name() == "presets"
    window.stack.set_visible_child_name("appearance")
    pump()
    assert window.stack.get_visible_child_name() == "appearance"
    window.stack.set_visible_child_name("presets")
    pump()

    appearance = window.appearance_view
    assert "appearance.traffic_lights" not in appearance._rows
    accent_row = appearance._rows["appearance.accent_color"][1]
    assert not accent_row.get_sensitive()
    assert accent_row.get_tooltip_text()
    scheme_row = appearance._rows["appearance.color_scheme"][1]
    assert scheme_row.get_sensitive()
    scheme_model = scheme_row.get_model()
    assert [scheme_model.get_string(i) for i in range(3)] == [
        "System Default",
        "Dark",
        "Light",
    ]
    scale_row = appearance._rows["appearance.text_scale"][1]
    adjustment = scale_row.get_adjustment()
    assert adjustment.get_lower() == 0.75
    assert adjustment.get_upper() == 2.0

    windows = window.windows_view
    double_click_row = windows._rows["windows.double_click"][1]
    assert double_click_row.get_sensitive()
    double_click_model = double_click_row.get_model()
    double_click_labels = [
        double_click_model.get_string(i)
        for i in range(double_click_model.get_n_items())
    ]
    assert len(double_click_labels) == 7
    assert "Open Window Menu" not in double_click_labels

    input_page = window.capability_views["input"]
    speed_row = input_page._rows["system.pointer_speed"][1]
    assert not speed_row.get_sensitive()
    assert speed_row.get_tooltip_text()
    assert input_page._rows["system.tap_to_click"][1].get_sensitive()

    topbar = window.topbar_view
    format_row = topbar._rows["topbar.clock_format"][1]
    format_model = format_row.get_model()
    assert format_model.get_string(0) == "24-Hour (14:30)"
    assert format_model.get_string(1) == "12-Hour AM/PM (2:30 PM)"

    window._undo_stack.clear()
    window._update_undo_button()
    layout_expander, layout_state = windows._rows["windows.button_layout"][2:]
    placement_row, close_row, minimize_row, maximize_row = layout_state
    assert placement_row.get_selected() == 0
    assert close_row.get_active()
    assert not minimize_row.get_active()
    minimize_row.set_active(True)
    pump()
    assert window.service.get_value("windows.button_layout") == "appmenu:minimize,close"
    assert window.undo_button.get_sensitive()
    window._on_undo_clicked(None)
    pump()
    assert window.service.get_value("windows.button_layout") == "appmenu:close"
    assert not minimize_row.get_active()
    assert not window.undo_button.get_sensitive()

    customize = window.customize_view
    traffic_lights_switch = customize._rows["traffic-lights"]
    traffic_lights_switch.set_active(True)
    pump()
    assert window.service.get_css_values()["appearance.traffic_lights"]
    traffic_lights_switch.set_active(False)
    pump()
    assert not window.service.get_css_values()["appearance.traffic_lights"]
    gtk3_switch = customize._rows["traffic-lights-gtk3"]
    gtk3_switch.set_active(True)
    pump()
    assert window.service.get_css_values()["appearance.traffic_lights_gtk3"]
    gtk3_switch.set_active(False)
    pump()
    assert not window.service.get_css_values()["appearance.traffic_lights_gtk3"]
    assert customize._sync_row is not None
    assert "wallpaper-macos-dark" in customize._rows
    assert "theme-whitesur-dark" in customize._rows
    assert "font-inter" in customize._rows
    assert "sound-mackali" in customize._rows
    assert "cursors-whitesur" in customize._rows
    assert "theme-mactahoe-dark" in customize._rows
    assert "theme-mactahoe-light" in customize._rows
    assert "cursors-mactahoe" in customize._rows
    assert "cursors-mactahoe-dark" in customize._rows
    assert customize._slideshow_row is not None
    assert customize._slideshow_folder is not None
    assert customize._slideshow_interval is not None
    assert window.stack.get_page(window.monitor_view).get_name() == "monitor"
    assert window.monitor_view._rows["cpu"].get_subtitle()
    assert (
        window.stack.get_page(window.shell_addons_view).get_name()
        == "shell-addons"
    )
    assert set(window.shell_addons_view._rows) == {"monitor", "clipboard"}
    assert set(window.shell_addons_view._option_rows) == {
        "menu_bar",
        "dynamic_island",
        "desktop_widgets",
        "dock",
        "control_center",
        "spotlight",
        "weather",
        "sun_widget",
        "widget_gravity",
    }
    assert set(window.shell_addons_view._text_rows) == {
        "weather_city",
        "latitude",
        "longitude",
    }
    assert set(window.shell_addons_view._effect_rows) == {
        "blur",
        "liquid_glass",
        "magic_lamp",
        "wobbly_windows",
        "desktop_cube",
    }
    assert window.shell_addons_view._terminal_row is not None
    assert window.shell_addons_view._gdm_row is not None
    assert window.shell_addons_view._keyd_row is not None
    assert set(window.shell_addons_view._clipboard_rows) == {
        "memory_only",
        "clear_on_lock",
    }
    assert window.shell_addons_view._clipboard_size_row is not None
    option = window.shell_addons_view._option_rows["menu_bar"]
    option.set_active(True)
    pump()
    assert window.service.paths.shell_config_file.exists()
    option.set_active(False)
    pump()
    assert window.shell_addons_view.helper_row.get_subtitle()
    assert (
        window.stack.get_page(window.compatibility_view).get_name()
        == "compatibility"
    )
    assert window.compatibility_view.coverage_row.get_subtitle()
    assert window.compatibility_view._extension_rows
    assert window.updates_view.update_row is not None

    pause = window.service.set_value("appearance.animations", False)
    window._on_pause_clicked()
    pump()
    assert window.service.is_paused()
    assert window.pause_banner.get_revealed()
    assert window.service.get_value("appearance.animations")
    window._on_pause_clicked()
    pump()
    assert not window.service.is_paused()
    assert not window.service.get_value("appearance.animations")
    window.service.revert_owned()
    window.refresh_views()
    pump()

    css_switch = appearance._rows["appearance.rounded_corners"][3]
    css_switch.set_active(True)
    pump()
    assert window.service.get_css_values()["appearance.rounded_corners"]
    assert window.undo_button.get_sensitive()
    window._on_undo_clicked(None)
    pump()
    assert not window.service.get_css_values()["appearance.rounded_corners"]
    assert not css_switch.get_active()

    window.search_entry.set_text("Focus Mode")
    pump(0.3)
    assert window.stack.get_visible_child_name() == "search"
    assert window.stack.get_page(window.search_view).get_visible()
    assert any(
        control.id == "windows.focus_mode"
        for _page, control in window.search_view._matches
    )
    assert not windows._rows["windows.double_click"][1].get_visible()
    assert windows._rows["windows.focus_mode"][1].get_visible()
    window.search_entry.set_text("fcus mde")
    pump(0.3)
    assert any(
        control.id == "windows.focus_mode"
        for _page, control in window.search_view._matches
    )
    window.open_search_page("windows")
    pump()
    assert window.stack.get_visible_child_name() == "windows"
    assert not window.stack.get_page(window.search_view).get_visible()
    assert windows._rows["windows.double_click"][1].get_visible()

    with mock.patch("scent.ui.pages.capability.confirm_action") as confirm:
        appearance._on_reset_clicked(None, "appearance.animations")
        assert confirm.called
        confirm.call_args.kwargs["on_confirm"]()
    pump()
    assert window.undo_button.get_sensitive()

    profiles = window.profiles_view
    recovery = window.recovery_view
    assert recovery.revert_button is not None
    assert recovery.reset_button is not None

    confirmed: list[bool] = []
    dialog = confirm_action(
        window,
        heading="Smoke confirmation",
        body="Exercise the alert dialog lifecycle.",
        confirm_label="Confirm",
        on_confirm=lambda: confirmed.append(True),
    )
    pump()
    dialog.emit("response", "confirm")
    pump()
    assert confirmed == [True]
    dialog.close()
    pump()

    window.service.set_value("appearance.animations", False)
    window.refresh_views()
    pump()
    animations_switch = appearance._rows["appearance.animations"][3]
    assert not animations_switch.get_active()
    assert recovery.revert_button.get_sensitive()
    assert recovery.reset_button.get_sensitive()

    profiles._save_profile("Smoke Profile", "UI smoke", overwrite=False)
    pump()
    saved = window.profile_manager.list_saved_profiles()
    assert len(saved) == 1
    assert saved[0].name == "Smoke Profile"

    export_path = root / "exported.scent"
    profiles._export_to_path(saved[0], export_path, overwrite=False)
    assert export_path.exists()
    assert oct(export_path.stat().st_mode & 0o777) == "0o600"

    imported_document = json.loads(export_path.read_text(encoding="utf-8"))
    imported_document["name"] = "Imported Smoke Profile"
    imported_path = root / "imported.scent"
    imported_path.write_text(json.dumps(imported_document), encoding="utf-8")
    profiles._import_from_path(imported_path, overwrite=True)
    pump()
    names = [profile.name for profile in window.profile_manager.list_saved_profiles()]
    assert names == ["Imported Smoke Profile", "Smoke Profile"]

    with mock.patch("scent.ui.pages.profiles.confirm_action") as confirm:
        profiles._import_from_path(export_path, overwrite=False)
        assert confirm.called
        confirm.call_args.kwargs["on_confirm"]()
    pump()
    assert len(window.profile_manager.list_saved_profiles()) == 2

    window.service.set_value("appearance.animations", True)
    window.refresh_views()
    pump()
    assert animations_switch.get_active()
    profiles._on_restore_clicked(None, saved[0])
    pump()
    assert not animations_switch.get_active()

    window._on_review_clicked(None)
    pump()

    imported = next(
        profile
        for profile in window.profile_manager.list_saved_profiles()
        if profile.name == "Imported Smoke Profile"
    )
    profiles._delete_profile(imported)
    pump()
    assert len(window.profile_manager.list_saved_profiles()) == 1

    file_dialog = Gtk.FileDialog()
    file_dialog.set_title("Smoke profile picker")
    file_dialog.set_filters(profiles._file_filters())
    file_dialog.set_default_filter(profiles._scent_file_filter())

    window.close()
    pump()
    print("GUI smoke OK (simulated reduced capabilities)")


def run_real_backend_smoke(root: Path) -> None:
    os.environ.pop("GSETTINGS_BACKEND", None)
    window = ScentWindow(
        paths=AppPaths.from_environment(),
        recover=False,
    )
    window.present()
    pump(0.15)
    assert window.sidebar.get_stack() is window.stack
    assert window.stack.get_pages().get_n_items() == 17
    available = sum(
        1
        for control_id in (
            "appearance.color_scheme",
            "appearance.accent_color",
            "appearance.animations",
            "appearance.text_scale",
            "topbar.show_weekday",
            "topbar.show_seconds",
            "topbar.clock_format",
            "topbar.show_battery_percentage",
            "windows.button_layout",
            "windows.double_click",
            "windows.focus_mode",
            "windows.edge_tiling",
            "system.tap_to_click",
            "system.natural_scroll",
            "system.pointer_speed",
            "system.dynamic_workspaces",
            "system.hot_corner",
            "system.sound_theme",
        )
        if window.service.is_available(control_id)
    )
    assert available > 0
    window.close()
    pump()
    print(f"GUI smoke OK (real Gio settings backend; {available}/18 settings available)")


def main() -> int:
    if not has_display():
        print("SKIP GUI smoke: no DISPLAY or WAYLAND_DISPLAY is available")
        return 0

    real_backend = "--real-backend" in sys.argv[1:]
    with tempfile.TemporaryDirectory(prefix="scent-gui-smoke-") as temp:
        root = Path(temp)
        isolate_environment(root)
        Adw.init()
        if real_backend:
            run_real_backend_smoke(root)
        else:
            run_fake_backend_smoke(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
