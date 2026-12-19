"""Twilight Flickers stratagems. December pack v1.5, page 5."""

from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems_generic_metadata import (
    CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND,
    EFFECT_SELECTION_KIND_KEY,
)
from warhammer40k_core.engine.stratagems_model import (
    CONTROLLED_OBJECTIVE_UNIT_TARGET_POLICY_ID,
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    JUST_SHOT_UNIT_TARGET_POLICY_ID,
    SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleIR
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_aeldari_twilight_ir as twilight_ir,
)

from .rule import DETACHMENT_ID, HARLEQUINS

CONTRIBUTION_ID = "warhammer_40000_11th:aeldari:twilight_flickers:stratagems"
TROUPE = "TROUPE"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            _presaged_rehearsal(),
            _captivating_performance(),
            _phantasmal_mirage(),
        ),
    )


def _presaged_rehearsal() -> StratagemCatalogRecord:
    rule = twilight_ir.presaged_rehearsal()
    return _record(
        key=twilight_ir.PRESAGED,
        name="Presaged Rehearsal",
        category=StratagemCategory.BATTLE_TACTIC,
        when="Fight phase, when a friendly Troupe unit is selected to fight.",
        target="That Troupe unit.",
        effect=rule.normalized_text,
        phase=BattlePhase.FIGHT,
        trigger=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_FIGHT,
        policy=SELECTED_TO_FIGHT_TARGET_POLICY_ID,
        keywords=(TROUPE,),
        faction_keywords=(),
        metadata={},
        rule=rule,
    )


def _captivating_performance() -> StratagemCatalogRecord:
    rule = twilight_ir.captivating_performance()
    return _record(
        key=twilight_ir.CAPTIVATING,
        name="Captivating Performance",
        category=StratagemCategory.STRATEGIC_PLOY,
        when="End of your Movement phase.",
        target="One friendly Troupe unit.",
        effect=rule.normalized_text,
        phase=BattlePhase.MOVEMENT,
        trigger=TimingTriggerKind.END_PHASE,
        policy=CONTROLLED_OBJECTIVE_UNIT_TARGET_POLICY_ID,
        keywords=(TROUPE,),
        faction_keywords=(),
        metadata={
            "requires_own_turn": True,
            EFFECT_SELECTION_KIND_KEY: CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND,
        },
        rule=rule,
    )


def _phantasmal_mirage() -> StratagemCatalogRecord:
    rule = twilight_ir.phantasmal_mirage()
    return _record(
        key=twilight_ir.MIRAGE,
        name="Phantasmal Mirage",
        category=StratagemCategory.STRATEGIC_PLOY,
        when="Your Shooting phase, when a friendly Harlequins Vehicle unit has shot.",
        target="That Harlequins Vehicle unit.",
        effect=rule.normalized_text,
        phase=BattlePhase.SHOOTING,
        trigger=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT,
        policy=JUST_SHOT_UNIT_TARGET_POLICY_ID,
        keywords=("VEHICLE",),
        faction_keywords=(HARLEQUINS,),
        metadata={"requires_own_turn": True},
        rule=rule,
    )


def _record(
    *,
    key: str,
    name: str,
    category: StratagemCategory,
    when: str,
    target: str,
    effect: str,
    phase: BattlePhase,
    trigger: TimingTriggerKind,
    policy: str,
    keywords: tuple[str, ...],
    faction_keywords: tuple[str, ...],
    metadata: dict[str, JsonValue],
    rule: RuleIR,
) -> StratagemCatalogRecord:
    return StratagemCatalogRecord(
        record_id=f"{rule.source_id}:{phase.value}",
        definition=StratagemDefinition(
            stratagem_id=key,
            name=name,
            source_id=rule.source_id,
            command_point_cost=1,
            category=category,
            when_descriptor=when,
            target_descriptor=target,
            effect_descriptor=effect,
            restrictions_descriptor=target,
            timing=StratagemTimingDescriptor(trigger_kind=trigger, phase=phase),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=policy,
                required_keywords=keywords,
                required_faction_keywords=faction_keywords,
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload={
                **metadata,
                "rule_ir": validate_json_value(rule.to_payload()),
            },
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=DETACHMENT_ID,
    )
