from __future__ import annotations

from functools import cache

from warhammer40k_core.core.datasheet import CatalogAbilitySourceKind
from warhammer40k_core.engine.catalog_descriptor_consumption import (
    CatalogDescriptorConsumptionRecord,
    ReviewedDescriptorBinding,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    army_rule,
    datasheets,
    discordant_disruption,
    epidemius,
    formless_horror,
    harmonic_alignment,
    model_sacrifice,
    shooting_disruption,
    sorcerous_syphon,
    sullen_malevolence,
    terrain_shadow,
    tormentbringer,
)

SHADOW_OF_CHAOS_CATALOG_ABILITY_ID = "000008433"


@cache
def _reviewed_bindings() -> tuple[CatalogDescriptorConsumptionRecord, ...]:
    from .july_2026_updates import altered_reality_binding

    # SHA-256 of each complete stock descriptor in daemons-reviewed-profiles.json,
    # encoded with sorted keys, compact separators and literal UTF-8 characters.
    seed = "000001466:seed-the-garden-of-nurgle"
    reality = "000001464:altered-reality"
    return (
        CatalogDescriptorConsumptionRecord(
            ability_id=sullen_malevolence.ABILITY,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.aura.leadership_modifier",),
            runtime_consumer_ids=(sullen_malevolence.ABILITY,),
            reviewed=ReviewedDescriptorBinding(
                datasheet_id=sullen_malevolence.DATASHEET,
                descriptor_sha256="0395508fbca0ab9f2dcb0906a2d0ec3ce237f8f373b914bdaff667de9e07349f",
                source_id=sullen_malevolence.SOURCE,
                binding=sullen_malevolence.binding,
            ),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=sorcerous_syphon.ABILITY,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.aura.psychic_wound_roll_modifier",),
            runtime_consumer_ids=(sorcerous_syphon.ABILITY,),
            reviewed=ReviewedDescriptorBinding(
                datasheet_id=sorcerous_syphon.DATASHEET,
                descriptor_sha256="514ff17a3e4e15dc6b538e1ddfec9b9d1ed31a586613b818d196834ff2b9fc50",
                source_id=sorcerous_syphon.SOURCE,
                binding=sorcerous_syphon.binding,
            ),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=seed,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.end_movement.terrain_shadow",),
            runtime_consumer_ids=(seed,),
            reviewed=ReviewedDescriptorBinding(
                datasheet_id="000001466",
                descriptor_sha256="ede13cbf7383aeb5a1432f0825b1b094372648d2df63a522a279fae09ebf42d4",
                source_id="40k-app:v1008:chaos-daemons:horticulous-slimux:" + seed,
                binding=terrain_shadow.binding,
            ),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=reality,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.attack_die.replacement",),
            runtime_consumer_ids=(reality,),
            reviewed=ReviewedDescriptorBinding(
                datasheet_id="000001464",
                descriptor_sha256="c0decf29aedf41722dc04f6105b15721e13f673b0b8b9e2d0a969655c58e79f7",
                source_id="40k-app:v1008:chaos-daemons:fluxmaster:" + reality,
                binding=altered_reality_binding,
            ),
        ),
    )


