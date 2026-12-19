"""Dance of Distortion. December pack v1.5, page 5.

Friendly Harlequins units have Stealth. The detachment is Acrobatic and
cannot be taken with another Acrobatic detachment.
"""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.common import canonical_keyword
from warhammer40k_core.engine.model_ability_grants import (
    ModelAbilityGrantBinding,
    ModelAbilityGrantContext,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    aeldari_acrobatic_detachments as acrobatic,
)

CONTRIBUTION_ID = "warhammer_40000_11th:aeldari:detachment:twilight_flickers:rule"
SOURCE_ID = "gw-11e-aeldari-faction-pack-2026-12:twilight-flickers:dance-of-distortion"
STEALTH_GRANT_ID = "warhammer_40000_11th:aeldari:twilight_flickers:dance_of_distortion:stealth"
DETACHMENT_ID = "twilight-flickers"
FACTION_ID = "aeldari"
HARLEQUINS = "HARLEQUINS"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        model_ability_grant_bindings=(
            ModelAbilityGrantBinding(
                modifier_id=STEALTH_GRANT_ID,
                source_id=SOURCE_ID,
                ability_id="core-stealth",
                handler=dance_of_distortion_model_ids,
            ),
        ),
    )


def dance_of_distortion_model_ids(context: ModelAbilityGrantContext) -> tuple[str, ...]:
    if type(context) is not ModelAbilityGrantContext:
        raise GameLifecycleError("Dance of Distortion requires a model-ability context.")
    army = context.state.army_definition_for_player(context.target.owner_player_id)
    if army is None or army.detachment_selection.faction_id != FACTION_ID:
        return ()
    selected = set(army.detachment_selection.detachment_ids)
    if DETACHMENT_ID not in selected:
        return ()
    if len(selected.intersection(acrobatic.ACROBATIC_DETACHMENT_IDS)) > 1:
        raise GameLifecycleError(
            "Twilight Flickers is Acrobatic and cannot be taken with another Acrobatic detachment."
        )
    keywords = {canonical_keyword(keyword) for keyword in context.target.faction_keywords}
    if HARLEQUINS not in keywords:
        return ()
    return tuple(
        model.model_instance_id
        for model in context.target.own_models
        if model.is_alive or model.model_instance_id in context.target.retained_model_ids
    )
