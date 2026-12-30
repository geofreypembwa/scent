"""Managed GTK stylesheet control definitions."""

from __future__ import annotations

from scent.core.settings.control_builders import css_control

CONTROLS = (
    css_control(
        "appearance.rounded_corners",
        "Modern Rounded Corners",
        "Apply rounded corners to application windows.",
        "rounded_corners",
        group="Window Styling",
    ),
    css_control(
        "appearance.subtle_borders",
        "Subtle Window Outlines",
        "Add a fine border and shadow to client-side decorated windows.",
        "subtle_borders",
        group="Window Styling",
    ),
    css_control(
        "topbar.compact_headers",
        "Compact UI Padding",
        "Reduce padding in header bars for more usable space.",
        "compact_headers",
        group="Compact Styling",
    ),
    css_control(
        "appearance.traffic_lights",
        "Traffic Light Window Controls",
        "Paint window buttons as macOS-style colored circles in GTK 4 apps.",
        "traffic_lights",
        group="Window Styling",
        category="customize",
    ),
    css_control(
        "appearance.traffic_lights_gtk3",
        "Traffic Light Window Controls (GTK 3)",
        "Paint window buttons as macOS-style colored circles in GTK 3 apps, including GNOME Terminal.",
        "traffic_lights_gtk3",
        group="Window Styling",
        category="customize",
    ),
    css_control(
        "appearance.translucent_windows",
        "Translucent Windows",
        "Make GTK 4 window backgrounds slightly transparent. Blur behind GNOME Shell panels needs a shell extension.",
        "translucent_windows",
        group="Window Styling",
    ),

)
