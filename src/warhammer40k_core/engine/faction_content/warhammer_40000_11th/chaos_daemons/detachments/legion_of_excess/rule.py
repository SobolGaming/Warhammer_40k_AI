from __future__ import annotations

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.fall_back_hooks import (
    FallBackEligibilityContext,
    FallBackEligibilityGrant,
    FallBackEligibilityHookBinding,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stratagems_generic_metadata import unit_has_keyword
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from .seductive_gambit import reroll_binding

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:legion_of_excess:rule"
BEGUILING_AURA_HOOK_ID = f"{CONTRIBUTION_ID}:beguiling-aura:fall-back-eligibility"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        attack_reroll_permission_bindings=(reroll_binding(),),
        fall_back_hook_bindings=(
            FallBackEligibilityHookBinding(
                hook_id=BEGUILING_AURA_HOOK_ID,
                source_id=source.BEGUILING_AURA_SOURCE_ID,
                handler=_beguiling_aura,
            ),
        ),
    )


def _beguiling_aura(context: FallBackEligibilityContext) -> FallBackEligibilityGrant | None:
    unit = rules_unit_view_by_id(state=context.state, unit_instance_id=context.unit_instance_id)
    if (
        unit.owner_player_id != context.player_id
        or not unit_has_keyword(unit, "SLAANESH")
        or source.LEGIONES_DAEMONICA not in unit.faction_keywords
        or not any(
            source.LEGION_OF_EXCESS in army.detachment_selection.detachment_ids
            for army in context.state.army_definitions
            if army.player_id == context.player_id
        )
    ):
        return None
    return FallBackEligibilityGrant(
        hook_id=BEGUILING_AURA_HOOK_ID,
        source_id=source.BEGUILING_AURA_SOURCE_ID,
        can_shoot=False,
        can_declare_charge=True,
        replay_payload={"battle_round": context.battle_round},
    )
