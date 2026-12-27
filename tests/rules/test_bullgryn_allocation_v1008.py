"""December Batch 15 card 27. Private roster projection with provisional heights."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.allocated_attack_damage_modifiers import (
    AllocatedAttackDamageModifierContext,
)
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
    allocated_attack_damage_modifier_descriptor_for_clause as describe,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.unit_factory import UnitFactory, UnitFactoryError
from warhammer40k_core.engine.wargear_wounds import initialize_wargear_wounds
from warhammer40k_core.engine.weapon_instances import equipped_weapon_profile_instances_for_model
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.parsed_tokens import parse_normalized_tokens
from warhammer40k_core.rules.rule_ir import RuleTargetKind
from warhammer40k_core.rules.rule_parser import parse_rule_ir
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    datasheet_keyword_lexicon_2026_06_14 as lexicon,
)

SLAB = "40k-app:v1008:ee982bc850dd21b097c2541df9aee471189c29129ba51da37cae46eb699ebbf5"
WALL = "40k-app:v1008:c80785d0d9bb93f7af4f8a81b158b6ef43697878ff14e8fea3cc3f7a28d6bdb8"
MAUL = "draft-gear:b2a33c2575aacdf57f53158c182c35d843fc744b74e390636707a585633cbf0e"


def _session() -> LocalGameSession:
    raw = (Path(__file__).parents[1] / "data/bullgryn-allocation-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "b3cc7f298a33598cfd41924a55f9aadb92b84901f254f42e4549deb03ba1724d"
    )
    data = json.loads(raw)
    catalog = ArmyCatalog.from_payload(data["army_catalog"])
    geo = tuple(ModelGeometryCatalogRecord.from_payload(x) for x in data["model_geometries"])
    a = ArmyMusterRequest.from_payload(data["request"])
    b = replace(a, army_id="army-b", player_id="player-b")
    layout = "reconnaissance-vs-reconnaissance-layout-3"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id=a.player_id,
        attacker_force_disposition_id=a.force_disposition_id,
        defender_player_id=b.player_id,
        defender_force_disposition_id=b.force_disposition_id,
    )
    game = LocalGameSession()
    game.start(
        GameConfig(
            private_rng_seed=fixture_private_rng_seed("bullgryn"),
            game_id="bullgryn",
            ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
                mission, rules_overlay_ids=()
            ),
            army_catalog=catalog,
            army_muster_requests=(a, b),
            model_geometries=geo,
            player_ids=(a.player_id, b.player_id),
            turn_order=(a.player_id, b.player_id),
            fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
            mission_setup=mission,
        )
    )
    begin(game)
    choose(game, "fixed:assassination:bring_it_down")

    def place(index: int, player: str, model: str) -> Pose:
        own = player == "player-a"
        if ":warlord:" in model:
            return Pose.at(3, 12) if own else Pose.at(41, 9)
        return Pose.at(7.05 if own else 30.95, 0.84 + 1.60 * index)

    req = choose(game, "fixed:assassination:bring_it_down", result_id="secondary-b")
    for i in range(4):
        assert req.decision_type == "select_deployment_unit"
        placement = choose(game, req.options[0].option_id, result_id=f"select-{i}")
        result = game.submit_parameterized_payload(
            request_id=placement.request_id,
            result_id=f"place-{i}",
            payload=deployment_placement_payload_for_request(
                game.lifecycle, request=placement, pose_factory=place
            ),
        )
        assert result.decision_request is not None, result.payload
        assert result.decision_request != placement, result.payload
        req = begin(game)
    assert req.decision_type == "select_movement_unit"
    return LocalGameSession.from_persistence_payload(game.to_persistence_payload())


def test_bearer_health_and_unit_allocation() -> None:
    game = _session()
    state = game.lifecycle.state
    assert state is not None
    a, b = state.army_definitions
    unit = a.unit_by_id("army-a:source-one")
    (shield,) = [s for s in unit.datasheet_abilities if s.source_id == SLAB]
    (wall,) = [s for s in unit.datasheet_abilities if s.source_id == WALL]
    for ability, scope in ((shield, RuleTargetKind.THIS_MODEL), (wall, RuleTargetKind.THIS_UNIT)):
        assert ability.effect_description
        parsed = parse_rule_ir(
            source_id=ability.source_id,
            parsed_text=parse_normalized_tokens(ability.effect_description),
            source_keyword_sequence_parts=lexicon.canonical_datasheet_keyword_sequence_parts(),
        )
        assert parsed.is_supported
        assert parsed.to_payload() == ability.rule_ir_payload
        (clause,) = parsed.clauses
        assert clause.target is not None
        assert clause.target.kind == scope
    assert wall.effect_description
    conditional = parse_rule_ir(
        source_id="control:conditional",
        parsed_text=parse_normalized_tokens(
            wall.effect_description.replace("this unit,", "this unit with a shield,")
        ),
        source_keyword_sequence_parts=lexicon.canonical_datasheet_keyword_sequence_parts(),
    )
    assert not any(describe(part) for part in conditional.clauses)
    (bearer,) = [m for m in unit.own_models if shield.source_wargear_id in m.wargear_ids]
    for m in unit.own_models:
        value = m.characteristic(Characteristic.WOUNDS)
        assert isinstance(value, CharacteristicValue)
        assert value.raw == 3
        assert m.starting_wounds == m.wounds_remaining == value.final == (4 if m == bearer else 3)
        if m == bearer:
            assert value.modifier_trace is not None
            assert value.modifier_trace.modifiers[0].source_id == SLAB
    with pytest.raises(UnitFactoryError, match="Overlapping"):
        initialize_wargear_wounds((bearer,), (shield, shield))
    with pytest.raises(UnitFactoryError, match="pristine"):
        initialize_wargear_wounds((replace(bearer, wounds_remaining=2),), (shield,))
    att = b.unit_by_id("army-b:source-one")
    registry = runtime_content_bundle(game.lifecycle).runtime_modifier_registry
    c = game.lifecycle.config.army_catalog
    profile = c.datasheet_by_id(unit.datasheet_id).model_profile_by_id(bearer.model_profile_id)
    assert game.lifecycle.config.model_geometries is not None
    model = UnitFactory(c, game.lifecycle.config.model_geometries).instantiate_materialized_model(
        datasheet_id=unit.datasheet_id,
        model_profile_id=profile.model_profile_id,
        model_instance_id="independent:shield",
        model_name=profile.name,
        wargear_ids=bearer.wargear_ids,
        source_id=SLAB,
        materialization_descriptor_id="control:shield",
    )
    assert model.starting_wounds == model.wounds_remaining == 4
    wp = next(
        p
        for m in att.own_models
        for p in equipped_weapon_profile_instances_for_model(model=m, army_catalog=c)
        if p.wargear_id == MAUL
    )
    for t in a.units:
        for m in t.own_models:
            ctx = AllocatedAttackDamageModifierContext(
                state=state,
                source_phase=BattlePhase.FIGHT,
                attacking_unit_instance_id=att.unit_instance_id,
                attacker_model_instance_id=wp.model_instance_id,
                target_unit_instance_id=t.unit_instance_id,
                allocated_model_instance_id=m.model_instance_id,
                weapon_profile=wp.weapon_profile,
                current_value=2,
            )
            mods = registry.allocated_attack_damage_modifiers(ctx)
            assert [(mod.source_id, mod.operand) for mod in mods] == (
                [(WALL, -1)] if t == unit else []
            )
            assert (
                registry.allocated_attack_damage_modifier(
                    replace(ctx, allocated_model_instance_id=wp.model_instance_id)
                )
                == 0
            )
    assert (
        ReplayRunner.from_payload(game.replay_artifact(artifact_id="bullgryn"))
        .run()
        .reproduced_exactly
    )