def descriptor_consumption_records() -> tuple[CatalogDescriptorConsumptionRecord, ...]:
    return (
        *_reviewed_bindings(),
        CatalogDescriptorConsumptionRecord(
            ability_id=model_sacrifice.ABILITY,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.selected_to_fight.mortal_wounds",),
            runtime_consumer_ids=(model_sacrifice.HOOK,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=sorcerous_syphon.BARRAGES_ABILITY,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.movement_phase_end.mortal_wounds",),
            runtime_consumer_ids=("movement_area_damage:" + sorcerous_syphon.BARRAGES_SOURCE,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=formless_horror.ABILITY,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.pre_attack_target.battle_shock",),
            runtime_consumer_ids=(formless_horror.TEST.hook,),
        ),
        *(
            CatalogDescriptorConsumptionRecord(
                ability_id=p.sheet + ":" + p.slug,
                source_kind=CatalogAbilitySourceKind.DATASHEET,
                semantic_categories=("datasheet.shooting_start.selected_enemy",),
                runtime_consumer_ids=(p.hook,),
            )
            for p in shooting_disruption.PROFILES
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=SHADOW_OF_CHAOS_CATALOG_ABILITY_ID,
            source_kind=CatalogAbilitySourceKind.FACTION,
            semantic_categories=("faction.army_rule.shadow_of_chaos",),
            runtime_consumer_ids=(army_rule.JULY_HOOK_ID,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=harmonic_alignment.ABILITY,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.leading.command_bodyguard_revival",),
            runtime_consumer_ids=(harmonic_alignment.ABILITY,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=tormentbringer.ABILITY,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.aura.weapon_keyword_grant",),
            runtime_consumer_ids=(tormentbringer.SOURCE,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=discordant_disruption.ABILITY,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.aura.weapon_keyword_grant",),
            runtime_consumer_ids=(discordant_disruption.SOURCE,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=epidemius.ABILITY,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.command_phase_start.command_point_gain",),
            runtime_consumer_ids=(epidemius.SUBSCRIPTION.handler_id,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=epidemius.BLESSING,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.leading.invulnerable_save",),
            runtime_consumer_ids=(epidemius.SAVE.modifier_id,),
        ),
        *(
            CatalogDescriptorConsumptionRecord(
                ability_id=ability_id,
                source_kind=CatalogAbilitySourceKind.DATASHEET,
                semantic_categories=("datasheet.aura.shadow_of_chaos",),
                runtime_consumer_ids=(army_rule.JULY_HOOK_ID,),
            )
            for ability_id in datasheets.GREATER_DAEMON_SHADOW_AURA_ABILITY_IDS
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=datasheets.BLOODTHIRSTER_DAEMON_LORD_ABILITY_ID,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.aura.melee_hit_roll_modifier",),
            runtime_consumer_ids=(datasheets.KHORNE_HIT_MODIFIER_ID,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=datasheets.BLOODTHIRSTER_RELENTLESS_CARNAGE_ABILITY_ID,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.fight_phase_end.mortal_wounds",),
            runtime_consumer_ids=(
                datasheets.RELENTLESS_CARNAGE_HOOK_ID,
                datasheets.RELENTLESS_CARNAGE_FNP_HOOK_ID,
            ),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=datasheets.SKARBRAND_RAGE_EMBODIED_ABILITY_ID,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.aura.melee_attacks_modifier",),
            runtime_consumer_ids=(datasheets.RAGE_EMBODIED_ATTACKS_MODIFIER_ID,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=datasheets.LORD_OF_CHANGE_DAEMON_LORD_ABILITY_ID,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.aura.ranged_strength_modifier",),
            runtime_consumer_ids=(datasheets.TZEENTCH_STRENGTH_MODIFIER_ID,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=datasheets.PLAGUEBEARERS_INFECTED_OUTBREAK_ABILITY_ID,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.objective_control.sticky",),
            runtime_consumer_ids=(datasheets.INFECTED_OUTBREAK_HOOK_ID,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=datasheets.KEEPER_DAEMON_LORD_SLAANESH_ABILITY_ID,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.aura.melee_armor_penetration_modifier",),
            runtime_consumer_ids=(datasheets.SLAANESH_AP_MODIFIER_ID,),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=datasheets.ROTIGUS_DELUGE_ABILITY_ID,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=(
                "datasheet.aura.movement_modifier",
                "datasheet.aura.objective_control_modifier",
            ),
            runtime_consumer_ids=(
                datasheets.DELUGE_MOVEMENT_MODIFIER_ID,
                datasheets.DELUGE_OBJECTIVE_CONTROL_MODIFIER_ID,
            ),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=datasheets.NURGLINGS_MISCHIEF_MAKERS_ABILITY_ID,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.selected_to_fight.melee_hit_roll_modifier",),
            runtime_consumer_ids=(
                datasheets.MISCHIEF_MAKERS_MODIFIER.selection_binding().hook_id,
                datasheets.MISCHIEF_MAKERS_HIT_MODIFIER_ID,
            ),
        ),
        CatalogDescriptorConsumptionRecord(
            ability_id=datasheets.POXBRINGER_FECULENT_DESPAIR_ABILITY_ID,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            semantic_categories=("datasheet.aura.battle_shock_modifier",),
            runtime_consumer_ids=(datasheets.FECULENT_DESPAIR_HOOK_ID,),
        ),
    )
