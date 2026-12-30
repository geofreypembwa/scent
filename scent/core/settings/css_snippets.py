"""Managed GTK CSS snippets and resource identifiers."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

CSS_ROUNDED_CORNERS = """
window.background,
window.csd {
    border-radius: 16px;
}
headerbar {
    border-top-left-radius: 16px;
    border-top-right-radius: 16px;
}
"""

CSS_COMPACT_HEADERS = """
headerbar {
    min-height: 38px;
    padding-top: 2px;
    padding-bottom: 2px;
}
windowcontrols button {
    min-width: 22px;
    min-height: 22px;
    padding: 0;
}
"""

CSS_SUBTLE_BORDERS = """
window.csd {
    border: 1px solid alpha(currentColor, 0.12);
    box-shadow: 0 10px 30px alpha(black, 0.25);
}
"""

CSS_TRANSLUCENT_WINDOWS = """
window.background,
window.csd {
    background-color: alpha(@window_bg_color, 0.88);
}
"""


def _load_css_file(name: str) -> str:
    path = Path(__file__).resolve().parents[2] / "data" / name
    return path.read_text(encoding="utf-8")


CSS_TRAFFIC_LIGHTS = _load_css_file("traffic-lights-gtk4.css")
CSS_TRAFFIC_LIGHTS_GTK3 = _load_css_file("traffic-lights-gtk3.css")

CSS_SNIPPETS = {
    "rounded_corners": CSS_ROUNDED_CORNERS,
    "subtle_borders": CSS_SUBTLE_BORDERS,
    "compact_headers": CSS_COMPACT_HEADERS,
    "traffic_lights": CSS_TRAFFIC_LIGHTS,
    "traffic_lights_gtk3": CSS_TRAFFIC_LIGHTS_GTK3,
    "translucent_windows": CSS_TRANSLUCENT_WINDOWS,
}

CSS_GTK3_FEATURES = frozenset({"traffic_lights_gtk3"})
CSS_GTK4_RESOURCE = "css:gtk4"
CSS_GTK3_RESOURCE = "css:gtk3"


def css_resource_for_feature(feature: Optional[str]) -> str:
    return CSS_GTK3_RESOURCE if feature in CSS_GTK3_FEATURES else CSS_GTK4_RESOURCE
