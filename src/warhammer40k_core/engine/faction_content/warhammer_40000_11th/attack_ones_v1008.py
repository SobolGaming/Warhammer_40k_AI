"""Bind the selected, source-pinned December attack reroll permissions."""

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.keyword_attack_rerolls import KeywordAttackOnes
from warhammer40k_core.engine.phase import GameLifecycleError

_IRONCLAD = "ironclad-champions"
_COMPANIONS = "honoured-companions"
_SOURCES = {
    (
        "space-marines",
        _IRONCLAD,
    ): "489acbc1d06939ca203b83393ca5e184d17610028b7cc5e760814797f36672a8",
    ("space-wolves", _IRONCLAD): "9f344412cc3c8e93058e37c69f65330953a46ca7ced44f49ee4a76265f363c5b",
    (
        "black-templars",
        _IRONCLAD,
    ): "cb4f04f58e6c2bb18bd4a75f71e295bc65a1f0e431d12a117edbf1a9e11bb63e",
    (
        "adeptus-custodes",
        _COMPANIONS,
    ): "8077c67c8537e35113e2e8a021a07657dee63dd9f11e26894b289ba8b3344af5",
}


def contributions_for_catalog(
    catalog: ArmyCatalog, selected: tuple[str, ...]
) -> tuple[RuntimeContentContribution, ...]:
    result: list[RuntimeContentContribution] = []
    for row in catalog.detachments:
        if row.detachment_id not in selected:
            continue
        for (faction, parent), digest in _SOURCES.items():
            source = f"40k-app:v1008:{digest}"
            if source not in row.rule_source_ids:
                continue
            ironclad = parent == _IRONCLAD
            disposition = "priority-assets" if ironclad else "take-and-hold"
            if (
                row.canonical_detachment_id != parent
                or row.faction_id != faction
                or row.detachment_point_cost != 1
                or row.force_disposition_ids != (disposition,)
                or f"gw-11e-mfm-2026-12:faction:{faction}:detachment:{parent}" not in row.source_ids
            ):
                raise GameLifecycleError("December attack reroll source binding drifted.")
            grant = KeywordAttackOnes(
                faction_id=faction,
                detachment_id=row.detachment_id,
                source_id=source,
                attacker_keywords=("DREADNOUGHT",) if ironclad else ("TRUSTED SENTINEL",),
                roll="attack_sequence.hit" if ironclad else "attack_sequence.wound",
                keyword_scope="unit",
                mandatory=False,
                required_faction_keyword="ADEPTUS ASTARTES" if ironclad else None,
                requires_objective_range=not ironclad,
            )
            result.append(
                RuntimeContentContribution(
                    contribution_id=f"{source}:unit-ones",
                    attack_reroll_permission_bindings=(grant.binding(),),
                )
            )
    return tuple(result)
