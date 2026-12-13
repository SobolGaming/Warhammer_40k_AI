"""Check a complete proposed rollout schedule before creating any sessions."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256

from warhammer40k_core.ai.artifact_provenance import AIArtifactIdentity
from warhammer40k_core.ai.deployment_dataset_split import DeploymentDatasetPartition
from warhammer40k_core.ai.policy_contracts import PolicyProvenanceError


@dataclass(frozen=True, slots=True)
class TournamentLayout:
    force_dispositions: tuple[str, str]
    canonical_geometry_sha256: str


@dataclass(frozen=True, slots=True)
class MusteredRoster:
    force_disposition: str
    export_sha256: str


@dataclass(frozen=True, slots=True)
class RolloutPlanEntry:
    partition: DeploymentDatasetPartition
    layout_id: str
    identity: AIArtifactIdentity
    roster_ids: tuple[str, str]
    roster_exports: tuple[bytes, bytes]


def _family(pair: tuple[str, str]) -> tuple[str, str]:
    if len(pair) != 2 or any(
        type(item) is not str or not item or item != item.strip() for item in pair
    ):
        raise PolicyProvenanceError("Expected two Force Disposition identifiers.")
    left, right = pair
    return (left, right) if left <= right else (right, left)


def require_rollout_preflight(
    schedule: tuple[RolloutPlanEntry, ...],
    *,
    active: AIArtifactIdentity,
    tournament_layouts: Mapping[str, TournamentLayout],
    legal_rosters: Mapping[str, MusteredRoster],
) -> None:
    """Require independent source inputs and a single partition per unordered family.

    Supply the active pin, official Tournament Companion inventory and legal
    muster results from the same trusted cutover. Layout-specific fields come
    from the inventory. Passing establishes separation, not holdout eligibility.
    """
    if not schedule or type(active) is not AIArtifactIdentity:
        raise PolicyProvenanceError("A nonempty schedule and active identity are required.")
    families = {_family(layout.force_dispositions) for layout in tournament_layouts.values()}
    if len(families) > 15:
        raise PolicyProvenanceError("Tournament Companion exceeds 15 disposition families.")
    assignments: dict[tuple[str, str], DeploymentDatasetPartition] = {}
    for entry in schedule:
        if (
            type(entry.partition) is not DeploymentDatasetPartition
            or type(entry.identity) is not AIArtifactIdentity
        ):
            raise PolicyProvenanceError("Invalid rollout partition or identity.")
        layout_id = entry.layout_id
        layout = tournament_layouts.get(layout_id)
        if layout is None:
            raise PolicyProvenanceError("Layout outside the Tournament Companion inventory.")
        entry.identity.require_match(
            replace(
                active,
                layout_id=layout_id,
                canonical_geometry_sha256=layout.canonical_geometry_sha256,
            )
        )
        if len(entry.roster_ids) != 2 or len(entry.roster_exports) != 2:
            raise PolicyProvenanceError("Each rollout requires two roster exports.")
        dispositions: list[str] = []
        for roster_id, export in zip(entry.roster_ids, entry.roster_exports, strict=True):
            roster = legal_rosters.get(roster_id)
            if (
                roster is None
                or type(export) is not bytes
                or not export
                or sha256(export).hexdigest() != roster.export_sha256
            ):
                raise PolicyProvenanceError("Unknown or stale roster export.")
            dispositions.append(roster.force_disposition)
        family = _family(layout.force_dispositions)
        if _family((dispositions[0], dispositions[1])) != family:
            raise PolicyProvenanceError("Roster dispositions differ from the layout family.")
        if assignments.setdefault(family, entry.partition) != entry.partition:
            raise PolicyProvenanceError("Force Disposition family crosses partitions.")
