"""Stock v1008 profile, actual runtime bindings and the core reserve choice."""

from tests.factions.chaos_daemons.december_formation import before_deployment, formation_model_scene
from tests.factions.chaos_daemons.december_game import december_config
from tests.factions.chaos_daemons.enrapturess import assert_replay, enrapturess_config, resume
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.catalog_descriptor_consumption import (
    catalog_descriptor_consumption_for,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import army_rule
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.saves import SaveKind, save_options_for_model
from warhammer40k_core.geometry.pose import Pose

SOURCE = "40k-app:v1008:chaos-daemons:infernal-enrapturess"
HARMONIC = "000001589:harmonic-alignment"
DISCORDANT = "000001589:discordant-disruption"
HARP = "army-alpha:harp"


def test_require_stock_source_and_selected_bearer() -> None:
    config = enrapturess_config(attached=False, solo=True, seed="01")
    assert config.army_catalog
    sheet = config.army_catalog.datasheet_by_id("000001589")
    assert sheet.source_ids == (SOURCE,)
    assert {a.ability_id for a in sheet.abilities} == {
        HARMONIC,
        DISCORDANT,
        "000008340",
        "000008343",
        "000008346",
        "000008433",
    }
    (leader,) = sheet.attachment_eligibilities
    assert [t.bodyguard_datasheet_id for t in leader.targets] == ["000001142"]
    life, units = formation_model_scene(
        config=config,
        poses={"harp": (Pose.at(25, 55),), "belakor": (Pose.at(12, 6),)},
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    assert life.state
    assert army_rule.unit_within_shadow_of_chaos(
        state=life.state, player_id="player-a", unit_instance_id=HARP
    )
    (model,) = units["harp"].own_models
    assert {v.characteristic.value: v.final for v in model.characteristics} == {
        "ballistic_skill": 0,
        "weapon_skill": 0,
        "movement": 9,
        "toughness": 3,
        "save": 7,
        "invulnerable_save": 5,
        "leadership": 7,
        "wounds": 3,
        "objective_control": 1,
    }
    assert [
        o.target_number
        for o in save_options_for_model(model=model, armor_penetration=-2)
        if o.save_kind is SaveKind.INVULNERABLE
    ] == [5]
    for game, selected in ((life, True), (before_deployment(december_config()), False)):
        bundle = runtime_content_bundle(game)
        for ability_id, active in (
            (
                HARMONIC,
                tuple(
                    s.handler_id
                    for s in bundle.event_index.all_subscriptions()
                    if s.source_rule_id == f"{SOURCE}:{HARMONIC}"
                ),
            ),
            (
                DISCORDANT,
                tuple(
                    m.modifier_id
                    for m in bundle.runtime_modifier_registry.all_weapon_profile_bindings()
                    if m.source_id == f"{SOURCE}:{DISCORDANT}"
                ),
            ),
        ):
            (ability,) = (a for a in sheet.abilities if a.ability_id == ability_id)
            record = catalog_descriptor_consumption_for(ability)
            assert record
            assert active == (record.runtime_consumer_ids if selected else ())


def test_unattached_enrapturess_can_declare_deep_strike() -> None:
    s = LocalGameSession()
    s.start(enrapturess_config(attached=False, seed="01"))
    for i in range(2):
        assert begin(s).decision_type == "select_secondary_missions"
        choose(s, "fixed:assassination:bring_it_down", result_id=f"mission-{i}")
    assert begin(s).decision_type == "select_reserve_declaration"
    s = resume(s)
    choose(s, "declare_deep_strike:" + HARP, result_id="deep-strike")
    state = s.lifecycle.state
    assert state
    assert set(state.unarrived_reserve_model_ids()) == {
        HARP + ":000001589:infernal-enrapturess:001"
    }
    assert_replay(s)
