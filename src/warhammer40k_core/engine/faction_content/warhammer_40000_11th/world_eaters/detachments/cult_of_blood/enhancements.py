"""Butcher Lord grants Infiltrators to the bearer. The MFM owns leader eligibility."""

from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.engine.core_catalog_ability_ids import CORE_INFILTRATORS_CATALOG_ABILITY_ID
from warhammer40k_core.engine.enhancement_bearers import enhancement_bearer_model
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementDatasheetAbilityGrant,
    EnhancementEffectBinding,
    EnhancementEffectContext,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:cult_of_blood:enhancements"
INFILTRATORS = f"{source.BUTCHER_SOURCE}:infiltrators"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        enhancement_effect_bindings=(
            EnhancementEffectBinding(
                INFILTRATORS, source.BUTCHER_SOURCE, source.BUTCHER, _infiltrators
            ),
        ),
    )


def _infiltrators(
    context: EnhancementEffectContext,
) -> tuple[EnhancementDatasheetAbilityGrant, ...]:
    model = enhancement_bearer_model(context.army, assignment=context.assignment)
    if context.target_unit.own_model_ids() != (model.model_instance_id,):
        raise GameLifecycleError("A bearer-only core grant requires one physical bearer.")
    return (
        EnhancementDatasheetAbilityGrant(
            effect_id=INFILTRATORS,
            source_id=source.BUTCHER_SOURCE,
            enhancement_id=source.BUTCHER,
            target_unit_instance_id=context.target_unit.unit_instance_id,
            datasheet_ability=DatasheetAbilityDescriptor(
                ability_id=CORE_INFILTRATORS_CATALOG_ABILITY_ID,
                name="Infiltrators",
                source_id=source.BUTCHER_SOURCE,
                support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
                source_kind=CatalogAbilitySourceKind.CORE,
                timing_tags=("deployment",),
                effect_description="The bearer has the Infiltrators ability.",
            ),
            replay_payload={
                "bearer_model_instance_id": model.model_instance_id,
                "assignment_source_id": context.assignment.source_id,
            },
        ),
    )
