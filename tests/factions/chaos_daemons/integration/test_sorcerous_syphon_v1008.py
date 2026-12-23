"""December stock Scribes: native Psychic wound scope, range and replay.

The geometry is positioned by the existing formation fixture, not by overriding
the staged models, typed profile, range calculation, dice or decisions.
"""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import events, exact_restore
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_gathering_wound_rules import WoundGatheringContext
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import rules_units_within
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    sorcerous_syphon,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.runtime_modifiers import WoundRollModifierContext
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose

PSYCHIC = "000001148:betraying-shades:witchfire"
FLAMES = "000001125:flickering-flames:standard"
BREATH = "000002582:hellfire-breath:standard"


def _scribes_config(scene: str) -> GameConfig:
    base = epitome_daemonettes_config(attached=False)
    catalog = base.army_catalog
    assert catalog is not None
    ours, theirs = base.army_muster_requests
    assert ours.warlord_selection is not None
    package_id = ours.points_source_package_id
    assert package_id is not None
    request = replace(
        ours,
        points_source_package_id=None,
        unit_points=(),
        unit_selections=(
            UnitMusterSelection(
                unit_selection_id="scribes",
                datasheet_id=sorcerous_syphon.DATASHEET,
                model_profile_selections=(
                    ModelProfileSelection(sorcerous_syphon.MODEL_PROFILE, 1),
                ),
            ),
            *(
                selection
                for selection in ours.unit_selections
                if selection.unit_selection_id == "daemonettes"
            ),
        ),
        warlord_selection=replace(
            ours.warlord_selection,
            unit_selection_id="scribes",
            model_profile_id=sorcerous_syphon.MODEL_PROFILE,
        ),
    )
    if scene != "single":
        assert theirs.points_source_package_id is not None
        enemy_package = theirs.points_source_package_id
        extra = (
            UnitMusterSelection(
                unit_selection_id="flamers",
                datasheet_id="000001125",
                model_profile_selections=(
                    ModelProfileSelection("000001125:pyrocaster", 1),
                    ModelProfileSelection("000001125:flamers", 2),
                ),
            )
            if scene == "unit"
            else UnitMusterSelection(
                unit_selection_id="bloodthirster",
                datasheet_id="000002582",
                model_profile_selections=(ModelProfileSelection("000002582:bloodthirster", 1),),
            )
        )
        theirs = replace(
            theirs,
            points_source_package_id=None,
            unit_points=(),
            unit_selections=(*theirs.unit_selections, extra),
        )
        theirs = replace(
            theirs,
            points_source_package_id=enemy_package,
            unit_points=calculate_mfm_army_points(
                catalog=catalog, request=theirs
            ).roster_unit_point_values(),
        )
    return replace(
        base,
        army_muster_requests=(
            replace(
                request,
                points_source_package_id=package_id,
                unit_points=calculate_mfm_army_points(
                    catalog=catalog, request=request
                ).roster_unit_point_values(),
            ),
            theirs,
        ),
    )


