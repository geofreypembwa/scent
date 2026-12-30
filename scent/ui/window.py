"""Main Scent preferences window and shared service wiring."""

from __future__ import annotations

from typing import Any, Mapping, Optional

from gi.repository import Adw, GLib, Gtk

from scent.core.assets.manager import AssetManager
from scent.core.settings.capabilities import CAPABILITY_PAGES
from scent.core.errors import RecoveryError, StorageError
from scent.core.assets.extensions import ExtensionManager
from scent.core.settings.gsettings import GioSettingsBackend, SettingsBackend
from scent.core.paths import AppPaths
from scent.core.transactions.profiles import ProfileManager
from scent.core.transactions.service import ControlChange, ControlService
from scent.core.diagnostics.updates import UpdateChecker
from scent.ui.pages.capability import CapabilityPage, SearchView
from scent.ui.common import show_toast
from scent.ui.pages.compatibility import CompatibilityView
from scent.ui.pages.customize import CustomizeView
from scent.ui.pages.monitor import MonitorView
from scent.ui.pages.presets import PresetsView
from scent.ui.pages.profiles import ProfilesView
from scent.ui.pages.recovery import RecoveryView
from scent.ui.pages.shell_addons import ShellAddonsView
from scent.ui.pages.updates import UpdatesView

PAGE_NAMES = (
    "presets",
    "customize",
    *(page.id for page in CAPABILITY_PAGES),
    "monitor",
    "shell-addons",
    "compatibility",
    "profiles",
    "recovery",
    "updates",
)
MAX_UNDO_ENTRIES = 30


def _format_change_value(value: Any) -> str:
    if isinstance(value, bool):
        return "On" if value else "Off"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value) or "None"
    if value in (None, ""):
        return "Default"
    return str(value)


