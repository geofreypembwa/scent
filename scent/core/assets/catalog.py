"""Pinned appearance asset catalog for Scent.

Every entry has a fixed HTTPS URL and a SHA-256 digest. Scent refuses an
asset when the downloaded bytes do not match the digest.

Wallpapers, GTK themes, cursors and the Inter font are pinned to files from
macKali and Google Fonts at fixed commits. They are downloaded only when the
user turns the matching switch on.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Optional

from scent.core.assets.catalog_cursors import _MACKALI_CURSORS
from scent.core.assets.catalog_mactahoe import (
    _MACTAHOE_CURSORS,
    _MACTAHOE_DARK_CURSORS,
)
from scent.core.errors import AssetError

MACKALI_COMMIT = "21f7b48804fa9a600fc6c6b9709a3ac2c7626817"
MACTAHOE_GTK_COMMIT = "0aa2a2ba1e07277a49dae9a3b90881c899d2afbe"
MACTAHOE_ICON_COMMIT = "839848b9a8a38a92a6936e30c4abe35cc6f2546d"
MACTAHOE_GTK_RAW = (
    "https://raw.githubusercontent.com/vinceliuice/MacTahoe-gtk-theme/"
    f"{MACTAHOE_GTK_COMMIT}/release"
)
MACTAHOE_ICON_RAW = (
    "https://raw.githubusercontent.com/vinceliuice/MacTahoe-icon-theme/"
    f"{MACTAHOE_ICON_COMMIT}/cursors"
)
MACKALI_RAW = (
    f"https://raw.githubusercontent.com/realmadede/macKali/{MACKALI_COMMIT}"
)
GOOGLE_FONTS_COMMIT = "d50d12f162efc7bde4ce60f64b03949c56c9f317"
GOOGLE_FONTS_RAW = (
    f"https://raw.githubusercontent.com/google/fonts/{GOOGLE_FONTS_COMMIT}"
)

ASSET_CATEGORIES: tuple[tuple[str, str, str], ...] = (
    ("wallpaper", "Wallpapers", "preferences-desktop-wallpaper-symbolic"),
    ("theme", "GTK Themes", "applications-graphics-symbolic"),
    ("icons", "Icon Themes", "applications-system-symbolic"),
    ("cursors", "Cursor Themes", "input-mouse-symbolic"),
    ("fonts", "Fonts", "preferences-desktop-font-symbolic"),
    ("sounds", "Sound Themes", "audio-volume-high-symbolic"),
)


@dataclass(frozen=True)
class AssetFile:
    """One pinned file of a multi-file asset."""

    path: str
    url: str
    sha256: str
    size: int = 0


@dataclass(frozen=True)
class AssetEntry:
    id: str
    name: str
    description: str
    category: str
    kind: str  # "file", "zip", "tar.xz", or "files"
    url: str
    sha256: str
    root: str  # AssetLocations root: assets, themes, icons, fonts, sounds
    target: str  # destination folder name
    filename: Optional[str] = None
    activate: Mapping[str, str] = field(default_factory=dict)
    license: str = ""
    size: Optional[int] = None
    files: tuple[AssetFile, ...] = ()


def _wallpaper(
    id: str,
    name: str,
    description: str,
    remote: str,
    sha256: str,
    size: int,
    filename: str,
    activate: Mapping[str, str],
) -> AssetEntry:
    return AssetEntry(
        id=id,
        name=name,
        description=description,
        category="wallpaper",
        kind="file",
        url=f"{MACKALI_RAW}/themes/wallpapers/{remote}",
        sha256=sha256,
        root="assets",
        target=id,
        filename=filename,
        activate=activate,
        license="GPL-3.0-or-later (macKali)",
        size=size,
    )


CATALOG: tuple[AssetEntry, ...] = (
    _wallpaper(
        "wallpaper-macos-dark",
        "macOS macKali Dark",
        "Dark macOS-style desktop background from macKali, 4K.",
        "macOS-macKali-Dark.png",
        "f82ecd90d48664b2327d8cbf54befa535b0ad77341bf127b812df30626b8ef20",
        2051808,
        "wallpaper.png",
        {"background.picture_uri_dark": "{file}"},
    ),
    _wallpaper(
        "wallpaper-macos-light",
        "macOS macKali Light",
        "Light macOS-style desktop background from macKali, 4K.",
        "macOS-macKali-Light.png",
        "467070983ffbf67c04cf6d6065c2757be2ed8c1865aab318840accd1691eae27",
        1828581,
        "wallpaper.png",
        {"background.picture_uri": "{file}"},
    ),
    _wallpaper(
        "wallpaper-alpine-meadow",
        "Alpine Meadow",
        "Green alpine meadow photograph from macKali.",
        "alpine-meadow.jpg",
        "944ad19e09c7234ecde97e220976486ea5b49ab33fab303652a8bea23f56f638",
        1581576,
        "wallpaper.jpg",
        {
            "background.picture_uri": "{file}",
            "background.picture_uri_dark": "{file}",
        },
    ),
    _wallpaper(
        "wallpaper-dolomites-lake",
        "Dolomites Lake",
        "Mountain lake photograph from macKali.",
        "dolomites-lake.jpg",
        "9c9ea955990b6613b97ce4f55a724015b48d29a4741ffa1fcd60d355696941f4",
        1832178,
        "wallpaper.jpg",
        {
            "background.picture_uri": "{file}",
            "background.picture_uri_dark": "{file}",
        },
    ),
    _wallpaper(
        "wallpaper-faroe-coast",
        "Faroe Coast",
        "Coastal landscape photograph from macKali.",
        "faroe-coast.jpg",
        "288174cb8bccd7e5523cb558bb7110323af6e96a1752e7b3c634b015532de775",
        2796525,
        "wallpaper.jpg",
        {
            "background.picture_uri": "{file}",
            "background.picture_uri_dark": "{file}",
        },
    ),
    _wallpaper(
        "wallpaper-obsidian-spheres",
        "Obsidian Spheres",
        "Dark abstract spheres background from macKali.",
        "obsidian-spheres.jpg",
        "aad656c0daa9d565ee921f616a270037daa473db983defac1cf9409a5afc03f6",
        374282,
        "wallpaper.jpg",
        {
            "background.picture_uri": "{file}",
            "background.picture_uri_dark": "{file}",
        },
    ),
    AssetEntry(
        id="theme-whitesur-dark",
        name="WhiteSur Dark GTK Theme",
        description="Dark macOS-style GTK 3 and GTK 4 theme from macKali.",
        category="theme",
        kind="tar.xz",
        url=f"{MACKALI_RAW}/themes/gtk/dist/WhiteSur-Dark.tar.xz",
        sha256="98ac7545ec5290b718875fdfbdd7f0f6b88126103d1eec259ec9fbf80be7b75f",
        root="themes",
        target="WhiteSur-Dark",
        activate={"appearance.gtk_theme": "WhiteSur-Dark"},
        license="GPL-3.0 (WhiteSur, macKali)",
        size=205840,
    ),
    AssetEntry(
        id="theme-whitesur-light",
        name="WhiteSur Light GTK Theme",
        description="Light macOS-style GTK 3 and GTK 4 theme from macKali.",
        category="theme",
        kind="tar.xz",
        url=f"{MACKALI_RAW}/themes/gtk/dist/WhiteSur-Light.tar.xz",
        sha256="2635570e218afab2d34b0663287054f7b995b9f7f810e97410dcad389987d5ba",
        root="themes",
        target="WhiteSur-Light",
        activate={"appearance.gtk_theme": "WhiteSur-Light"},
        license="GPL-3.0 (WhiteSur, macKali)",
        size=214144,
    ),
    AssetEntry(
        id="font-inter",
        name="Inter Font",
        description="Inter variable font for interface and document text.",
        category="fonts",
        kind="file",
        url=(
            f"{GOOGLE_FONTS_RAW}/ofl/inter/Inter%5Bopsz%2Cwght%5D.ttf"
        ),
        sha256="29160a80ff49ddcab2c97711247e08b1fab27a484a329ce8b813d820dc559031",
        root="fonts",
        target="inter",
        filename="Inter.ttf",
        license="SIL OFL 1.1 (Inter)",
        size=876576,
    ),
)

def _mackali_sound(path: str, sha256: str, size: int) -> AssetFile:
    return AssetFile(
        path=path,
        url=f"{MACKALI_RAW}/themes/sounds/macKali/{path}",
        sha256=sha256,
        size=size,
    )


_MACKALI_SOUND_FILES: tuple[AssetFile, ...] = (
    _mackali_sound(
        "index.theme",
        "543eb07b9340f5db860491cfa22ab5216963c2a1c31505e61145096159366ccd",
        166,
    ),
    _mackali_sound(
        "stereo/audio-volume-change.wav",
        "6b6a93d724d304743c4346c516abee2745b6100ab9741802766f3f5e99a76029",
        3572,
    ),
    _mackali_sound(
        "stereo/bell-window-system.wav",
        "cdce6a55de0bd0ac5d7c4d1c49c99e644ebebd5f234ed7200786c7097fdaf123",
        10628,
    ),
    _mackali_sound(
        "stereo/bell.wav",
        "cdce6a55de0bd0ac5d7c4d1c49c99e644ebebd5f234ed7200786c7097fdaf123",
        10628,
    ),
    _mackali_sound(
        "stereo/camera-shutter.wav",
        "71b537d27d1fcea8b439e7bbe7af388d2b8451dda6abe2fe57d3df65eab21c50",
        6218,
    ),
    _mackali_sound(
        "stereo/complete.wav",
        "0013c9dec817ee236ffe048f99dcc2caec389f1028e5c096a1406ec52d198558",
        22976,
    ),
    _mackali_sound(
        "stereo/device-added.wav",
        "ac9fbf8bde221d0f4ddc1150ab90a9025e7e78d29f5b6d65bb27516150d03949",
        13274,
    ),
    _mackali_sound(
        "stereo/device-removed.wav",
        "1a02de55fe0d63ad2701c5ce8d1afb0042b33d8f9100afd846b726dcf491678d",
        13274,
    ),
    _mackali_sound(
        "stereo/dialog-error.wav",
        "fbb97a3abe770562b699c0b7be9c6d1fddc8baf180189437bd88cf27d83110c7",
        12392,
    ),
    _mackali_sound(
        "stereo/dialog-information.wav",
        "cdce6a55de0bd0ac5d7c4d1c49c99e644ebebd5f234ed7200786c7097fdaf123",
        10628,
    ),
    _mackali_sound(
        "stereo/dialog-question.wav",
        "cdce6a55de0bd0ac5d7c4d1c49c99e644ebebd5f234ed7200786c7097fdaf123",
        10628,
    ),
    _mackali_sound(
        "stereo/dialog-warning.wav",
        "c90cf82ff179907461abe6fa90c91a909ef23fc65b31400a0a31153fa14d4f9f",
        9746,
    ),
    _mackali_sound(
        "stereo/message-new-email.wav",
        "f05feaae4599f1bcb64df549ebcd515e18a16b6ec380efa04d6fe6bfe72d611e",
        16802,
    ),
    _mackali_sound(
        "stereo/message-new-instant.wav",
        "f05feaae4599f1bcb64df549ebcd515e18a16b6ec380efa04d6fe6bfe72d611e",
        16802,
    ),
    _mackali_sound(
        "stereo/message-sent-email.wav",
        "156b7e658ece9a44893244b197572fe58f4045e66d2c7304dfd95e2191c22dc0",
        13274,
    ),
    _mackali_sound(
        "stereo/screen-capture.wav",
        "71b537d27d1fcea8b439e7bbe7af388d2b8451dda6abe2fe57d3df65eab21c50",
        6218,
    ),
    _mackali_sound(
        "stereo/trash-empty.wav",
        "453aa88d24fb257c6ae0308f06ba063f66bc1c2ccf218e0756bd6148809d13f4",
        12392,
    ),
)

def _mackali_cursor_files() -> tuple[AssetFile, ...]:
    return tuple(
        AssetFile(
            path=path,
            url=f"{MACKALI_RAW}/themes/cursors/dist/{source}",
            sha256=sha256,
            size=size,
        )
        for path, source, sha256, size in _MACKALI_CURSORS
    )


_MACKALI_CURSOR_FILES = _mackali_cursor_files()


def _mactahoe_cursor_files(
    items: tuple[tuple[str, str, str, int], ...], prefix: str
) -> tuple[AssetFile, ...]:
    return tuple(
        AssetFile(
            path=path,
            url=f"{MACTAHOE_ICON_RAW}/{prefix}/{source}",
            sha256=sha256,
            size=size,
        )
        for path, source, sha256, size in items
    )


_MACTAHOE_CURSOR_FILES = _mactahoe_cursor_files(_MACTAHOE_CURSORS, "dist")
_MACTAHOE_DARK_CURSOR_FILES = _mactahoe_cursor_files(
    _MACTAHOE_DARK_CURSORS, "dist-dark"
)

CATALOG = CATALOG + (
    AssetEntry(
        id="theme-mactahoe-dark",
        name="MacTahoe Dark GTK Theme",
        description=(
            "macKali's default dark macOS-style GTK 3 and GTK 4 theme."
        ),
        category="theme",
        kind="tar.xz",
        url=f"{MACTAHOE_GTK_RAW}/MacTahoe-Dark.tar.xz",
        sha256="08e816e5352247955d1cfa64b44af0aeee77cfbc52b52b4f4d4becf650cf5e15",
        root="themes",
        target="MacTahoe-Dark",
        activate={"appearance.gtk_theme": "MacTahoe-Dark"},
        license="MIT (MacTahoe GTK, macKali)",
        size=214984,
    ),
    AssetEntry(
        id="theme-mactahoe-light",
        name="MacTahoe Light GTK Theme",
        description=(
            "macKali's default light macOS-style GTK 3 and GTK 4 theme."
        ),
        category="theme",
        kind="tar.xz",
        url=f"{MACTAHOE_GTK_RAW}/MacTahoe-Light.tar.xz",
        sha256="cfbc592771b487e51375f28d4a3d25cb94d3abaaaece57d6b371d8186d308991",
        root="themes",
        target="MacTahoe-Light",
        activate={"appearance.gtk_theme": "MacTahoe-Light"},
        license="MIT (MacTahoe GTK, macKali)",
        size=222956,
    ),
    AssetEntry(
        id="cursors-mactahoe",
        name="MacTahoe Cursors",
        description=(
            "macKali's default macOS-style light pointer cursors."
        ),
        category="cursors",
        kind="files",
        url="",
        sha256="",
        root="icons",
        target="MacTahoe-cursors",
        activate={"appearance.cursor_theme": "MacTahoe-cursors"},
        license="GPL-3.0 (MacTahoe Cursors, macKali)",
        size=sum(item.size for item in _MACTAHOE_CURSOR_FILES),
        files=_MACTAHOE_CURSOR_FILES,
    ),
    AssetEntry(
        id="cursors-mactahoe-dark",
        name="MacTahoe Dark Cursors",
        description=(
            "macKali's default macOS-style dark pointer cursors."
        ),
        category="cursors",
        kind="files",
        url="",
        sha256="",
        root="icons",
        target="MacTahoe-dark-cursors",
        activate={"appearance.cursor_theme": "MacTahoe-dark-cursors"},
        license="GPL-3.0 (MacTahoe Cursors, macKali)",
        size=sum(item.size for item in _MACTAHOE_DARK_CURSOR_FILES),
        files=_MACTAHOE_DARK_CURSOR_FILES,
    ),
    AssetEntry(
        id="sound-mackali",
        name="macKali Sound Theme",
        description=(
            "Subtle desktop UI sounds from macKali for dialogs, alerts, and "
            "notifications."
        ),
        category="sounds",
        kind="files",
        url="",
        sha256="",
        root="sounds",
        target="macKali",
        activate={"system.sound_theme": "macKali"},
        license="GPL-3.0 (macKali)",
        size=sum(item.size for item in _MACKALI_SOUND_FILES),
        files=_MACKALI_SOUND_FILES,
    ),
    AssetEntry(
        id="cursors-whitesur",
        name="WhiteSur Cursors",
        description=(
            "macOS-style pointer cursors from macKali with HiDPI sizes."
        ),
        category="cursors",
        kind="files",
        url="",
        sha256="",
        root="icons",
        target="WhiteSur-cursors",
        activate={"appearance.cursor_theme": "WhiteSur-cursors"},
        license="GPL-3.0 (WhiteSur Cursors, macKali)",
        size=sum(item.size for item in _MACKALI_CURSOR_FILES),
        files=_MACKALI_CURSOR_FILES,
    ),
)

_BY_ID = {entry.id: entry for entry in CATALOG}


def get_asset(asset_id: str) -> AssetEntry:
    try:
        return _BY_ID[asset_id]
    except KeyError as exc:
        raise AssetError(f"Unknown asset: {asset_id}") from exc


def assets_in_category(category: str) -> tuple[AssetEntry, ...]:
    return tuple(entry for entry in CATALOG if entry.category == category)