@pytest.mark.parametrize(
    ("scene", "gap", "expected", "weapon"),
    [
        ("single", 0.0, -1, PSYCHIC),
        ("single", 0.08, 0, PSYCHIC),
        ("unit", 0.0, -1, FLAMES),
        ("ordinary", 0.0, 0, BREATH),
    ],
)
def test_sorcerous_syphon_at_physical_boundary(
    scene: str, gap: float, expected: int, weapon: str
) -> None:
    config = _scribes_config(scene)
    catalog = config.army_catalog
    assert catalog is not None
    # Only the nearest Flamer reaches the aura. It does not fire;
    # the declared attack is made by a different, farther teammate.
    attacker_key, base_mm = {
        "single": ("belakor", 100),
        "unit": ("flamers", 32),
        "ordinary": ("bloodthirster", 120),
    }[scene]
    # Keep the target outside 2-inch engagement range without moving the aura.
    target_x = 31 if scene == "unit" else 30
    poses = {
        "scribes": (Pose.at(25.0 - (base_mm + 60) / 50.8 - 12.0 - gap, 55),),
        "daemonettes": tuple(Pose.at(target_x + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
        "belakor": (Pose.at(25.0, 55) if scene == "single" else Pose.at(5.0, 40),),
    }
    if scene == "unit":
        poses["flamers"] = (Pose.at(25.0, 55), Pose.at(27.0, 55), Pose.at(27.0, 56.4))
    elif scene == "ordinary":
        poses["bloodthirster"] = (Pose.at(25.0, 55),)
    life, units = formation_model_scene(
        config=config,
        poses=poses,
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    profiles = {p.profile_id: p for item in catalog.wargear for p in item.weapon_profiles}
    profile = profiles[weapon]
    attacker = units[attacker_key]
    firing_id = attacker.own_models[int(scene == "unit")].model_instance_id
    for current in (life, exact_restore(life)):
        assert current.state is not None
        registry = runtime_content_bundle(current).runtime_modifier_registry
        (binding,) = tuple(
            row
            for row in registry.all_wound_roll_bindings()
            if row.source_id == sorcerous_syphon.SOURCE
        )
        gathering = binding.gathering_handler
        assert gathering is not None
        if scene == "unit":
            assert rules_units_within(
                current.state,
                attacker.unit_instance_id,
                units["scribes"].unit_instance_id,
                12.0,
                attacker_model_instance_id=attacker.own_models[0].model_instance_id,
            )
            assert not rules_units_within(
                current.state,
                attacker.unit_instance_id,
                units["scribes"].unit_instance_id,
                12.0,
                attacker_model_instance_id=firing_id,
            )
        base = WoundGatheringContext(
            state=current.state,
            source_phase=BattlePhase.SHOOTING,
            attacking_unit_instance_id=attacker.unit_instance_id,
            attacker_model_instance_id=firing_id,
            target_unit_instance_id=units["daemonettes"].unit_instance_id,
            weapon_profile=profile,
        )
        assert gathering(base) == expected
        assert (
            binding.handler(
                WoundRollModifierContext(
                    state=base.state,
                    source_phase=base.source_phase,
                    attacking_unit_instance_id=base.attacking_unit_instance_id,
                    attacker_model_instance_id=base.attacker_model_instance_id,
                    target_unit_instance_id=base.target_unit_instance_id,
                    weapon_profile=base.weapon_profile,
                    strength=profile.strength_for_interaction(),
                    toughness=3,
                )
            )
            == expected
        )

    session = formation_session(life)
    assert begin(session).decision_type == "select_shooting_unit"
    selected = choose(session, attacker.unit_instance_id, result_id="select-attacker")
    if selected.decision_type == "select_shooting_unit_grant":
        choose(session, "decline_shooting_unit_grant", result_id="decline-grant")
    declaration = choose(session, "normal", result_id="select-normal")
    row = next(
        w
        for w in weapon_rows(declaration)
        if w["weapon_profile_id"] == weapon and w["model_instance_id"] == firing_id
    )
    assert (
        submit(session, [row], [units["daemonettes"].unit_instance_id], "normal").status_kind
        is not LifecycleStatusKind.INVALID
    )
    assert any(
        payload_object(event.payload)["decision_type"] == "select_attack_weapon_group"
        for event in events(life, "attack_sequence_auto_selection_recorded")
    ), "The accepted shot must actually enter native gathered attack resolution"
    wound_modifier_values = [
        payload_object(step["payload"])["modifier"]
        for event in events(life, "attack_sequence_step")
        if (step := payload_object(event.payload))["step"] == "wound"
    ]
    assert wound_modifier_values
    assert set(wound_modifier_values) == {expected}
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="sorcerous-syphon-boundary"))
        .run()
        .reproduced_exactly
    )


