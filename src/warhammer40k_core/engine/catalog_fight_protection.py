"""Once per led formation, record its first qualifying Fight destruction."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.engine.abilities import (
    AbilityCatalogIndex,
    AbilitySourceKind,
    ability_record_is_active_generic_rule_ir,
)
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    conditional_leading_source_unit_applies,
)
from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
    catalog_protection_descriptor,
)
from warhammer40k_core.engine.catalog_rule_consumption import catalog_rule_clauses_from_record
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.unit_destroyed_hooks import (
    UnitDestroyedContext,
    UnitDestroyedHookBinding,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

_HOOK = "catalog-ir:leading-protection-fight-destruction"


def _key(unit_id: str, clause_id: str) -> str:
    return f"{_HOOK}:{unit_id}:{clause_id}"


def has_fight_destruction(state: GameState, target: str, unit_id: str, clause_id: str) -> bool:
    return any(
        e.effect_id == _key(unit_id, clause_id) for e in state.persisting_effects_for_unit(target)
    )


@dataclass(frozen=True, slots=True)
class _Source:
    player_id: str
    datasheet_id: str
    source_id: str
    clause_id: str

    def record(self, context: UnitDestroyedContext) -> None:
        if (
            context.completed_phase is not BattlePhase.FIGHT
            or context.destroying_player_id != self.player_id
            or context.destroyed_player_id == self.player_id
        ):
            return
        credited = context.model_destroyed_payload.get("source_rules_unit_instance_id")
        if not isinstance(credited, str):
            return
        state = context.state
        view = rules_unit_view_by_id(state=state, unit_instance_id=credited)
        if view.owner_player_id != self.player_id or view.unit_instance_id != credited:
            return
        for component in view.components:
            unit = component.unit
            uid = unit.unit_instance_id
            if unit.datasheet_id != self.datasheet_id or not active_ability_model_ids_for_unit(
                state=state, unit=unit
            ):
                continue
            if not conditional_leading_source_unit_applies(
                state=state, rules_unit_instance_id=credited, source_unit_instance_id=uid
            ):
                continue
            if has_fight_destruction(state, credited, uid, self.clause_id):
                continue
            effect = PersistingEffect(
                effect_id=_key(uid, self.clause_id),
                source_rule_id=self.source_id,
                owner_player_id=self.player_id,
                target_unit_instance_ids=(credited,),
                started_battle_round=state.battle_round,
                started_phase=context.completed_phase,
                expiration=EffectExpiration.end_of_battle(),
                effect_payload={
                    "effect_kind": _HOOK,
                    "source_unit_instance_id": uid,
                    "destroyed_unit_instance_id": context.destroyed_unit_instance_id,
                    "model_destroyed_event_id": context.model_destroyed_event_id,
                },
            )
            state.record_persisting_effect(effect)
            context.decisions.event_log.append(
                "leading_protection_condition_met", effect.to_payload()
            )


def fight_protection_bindings(
    indexes: Mapping[str, AbilityCatalogIndex],
) -> tuple[UnitDestroyedHookBinding, ...]:
    bindings: list[UnitDestroyedHookBinding] = []
    for player, index in sorted(indexes.items()):
        for record in index.all_records():
            if (
                not ability_record_is_active_generic_rule_ir(record)
                or record.source_kind is not AbilitySourceKind.DATASHEET
                or record.datasheet_id is None
            ):
                continue
            for clause in catalog_rule_clauses_from_record(record):
                descriptor = catalog_protection_descriptor(clause)
                if descriptor is None or descriptor.fight_kill_threshold is None:
                    continue
                source = _Source(
                    player, record.datasheet_id, record.definition.source_id, clause.clause_id
                )
                bindings.append(
                    UnitDestroyedHookBinding(
                        hook_id=f"{_HOOK}:{player}:{record.record_id}",
                        source_id=source.source_id,
                        maintenance_handler=source.record,
                    )
                )
    return tuple(bindings)
