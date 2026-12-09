from __future__ import annotations

from typing import cast

from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementDatasheetAbilityGrant,
    EnhancementEffectBinding,
    EnhancementEffectContext,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_mercurial_host_ir_support_2026_27 as source,
)

TACTICAL_PERFECTION_EFFECT_ID = (
    f"{source.SOURCE_PACKAGE_ID}:{source.TACTICAL_PERFECTION_SOURCE_ROW_ID}:redeploy"
)


CONTRIBUTION_ID = (
    "warhammer_40000_11th:emperors_children:detachment:mercurial_host:enhancements:scaffold"
)


def runtime_contribution() -> RuntimeContentContribution:
    rule_ir = source.tactical_perfection_rule_ir()
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        enhancement_effect_bindings=(
            EnhancementEffectBinding(
                effect_id=TACTICAL_PERFECTION_EFFECT_ID,
                source_id=rule_ir.source_id,
                enhancement_id=source.TACTICAL_PERFECTION_ID,
                handler=_tactical_perfection,
            ),
        ),
    )


def _tactical_perfection(
    context: EnhancementEffectContext,
) -> tuple[EnhancementDatasheetAbilityGrant, ...]:
    rule_ir = source.tactical_perfection_rule_ir()
    return (
        EnhancementDatasheetAbilityGrant(
            effect_id=TACTICAL_PERFECTION_EFFECT_ID,
            source_id=rule_ir.source_id,
            enhancement_id=source.TACTICAL_PERFECTION_ID,
            target_unit_instance_id=context.target_unit.unit_instance_id,
            datasheet_ability=DatasheetAbilityDescriptor(
                ability_id=source.TACTICAL_PERFECTION_ID,
                name="Tactical Perfection",
                source_id=rule_ir.source_id,
                support=CatalogAbilitySupport.GENERIC_RULE_IR,
                source_kind=CatalogAbilitySourceKind.DATASHEET,
                effect_description=rule_ir.normalized_text,
                rule_ir_payload=cast(CatalogJsonObject, rule_ir.to_payload()),
            ),
            replay_payload={
                "assignment_source_id": context.assignment.source_id,
                "rule_ir_hash": rule_ir.ir_hash(),
            },
        ),
    )
