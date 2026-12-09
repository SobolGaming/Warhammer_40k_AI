"""Brazen Fury uses the native cascade for casualty-triggered Surge moves."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.shooting_end_surge_hooks import (
    ShootingEndSurgeContext,
    ShootingEndSurgeGrant,
    ShootingEndSurgeHookBinding,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as faction,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_slaughterband_v995 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:possessed_slaughterband:rule"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        shooting_end_surge_hook_bindings=(
            ShootingEndSurgeHookBinding(
                hook_id=source.BRAZEN_FURY_SOURCE_ID,
                source_id=source.BRAZEN_FURY_SOURCE_ID,
                handler=_brazen_fury_grants,
                requires_destroyed_model_evidence=True,
            ),
        ),
    )


def _brazen_fury_grants(context: ShootingEndSurgeContext) -> tuple[ShootingEndSurgeGrant, ...]:
    state = context.state
    army = state.army_definition_for_player(context.reacting_player_id)
    if (
        army is None
        or army.detachment_selection.faction_id != faction.WORLD_EATERS_FACTION_ID
        or source.DETACHMENT_ID not in army.detachment_selection.detachment_ids
        or state.active_player_id != context.shooting_player_id
    ):
        return ()
    grants: dict[str, ShootingEndSurgeGrant] = {}
    for casualty_id in context.casualty_target_unit_instance_ids:
        unit = rules_unit_view_by_id(state=state, unit_instance_id=casualty_id)
        if (
            unit.owner_player_id != context.reacting_player_id
            or faction.WORLD_EATERS_FACTION_KEYWORD not in unit.faction_keywords
            or "POSSESSED" not in unit.keywords
        ):
            continue
        grants[unit.unit_instance_id] = ShootingEndSurgeGrant(
            hook_id=source.BRAZEN_FURY_SOURCE_ID,
            source_id=source.BRAZEN_FURY_SOURCE_ID,
            unit_instance_id=unit.unit_instance_id,
            independent_unit_reaction=True,
            replay_payload={"attack_casualty_target_unit_instance_id": casualty_id},
        )
    return tuple(grants.values())
