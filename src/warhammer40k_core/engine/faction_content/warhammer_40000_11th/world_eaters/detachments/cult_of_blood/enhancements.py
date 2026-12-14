"""Butcher Lord grants Infiltrators to the bearer. The MFM owns leader eligibility."""

from typing import cast

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.core.modifiers import ModifierOperation
from warhammer40k_core.engine.core_catalog_ability_ids import CORE_INFILTRATORS_CATALOG_ABILITY_ID
from warhammer40k_core.engine.damage_allocation import FeelNoPainSource
from warhammer40k_core.engine.enhancement_bearers import enhancement_bearer_model
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementCharacteristicModifier,
    EnhancementDatasheetAbilityGrant,
    EnhancementEffectBinding,
    EnhancementEffectContext,
    EnhancementFeelNoPainGrant,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:cult_of_blood:enhancements"
INFILTRATORS = f"{source.BUTCHER_SOURCE}:infiltrators"


FORM_EFFECT = f"{source.FORM_SOURCE}:bearer"
REDEPLOY_EFFECT = f"{source.SLAUGHTER_SOURCE}:redeploy"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        enhancement_effect_bindings=(
            EnhancementEffectBinding(FORM_EFFECT, source.FORM_SOURCE, source.FORM, _brazen_form),
            EnhancementEffectBinding(
                REDEPLOY_EFFECT, source.SLAUGHTER_SOURCE, source.SLAUGHTER, _redeploy
            ),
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


def _brazen_form(
    context: EnhancementEffectContext,
) -> tuple[EnhancementCharacteristicModifier, EnhancementFeelNoPainGrant]:
    model = enhancement_bearer_model(context.army, assignment=context.assignment)
    unit = context.target_unit
    if unit.own_model_ids() != (model.model_instance_id,) or "MONSTER" not in model.keywords:
        raise GameLifecycleError("Brazen Form requires one physical Monster bearer.")
    model_id = model.model_instance_id
    return (
        EnhancementCharacteristicModifier(
            FORM_EFFECT,
            source.FORM_SOURCE,
            source.FORM,
            unit.unit_instance_id,
            Characteristic.TOUGHNESS,
            ModifierOperation.ADD,
            1,
            f"{FORM_EFFECT}:{model_id}:toughness",
            replay_payload={"model_instance_id": model_id},
        ),
        EnhancementFeelNoPainGrant(
            FORM_EFFECT,
            source.FORM_SOURCE,
            source.FORM,
            unit.unit_instance_id,
            model_id,
            FeelNoPainSource(source_id=f"{FORM_EFFECT}:{model_id}:feel-no-pain", threshold=5),
            replay_payload={"model_instance_id": model_id, "threshold": 5},
        ),
    )


def _redeploy(context: EnhancementEffectContext) -> tuple[EnhancementDatasheetAbilityGrant, ...]:
    ir = source.strategic_slaughter_rule_ir()
    return (
        EnhancementDatasheetAbilityGrant(
            REDEPLOY_EFFECT,
            ir.source_id,
            source.SLAUGHTER,
            context.target_unit.unit_instance_id,
            DatasheetAbilityDescriptor(
                ability_id=source.SLAUGHTER,
                name="Strategic Slaughter",
                source_id=ir.source_id,
                support=CatalogAbilitySupport.GENERIC_RULE_IR,
                source_kind=CatalogAbilitySourceKind.DATASHEET,
                effect_description=ir.normalized_text,
                rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
            ),
            replay_payload={
                "assignment_source_id": context.assignment.source_id,
                "rule_ir_hash": ir.ir_hash(),
            },
        ),
    )
