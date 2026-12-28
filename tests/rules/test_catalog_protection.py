from dataclasses import replace
from typing import cast

import pytest

from tests.phase15a_charge_declaration_helpers import charge_lifecycle, compact_test_unit_poses
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.engine.ability_catalog import (
    build_player_ability_index,
    catalog_ability_records_from_catalog,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_ir_consumers_for_rule,
    record_catalog_feel_no_pain_sources_for_unit,
)
from warhammer40k_core.engine.damage_allocation import (
    DamageKind,
    FeelNoPainAttackCondition,
    FeelNoPainSource,
    apply_damage_to_model,
)
from warhammer40k_core.engine.faction_content.feel_no_pain_sources import (
    feel_no_pain_sources_for_damage,
)
from warhammer40k_core.engine.feel_no_pain_conditions import feel_no_pain_source_applies_to_attack
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mortal_wound_model_allocation import mortal_wound_feel_no_pain_sources
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.parsed_tokens import parse_normalized_tokens
from warhammer40k_core.rules.rule_parser import parse_rule_ir
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    datasheet_keyword_lexicon_2026_06_14 as lexicon,
)


def protection(text: str, key: str, gear: str | None = None) -> DatasheetAbilityDescriptor:
    ir = parse_rule_ir(
        source_id=key,
        parsed_text=parse_normalized_tokens(text),
        source_keyword_sequence_parts=lexicon.canonical_datasheet_keyword_sequence_parts(),
    )
    assert ir.is_supported
    assert catalog_rule_ir_consumers_for_rule(ir) == ("catalog-ir:feel-no-pain-source",)
    return DatasheetAbilityDescriptor(
        ability_id=key,
        name="Protection",
        source_id=key,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        source_kind=CatalogAbilitySourceKind.DATASHEET
        if gear is None
        else CatalogAbilitySourceKind.WARGEAR,
        source_wargear_id=gear,
        effect_description=text,
        rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
    )


def protection_state(catalog: ArmyCatalog) -> GameState:
    lifecycle, _ = charge_lifecycle(
        alpha_unit_ids=("source", "leader", "next"),
        alpha_attached_unit_ids=("source", "leader"),
        alpha_origins={"leader": Pose.at(17, 20)},
        game_id="catalog-protection",
        enemy_model_poses=compact_test_unit_poses(origin=Pose.at(10, 26), model_count=5),
        catalog=catalog,
    )
    state = lifecycle.state
    assert state is not None
    return state


@pytest.mark.parametrize("gear", [True, False])
def test_protection_keeps_source_and_damage_scope(gear: bool) -> None:
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    leader = catalog.datasheet_by_id("core-character-leader")
    guard = catalog.datasheet_by_id("core-intercessor-like-infantry")
    if gear:
        grant = protection(
            "The bearer has the Feel No Pain 5+ ability.", "test:bearer", "core-leader-blade"
        )
    else:
        grant = protection(
            "While this model is leading a unit, "
            "models in that unit have the Feel No Pain 5+ ability.",
            "test:leading",
        )
        ward = protection(
            "Models in this unit have the Feel No Pain 4+ ability "
            "against Psychic Attacks and mortal wounds.",
            "test:ward",
        )
        guard = replace(guard, abilities=(*guard.abilities, ward))
    leader = replace(leader, abilities=(*leader.abilities, grant))
    updated = {u.datasheet_id: u for u in (guard, leader)}
    catalog = replace(
        catalog, datasheets=tuple(updated.get(d.datasheet_id, d) for d in catalog.datasheets)
    )
    state = protection_state(catalog)
    army = state.army_definitions[0]
    (group,) = army.attached_units
    body = next(u for u in army.units if u.unit_instance_id == group.bodyguard_unit_instance_id)
    character = next(u for u in army.units if u.unit_instance_id in group.leader_unit_instance_ids)
    (bearer,) = character.own_models
    for u in (character, body):
        for mid in u.own_model_ids():
            sources = feel_no_pain_sources_for_damage(state=state, model_instance_id=mid)
            normal = sorted(
                x.threshold
                for x in sources
                if feel_no_pain_source_applies_to_attack(source=x, is_psychic_attack=False)
            )
            assert normal == ([5] if not gear or u is character else [])
            assert sorted(x.threshold for x in sources) == (normal if gear else [4, 5])
            assert mortal_wound_feel_no_pain_sources(state=state, model_instance_id=mid) == sources
            assert all(
                feel_no_pain_source_applies_to_attack(source=x, is_psychic_attack=True)
                for x in sources
            )
    if gear:
        clone = GameState.from_payload(state.to_payload())
        index = build_player_ability_index(
            catalog_ability_records_from_catalog(catalog), army=army, catalog=catalog
        )
        ((mid, source),) = record_catalog_feel_no_pain_sources_for_unit(
            state=clone,
            ability_index=index,
            unit=character,
            current_model_instance_ids=character.own_model_ids(),
        )
        assert mid == bearer.model_instance_id
        assert feel_no_pain_sources_for_damage(state=clone, model_instance_id=mid) == (source,)
    apply_damage_to_model(
        state=state,
        target_unit_instance_id=group.attached_unit_instance_id,
        model_instance_id=bearer.model_instance_id,
        damage=bearer.current_wounds,
        damage_kind=DamageKind.NORMAL,
    )
    restored = GameState.from_payload(state.to_payload())
    for mid in body.own_model_ids():
        remaining = feel_no_pain_sources_for_damage(state=restored, model_instance_id=mid)
        assert [s.threshold for s in remaining] == ([] if gear else [4])


