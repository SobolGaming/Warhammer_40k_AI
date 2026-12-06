from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.engine.advance_hooks import (
    AdvanceMoveContext,
    AdvanceMoveGrant,
    AdvanceMoveHookBinding,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_identities_share_lineage
from warhammer40k_core.engine.stratagems import (
    NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
    StratagemCatalogRecord,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

from ..activation import stratagem_record

DETACHMENT_ID = "mercurial-host"
VIOLENT_EXCESS_ID = "000009999002"
COMBAT_STIMMS_ID = "000009999003"
HONOUR_THE_PRINCE_ID = "000009999004"
CAPRICIOUS_REACTIONS_ID = "000009999006"
_HONOUR_THE_PRINCE_SOURCE_ID = (
    f"gw-11e-phase17e-exact-faction-subrules-2026-27:stratagem:emperors-children:"
    f"{DETACHMENT_ID}:{HONOUR_THE_PRINCE_ID}"
)
_HONOUR_THE_PRINCE_HOOK_ID = f"{_HONOUR_THE_PRINCE_SOURCE_ID}:fixed-advance"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id="warhammer_40000_11th:emperors_children:mercurial-host:stratagems:rule-ir",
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
