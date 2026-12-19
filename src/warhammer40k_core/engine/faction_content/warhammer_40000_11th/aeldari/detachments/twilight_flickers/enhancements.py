"""Shadowfall Masks and Prelude Performer. December pack v1.5, page 5."""

from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.engine.core_catalog_ability_ids import (
    CORE_FIGHTS_FIRST_CATALOG_ABILITY_ID,
    CORE_SCOUTS_CATALOG_ABILITY_ID,
)
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementDatasheetAbilityGrant,
    EnhancementEffectBinding,
    EnhancementEffectContext,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.common import canonical_keyword
from warhammer40k_core.engine.phase import GameLifecycleError

from .rule import DETACHMENT_ID, FACTION_ID, HARLEQUINS

CONTRIBUTION_ID = "warhammer_40000_11th:aeldari:twilight_flickers:enhancements"
MASKS_ID = "shadowfall-masks"
PRELUDE_ID = "prelude-performer"
MASKS_SOURCE = "gw-11e-aeldari-faction-pack-2026-12:twilight-flickers:shadowfall-masks"
PRELUDE_SOURCE = "gw-11e-aeldari-faction-pack-2026-12:twilight-flickers:prelude-performer"
MASKS_EFFECT = "warhammer_40000_11th:aeldari:twilight_flickers:shadowfall_masks"
PRELUDE_EFFECT = "warhammer_40000_11th:aeldari:twilight_flickers:prelude_performer"
TROUPE = "TROUPE"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        enhancement_effect_bindings=(
            EnhancementEffectBinding(
                effect_id=MASKS_EFFECT,
                source_id=MASKS_SOURCE,
                enhancement_id=MASKS_ID,
                handler=shadowfall_masks,
            ),
            EnhancementEffectBinding(
                effect_id=PRELUDE_EFFECT,
                source_id=PRELUDE_SOURCE,
                enhancement_id=PRELUDE_ID,
                handler=prelude_performer,
            ),
        ),
    )


def shadowfall_masks(
    context: EnhancementEffectContext,
) -> tuple[EnhancementDatasheetAbilityGrant, ...]:
    _require_detachment(context, "Shadowfall Masks")
    if TROUPE not in _keywords(context):
        raise GameLifecycleError("Shadowfall Masks requires a Troupe unit.")
    return (
        _grant(
            context,
            effect_id=MASKS_EFFECT,
            source_id=MASKS_SOURCE,
            enhancement_id=MASKS_ID,
            ability_id=CORE_FIGHTS_FIRST_CATALOG_ABILITY_ID,
            name="Fights First",
            description="This unit has Fights First.",
            parameter_tokens=(),
        ),
    )


def prelude_performer(
    context: EnhancementEffectContext,
) -> tuple[EnhancementDatasheetAbilityGrant, ...]:
    _require_detachment(context, "Prelude Performer")
    faction_keywords = {
        canonical_keyword(keyword) for keyword in context.target_unit.faction_keywords
    }
    if HARLEQUINS not in faction_keywords:
        raise GameLifecycleError("Prelude Performer requires a Harlequins model.")
    return (
        _grant(
            context,
            effect_id=PRELUDE_EFFECT,
            source_id=PRELUDE_SOURCE,
            enhancement_id=PRELUDE_ID,
            ability_id=CORE_SCOUTS_CATALOG_ABILITY_ID,
            name="Scouts",
            description='This unit has Scouts 6".',
            parameter_tokens=("6",),
        ),
    )


def _grant(
    context: EnhancementEffectContext,
    *,
    effect_id: str,
    source_id: str,
    enhancement_id: str,
    ability_id: str,
    name: str,
    description: str,
    parameter_tokens: tuple[str, ...],
) -> EnhancementDatasheetAbilityGrant:
    return EnhancementDatasheetAbilityGrant(
        effect_id=effect_id,
        source_id=source_id,
        enhancement_id=enhancement_id,
        target_unit_instance_id=context.target_unit.unit_instance_id,
        datasheet_ability=DatasheetAbilityDescriptor(
            ability_id=ability_id,
            name=name,
            source_id=source_id,
            support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
            source_kind=CatalogAbilitySourceKind.CORE,
            effect_description=description,
            parameter_tokens=parameter_tokens,
        ),
        replay_payload={"assignment_source_id": context.assignment.source_id},
    )


def _require_detachment(context: EnhancementEffectContext, label: str) -> None:
    if type(context) is not EnhancementEffectContext:
        raise GameLifecycleError(f"{label} requires an enhancement context.")
    army = context.army
    if (
        army.detachment_selection.faction_id != FACTION_ID
        or DETACHMENT_ID not in army.detachment_selection.detachment_ids
    ):
        raise GameLifecycleError(f"{label} requires Twilight Flickers.")


def _keywords(context: EnhancementEffectContext) -> set[str]:
    return {canonical_keyword(keyword) for keyword in context.target_unit.keywords}
