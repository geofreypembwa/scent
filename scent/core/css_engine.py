"""Safe management of Scent's block in the user's GTK 4 stylesheet."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Optional, Sequence

from scent.core.errors import CssError, CssMarkerError, StorageError
from scent.core.storage import atomic_write_json, atomic_write_text

LEGACY_PREFIX = "brisk"
SCENT_PREFIX = "scent"
MARKER_LABEL = "Scent"
MANAGED_VERSION = 1

_START_RE = re.compile(r"^# >>> (Scent|BRISK) managed settings >>>$")
_END_RE = re.compile(r"^# <<< (Scent|BRISK) managed settings <<<$")
_FEATURE_START_RE = re.compile(
    r"^/\* scent-feature:\s*([a-z0-9][a-z0-9._-]*)\s*\*/$"
)
_FEATURE_END_RE = re.compile(
    r"^/\* scent-feature-end:\s*([a-z0-9][a-z0-9._-]*)\s*\*/$"
)
_FEATURE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_SEPARATOR_MARKER = "/* scent-boundary-newline: 1 */"
_MARKER_FRAGMENTS = (
    "managed settings >>>",
    "<<< managed settings",
    "scent-feature:",
    "scent-boundary-newline:",
)


@dataclass(frozen=True)
class ParsedCss:
    before: str
    managed: str
    after: str
    legacy: bool
    separator_newline: bool = False

    def render(self, managed: Optional[str] = None) -> str:
        block = self.managed if managed is None else managed
        separator = "\n" if self.separator_newline and block else ""
        return f"{self.before}{separator}{block}{self.after}"


@dataclass(frozen=True)
class CssSnapshot:
    exists: bool
    text: str

    def to_dict(self) -> dict[str, object]:
        return {"exists": self.exists, "text": self.text}

    @classmethod
    def from_dict(cls, data: object) -> "CssSnapshot":
        if not isinstance(data, dict):
            raise CssError("Stored CSS snapshot is invalid")
        exists = data.get("exists")
        text = data.get("text")
        if not isinstance(exists, bool) or not isinstance(text, str):
            raise CssError("Stored CSS snapshot is invalid")
        return cls(exists=exists, text=text)


def _validate_feature_name(name: str) -> str:
    if not isinstance(name, str) or not _FEATURE_NAME_RE.match(name):
        raise CssError(f"Invalid CSS feature name: {name!r}")
    return name


def _validate_feature_css(css: str) -> str:
    if not isinstance(css, str):
        raise CssError("Feature CSS must be a string")
    for fragment in _MARKER_FRAGMENTS:
        if fragment in css:
            raise CssError(f"Feature CSS cannot contain reserved text {fragment!r}")
    return css.strip("\n")


def render_managed_css(
    features: Sequence[tuple[str, str]], *, separator_newline: bool = False
) -> str:
    """Build the complete managed block from named feature stylesheets."""
    parts = [
        f"# >>> {MARKER_LABEL} managed settings >>>\n",
        "/* Managed by Scent. Changes inside this block may be overwritten. */\n",
        f"/* scent-managed-version: {MANAGED_VERSION} */\n",
    ]
    if separator_newline:
        parts.append(f"{_SEPARATOR_MARKER}\n")
    parts.append("\n")
    seen: set[str] = set()
    for name, css in features:
        feature_name = _validate_feature_name(name)
        if feature_name in seen:
            raise CssError(f"Duplicate CSS feature: {feature_name}")
        seen.add(feature_name)
        body = _validate_feature_css(css)
        if not body:
            continue
        parts.extend(
            [
                f"/* scent-feature: {feature_name} */\n",
                body,
                "\n",
                f"/* scent-feature-end: {feature_name} */\n",
                "\n",
            ]
        )
    parts.append(f"# <<< {MARKER_LABEL} managed settings <<<\n")
    return "".join(parts)


def parse_managed_css(text: str) -> ParsedCss:
    """Split a stylesheet into preserved content and one exact managed block.

    More than one managed section, one-sided markers, mismatched labels, or
    marker-like lines that are not exact are rejected rather than guessed at.
    """
    if not isinstance(text, str):
        raise CssError("Stylesheet content must be text")

    lines = text.splitlines(keepends=True)
    start_index: Optional[int] = None
    end_index: Optional[int] = None
    start_label: Optional[str] = None
    end_label: Optional[str] = None

    for index, line in enumerate(lines):
        bare = line.rstrip("\r\n")
        start_match = _START_RE.match(bare)
        end_match = _END_RE.match(bare)

        if start_match:
            if start_index is not None:
                raise CssMarkerError("Multiple Scent start markers were found in gtk.css")
            start_index = index
            start_label = start_match.group(1)
            continue

        if end_match:
            if end_index is not None:
                raise CssMarkerError("Multiple Scent end markers were found in gtk.css")
            end_index = index
            end_label = end_match.group(1)
            continue

        if "managed settings >>>" in bare or "<<< managed settings" in bare:
            raise CssMarkerError(
                f"Malformed Scent marker on line {index + 1} of gtk.css"
            )

    if start_index is None and end_index is None:
        return ParsedCss(before=text, managed="", after="", legacy=False)
    if start_index is None or end_index is None:
        raise CssMarkerError("Scent start and end markers must both be present")
    if end_index <= start_index:
        raise CssMarkerError("Scent end marker appears before its start marker")
    if start_label != end_label:
        raise CssMarkerError("Scent start and end markers use different labels")

    managed_lines = lines[start_index : end_index + 1]
    header_lines: list[str] = []
    for managed_line in managed_lines:
        if _FEATURE_START_RE.match(managed_line.rstrip("\r\n")):
            break
        header_lines.append(managed_line)
    separator_newline = any(
        line.rstrip("\r\n") == _SEPARATOR_MARKER for line in header_lines
    )
    before = "".join(lines[:start_index])
    if separator_newline:
        if not before.endswith("\n"):
            raise CssMarkerError(
                "Scent separator marker does not follow a line break in gtk.css"
            )
        before = before[:-1]

    return ParsedCss(
        before=before,
        managed="".join(managed_lines),
        after="".join(lines[end_index + 1 :]),
        legacy=start_label == "BRISK",
        separator_newline=separator_newline,
    )


def extract_feature_css(managed: str) -> dict[str, str]:
    """Parse named feature blocks from a managed CSS section."""
    features: dict[str, str] = {}
    active_name: Optional[str] = None
    buffer: list[str] = []

    for line in managed.splitlines(keepends=True):
        bare = line.rstrip("\r\n")
        start_match = _FEATURE_START_RE.match(bare)
        end_match = _FEATURE_END_RE.match(bare)

        if start_match:
            name = start_match.group(1)
            if active_name is not None:
                raise CssMarkerError(
                    f"Nested CSS feature marker {name!r} inside {active_name!r}"
                )
            if name in features:
                raise CssMarkerError(f"Duplicate CSS feature marker: {name}")
            active_name = name
            buffer = []
            continue

        if end_match:
            name = end_match.group(1)
            if active_name != name:
                raise CssMarkerError(
                    f"CSS feature end marker {name!r} does not match start"
                )
            body = "".join(buffer).strip("\n")
            features[name] = body
            active_name = None
            buffer = []
            continue

        if active_name is not None:
            buffer.append(line)

    if active_name is not None:
        raise CssMarkerError(f"Unclosed CSS feature marker: {active_name}")

    return features


def update_managed_features(
    current_text: str,
    updates: Mapping[str, Optional[str]],
) -> tuple[str, bool]:
    """Return updated full stylesheet text and whether a legacy block was found."""
    parsed = parse_managed_css(current_text)
    features: dict[str, str] = {}
    if parsed.managed:
        for name, css in extract_feature_css(parsed.managed).items():
            features[name] = css

    for name, css in updates.items():
        feature_name = _validate_feature_name(name)
        if css is None:
            features.pop(feature_name, None)
        else:
            features[feature_name] = _validate_feature_css(css)

    if not features:
        if not parsed.managed:
            return current_text, parsed.legacy
        return parsed.render(managed=""), parsed.legacy

    if not parsed.managed:
        separator_newline = bool(parsed.before) and not parsed.before.endswith("\n")
        parsed = ParsedCss(
            before=parsed.before,
            managed="",
            after=parsed.after,
            legacy=parsed.legacy,
            separator_newline=separator_newline,
        )
    managed = render_managed_css(
        list(features.items()), separator_newline=parsed.separator_newline
    )
    return parsed.render(managed=managed), parsed.legacy


def remove_managed_block(current_text: str) -> tuple[str, bool]:
    """Return stylesheet text with the managed block removed."""
    parsed = parse_managed_css(current_text)
    if not parsed.managed:
        return current_text, False
    return parsed.render(managed=""), True


class CssEngine:
    """Read, update, back up, and restore the GTK 4 stylesheet safely."""

    def __init__(self, css_path: Path, backup_path: Path):
        self.css_path = css_path
        self.backup_path = backup_path

    def exists(self) -> bool:
        return self.css_path.exists()

    def snapshot(self) -> CssSnapshot:
        if not self.css_path.exists():
            return CssSnapshot(exists=False, text="")
        try:
            return CssSnapshot(exists=True, text=self.css_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError) as exc:
            raise CssError(f"Could not read {self.css_path}: {exc}") from exc

    def _ensure_backup(self, current: CssSnapshot) -> None:
        if self.backup_path.exists():
            return
        record = {
            "version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "css_path": str(self.css_path),
            "original_existed": current.exists,
            "original_text": current.text,
        }
        try:
            atomic_write_json(self.backup_path, record, mode=0o600)
        except StorageError as exc:
            raise CssError(f"Could not create CSS backup: {exc}") from exc

    def _write_text(self, text: str) -> None:
        try:
            atomic_write_text(self.css_path, text, mode=0o644)
        except StorageError as exc:
            raise CssError(f"Could not write {self.css_path}: {exc}") from exc

    def apply_features(self, features: Sequence[tuple[str, str]]) -> str:
        """Replace the managed block while preserving all outside content."""
        current = self.snapshot()
        parsed = parse_managed_css(current.text)
        if not parsed.managed and not features:
            updated = current.text
        else:
            if not parsed.managed:
                separator_newline = bool(parsed.before) and not parsed.before.endswith(
                    "\n"
                )
                parsed = ParsedCss(
                    before=parsed.before,
                    managed="",
                    after=parsed.after,
                    legacy=parsed.legacy,
                    separator_newline=separator_newline,
                )
            rendered = render_managed_css(
                features, separator_newline=parsed.separator_newline
            )
            updated = parsed.render(managed=rendered)
        if self._unchanged(current, updated):
            return updated
        self._ensure_backup(current)
        self._write_text(updated)
        return updated

    def update_features(self, updates: Mapping[str, Optional[str]]) -> str:
        """Merge feature updates into the existing managed block."""
        current = self.snapshot()
        updated, _legacy = update_managed_features(current.text, updates)
        if self._unchanged(current, updated):
            return updated
        self._ensure_backup(current)
        self._write_text(updated)
        return updated

    @staticmethod
    def _unchanged(current: CssSnapshot, updated: str) -> bool:
        if updated != current.text:
            return False
        return current.exists or updated == ""

    def remove_managed(self) -> bool:
        """Remove the managed block and return whether one was removed."""
        current = self.snapshot()
        updated, removed = remove_managed_block(current.text)
        if not removed:
            return False
        self._ensure_backup(current)
        self._write_text(updated)
        return True

    def restore(self, snapshot: CssSnapshot) -> None:
        """Restore a transaction snapshot, including deleting a newly-created file."""
        if snapshot.exists:
            self._write_text(snapshot.text)
            return
        try:
            self.css_path.unlink(missing_ok=True)
        except OSError as exc:
            raise CssError(f"Could not remove {self.css_path}: {exc}") from exc

    def read_backup(self) -> Optional[dict[str, object]]:
        if not self.backup_path.exists():
            return None
        try:
            data = json.loads(self.backup_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise CssError(f"Could not read CSS backup metadata: {exc}") from exc
        if not isinstance(data, dict):
            raise CssError("CSS backup metadata is invalid")
        return data
