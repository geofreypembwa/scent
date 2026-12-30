"""Resource providers used by Scent's multi-resource transaction engine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Mapping

from scent.core.transactions.css_engine import (
    CssEngine,
    CssSnapshot,
    parse_managed_css,
    remove_managed_block,
    update_managed_features,
)
from scent.core.errors import CssError, TransactionError, ValidationError
from scent.core.settings.gsettings import SettingState, SettingTarget, SettingsBackend
from scent.core.transactions.ledger import parse_target

CSS_RESOURCE_ID = "css:gtk4"
CSS_GTK3_RESOURCE_ID = "css:gtk3"
CSS_RESOURCE_IDS = (CSS_RESOURCE_ID, CSS_GTK3_RESOURCE_ID)
GSETTINGS_PREFIX = "gsettings:"


def is_css_resource(resource_id: str) -> bool:
    return resource_id in CSS_RESOURCE_IDS
FILE_PREFIX = "file:"


def resource_id_for_target(target: SettingTarget) -> str:
    return f"{GSETTINGS_PREFIX}{target.identifier}"


def target_for_resource_id(resource_id: str) -> SettingTarget:
    if not isinstance(resource_id, str) or not resource_id.startswith(GSETTINGS_PREFIX):
        raise ValidationError(f"Invalid GSettings resource identifier: {resource_id!r}")
    return parse_target(resource_id[len(GSETTINGS_PREFIX) :])


def provider_name_for(resource_id: str) -> str:
    if resource_id.startswith(GSETTINGS_PREFIX):
        return "gsettings"
    if is_css_resource(resource_id):
        return "css"
    if resource_id.startswith(FILE_PREFIX):
        return "file"
    raise ValidationError(f"Unknown resource identifier: {resource_id!r}")


@dataclass(frozen=True)
class ResourceAction:
    resource_id: str
    kind: str
    payload: Mapping[str, Any] = field(default_factory=dict)

    @property
    def provider_name(self) -> str:
        return provider_name_for(self.resource_id)


class ResourceProvider(ABC):
    """Captures, applies, restores, and verifies one resource family."""

    name: str

    @abstractmethod
    def capture(self, resource_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def apply(self, action: ResourceAction) -> None:
        raise NotImplementedError

    @abstractmethod
    def restore(self, resource_id: str, snapshot: Mapping[str, Any]) -> None:
        raise NotImplementedError

    @abstractmethod
    def verify(self, resource_id: str, expected: Mapping[str, Any]) -> None:
        raise NotImplementedError


class GSettingsProvider(ResourceProvider):
    name = "gsettings"

    def __init__(self, backend: SettingsBackend):
        self.backend = backend

    def capture(self, resource_id: str) -> dict[str, Any]:
        target = target_for_resource_id(resource_id)
        return self.backend.capture(target.schema_id, target.key).to_dict()

    def apply(self, action: ResourceAction) -> None:
        target = target_for_resource_id(action.resource_id)
        if action.kind == "set":
            self.backend.set(
                target.schema_id, target.key, action.payload.get("value")
            )
            return
        if action.kind == "reset":
            self.backend.reset(target.schema_id, target.key)
            return
        if action.kind == "restore":
            snapshot = action.payload.get("snapshot")
            if not isinstance(snapshot, Mapping):
                raise TransactionError("GSettings restore action has no snapshot")
            self.backend.restore(
                target.schema_id, target.key, SettingState.from_dict(dict(snapshot))
            )
            return
        raise TransactionError(f"Unknown GSettings transaction action: {action.kind!r}")

    def restore(self, resource_id: str, snapshot: Mapping[str, Any]) -> None:
        target = target_for_resource_id(resource_id)
        self.backend.restore(
            target.schema_id, target.key, SettingState.from_dict(dict(snapshot))
        )

    def verify(self, resource_id: str, expected: Mapping[str, Any]) -> None:
        target = target_for_resource_id(resource_id)
        actual = self.backend.get(target.schema_id, target.key)
        wanted = expected.get("value")
        if actual != wanted:
            raise TransactionError(
                f"Verification failed for {resource_id}: "
                f"expected {wanted!r}, observed {actual!r}"
            )


class CssProvider(ResourceProvider):
    name = "css"

    def __init__(self, engines: CssEngine | Mapping[str, CssEngine]):
        if isinstance(engines, Mapping):
            self.engines = dict(engines)
        else:
            self.engines = {CSS_RESOURCE_ID: engines}
        self.engine = self.engines.get(CSS_RESOURCE_ID)

    def _engine(self, resource_id: str) -> CssEngine:
        try:
            return self.engines[resource_id]
        except KeyError as exc:
            raise ValidationError(f"Unknown CSS resource: {resource_id!r}") from exc

    @staticmethod
    def _snapshot_data(snapshot: CssSnapshot) -> dict[str, Any]:
        return snapshot.to_dict()

    def capture(self, resource_id: str) -> dict[str, Any]:
        return self._snapshot_data(self._engine(resource_id).snapshot())

    def apply(self, action: ResourceAction) -> None:
        engine = self._engine(action.resource_id)
        if action.kind == "update_features":
            features = action.payload.get("features")
            if not isinstance(features, Mapping):
                raise CssError("CSS update action is missing features")
            engine.update_features(dict(features))
            return
        if action.kind == "remove":
            engine.remove_managed()
            return
        if action.kind in ("restore", "css_restore"):
            snapshot = action.payload.get("snapshot")
            if snapshot is None:
                raise CssError("CSS restore action is missing its snapshot")
            engine.restore(CssSnapshot.from_dict(snapshot))
            return
        raise CssError(f"Unknown CSS action: {action.kind!r}")

    def restore(self, resource_id: str, snapshot: Mapping[str, Any]) -> None:
        self._engine(resource_id).restore(CssSnapshot.from_dict(dict(snapshot)))

    def verify(self, resource_id: str, expected: Mapping[str, Any]) -> None:
        expected_snapshot = CssSnapshot.from_dict(dict(expected))
        actual = self._engine(resource_id).snapshot()
        if actual.exists != expected_snapshot.exists or (
            expected_snapshot.exists and actual.text != expected_snapshot.text
        ):
            raise TransactionError("Verification failed for the managed GTK stylesheet")


def expected_css_snapshot(
    pre: CssSnapshot,
    action: ResourceAction,
) -> CssSnapshot:
    if action.kind == "update_features":
        features = action.payload.get("features")
        if not isinstance(features, Mapping):
            raise CssError("CSS update action is missing features")
        text, _legacy = update_managed_features(pre.text, dict(features))
        return CssSnapshot(exists=pre.exists or bool(text), text=text)
    if action.kind == "remove":
        text, removed = remove_managed_block(pre.text)
        return CssSnapshot(exists=pre.exists, text=text if removed else pre.text)
    if action.kind in ("restore", "css_restore"):
        snapshot = action.payload.get("snapshot")
        if snapshot is None:
            raise CssError("CSS restore action is missing its snapshot")
        return CssSnapshot.from_dict(snapshot)
    raise CssError(f"Unknown CSS action: {action.kind!r}")


def css_snapshot_changed(pre: CssSnapshot, expected: CssSnapshot) -> bool:
    return pre.exists != expected.exists or (
        (pre.exists or expected.exists) and pre.text != expected.text
    )


def css_block_present(text: str) -> bool:
    return bool(parse_managed_css(text).managed)
