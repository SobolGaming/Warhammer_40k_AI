"""World Eaters Berzerker Warband Stratagems."""

from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.stratagem_handlers import StratagemHandlerBinding
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.shooting_surge_distance import SURGE_ELIGIBLE_UNITS_KEY
from warhammer40k_core.engine.stratagems import (
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    SELECTED_TARGET_UNIT_CONTEXT_KEY,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
    SELECTED_TO_ADVANCE_UNIT_IDS_CONTEXT_KEY,
    TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
    TARGET_REQUIRES_CHARGE_MOVE_THIS_TURN_KEY,
    TARGET_REQUIRES_SURGE_ELIGIBILITY_KEY,
)
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedHookBinding
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

from . import skulls_for_the_skull_throne as skulls
from .blood_offering import blood_offering_candidates, blood_offering_record

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:berzerker_warband:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    rule = source.frenzied_resilience_rule_ir()
    selected_target_key = SELECTED_TARGET_UNIT_CONTEXT_KEY
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_handler_bindings=(
            StratagemHandlerBinding(handler_id=skulls.HANDLER_ID, handler=skulls.start_roll),
        ),
        unit_destroyed_hook_bindings=(
            UnitDestroyedHookBinding(
                hook_id=skulls.SOURCE_ID,
                source_id=skulls.SOURCE_ID,
                model_candidate_handler=skulls.candidates,
                model_result_handler=skulls.apply_result,
                required_stratagem_id=skulls.STRATAGEM_ID,
                model_candidates_after_attack_sequence=True,
            ),
            UnitDestroyedHookBinding(
                hook_id=source.BLOOD_OFFERING_SOURCE_ID,
                source_id=source.BLOOD_OFFERING_SOURCE_ID,
                candidate_handler=blood_offering_candidates,
                includes_self_destruction=True,
                required_stratagem_id=source.BLOOD_OFFERING_STRATAGEM_ID,
            ),
        ),
        stratagem_records=(
            blood_offering_record(),
            skulls.stratagem_record(),
            StratagemCatalogRecord(
                record_id=source.APOPLECTIC_FRENZY_SOURCE_ID,
                definition=StratagemDefinition(
                    stratagem_id=source.APOPLECTIC_FRENZY_STRATAGEM_ID,
                    name="Apoplectic Frenzy",
                    source_id=source.APOPLECTIC_FRENZY_SOURCE_ID,
                    command_point_cost=source.APOPLECTIC_FRENZY_CP,
                    category=StratagemCategory.STRATEGIC_PLOY,
                    when_descriptor=source.APOPLECTIC_FRENZY_WHEN,
                    target_descriptor=source.APOPLECTIC_FRENZY_TARGET,
                    effect_descriptor=source.APOPLECTIC_FRENZY_EFFECT,
                    restrictions_descriptor="Berzerker Warband Stratagem.",
                    timing=StratagemTimingDescriptor(
                        trigger_kind=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_ADVANCE,
                        phase=BattlePhase.MOVEMENT,
                    ),
                    target_spec=StratagemTargetSpec(
                        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                        required_keywords=("KHORNE BERZERKERS",),
                    ),
                    handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
                    effect_payload=validate_json_value(
                        {
                            "rule_ir": source.apoplectic_frenzy_rule_ir().to_payload(),
                            "requires_own_turn": True,
                            REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [
                                SELECTED_TO_ADVANCE_UNIT_IDS_CONTEXT_KEY,
                            ],
                            TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: (
                                SELECTED_TO_ADVANCE_UNIT_IDS_CONTEXT_KEY
                            ),
                        }
                    ),
                ),
                availability_kind=StratagemAvailabilityKind.DETACHMENT,
                detachment_id=source.BERZERKER_WARBAND_ID,
            ),
            StratagemCatalogRecord(
                record_id=source.HACK_AND_SLASH_SOURCE_ID,
                definition=StratagemDefinition(
                    stratagem_id=source.HACK_AND_SLASH_STRATAGEM_ID,
                    name="Hack and Slash",
                    source_id=source.HACK_AND_SLASH_SOURCE_ID,
                    command_point_cost=source.HACK_AND_SLASH_CP,
                    category=StratagemCategory.BATTLE_TACTIC,
                    when_descriptor="Fight phase.",
                    target_descriptor=(
                        "One friendly World Eaters unit that made a Charge move this turn "
                        "and has not been selected to fight this phase."
                    ),
                    effect_descriptor="Improve the unit's melee AP by 1 for this phase.",
                    restrictions_descriptor="Berzerker Warband Stratagem.",
                    timing=StratagemTimingDescriptor(
                        trigger_kind=TimingTriggerKind.DURING_PHASE,
                        phase=BattlePhase.FIGHT,
                    ),
                    target_spec=StratagemTargetSpec(
                        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                        required_faction_keywords=(source.WORLD_EATERS_FACTION_KEYWORD,),
                    ),
                    handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
                    effect_payload=validate_json_value(
                        {
                            "rule_ir": source.hack_and_slash_rule_ir().to_payload(),
                            TARGET_REQUIRES_CHARGE_MOVE_THIS_TURN_KEY: True,
                            TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY: True,
                        }
                    ),
                ),
                availability_kind=StratagemAvailabilityKind.DETACHMENT,
                detachment_id=source.BERZERKER_WARBAND_ID,
            ),
            StratagemCatalogRecord(
                record_id=source.BERZERKERS_WRATH_SOURCE_ID,
                definition=StratagemDefinition(
                    stratagem_id=source.BERZERKERS_WRATH_STRATAGEM_ID,
                    name="Berzerker's Wrath",
                    source_id=source.BERZERKERS_WRATH_SOURCE_ID,
                    command_point_cost=source.BERZERKERS_WRATH_CP,
                    category=StratagemCategory.STRATEGIC_PLOY,
                    when_descriptor="Opponent's Shooting phase, just after an enemy unit has shot.",
                    target_descriptor=(
                        "One Khorne Berzerkers unit eligible for Blood Surge from those attacks."
                    ),
                    effect_descriptor=(
                        "Replace the distance roll for that Surge move with up to 8 inches."
                    ),
                    restrictions_descriptor="Berzerker Warband Stratagem.",
                    timing=StratagemTimingDescriptor(
                        trigger_kind=TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT,
                        phase=BattlePhase.SHOOTING,
                    ),
                    target_spec=StratagemTargetSpec(
                        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                        required_faction_keywords=(source.WORLD_EATERS_FACTION_KEYWORD,),
                    ),
                    handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
                    effect_payload=validate_json_value(
                        {
                            "rule_ir": source.berzerkers_wrath_rule_ir().to_payload(),
                            "requires_opponent_turn": True,
                            REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [SURGE_ELIGIBLE_UNITS_KEY],
                            TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: SURGE_ELIGIBLE_UNITS_KEY,
                            TARGET_REQUIRES_SURGE_ELIGIBILITY_KEY: True,
                        }
                    ),
                ),
                availability_kind=StratagemAvailabilityKind.DETACHMENT,
                detachment_id=source.BERZERKER_WARBAND_ID,
            ),
            StratagemCatalogRecord(
                record_id=source.FRENZIED_RESILIENCE_SOURCE_ID,
                definition=StratagemDefinition(
                    stratagem_id=source.FRENZIED_RESILIENCE_STRATAGEM_ID,
                    name="Frenzied Resilience",
                    source_id=source.FRENZIED_RESILIENCE_SOURCE_ID,
                    command_point_cost=source.FRENZIED_RESILIENCE_CP,
                    category=StratagemCategory.BATTLE_TACTIC,
                    when_descriptor="Fight phase, after an enemy unit selects its targets.",
                    target_descriptor="One selected friendly World Eaters target unit.",
                    effect_descriptor=(
                        "Attacks allocated to a model in that unit lose 1 Damage for this phase."
                    ),
                    restrictions_descriptor="Berzerker Warband Stratagem.",
                    timing=StratagemTimingDescriptor(
                        trigger_kind=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
                        phase=BattlePhase.FIGHT,
                    ),
                    target_spec=StratagemTargetSpec(
                        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                        required_faction_keywords=(source.WORLD_EATERS_FACTION_KEYWORD,),
                    ),
                    handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
                    effect_payload=validate_json_value(
                        {
                            "rule_ir": rule.to_payload(),
                            REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [selected_target_key],
                            TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: selected_target_key,
                        }
                    ),
                ),
                availability_kind=StratagemAvailabilityKind.DETACHMENT,
                detachment_id=source.BERZERKER_WARBAND_ID,
            ),
        ),
    )
