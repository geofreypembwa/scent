"""Hash-checked HTTPS downloads for Scent's pinned asset catalog."""

from __future__ import annotations

import os
import stat
import tempfile
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from scent.core.errors import AssetError
from scent.core.transactions.files import verify_sha256

DEFAULT_TIMEOUT = 30
DEFAULT_MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024
USER_AGENT = "Scent/0.1 (+https://github.com/realmadede/macKali)"


def _validate_url(url: object) -> str:
    if not isinstance(url, str) or not url:
        raise AssetError("Asset URL is missing")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise AssetError(f"Asset URL must use HTTPS: {url!r}")
    return url


def _validate_hash(expected_sha256: object) -> str:
    if (
        not isinstance(expected_sha256, str)
        or len(expected_sha256) != 64
        or any(char not in "0123456789abcdef" for char in expected_sha256)
    ):
        raise AssetError(f"Invalid pinned SHA-256 hash: {expected_sha256!r}")
    return expected_sha256


def download_file(
    url: str,
    destination: Path,
    *,
    expected_sha256: str,
    opener: Optional[Callable[..., Any]] = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_DOWNLOAD_BYTES,
) -> Path:
    """Download an HTTPS file, check its SHA-256, then move it into place.

    A failed download or hash check leaves no file at the destination.
    """
    _validate_url(url)
    expected = _validate_hash(expected_sha256)
    destination = Path(destination)
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    open_url = opener or urllib.request.urlopen
    tmp_name: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".part",
            delete=False,
        ) as output:
            tmp_name = output.name
            try:
                response = open_url(request, timeout=timeout)
            except TypeError:
                response = open_url(request)
            with response:
                total = 0
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise AssetError(
                            f"Download exceeds the {max_bytes} byte limit"
                        )
                    output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
            os.fchmod(output.fileno(), 0o600)
        verify_sha256(Path(tmp_name), expected)
        os.replace(tmp_name, destination)
        tmp_name = None
    except AssetError:
        raise
    except Exception as exc:
        raise AssetError(f"Could not download asset: {exc}") from exc
    finally:
        if tmp_name:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
    try:
        os.chmod(destination, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    return destination
