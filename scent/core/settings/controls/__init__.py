"""Control definitions grouped by capability page."""

from __future__ import annotations

from scent.core.settings.controls.appearance import CONTROLS as APPEARANCE_CONTROLS
from scent.core.settings.controls.background import CONTROLS as BACKGROUND_CONTROLS
from scent.core.settings.controls.css import CONTROLS as CSS_CONTROLS
from scent.core.settings.controls.input import CONTROLS as INPUT_CONTROLS
from scent.core.settings.controls.notifications import CONTROLS as NOTIFICATIONS_CONTROLS
from scent.core.settings.controls.shortcuts import CONTROLS as SHORTCUTS_CONTROLS
from scent.core.settings.controls.system import CONTROLS as SYSTEM_CONTROLS
from scent.core.settings.controls.topbar import CONTROLS as TOPBAR_CONTROLS
from scent.core.settings.controls.windows import CONTROLS as WINDOWS_CONTROLS

SETTING_CONTROLS = (
    *WINDOWS_CONTROLS,
    *TOPBAR_CONTROLS,
    *APPEARANCE_CONTROLS,
    *SYSTEM_CONTROLS,
    *INPUT_CONTROLS,
    *BACKGROUND_CONTROLS,
    *NOTIFICATIONS_CONTROLS,
    *SHORTCUTS_CONTROLS,
)

__all__ = ["CSS_CONTROLS", "SETTING_CONTROLS"]