@pytest.mark.parametrize(
    ("subject", "gear", "psychic", "threshold", "personal"),
    [
        ("Models in the bearer's unit have", True, True, 4, False),
        ("The bearer's unit has", True, False, 6, False),
        ("Models in this unit have", False, False, 4, False),
        ("This model has", False, False, 4, True),
    ],
)
def test_restricted_protection(
    subject: str, gear: bool, psychic: bool, threshold: int, personal: bool
) -> None:
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    leader = catalog.datasheet_by_id("core-character-leader")
    scope = "mortal wounds and Psychic Attacks" if psychic else "mortal wounds"
    grant = protection(
        f"{subject} the Feel No Pain {threshold}+ ability against {scope}.",
        "test:restricted",
        "core-leader-blade" if gear else None,
    )
    leader = replace(leader, abilities=(*leader.abilities, grant))
    catalog = replace(
        catalog,
        datasheets=tuple(
            leader if d.datasheet_id == leader.datasheet_id else d for d in catalog.datasheets
        ),
    )
    state = protection_state(catalog)
    army = state.army_definitions[0]
    (group,) = army.attached_units
    body = next(u for u in army.units if u.unit_instance_id == group.bodyguard_unit_instance_id)
    character = next(u for u in army.units if u.unit_instance_id in group.leader_unit_instance_ids)
    (bearer,) = character.own_models
    for u in (character, body):
        for mid in u.own_model_ids():
            sources = feel_no_pain_sources_for_damage(state=state, model_instance_id=mid)
            if personal and u is body:
                assert not sources
                continue
            (source,) = sources
            assert source.threshold == threshold
            assert type(source).from_payload(source.to_payload()) == source
            assert not feel_no_pain_source_applies_to_attack(source=source, is_psychic_attack=False)
            assert (
                feel_no_pain_source_applies_to_attack(source=source, is_psychic_attack=True)
                is psychic
            )
            assert mortal_wound_feel_no_pain_sources(state=state, model_instance_id=mid) == sources
    apply_damage_to_model(
        state=state,
        target_unit_instance_id=group.attached_unit_instance_id,
        model_instance_id=bearer.model_instance_id,
        damage=bearer.current_wounds,
        damage_kind=DamageKind.NORMAL,
    )
    restored = GameState.from_payload(state.to_payload())
    for mid in body.own_model_ids():
        assert not feel_no_pain_sources_for_damage(state=restored, model_instance_id=mid)


def test_incomplete_mortal_qualifiers_fail_closed() -> None:
    with pytest.raises(GameLifecycleError, match="requires an attack condition"):
        FeelNoPainSource(source_id="test", threshold=4, mortal_wounds=True)
    with pytest.raises(GameLifecycleError, match="requires mortal wounds scope"):
        FeelNoPainSource(
            source_id="test", threshold=4, attack_condition=FeelNoPainAttackCondition.MORTAL_ONLY
        )
    ir = parse_rule_ir(
        source_id="test:unsupported",
        parsed_text=parse_normalized_tokens(
            "The bearer has the Feel No Pain 3+ ability against mortal wounds."
        ),
        source_keyword_sequence_parts=lexicon.canonical_datasheet_keyword_sequence_parts(),
    )
    assert not ir.is_supported
    assert any("against mortal wounds" in d.source_span.text for d in ir.diagnostics)


