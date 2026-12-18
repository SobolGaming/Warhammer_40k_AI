"""December Disciple of Khorne grants Deep Strike to the bearer alone."""

from warhammer40k_core.engine.enhancement_bearers import enhancement_bearer_model
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementEffectBinding,
    EnhancementEffectContext,
    EnhancementUnitKeywordGrant,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_daemonkin_v1008 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:khorne_daemonkin:enhancements"
_CARD = "v1008:sha256:b0b5e9cd004ed9168f6e8a6784db93d21f744ffe0ae4df0a6eb4d7213870e254"
_EFFECT = f"{_CARD}:disciple-of-khorne:deep-strike"
_PAYMENT = (
    "gw-11e-mfm-2026-12:faction:world-eaters:detachment:khorne-daemonkin:"
    "enhancement:disciple-of-khorne"
)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        enhancement_effect_bindings=(
            EnhancementEffectBinding(
                effect_id=_EFFECT,
                source_id=_CARD,
                enhancement_id=source.DISCIPLE,
                handler=_disciple,
            ),
        ),
    )


def _disciple(context: EnhancementEffectContext) -> tuple[EnhancementUnitKeywordGrant, ...]:
    army, assignment, unit = context.army, context.assignment, context.target_unit
    selection = army.detachment_selection
    if (
        selection.faction_id != source.FACTION
        or source.DETACHMENT not in selection.detachment_ids
        or source.DISCIPLE not in selection.enhancement_ids
        or assignment.enhancement_id != source.DISCIPLE
        or assignment.source_id != _PAYMENT
        or not any(
            line.enhancement_id == source.DISCIPLE
            and line.target_unit_selection_id == assignment.target_unit_selection_id
            and line.points == 15
            and line.source_id == _PAYMENT
            for line in army.enhancement_point_values
        )
    ):
        return ()
    bearer = enhancement_bearer_model(army, assignment=assignment)
    # A source-unit grant is bearer-only precisely because this Lord is a singleton.
    if (
        unit.datasheet_id != source.LORD
        or unit.own_models != (bearer,)
        or not bearer.is_alive
        or bearer.faction_keywords != (source.KEYWORD,)
    ):
        raise GameLifecycleError("Disciple of Khorne requires the converted Lord on Juggernaut.")
    if not any(
        page.source_id == "faction-app:blood-legions:detachment:khorne-daemonkin"
        and page.app_version == "1008"
        and f"v1008:sha256:{page.capture_sha256}" == _CARD
        for page in source.source_audit().observations
    ):
        raise GameLifecycleError("Disciple of Khorne card authority drifted.")
    return (
        EnhancementUnitKeywordGrant(
            effect_id=_EFFECT,
            source_id=_CARD,
            enhancement_id=source.DISCIPLE,
            target_unit_instance_id=unit.unit_instance_id,
            keyword="DEEP STRIKE",
            for_current_rules_unit=False,
            replay_payload={"bearer_model_id": bearer.model_instance_id, "payment_id": _PAYMENT},
        ),
    )
