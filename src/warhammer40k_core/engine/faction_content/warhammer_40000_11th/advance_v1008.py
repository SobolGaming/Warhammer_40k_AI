"""December Advance grants selected by exact MFM and app identities."""

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.keyword_advance import KeywordAdvance
from warhammer40k_core.engine.phase import GameLifecycleError

_PARENT = "tacticus-attack-force"
_SOURCES = {
    "space-marines": "d8243633b2980f5352c25ea29c3088292d9b7d54f8c54276bcfd6ebe977ad23f",
    "space-wolves": "5aeb4a6e899319512e7317958b8fad6e56d6b0eef7578a824ed0a752fc88a766",
    "black-templars": "1ecb65ff8503eba85290971f5996b1d7efd38ad8060b865b7c94f32d9c0fbfed",
}


def contributions_for_catalog(
    catalog: ArmyCatalog, selected: tuple[str, ...]
) -> tuple[RuntimeContentContribution, ...]:
    result: list[RuntimeContentContribution] = []
    for row in catalog.detachments:
        if row.detachment_id not in selected:
            continue
        for faction, digest in _SOURCES.items():
            source = f"40k-app:v1008:{digest}"
            if source not in row.rule_source_ids:
                continue
            if (
                row.canonical_detachment_id != _PARENT
                or row.faction_id != faction
                or row.detachment_point_cost != 1
                or row.force_disposition_ids != ("take-and-hold",)
                or f"gw-11e-mfm-2026-12:faction:{faction}:detachment:{_PARENT}"
                not in row.source_ids
            ):
                raise GameLifecycleError("December Advance source binding drifted.")
            grant = KeywordAdvance(faction, row.detachment_id, source, "TACTICUS")
            result.append(
                RuntimeContentContribution(
                    contribution_id=f"{source}:advance",
                    battle_formation_hook_bindings=(grant.binding(),),
                )
            )
    return tuple(result)
