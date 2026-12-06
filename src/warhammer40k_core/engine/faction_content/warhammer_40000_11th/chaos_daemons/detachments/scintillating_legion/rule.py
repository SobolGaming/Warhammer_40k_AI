from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from warhammer40k_core.engine.ability_presence import ability_presence
from warhammer40k_core.engine.command_phase_start_hooks import (
    CommandPhaseStartEffectContext,
    CommandPhaseStartHookBinding,
)
from warhammer40k_core.engine.enhancement_bearers import (
    enhancement_bearer_model,
    enhancement_bearer_unit,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.paid_attack_reroll_windows import register_paid_attack_reroll_policy
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.start_battle_hooks import (
    StartBattleHookBinding,
    StartBattleRequestContext,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:scintillating_legion:rule"
_COMMAND_FLUX_HOOK_ID = f"{CONTRIBUTION_ID}:command-flux"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        hook_bindings=(
            StartBattleHookBinding(
                hook_id=f"{CONTRIBUTION_ID}:start-battle-flux",
                source_id=source.FATES_IN_FLUX_SOURCE_ID,
                candidate_handler=_starting_flux_candidates,
            ),
        ),
        command_phase_start_hook_bindings=(
            CommandPhaseStartHookBinding(
                hook_id=_COMMAND_FLUX_HOOK_ID,
                source_id=source.FATES_IN_FLUX_SOURCE_ID,
                candidate_handler=_command_flux_candidates,
            ),
        ),
    )


def _starting_flux_candidates(
    context: StartBattleRequestContext,
) -> tuple[TimingRuleCandidate, ...]:
    candidates: list[TimingRuleCandidate] = []
    for army in context.state.army_definitions:
        if source.SCINTILLATING_LEGION not in army.detachment_selection.detachment_ids:
            continue
        source_id = f"{source.FATES_IN_FLUX_SOURCE_ID}:start-battle:{army.player_id}"
        ledger = context.state.faction_resource_ledger_for_player(army.player_id)
        if not context.include_resolved and any(
            transaction.source_id == source_id for transaction in ledger.transactions
        ):
            continue
        candidates.append(
            TimingRuleCandidate(
                participant=SequencingParticipant(
                    participant_id=source_id,
                    player_id=army.player_id,
                    source_rule_id=source.FATES_IN_FLUX_SOURCE_ID,
                    requirement=SequencingRequirement.MANDATORY,
                ),
                activate=partial(_gain_starting_flux, context, army.player_id, source_id),
            )
        )
    return tuple(candidates)


def _gain_starting_flux(context: StartBattleRequestContext, player_id: str, source_id: str) -> None:
    gain = context.state.gain_starting_faction_resource(
        player_id=player_id, resource_kind=source.FLUX_RESOURCE_KIND, amount=3, source_id=source_id
    )
    context.decisions.event_log.append(
        "faction_resource_gained",
        {
            "reason": "start_battle",
            "source_rule_id": source.FATES_IN_FLUX_SOURCE_ID,
            "resource_result": validate_json_value(gain.to_payload()),
        },
    )
    register_paid_attack_reroll_policy(
        state=context.state,
        owner_player_id=player_id,
        source_rule_id=source.FATES_IN_FLUX_SOURCE_ID,
        resource_kind=source.FLUX_RESOURCE_KIND,
        owner_attack_rolls=source.FLUX_OWNER_ATTACK_ROLLS,
        opponent_attack_rolls=source.FLUX_OPPONENT_ATTACK_ROLLS,
        owner_keyword="TZEENTCH",
        owner_faction_keyword=source.LEGIONES_DAEMONICA,
    )


def _command_flux_candidates(
    context: CommandPhaseStartEffectContext,
) -> tuple[TimingRuleCandidate, ...]:
    state = context.state
    active = context.active_player_id
    army = state.army_definition_for_player(active)
    if (
        army is None
        or source.SCINTILLATING_LEGION not in army.detachment_selection.detachment_ids
        or not any(
            state.faction_resource_total(player_id=player, resource_kind=source.FLUX_RESOURCE_KIND)
            > 0
            for player in state.player_ids
            if player != active
        )
    ):
        return ()
    source_ids: tuple[str, ...] = (source.FATES_IN_FLUX_SOURCE_ID,)
    if _eye_bearer_is_on_battlefield(context, army):
        source_ids += (source.INESCAPABLE_EYE_SOURCE_ID,)
    return (
        TimingRuleCandidate(
            participant=SequencingParticipant(
                participant_id=f"{_COMMAND_FLUX_HOOK_ID}:{active}",
                player_id=active,
                source_rule_id=source.FATES_IN_FLUX_SOURCE_ID,
                requirement=SequencingRequirement.MANDATORY,
                payload={"gain_source_ids": list(source_ids)},
            ),
            activate=partial(_gain_command_flux, context, source_ids),
        ),
    )


def _eye_bearer_is_on_battlefield(
    context: CommandPhaseStartEffectContext, army: ArmyDefinition
) -> bool:
    for assignment in army.enhancement_assignments:
        if assignment.enhancement_id != source.INESCAPABLE_EYE_ENHANCEMENT_ID:
            continue
        model = enhancement_bearer_model(army, assignment=assignment)
        if (
            "TZEENTCH" not in model.keywords
            or source.LEGIONES_DAEMONICA not in model.faction_keywords
        ):
            continue
        unit = enhancement_bearer_unit(army, assignment=assignment)
        rules_unit = rules_unit_view_by_id(
            state=context.state, unit_instance_id=unit.unit_instance_id
        )
        if (
            model.model_instance_id
            in ability_presence(state=context.state, rules_unit=rules_unit).battlefield_model_ids
        ):
            return True
    return False


def _gain_command_flux(
    context: CommandPhaseStartEffectContext, source_ids: tuple[str, ...]
) -> None:
    state = context.state
    player_id = context.active_player_id
    for source_id in source_ids:
        gain = state.gain_faction_resource(
            player_id=player_id,
            resource_kind=source.FLUX_RESOURCE_KIND,
            amount=1,
            source_id=f"{source_id}:command:{state.battle_round}:{player_id}",
        )
        context.decisions.event_log.append(
            "faction_resource_gained",
            {
                "reason": "command_phase_start",
                "source_rule_id": source_id,
                "resource_result": validate_json_value(gain.to_payload()),
            },
        )
