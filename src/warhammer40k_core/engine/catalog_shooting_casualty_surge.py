"""Bind datasheet casualty triggers to the ordinary Shooting-end Surge continuation."""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial

from warhammer40k_core.engine.abilities import (
    AbilityCatalogIndex,
    AbilityCatalogRecord,
    ability_record_is_active_generic_rule_ir,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_clauses_from_record,
    catalog_rule_current_placed_alive_model_instance_ids_for_unit,
    catalog_rule_record_source_matches_unit,
)
from warhammer40k_core.engine.catalog_triggered_movement_support import (
    SHOOTING_CASUALTY_SURGE_CONSUMER_ID,
    shooting_casualty_surge_bonus,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.shooting_end_surge_hooks import (
    ShootingEndSurgeContext,
    ShootingEndSurgeGrant,
    ShootingEndSurgeHookBinding,
)


def shooting_casualty_surge_bindings(
    indexes: Mapping[str, AbilityCatalogIndex],
) -> tuple[ShootingEndSurgeHookBinding, ...]:
    bindings: list[ShootingEndSurgeHookBinding] = []
    for player_id, index in sorted(indexes.items()):
        for record in index.all_records():
            if not ability_record_is_active_generic_rule_ir(record):
                continue
            for clause in catalog_rule_clauses_from_record(record):
                bonus = shooting_casualty_surge_bonus(clause)
                if bonus is None:
                    continue
                source_id = record.definition.source_id
                hook_id = (
                    f"{SHOOTING_CASUALTY_SURGE_CONSUMER_ID}:{player_id}"
                    f":{source_id}:{clause.clause_id}"
                )
                bindings.append(
                    ShootingEndSurgeHookBinding(
                        hook_id=hook_id,
                        source_id=source_id,
                        handler=partial(
                            _grants, record=record, owner_id=player_id, hook_id=hook_id, bonus=bonus
                        ),
                        requires_destroyed_model_evidence=True,
                    )
                )
    return tuple(bindings)


def _grants(
    context: ShootingEndSurgeContext,
    *,
    record: AbilityCatalogRecord,
    owner_id: str,
    hook_id: str,
    bonus: int,
) -> tuple[ShootingEndSurgeGrant, ...]:
    state = context.state
    if (
        context.reacting_player_id != owner_id
        or state.active_player_id != context.shooting_player_id
    ):
        return ()
    grants: dict[str, ShootingEndSurgeGrant] = {}
    for target_id in context.casualty_target_unit_instance_ids:
        target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
        if target.owner_player_id != owner_id or target.unit_instance_id in grants:
            continue
        for component in target.living_components:
            unit = component.unit
            placed = catalog_rule_current_placed_alive_model_instance_ids_for_unit(
                state=state,
                unit=unit,
            )
            if not placed or not catalog_rule_record_source_matches_unit(
                record=record,
                unit=unit,
                current_model_instance_ids=placed,
            ):
                continue
            grants[target.unit_instance_id] = ShootingEndSurgeGrant(
                hook_id=hook_id,
                source_id=record.definition.source_id,
                unit_instance_id=target.unit_instance_id,
                max_distance_bonus_inches=bonus,
                independent_unit_reaction=True,
                replay_payload={
                    "catalog_record_id": record.record_id,
                    "source_component_unit_instance_id": unit.unit_instance_id,
                    "attack_casualty_target_unit_instance_id": target_id,
                },
            )
            break
    return tuple(grants.values())
