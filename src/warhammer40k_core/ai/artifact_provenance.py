"""Exact identity checks for persisted rollout artifacts before payload decoding."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, fields
from enum import StrEnum
from hashlib import sha256
from typing import Self, cast

from warhammer40k_core.ai.policy_contracts import PolicyProvenanceError

_MANIFEST_SCHEMA = "ai-artifact-manifest-v1"


class AIArtifactKind(StrEnum):
    RANKER_WEIGHTS = "ranker_weights"
    OBSERVATIONS = "observations"
    REPLAY = "replay"


@dataclass(frozen=True, slots=True)
class AIArtifactIdentity:
    """A pin supplied by the caller from independently selected inputs.

    The layout ID identifies the source layout. Canonical geometry covers the
    compiled battlefield and model geometry used by that workload.
    """

    ruleset_id: str
    ruleset_descriptor_sha256: str
    app_data_id: str
    app_data_sha256: str
    mfm_id: str
    mfm_sha256: str
    companion_id: str
    companion_sha256: str
    layout_id: str
    canonical_geometry_sha256: str
    engine_build_sha256: str
    feature_schema: str
    action_schema: str
    reward_schema: str

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name.endswith("_sha256"):
                if not _is_digest(value):
                    raise PolicyProvenanceError(f"{field.name} must be a lowercase SHA-256.")
            else:
                _identity_text(value, field.name)

    def to_payload(self) -> dict[str, str]:
        return {field.name: getattr(self, field.name) for field in fields(self)}

    @classmethod
    def from_payload(cls, payload: object) -> Self:
        names = {field.name for field in fields(cls)}
        row = _object_with_fields(payload, names, "AI artifact identity")
        return cls(**{name: _identity_text(row[name], name) for name in names})

    def require_match(self, expected: AIArtifactIdentity) -> None:
        if type(expected) is not AIArtifactIdentity:
            raise PolicyProvenanceError("An explicit expected AI artifact identity is required.")
        mismatches = [
            field.name
            for field in fields(self)
            if getattr(self, field.name) != getattr(expected, field.name)
        ]
        if mismatches:
            raise PolicyProvenanceError("AI artifact identity mismatch: " + ", ".join(mismatches))


def create_ai_artifact_manifest(
    payload: bytes, *, kind: AIArtifactKind, identity: AIArtifactIdentity
) -> bytes:
    """Bind an opaque payload to its kind and exact workload identity."""
    if type(identity) is not AIArtifactIdentity or type(kind) is not AIArtifactKind:
        raise PolicyProvenanceError("An explicit AI artifact identity and kind are required.")
    manifest = {
        "schema": _MANIFEST_SCHEMA,
        "kind": kind.value,
        "identity": identity.to_payload(),
        "payload_sha256": sha256(payload).hexdigest(),
    }
    return json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")


def require_ai_artifact_payload(
    manifest: bytes,
    payload: bytes,
    *,
    expected_kind: AIArtifactKind,
    expected_identity: AIArtifactIdentity,
) -> bytes:
    """Return verified bytes. Callers decode weights, rows, or replays afterward."""
    if (
        type(expected_identity) is not AIArtifactIdentity
        or type(expected_kind) is not AIArtifactKind
    ):
        raise PolicyProvenanceError(
            "An explicit expected AI artifact identity and kind are required."
        )
    try:
        decoded: object = json.loads(manifest, object_pairs_hook=_unique_object)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PolicyProvenanceError("AI artifact manifest must be valid JSON.") from exc
    row = _object_with_fields(
        decoded, {"schema", "kind", "identity", "payload_sha256"}, "AI artifact manifest"
    )
    if row["schema"] != _MANIFEST_SCHEMA:
        raise PolicyProvenanceError("Unsupported AI artifact manifest schema.")
    if row["kind"] != expected_kind.value:
        raise PolicyProvenanceError("AI artifact kind mismatch.")
    AIArtifactIdentity.from_payload(row["identity"]).require_match(expected_identity)
    if (
        not _is_digest(row["payload_sha256"])
        or row["payload_sha256"] != sha256(payload).hexdigest()
    ):
        raise PolicyProvenanceError("AI artifact payload digest mismatch.")
    return payload


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    row: dict[str, object] = {}
    for key, value in pairs:
        if key in row:
            raise PolicyProvenanceError(f"Duplicate AI artifact manifest field: {key}.")
        row[key] = value
    return row


def _object_with_fields(value: object, names: set[str], context: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise PolicyProvenanceError(f"{context} must be a JSON object.")
    row = cast(dict[str, object], value)
    if row.keys() != names:
        raise PolicyProvenanceError(f"{context} has missing or unknown fields.")
    return row


def _identity_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise PolicyProvenanceError(f"{name} must be a nonempty identity string.")
    return value


def _is_digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None
