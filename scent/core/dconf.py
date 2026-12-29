"""Small wrapper around the user `dconf` command for raw key access.

Some settings live in schemas that belong to optional extensions or to GNOME
Terminal. Scent writes those keys as plain GVariant text and restores the old
text on disable. Nothing here uses root.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import Callable, Optional, Sequence

from scent.core.errors import ScentError


def _run_command(args: Sequence[str]) -> str:
    if shutil.which(args[0]) is None:
        raise ScentError(f"{args[0]} is not installed")
    try:
        result = subprocess.run(
            list(args),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ScentError(f"{args[0]} failed: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit status {result.returncode}"
        raise ScentError(f"{args[0]} failed: {detail}")
    return result.stdout


class Dconf:
    """Read, write, and reset dconf keys by full path."""

    def __init__(
        self,
        *,
        runner: Optional[Callable[[Sequence[str]], str]] = None,
    ) -> None:
        self._runner = runner or _run_command

    def read(self, path: str) -> Optional[str]:
        text = self._runner(["dconf", "read", path]).strip()
        return text or None

    def write(self, path: str, value: str) -> None:
        self._runner(["dconf", "write", path, value])

    def reset(self, path: str) -> None:
        self._runner(["dconf", "reset", path])

    def reset_dir(self, path: str) -> None:
        self._runner(["dconf", "reset", "-f", path])
