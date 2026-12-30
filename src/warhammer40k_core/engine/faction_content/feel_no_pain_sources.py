"""Resolve transient faction Feel No Pain alongside native model inventory."""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.damage_allocation_validation import (
    validate_unique_sorted_exact_type_tuple,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.damage_allocation import FeelNoPainSource
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import RulesUnitView

type Provider = Callable[["GameState", "RulesUnitView"], "FeelNoPainSource | None"]


@cache
def _providers() -> dict[str, Provider]:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.scintillating_legion import (  # noqa: E501
        improbable_shield,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_mono_god_2026_09 as daemons,
    )

    return {daemons.IMPROBABLE_SHIELD_ENHANCEMENT_ID: improbable_shield.feel_no_pain_source}


type ModelProvider = Callable[["GameState", "RulesUnitView", str], "FeelNoPainSource | None"]


@cache
def _model_providers() -> dict[str, ModelProvider]:
    from .warhammer_40000_11th.chaos_daemons.detachments.shadow_legion import rule, stock_allies
    from .warhammer_40000_11th.world_eaters import collar

    return {
        rule.DETACHMENT_ID: stock_allies.mutated_bodyguard,
        collar.DETACHMENT: collar.damage_source,
    }


def _catalog_sources(
    state: GameState, view: RulesUnitView, model_id: str, package_id: str
) -> tuple[FeelNoPainSource, ...]:
    from warhammer40k_core.core.datasheet import CatalogAbilitySourceKind, CatalogAbilitySupport
    from warhammer40k_core.engine.ability_catalog import catalog_record_id
    from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
    from warhammer40k_core.engine.catalog_conditional_leader_queries import (
        conditional_leading_source_unit_applies,
    )
    from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
        catalog_protection_descriptor,
    )
    from warhammer40k_core.engine.catalog_source_model_presence import (
        current_wargear_bearer_model_ids,
    )
    from warhammer40k_core.engine.damage_allocation import (
        FeelNoPainAttackCondition,
        FeelNoPainSource,
    )
    from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload, RuleTargetKind

    if not view.model_by_id(model_id).is_alive:
        return ()
    grants: list[FeelNoPainSource] = []
    for component in view.components:
        unit = component.unit
        for ability in unit.datasheet_abilities:
            if (
                ability.support is not CatalogAbilitySupport.GENERIC_RULE_IR
                or ability.rule_ir_payload is None
            ):
                continue
            rule = RuleIR.from_payload(cast(RuleIRPayload, ability.rule_ir_payload))
            for clause in rule.clauses:
                grant = catalog_protection_descriptor(clause)
                if grant is None:
                    continue
                active = active_ability_model_ids_for_unit(state=state, unit=unit)
                if not active:
                    continue
                if grant.requires_bearer or (
                    grant.target is RuleTargetKind.THIS_MODEL
                    and grant.psychic_only
                    and ability.source_kind is CatalogAbilitySourceKind.WARGEAR
                ):
                    if (
                        ability.source_kind is not CatalogAbilitySourceKind.WARGEAR
                        or ability.source_wargear_id is None
                    ):
                        continue
                    bearers = current_wargear_bearer_model_ids(
                        unit=unit,
                        current_model_instance_ids=active,
                        wargear_id=ability.source_wargear_id,
                    )
                    if not bearers or (
                        grant.target is RuleTargetKind.THIS_MODEL and model_id not in bearers
                    ):
                        continue
                    record_id = catalog_record_id(
                        source_package_id=package_id,
                        datasheet_id=unit.datasheet_id,
                        descriptor=ability,
                        clause=clause if len(rule.clauses) > 1 else None,
                    )
                    source_id = f"{record_id}:{clause.clause_id}:effect-000"
                else:
                    if grant.target is RuleTargetKind.THIS_MODEL and model_id not in active:
                        continue
                    if ability.source_kind is not CatalogAbilitySourceKind.DATASHEET:
                        continue
                    if (
                        grant.target is RuleTargetKind.SELECTED_UNIT
                        and not conditional_leading_source_unit_applies(
                            state=state,
                            rules_unit_instance_id=view.unit_instance_id,
                            source_unit_instance_id=unit.unit_instance_id,
                        )
                    ):
                        continue
                    source_id = f"catalog-ir:{unit.unit_instance_id}:{clause.clause_id}:effect-000"
                threshold = grant.threshold
                if grant.fight_kill_threshold is not None:
                    from warhammer40k_core.engine.catalog_fight_protection import (
                        has_fight_destruction,
                    )

                    if has_fight_destruction(
                        state, view.unit_instance_id, unit.unit_instance_id, clause.clause_id
                    ):
                        threshold = grant.fight_kill_threshold
                grants.append(
                    FeelNoPainSource(
                        source_id=source_id,
                        threshold=threshold,
                        attack_condition=FeelNoPainAttackCondition.PSYCHIC_ATTACK
                        if grant.psychic_only
                        else FeelNoPainAttackCondition.MORTAL_ONLY
                        if grant.mortal_wounds
                        else None,
                        mortal_wounds=grant.mortal_wounds,
                    )
                )
    return tuple(grants)


