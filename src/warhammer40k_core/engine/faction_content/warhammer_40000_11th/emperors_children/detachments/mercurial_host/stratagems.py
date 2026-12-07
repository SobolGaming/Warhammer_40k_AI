from __future__ import annotations

from dataclasses import replace
from typing import cast

from warhammer40k_core.engine.advance_hooks import (
    AdvanceMoveContext,
    AdvanceMoveGrant,
    AdvanceMoveHookBinding,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_identities_share_lineage
from warhammer40k_core.engine.stratagems import (
    NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
    StratagemCatalogRecord,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    ENEMY_MOVE_REACTION_RANGE_KEY,
    PHASE_END_EDGE_BAND_KEY,
    PHASE_END_EDGE_BAND_UNIT_IDS_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
    UNITS_WITHIN_ENEMY_MOVE_RANGE_KEY,
)
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleIRPayload,
    RuleParameter,
)

from ..activation import stratagem_record

DETACHMENT_ID = "mercurial-host"
VIOLENT_EXCESS_ID = "000009999002"
COMBAT_STIMMS_ID = "000009999003"
HONOUR_THE_PRINCE_ID = "000009999004"
CAPRICIOUS_REACTIONS_ID = "000009999006"
DARK_VIGOUR_ID = "000009999005"
CRUEL_RAIDERS_ID = "000009999007"
_HONOUR_THE_PRINCE_SOURCE_ID = (
    f"gw-11e-phase17e-exact-faction-subrules-2026-27:stratagem:emperors-children:"
    f"{DETACHMENT_ID}:{HONOUR_THE_PRINCE_ID}"
)
_HONOUR_THE_PRINCE_HOOK_ID = f"{_HONOUR_THE_PRINCE_SOURCE_ID}:fixed-advance"


CONTRIBUTION_ID = (
    "warhammer_40000_11th:emperors_children:detachment:mercurial_host:stratagems:scaffold"
)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        advance_move_hook_bindings=(
            AdvanceMoveHookBinding(
                hook_id=_HONOUR_THE_PRINCE_HOOK_ID,
                source_id=_HONOUR_THE_PRINCE_SOURCE_ID,
                handler=_honour_the_prince_fixed_advance,
            ),
        ),
        stratagem_records=(
            *(
                _honour_the_prince_record(trigger)
                for trigger in (TimingTriggerKind.START_PHASE, TimingTriggerKind.DURING_PHASE)
            ),
            stratagem_record(
                detachment_id=DETACHMENT_ID,
                stratagem_id=VIOLENT_EXCESS_ID,
                phase=BattlePhase.FIGHT,
                trigger=TimingTriggerKind.DURING_PHASE,
            ),
            stratagem_record(
                detachment_id=DETACHMENT_ID,
                stratagem_id=COMBAT_STIMMS_ID,
                phase=BattlePhase.FIGHT,
                incoming_roll_modifier=True,
            ),
            _dark_vigour_record(),
            _cruel_raiders_record(),
            stratagem_record(
                detachment_id=DETACHMENT_ID,
                stratagem_id=CAPRICIOUS_REACTIONS_ID,
                phase=BattlePhase.SHOOTING,
                opponent_turn=True,
                incoming_roll_modifier=True,
            ),
        ),
    )


def _honour_the_prince_record(trigger: TimingTriggerKind) -> StratagemCatalogRecord:
    record = stratagem_record(
        detachment_id=DETACHMENT_ID,
        stratagem_id=HONOUR_THE_PRINCE_ID,
        phase=BattlePhase.MOVEMENT,
        trigger=trigger,
        target_policy_id=NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
        own_turn=True,
    )
    if record.definition.source_id != _HONOUR_THE_PRINCE_SOURCE_ID:
        raise GameLifecycleError("Honour the Prince source identity drift.")
    return replace(record, record_id=f"{record.record_id}:{trigger.value}")


