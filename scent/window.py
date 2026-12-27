"""Main Scent preferences window and shared service wiring."""

from __future__ import annotations

from gi.repository import Adw

from scent.core.errors import RecoveryError
from scent.core.gsettings import GioSettingsBackend
from scent.core.paths import AppPaths
from scent.core.profiles import ProfileManager
from scent.core.service import ControlService
from scent.views.appearance_view import AppearanceView
from scent.views.common import show_toast
from scent.views.presets_view import PresetsView
from scent.views.profiles_view import ProfilesView
from scent.views.system_view import SystemView
from scent.views.topbar_view import TopBarView
from scent.views.windows_view import WindowsView


class ScentWindow(Adw.PreferencesWindow):
    """Central preferences window for Scent."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self.set_title("Scent")
        self.set_default_size(860, 640)
        self.set_search_enabled(True)

        paths = AppPaths.from_environment()
        self.service = ControlService(paths, GioSettingsBackend())
        self.profile_manager = ProfileManager(self.service, paths.profiles_dir)

        self._recovery_error: str | None = None
        try:
            self.service.recover_interrupted()
        except RecoveryError as exc:
            self._recovery_error = str(exc)

        self.set_title("Scent")

        self.presets_view = PresetsView(self.service, self, self.refresh_views)
        self.windows_view = WindowsView(self.service, self, self.refresh_views)
        self.topbar_view = TopBarView(self.service, self, self.refresh_views)
        self.appearance_view = AppearanceView(self.service, self, self.refresh_views)
        self.system_view = SystemView(self.service, self, self.refresh_views)
        self.profiles_view = ProfilesView(
            self.service, self, self.refresh_views, self.profile_manager
        )
        self._views = (
            self.presets_view,
            self.windows_view,
            self.topbar_view,
            self.appearance_view,
            self.system_view,
            self.profiles_view,
        )

        for view in self._views:
            self.add(view)

        if self._recovery_error is not None:
            self.connect("map", self._show_recovery_error)

    def refresh_views(self) -> None:
        for view in self._views:
            view.reload()

    def _show_recovery_error(self, *_args) -> None:
        if self._recovery_error is None:
            return
        message = self._recovery_error
        self._recovery_error = None
        show_toast(self, f"A previous change could not be recovered: {message}")