def test_model_psychic_only_protection_is_not_an_attached_unit_grant() -> None:
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    leader = catalog.datasheet_by_id("core-character-leader")
    grant = protection(
        "This model has the Feel No Pain 2+ ability against Psychic Attacks.",
        "test:model-psychic-only",
    )
    updated = replace(leader, abilities=(*leader.abilities, grant))
    state = protection_state(
        replace(
            catalog,
            datasheets=tuple(
                updated if sheet.datasheet_id == leader.datasheet_id else sheet
                for sheet in catalog.datasheets
            ),
        )
    )
    army = state.army_definitions[0]
    (group,) = army.attached_units
    body = next(u for u in army.units if u.unit_instance_id == group.bodyguard_unit_instance_id)
    character = next(u for u in army.units if u.unit_instance_id in group.leader_unit_instance_ids)
    (mid,) = character.own_model_ids()
    for current in (state, GameState.from_payload(state.to_payload())):
        for other in body.own_model_ids():
            assert not feel_no_pain_sources_for_damage(state=current, model_instance_id=other)
        assert not mortal_wound_feel_no_pain_sources(state=current, model_instance_id=mid)
        sources = feel_no_pain_sources_for_damage(state=current, model_instance_id=mid)
        assert len(sources) == 1
        (source,) = sources
        assert source.threshold == 2
        assert source.attack_condition is FeelNoPainAttackCondition.PSYCHIC_ATTACK
        assert feel_no_pain_source_applies_to_attack(source=source, is_psychic_attack=True)
        assert not feel_no_pain_source_applies_to_attack(source=source, is_psychic_attack=False)


@pytest.mark.parametrize("include_mortals", [False, True])
def test_equipped_model_psychic_grant_matches_materialized_source(include_mortals: bool) -> None:
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    leader = catalog.datasheet_by_id("core-character-leader")
    scope = "Psychic Attacks and mortal wounds" if include_mortals else "Psychic Attacks"
    ability = protection(
        f"The bearer has the Feel No Pain 3+ ability against {scope}.",
        "test:personal-psychic-grant",
        "core-leader-blade",
    )
    equipped = replace(leader, abilities=(*leader.abilities, ability))
    catalog = replace(
        catalog,
        datasheets=tuple(equipped if d == leader else d for d in catalog.datasheets),
    )
    state = protection_state(catalog)
    army = state.army_definitions[0]
    (group,) = army.attached_units
    owner = army.unit_by_id(group.leader_unit_instance_ids[0])
    guard = army.unit_by_id(group.bodyguard_unit_instance_id)
    (mid,) = owner.own_model_ids()
    clone = GameState.from_payload(state.to_payload())
    index = build_player_ability_index(
        catalog_ability_records_from_catalog(catalog), army=army, catalog=catalog
    )
    ((recorded, grant),) = record_catalog_feel_no_pain_sources_for_unit(
        state=clone, ability_index=index, unit=owner, current_model_instance_ids=(mid,)
    )
    assert recorded == mid
    assert grant.threshold == 3
    assert grant.attack_condition is FeelNoPainAttackCondition.PSYCHIC_ATTACK
    assert grant.mortal_wounds is include_mortals
    assert not feel_no_pain_source_applies_to_attack(source=grant, is_psychic_attack=False)
    assert feel_no_pain_source_applies_to_attack(source=grant, is_psychic_attack=True)
    for current in (state, clone):
        assert feel_no_pain_sources_for_damage(state=current, model_instance_id=mid) == (grant,)
        assert mortal_wound_feel_no_pain_sources(state=current, model_instance_id=mid) == (
            (grant,) if include_mortals else ()
        )
        for other in guard.own_model_ids():
            assert not feel_no_pain_sources_for_damage(state=current, model_instance_id=other)


def test_leading_protection_requires_enemy_unit_destruction_before_replacement() -> None:
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    leader = catalog.datasheet_by_id("core-character-leader")
    grant = protection(
        "While this model is leading a unit, models in that unit have the Feel No Pain 6+ ability. "
        "If that unit destroys one or more enemy units in the Fight phase, until the end of "
        "the battle, "
        "models in that unit have the Feel No Pain 5+ ability instead.",
        "test:leading-fight-replacement",
    )
    leader = replace(leader, abilities=(*leader.abilities, grant))
    state = protection_state(
        replace(
            catalog,
            datasheets=tuple(
                leader if d.datasheet_id == leader.datasheet_id else d for d in catalog.datasheets
            ),
        )
    )
    army = state.army_definitions[0]
    (group,) = army.attached_units
    members = {group.bodyguard_unit_instance_id, *group.leader_unit_instance_ids}
    for unit in army.units:
        for mid in unit.own_model_ids():
            grants = feel_no_pain_sources_for_damage(state=state, model_instance_id=mid)
            assert [g.threshold for g in grants] == (
                [6] if unit.unit_instance_id in members else []
            )