@cache
def datasheet_damage_providers() -> tuple[tuple[str, Provider], ...]:
    from .warhammer_40000_11th.chaos_daemons import swallow_energy

    return ((swallow_energy.SOURCE, swallow_energy.feel_no_pain_source),)


def feel_no_pain_sources_for_damage(
    *, state: GameState, model_instance_id: str
) -> tuple[FeelNoPainSource, ...]:
    """Re-evaluate living sources at damage time without materializing temporary grants."""
    native = state.feel_no_pain_sources_for_model(model_instance_id=model_instance_id)
    if state.battlefield_state is None:
        return native

    providers = _providers()
    model_providers = _model_providers()
    # Unrelated armies should not need a model or formation lookup.
    if (
        not any(
            army.attached_units or any(u.datasheet_abilities for u in army.units)
            for army in state.army_definitions
        )
        and not any(
            tag in model_providers
            for army in state.army_definitions
            for tag in army.detachment_selection.detachment_ids
        )
        and not any(
            assignment.enhancement_id in providers
            for army in state.army_definitions
            for assignment in army.enhancement_assignments
        )
    ):
        return native
    if model_instance_id not in state.battlefield_state.placed_model_ids():
        return native
    from warhammer40k_core.engine.damage_allocation import FeelNoPainSource
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    unit = rules_unit_view_by_id(
        state=state, unit_instance_id=state.unit_instance_id_for_model(model_instance_id)
    )
    army = state.army_definition_for_player(unit.owner_player_id)
    if army is None:
        return native
    dynamic = tuple(
        result
        for assignment in army.enhancement_assignments
        if (provider := providers.get(assignment.enhancement_id)) is not None
        and (result := provider(state, unit)) is not None
    )
    by_model = tuple(
        grant
        for tag in army.detachment_selection.detachment_ids
        if (lookup := model_providers.get(tag)) is not None
        and (grant := lookup(state, unit, model_instance_id)) is not None
    )
    # A materialized wargear record has the same stable identity. Preserve only
    # exact equality here so conflicting data still reaches duplicate validation.
    catalog = tuple(
        source
        for source in _catalog_sources(state, unit, model_instance_id, army.source_package_id)
        if source not in native and source not in by_model
    )
    additional = tuple(
        grant
        for _, resolve in datasheet_damage_providers()
        if (grant := resolve(state, unit)) is not None
    )
    return validate_unique_sorted_exact_type_tuple(
        (*native, *catalog, *dynamic, *by_model, *additional),
        item_type=FeelNoPainSource,
        collection_label="Feel No Pain damage sources",
        identity=lambda source: source.source_id,
        duplicate_message="Feel No Pain source identity is duplicated.",
    )
