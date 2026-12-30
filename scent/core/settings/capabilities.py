"""Shared capability model and page definitions for Scent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from scent.core.settings.gsettings import SettingTarget


@dataclass(frozen=True)
class ControlDefinition:
    id: str
    label: str
    description: str
    target: Optional[SettingTarget] = None
    css_feature: Optional[str] = None
    category: str = "appearance"
    group: str = "General"
    ui_kind: str = "auto"

    @property
    def is_setting(self) -> bool:
        return self.target is not None

    @property
    def is_css(self) -> bool:
        return self.css_feature is not None


@dataclass(frozen=True)
class PageDefinition:
    id: str
    title: str
    icon_name: str
    description: str = ""
    generated: bool = True


CAPABILITY_PAGES: tuple[PageDefinition, ...] = (
    PageDefinition(
        "windows",
        "Windows",
        "window-new-symbolic",
        "Titlebars, window focus, workspaces, and window behavior.",
    ),
    PageDefinition(
        "topbar",
        "Top Bar",
        "preferences-system-time-symbolic",
        "Clock, calendar, and system indicators.",
    ),
    PageDefinition(
        "appearance",
        "Appearance",
        "applications-graphics-symbolic",
        "Colors, typography, cursors, and managed GTK stylesheet tweaks.",
    ),
    PageDefinition(
        "system",
        "System",
        "preferences-system-symbolic",
        "Workspaces, overview behavior, and desktop shell preferences.",
    ),
    PageDefinition(
        "input",
        "Input",
        "input-mouse-symbolic",
        "Touchpad, mouse, pointer, and keyboard behavior.",
    ),
    PageDefinition(
        "background",
        "Background",
        "preferences-desktop-wallpaper-symbolic",
        "Desktop background and lock screen appearance.",
    ),
    PageDefinition(
        "notifications",
        "Notifications",
        "preferences-system-notifications-symbolic",
        "Notification banners and lock screen visibility.",
    ),
    PageDefinition(
        "shortcuts",
        "Shortcuts",
        "input-keyboard-symbolic",
        "Native window manager keyboard shortcuts.",
    ),
)


def page_definition(page_id: str) -> PageDefinition:
    for page in CAPABILITY_PAGES:
        if page.id == page_id:
            return page
    raise KeyError(page_id)