def _honour_the_prince_fixed_advance(context: AdvanceMoveContext) -> AdvanceMoveGrant | None:
    if context.movement_phase_action != "advance":
        return None
    state = context.state
    matching = tuple(
        use
        for use in state.stratagem_use_records_for_player(context.player_id)
        if use.source_id == _HONOUR_THE_PRINCE_SOURCE_ID
        and use.effects_resolved
        and use.battle_round == context.battle_round
        and use.active_player_id == context.player_id
        and use.phase is BattlePhase.MOVEMENT
        and any(
            rules_unit_identities_share_lineage(
                state=state,
                first_unit_instance_id=unit_id,
                second_unit_instance_id=context.unit_instance_id,
            )
            for unit_id in use.targeted_unit_instance_ids
        )
    )
    if not matching:
        return None
    if len(matching) != 1:
        raise GameLifecycleError("Honour the Prince fixed Advance requires one accepted use.")
    (use,) = matching
    return AdvanceMoveGrant(
        hook_id=_HONOUR_THE_PRINCE_HOOK_ID,
        source_id=use.source_id,
        label="Honour the Prince",
        granted_ranged_weapon_keywords=(),
        fixed_advance_inches=6,
        automatic=True,
        replay_payload={"stratagem_use_id": use.use_id, "fixed_advance_inches": 6},
    )


def _dark_vigour_record() -> StratagemCatalogRecord:
    record = stratagem_record(
        detachment_id=DETACHMENT_ID,
        stratagem_id=DARK_VIGOUR_ID,
        phase=BattlePhase.MOVEMENT,
        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
        opponent_turn=True,
    )
    definition = record.definition
    payload = definition.effect_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Dark Vigour requires a source rule.")
    rule = RuleIR.from_payload(cast(RuleIRPayload, payload["rule_ir"]))
    (target,) = rule.clauses
    text = 'Your unit can make a Normal move of up to 6".'
    start = len(rule.normalized_text) + 1
    span = TextSpan(start=start, end=start + len(text), text=text)
    move = replace(
        target,
        clause_id=f"{rule.rule_id}:normal-move",
        source_span=span,
        effects=(
            RuleEffectSpec(
                kind=RuleEffectKind.GRANT_ABILITY,
                source_span=span,
                parameters=(
                    RuleParameter("ability", "triggered_normal_move"),
                    RuleParameter("fixed_distance_inches", 6),
                    RuleParameter("source_event_id_context_key", "trigger_event_id"),
                ),
            ),
        ),
    )
    rule = replace(
        rule,
        normalized_text=f"{rule.normalized_text} {text}",
        clauses=(target, move),
    )
    return replace(
        record,
        definition=replace(
            definition,
            target_spec=replace(definition.target_spec, excluded_keywords=("BEAST", "VEHICLE")),
            effect_payload={
                **payload,
                ENEMY_MOVE_REACTION_RANGE_KEY: 8,
                TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: UNITS_WITHIN_ENEMY_MOVE_RANGE_KEY,
                "rule_ir": validate_json_value(rule.to_payload()),
            },
        ),
    )


def _cruel_raiders_record() -> StratagemCatalogRecord:
    record = stratagem_record(
        detachment_id=DETACHMENT_ID,
        stratagem_id=CRUEL_RAIDERS_ID,
        phase=BattlePhase.FIGHT,
        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
        opponent_turn=True,
    )
    definition = record.definition
    payload = definition.effect_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Cruel Raiders requires a source rule.")
    rule = RuleIR.from_payload(cast(RuleIRPayload, payload["rule_ir"]))
    (target,) = rule.clauses
    text = "Remove your unit from the battlefield and place it into Strategic Reserves."
    start = len(rule.normalized_text) + 1
    span = TextSpan(start=start, end=start + len(text), text=text)
    reserves = replace(
        target,
        clause_id=f"{rule.rule_id}:leave-battlefield",
        source_span=span,
        effects=(
            RuleEffectSpec(
                kind=RuleEffectKind.PLACEMENT_PERMISSION,
                source_span=span,
                parameters=(
                    RuleParameter("placement_kind", "strategic_reserves"),
                    RuleParameter("operation", "remove_to_reserves"),
                    RuleParameter("reserve_origin", "during_battle_stratagem"),
                ),
            ),
        ),
    )
    rule = replace(
        rule,
        normalized_text=f"{rule.normalized_text} {text}",
        clauses=(target, reserves),
    )
    return replace(
        record,
        definition=replace(
            definition,
            effect_payload={
                **payload,
                PHASE_END_EDGE_BAND_KEY: {
                    "edge_distance_inches": 9,
                    "enemy_exclusion_inches": 3,
                },
                TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: PHASE_END_EDGE_BAND_UNIT_IDS_KEY,
                "rule_ir": validate_json_value(rule.to_payload()),
            },
        ),
    )
