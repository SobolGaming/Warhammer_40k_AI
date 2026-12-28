from dataclasses import replace
from typing import cast

import pytest

from tests.order120_psychic_damage_helpers import official_psychic_damage_source
from tests.phase15a_charge_declaration_helpers import charge_lifecycle, compact_test_unit_poses
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.engine.ability_damage_context import ability_damage_source_context
from warhammer40k_core.engine.catalog_rule_consumption import catalog_rule_ir_consumers_for_rule
from warhammer40k_core.engine.damage_allocation import DamageKind, apply_damage_to_model
from warhammer40k_core.engine.faction_content.feel_no_pain_sources import (
    feel_no_pain_sources_for_damage,
)
from warhammer40k_core.engine.feel_no_pain_conditions import feel_no_pain_source_applies_to_attack
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mortal_wound_model_allocation import mortal_wound_feel_no_pain_sources
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.parsed_tokens import parse_normalized_tokens
from warhammer40k_core.rules.rule_ir import RuleIR
from warhammer40k_core.rules.rule_parser import parse_rule_ir
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    datasheet_keyword_lexicon_2026_06_14 as lexicon,
)


def grant(extra: str = "", threshold: int = 5) -> RuleIR:
    return parse_rule_ir(
        source_id="test:leading-protection",
        parsed_text=parse_normalized_tokens(
            "While this model is leading a unit, "
            f"models in that unit have the Feel No Pain {threshold}+ ability" + extra + "."
        ),
        source_keyword_sequence_parts=lexicon.canonical_datasheet_keyword_sequence_parts(),
    )


def test_consumer_requires_known_damage_scope() -> None:
    ir = grant()
    assert catalog_rule_ir_consumers_for_rule(ir) == ("catalog-ir:feel-no-pain-source",)
    scoped = grant(" against Psychic Attacks")
    assert scoped.is_supported
    assert catalog_rule_ir_consumers_for_rule(scoped) == ("catalog-ir:feel-no-pain-source",)
    mixed = grant(" against mortal wounds and Psychic Attacks", 4)
    assert not catalog_rule_ir_consumers_for_rule(mixed)


@pytest.mark.parametrize(
    ("has_grant", "psychic_only"), [(True, False), (False, False), (True, True)]
)
def test_damage_grant_tracks_the_attached_source(has_grant: bool, psychic_only: bool) -> None:
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    ir = grant(" against Psychic Attacks", 4) if psychic_only else grant()
    src = official_psychic_damage_source()
    context = ability_damage_source_context(
        source=src, source_context={"source_rule_id": src.source_rule_id}
    )
    sheet = catalog.datasheet_by_id("core-character-leader")
    descriptor = DatasheetAbilityDescriptor(
        ability_id="test:leading",
        name="Protection",
        source_id=ir.source_id,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        source_kind=CatalogAbilitySourceKind.DATASHEET,
        effect_description=ir.normalized_text,
        rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
    )
    if has_grant:
        sheet = replace(sheet, abilities=(*sheet.abilities, descriptor))
    catalog = replace(
        catalog,
        datasheets=tuple(
            sheet if row.datasheet_id == sheet.datasheet_id else row for row in catalog.datasheets
        ),
    )
    lifecycle, _ = charge_lifecycle(
        alpha_unit_ids=("source", "leader", "next"),
        alpha_attached_unit_ids=("source", "leader"),
        alpha_origins={"leader": Pose.at(17, 20)},
        game_id="attached-protection",
        enemy_model_poses=compact_test_unit_poses(origin=Pose.at(10, 26), model_count=5),
        catalog=catalog,
    )
    state = lifecycle.state
    assert state is not None
    army, enemy = state.army_definitions
    (group,) = army.attached_units
    (leader,) = [u for u in army.units if u.unit_instance_id in group.leader_unit_instance_ids]
    (owner,) = leader.own_models
    for u in (*army.units, *enemy.units):
        for m in u.own_models:
            rows = feel_no_pain_sources_for_damage(
                state=state, model_instance_id=m.model_instance_id
            )
            expected = has_grant and u.unit_instance_id in (
                leader.unit_instance_id,
                group.bodyguard_unit_instance_id,
            )
            assert [r.threshold for r in rows] == ([4 if psychic_only else 5] if expected else [])
            ordinary = mortal_wound_feel_no_pain_sources(
                state=state, model_instance_id=m.model_instance_id
            )
            assert ordinary == (() if psychic_only else rows)
            assert (
                mortal_wound_feel_no_pain_sources(
                    state=state, model_instance_id=m.model_instance_id, source_context=context
                )
                == rows
            )
            if expected:
                assert feel_no_pain_source_applies_to_attack(source=rows[0], is_psychic_attack=True)
                assert (
                    feel_no_pain_source_applies_to_attack(source=rows[0], is_psychic_attack=False)
                    is not psychic_only
                )
                assert not rows[0].mortal_wounds
                assert leader.unit_instance_id in rows[0].source_id
                assert ir.clauses[0].clause_id in rows[0].source_id
    apply_damage_to_model(
        state=state,
        target_unit_instance_id=group.attached_unit_instance_id,
        model_instance_id=owner.model_instance_id,
        damage=owner.current_wounds,
        damage_kind=DamageKind.NORMAL,
    )
    restored = GameState.from_payload(state.to_payload())
    for u in army.units:
        if u.unit_instance_id == group.bodyguard_unit_instance_id:
            for m in u.own_models:
                assert not feel_no_pain_sources_for_damage(
                    state=restored, model_instance_id=m.model_instance_id
                )