def test_sorcerous_syphon_ends_between_enemy_psychic_volleys_on_bearer_death() -> None:
    """Replay from a wounded Scribes checkpoint through the next shooter's first allocation."""
    from tests.factions.chaos_daemons.december_formation import FORMATION_DECISIONS
    from warhammer40k_core.engine.damage_allocation import (
        MortalWoundApplicationProgress,
        continue_mortal_wound_application,
        model_by_id,
    )
    from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )

    life, units = formation_model_scene(
        config=replace(_scribes_config("unit"), private_rng_seed="01" * 32),
        poses={
            "scribes": (Pose.at(18, 55),),
            "belakor": (Pose.at(25, 55),),
            "flamers": (Pose.at(24, 60), Pose.at(25.5, 60), Pose.at(27, 60)),
            "daemonettes": tuple(Pose.at(31 + i * 1.3, y) for y in (55, 56.3) for i in range(5)),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    (scribe,) = units["scribes"].own_model_ids()
    state = life.state
    assert state is not None
    prior = continue_mortal_wound_application(
        state=state,
        decisions=life.decision_controller,
        request_id="fixture:prior-damage",
        progress=MortalWoundApplicationProgress.start(
            application_id="fixture:prior-damage",
            source_rule_id="fixture:prior-wounds",
            source_context={"source_kind": "fixture"},
            target_unit_instance_id=units["scribes"].unit_instance_id,
            defender_player_id="player-a",
            mortal_wounds=5,
            spill_over=False,
            priority_model_ids=(scribe,),
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=state,
                destroying_player_id="player-b",
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=BattlePhase.SHOOTING,
                source_step="fixture",
            ),
        ),
    )
    assert prior.request is None
    assert prior.application is not None
    assert model_by_id(state=state, model_instance_id=scribe).current_wounds == 1
    assert not events(life, "model_destroyed")

    for key in ("belakor", "flamers"):
        assert rules_units_within(
            state,
            units["scribes"].unit_instance_id,
            units[key].unit_instance_id,
            12.0,
            attacker_model_instance_id=scribe,
        )
    session = formation_session(life)
    for shooter, weapon, target, expected in (
        ("belakor", PSYCHIC, "scribes", -1),
        ("flamers", FLAMES, "daemonettes", 0),
    ):
        selection = begin(session)
        assert selection.decision_type == "select_shooting_unit"
        assert selection.actor_id == "player-b"
        assert state.current_battle_phase is BattlePhase.SHOOTING
        actor = units[shooter].unit_instance_id
        selected = choose(session, actor, result_id=f"select-{shooter}")
        if selected.decision_type == "select_shooting_unit_grant":
            choose(session, "decline_shooting_unit_grant", result_id=f"decline-{shooter}")
        declaration = choose(session, "normal", result_id=f"normal-{shooter}")
        row = next(item for item in weapon_rows(declaration) if item["weapon_profile_id"] == weapon)
        assert row["model_instance_id"] in units[shooter].own_model_ids()
        offset = len(events(life, "attack_sequence_step"))
        status = submit(
            session, [row], [units[target].unit_instance_id], "normal", result_id=f"shoot-{shooter}"
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        accepted = payload_object(events(life, "shooting_declaration_accepted")[-1].payload)
        assert accepted["request_id"] == declaration.request_id
        assert accepted["unit_instance_id"] == actor
        wounds = [
            payload_object(step["payload"])
            for event in events(life, "attack_sequence_step")[offset:]
            if (step := payload_object(event.payload))["step"] == "wound"
        ]
        assert wounds
        assert all(w["weapon_profile_id"] == weapon and w["modifier"] == expected for w in wounds)
        if shooter == "belakor":
            (death,) = events(life, "model_destroyed")
            assert payload_object(death.payload)["model_instance_id"] == scribe
            restored = exact_restore(life)
            for snapshot in (life, restored):
                assert snapshot.state is not None
                assert snapshot.state.battlefield_state is not None
                assert scribe in snapshot.state.battlefield_state.removed_model_ids
                assert not model_by_id(state=snapshot.state, model_instance_id=scribe).is_alive
    pending = begin(session)
    assert pending.decision_type == "select_damage_allocation_model"
    assert pending.actor_id == "player-a"
    assert {option.option_id for option in pending.options} <= set(
        units["daemonettes"].own_model_ids()
    )
    exact_restore(life)
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="syphon-emitter-loss")
    ).run()
    assert replay.reproduced_exactly
    assert (
        replay.reproduced_decision_count
        == session.decision_record_count() - FORMATION_DECISIONS
        > 0
    )
