"""Manual update check with an optional desktop notification."""

from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from scent.core.errors import AssetError, StorageError
from scent.core.paths import AppPaths
from scent.core.storage import atomic_write_json

DEFAULT_MANIFEST_URL = (
    "https://raw.githubusercontent.com/realmadede/scent/main/update.json"
)
MAX_MANIFEST_BYTES = 64 * 1024
_VERSION_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?$")


def _fallback_version() -> str:
    try:
        from importlib.metadata import version

        return version("scent-desktop")
    except Exception:
        return "0.0.1"


def parse_version(value: object) -> tuple[int, ...]:
    if not isinstance(value, str):
        raise AssetError("Version must be a string")
    match = _VERSION_RE.match(value.strip())
    if not match:
        raise AssetError(f"Invalid version string: {value!r}")
    return tuple(int(part or 0) for part in match.groups())


def is_newer(latest: str, current: str) -> bool:
    latest_parts = parse_version(latest)
    current_parts = parse_version(current)
    length = max(len(latest_parts), len(current_parts))
    return latest_parts + (0,) * (length - len(latest_parts)) > current_parts + (
        0,
    ) * (length - len(current_parts))


def _validate_url(url: object) -> str:
    if not isinstance(url, str) or not url:
        raise AssetError("Update URL is missing")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise AssetError(f"Update URL must use HTTPS: {url!r}")
    return url


@dataclass(frozen=True)
class UpdateInfo:
    current: str
    latest: str
    url: str
    newer: bool


def _default_opener(request: Any, timeout: float) -> Any:
    return urllib.request.urlopen(request, timeout=timeout)


class UpdateChecker:
    """Checks a pinned version manifest on request, never on startup."""

    def __init__(
        self,
        paths: AppPaths,
        *,
        current_version: Optional[str] = None,
        manifest_url: Optional[str] = None,
        opener: Optional[Callable[..., Any]] = None,
        timeout: float = 15,
    ):
        self.paths = paths
        self.current_version = current_version or _fallback_version()
        self.manifest_url = (
            manifest_url
            or os.environ.get("SCENT_UPDATE_URL")
            or DEFAULT_MANIFEST_URL
        )
        self.opener = opener or _default_opener
        self.timeout = timeout

    def check(self) -> UpdateInfo:
        url = _validate_url(self.manifest_url)
        request = urllib.request.Request(
            url, headers={"User-Agent": "Scent update check"}
        )
        raw = b""
        try:
            with self.opener(request, self.timeout) as response:
                while True:
                    chunk = response.read(8192)
                    if not chunk:
                        break
                    raw += chunk
                    if len(raw) > MAX_MANIFEST_BYTES:
                        raise AssetError("Update manifest is too large")
        except AssetError:
            raise
        except Exception as exc:
            raise AssetError(f"Could not check for updates: {exc}") from exc
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise AssetError(f"Update manifest is invalid: {exc}") from exc
        if not isinstance(data, dict):
            raise AssetError("Update manifest must be a JSON object")
        latest = data.get("version")
        download_url = data.get("url", url)
        parse_version(latest)
        _validate_url(download_url)
        current = self.current_version
        parse_version(current)
        return UpdateInfo(
            current=current,
            latest=str(latest),
            url=download_url,
            newer=is_newer(str(latest), current),
        )

    def _load_settings(self) -> dict[str, Any]:
        if not self.paths.updates_file.exists():
            return {"notify": False}
        try:
            data = json.loads(
                self.paths.updates_file.read_text(encoding="utf-8")
            )
        except (OSError, UnicodeError, json.JSONDecodeError):
            return {"notify": False}
        if not isinstance(data, dict) or not isinstance(
            data.get("notify"), bool
        ):
            return {"notify": False}
        return {"notify": data["notify"]}

    def notify_enabled(self) -> bool:
        return bool(self._load_settings()["notify"])

    def set_notify_enabled(self, enabled: bool) -> None:
        try:
            atomic_write_json(
                self.paths.updates_file,
                {"notify": bool(enabled)},
                mode=0o600,
            )
        except StorageError as exc:
            raise AssetError(f"Could not save update options: {exc}") from exc