class ScentWindow(Adw.ApplicationWindow):
    """Central preferences window for Scent."""

    def __init__(
        self,
        *,
        paths: Optional[AppPaths] = None,
        backend: Optional[SettingsBackend] = None,
        service: Optional[ControlService] = None,
        profile_manager: Optional[ProfileManager] = None,
        recover: bool = True,
        **kwargs,
    ):
        super().__init__(**kwargs)

        self.set_title("Scent")
        self.set_default_size(980, 700)

        if service is None:
            paths = paths or AppPaths.from_environment()
            service = ControlService(paths, backend or GioSettingsBackend())
        else:
            if backend is not None:
                raise ValueError("Pass backend only when creating a new service")
            paths = paths or service.paths
        self.service = service
        self.assets = AssetManager(self.service)
        self.extensions = ExtensionManager(self.service, self.assets)
        self.updates = UpdateChecker(paths)
        self.profile_manager = profile_manager or ProfileManager(
            self.service,
            paths.profiles_dir,
            assets=self.assets,
            extensions=self.extensions,
        )

        self._recovery_error: str | None = None
        if recover:
            try:
                self.service.recover_interrupted()
            except (RecoveryError, StorageError) as exc:
                self._recovery_error = str(exc)

        self._undo_stack: list[tuple[str, Mapping[str, Mapping[str, Any]]]] = []
        self._pre_search_page = "presets"

        self.presets_view = PresetsView(
            self.service, self, self.refresh_views, assets=self.assets
        )
        self.capability_views: dict[str, CapabilityPage] = {
            page.id: CapabilityPage(page, self.service, self, self.refresh_views)
            for page in CAPABILITY_PAGES
        }
        self.windows_view = self.capability_views["windows"]
        self.topbar_view = self.capability_views["topbar"]
        self.appearance_view = self.capability_views["appearance"]
        self.system_view = self.capability_views["system"]
        self.customize_view = CustomizeView(
            self.service,
            self.assets,
            self.extensions,
            self,
            self.refresh_views,
        )
        self.monitor_view = MonitorView()
        self.shell_addons_view = ShellAddonsView(self.service, self)
        self.compatibility_view = CompatibilityView(self.service, self)
        self.profiles_view = ProfilesView(
            self.service,
            self,
            self.refresh_views,
            self.profile_manager,
        )
        self.recovery_view = RecoveryView(
            self.service, self, self.refresh_views
        )
        self.updates_view = UpdatesView(self.updates, self)
        self.search_view = SearchView(self)
        self._views = (
            self.presets_view,
            self.customize_view,
            *self.capability_views.values(),
            self.monitor_view,
            self.shell_addons_view,
            self.compatibility_view,
            self.profiles_view,
            self.recovery_view,
            self.updates_view,
        )

        self.stack = Adw.ViewStack()
        self.stack.add_titled_with_icon(
            self.presets_view,
            "presets",
            self.presets_view.get_title(),
            self.presets_view.get_icon_name(),
        )
        self.stack.add_titled_with_icon(
            self.customize_view,
            "customize",
            self.customize_view.get_title(),
            self.customize_view.get_icon_name(),
        )
        for page in CAPABILITY_PAGES:
            view = self.capability_views[page.id]
            self.stack.add_titled_with_icon(
                view,
                page.id,
                page.title,
                page.icon_name,
            )
        self.stack.add_titled_with_icon(
            self.monitor_view,
            "monitor",
            self.monitor_view.get_title(),
            self.monitor_view.get_icon_name(),
        )
        self.stack.add_titled_with_icon(
            self.shell_addons_view,
            "shell-addons",
            self.shell_addons_view.get_title(),
            self.shell_addons_view.get_icon_name(),
        )
        self.stack.add_titled_with_icon(
            self.compatibility_view,
            "compatibility",
            self.compatibility_view.get_title(),
            self.compatibility_view.get_icon_name(),
        )
        self.stack.add_titled_with_icon(
            self.profiles_view,
            "profiles",
            self.profiles_view.get_title(),
            self.profiles_view.get_icon_name(),
        )
        self.stack.add_titled_with_icon(
            self.recovery_view,
            "recovery",
            self.recovery_view.get_title(),
            self.recovery_view.get_icon_name(),
        )
        self.stack.add_titled_with_icon(
            self.updates_view,
            "updates",
            self.updates_view.get_title(),
            self.updates_view.get_icon_name(),
        )
        self.stack.add_titled_with_icon(
            self.search_view,
            "search",
            "Search",
            "system-search-symbolic",
        )
        search_stack_page = self.stack.get_page(self.search_view)
        search_stack_page.set_visible(False)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)

        self.sidebar = Adw.ViewSwitcherSidebar()
        self.sidebar.set_stack(self.stack)
        self.sidebar.set_size_request(210, -1)

        layout = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        layout.append(self.sidebar)
        layout.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        layout.append(self.stack)

        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(layout)

        self.header_bar = Adw.HeaderBar()
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search settings")
        self.search_entry.set_size_request(300, -1)
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.header_bar.set_title_widget(self.search_entry)

        self.pause_button = Gtk.Button.new_from_icon_name(
            "media-playback-pause-symbolic"
        )
        self.pause_button.set_tooltip_text("Pause Scent")
        self.pause_button.connect("clicked", self._on_pause_clicked)
        self.header_bar.pack_end(self.pause_button)

        self.review_button = Gtk.Button.new_from_icon_name("view-reveal-symbolic")
        self.review_button.set_tooltip_text("Review differences from GNOME defaults")
        self.review_button.connect("clicked", self._on_review_clicked)
        self.header_bar.pack_end(self.review_button)

        self.undo_button = Gtk.Button.new_from_icon_name("edit-undo-symbolic")
        self.undo_button.set_tooltip_text("Nothing to undo")
        self.undo_button.set_sensitive(False)
        self.undo_button.connect("clicked", self._on_undo_clicked)
        self.header_bar.pack_end(self.undo_button)

        self.pause_banner = Adw.Banner()
        self.pause_banner.set_title(
            "Scent is paused. Scent changes are reverted until you resume."
        )
        self.pause_banner.set_button_label("Resume")
        self.pause_banner.set_revealed(False)
        self.pause_banner.connect("button-clicked", self._on_pause_clicked)

        toolbar_view = Adw.ToolbarView()
        toolbar_view.add_top_bar(self.header_bar)
        toolbar_view.add_top_bar(self.pause_banner)
        toolbar_view.set_content(self.toast_overlay)
        self.set_content(toolbar_view)

        self._update_pause_state()

        if self._recovery_error is not None:
            self.connect("map", self._show_recovery_error)

    def add_toast(self, toast: Adw.Toast) -> None:
        self.toast_overlay.add_toast(toast)

    def record_transaction(self, outcome: object, label: str) -> None:
        if outcome is None or getattr(outcome, "changed", True) is False:
            return
        before = getattr(outcome, "before_resources", None)
        if not before:
            return
        self._undo_stack.append((label, before))
        if len(self._undo_stack) > MAX_UNDO_ENTRIES:
            del self._undo_stack[0]
        self._update_undo_button()

    def _update_undo_button(self) -> None:
        if not self._undo_stack:
            self.undo_button.set_sensitive(False)
            self.undo_button.set_tooltip_text("Nothing to undo")
            return
        label = self._undo_stack[-1][0]
        self.undo_button.set_sensitive(True)
        self.undo_button.set_tooltip_text(f"Undo: {label}")

    def _on_undo_clicked(self, _button: Gtk.Button) -> None:
        if not self._undo_stack:
            return
        label, resources = self._undo_stack.pop()
        self._update_undo_button()
        try:
            self.service.restore_resources(resources)
        except Exception as exc:
            self._undo_stack.append((label, resources))
            self._update_undo_button()
            show_toast(self, f"Could not undo {label}: {exc}")
            return
        self.refresh_views()
        show_toast(self, f"Undid: {label}")

    def _on_review_clicked(self, _button: Gtk.Button) -> None:
        dialog = Adw.Dialog()
        dialog.set_title("Current Changes")
        dialog.set_content_width(600)
        dialog.set_content_height(560)

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup()
        group.set_title("Differences from GNOME Defaults")
        group.set_description(
            "Values are computed from the active settings and managed stylesheet state."
        )
        page.add(group)

        try:
            changes: list[ControlChange] = self.service.review_changes()
        except Exception as exc:
            row = Adw.ActionRow()
            row.set_title("Could not review changes")
            row.set_subtitle(GLib.markup_escape_text(str(exc)))
            group.add(row)
        else:
            if not changes:
                row = Adw.ActionRow()
                row.set_title("No differences found")
                row.set_subtitle("Controlled settings match their defaults.")
                group.add(row)
            for change in changes:
                row = Adw.ActionRow()
                row.set_title(change.label)
                row.set_subtitle(
                    GLib.markup_escape_text(
                        f"{_format_change_value(change.current)}  →  "
                        f"Default: {_format_change_value(change.default)}"
                    )
                )
                group.add(row)

        header = Adw.HeaderBar()
        header.set_show_title(True)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(page)
        dialog.set_child(toolbar)
        dialog.present(self)

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        query = entry.get_text().strip()
        for page in self.capability_views.values():
            page.filter(query)
        self.search_view.set_query(query)
        search_page = self.stack.get_page(self.search_view)
        search_page.set_visible(bool(query))
        if query:
            current = self.stack.get_visible_child_name()
            if current and current != "search":
                self._pre_search_page = current
            self.stack.set_visible_child_name("search")
        elif self.stack.get_visible_child_name() == "search":
            self.stack.set_visible_child_name(self._pre_search_page)

    def open_search_page(self, page_id: str) -> None:
        self.search_entry.set_text("")
        for page in self.capability_views.values():
            page.filter("")
        self.search_view.set_query("")
        self.stack.get_page(self.search_view).set_visible(False)
        self.stack.set_visible_child_name(page_id)

    def _on_pause_clicked(self, *_args) -> None:
        paused = self.service.is_paused()
        try:
            if paused:
                self.service.resume()
            else:
                self.service.pause()
        except Exception as exc:
            show_toast(
                self,
                f"Could not {'resume' if paused else 'pause'} Scent: {exc}",
            )
        self.refresh_views()
        show_toast(
            self,
            "Scent resumed." if paused else "Scent paused. Changes are reverted.",
        )

    def _update_pause_state(self) -> None:
        try:
            paused = self.service.is_paused()
        except Exception:
            paused = False
        self.stack.set_sensitive(not paused)
        self.pause_banner.set_revealed(paused)
        if paused:
            self.pause_button.set_icon_name("media-playback-start-symbolic")
            self.pause_button.set_tooltip_text("Resume Scent")
        else:
            self.pause_button.set_icon_name("media-playback-pause-symbolic")
            self.pause_button.set_tooltip_text("Pause Scent")

    def refresh_views(self) -> None:
        self._update_pause_state()
        for view in self._views:
            view.reload()
        query = self.search_entry.get_text().strip()
        if query:
            for page in self.capability_views.values():
                page.filter(query)
            self.search_view.set_query(query)

    def _show_recovery_error(self, *_args) -> None:
        if self._recovery_error is None:
            return
        message = self._recovery_error
        self._recovery_error = None
        show_toast(self, f"A previous change could not be recovered: {message}")
