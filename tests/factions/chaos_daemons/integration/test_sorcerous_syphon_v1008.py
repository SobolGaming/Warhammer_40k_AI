"""December stock Scribes: native Psychic wound scope, range and replay.

The geometry is positioned by the existing formation fixture, not by overriding
the staged models, typed profile, range calculation, dice or decisions.
"""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import assert_aura_consumer, events, exact_restore
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_gathering_wound_rules import WoundGatheringContext
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import rules_units_within
from warhammer40k_core.engine.faction_content.runtime_evidence import RuntimeEvidenceProvider
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    sorcerous_syphon,
    swallow_energy,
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
    assert_aura_consumer(
        config,
        runtime_content_bundle(life),
        datasheet_id="000001119",
        source="40k-app:v1008:chaos-daemons:the-blue-scribes:000001119:sorcerous-syphon",
        category="datasheet.aura.psychic_wound_roll_modifier",
        provider=RuntimeEvidenceProvider.WOUND_ROLL_MODIFIER,
    )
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


@pytest.mark.parametrize(
    ("actor", "gap"), [("player-a", 6.0), ("player-a", 6.01), ("player-b", 6.0)]
)
def test_barrage_trigger(actor: str, gap: float) -> None:
    from warhammer40k_core.engine.boundary_sequencing import boundary_context
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit,
    )
    from warhammer40k_core.engine.rules_units import placed_alive_rules_unit_views
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    config = _scribes_config("unit")
    life, units = formation_model_scene(
        config=config,
        poses={
            "scribes": (Pose.at(25 - (32 + 60) / 50.8 - gap, 55),),
            "flamers": (Pose.at(25, 55), Pose.at(27, 55), Pose.at(27, 56.4)),
            "daemonettes": tuple(Pose.at(31 + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
            "belakor": (Pose.at(5, 40),),
        },
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id=actor,
    )
    state = life.state
    assert state is not None
    bearer = units["scribes"]
    (source,) = [
        a for a in bearer.datasheet_abilities if a.ability_id == "000001119:sorcerous-barrages"
    ]
    assert (
        source.source_id
        == "40k-app:v1008:chaos-daemons:the-blue-scribes:000001119:sorcerous-barrages"
    )
    window = boundary_context(state, TimingTriggerKind.END_PHASE).timing_window
    (caster,) = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id=bearer.unit_instance_id
    )
    models = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id=units["flamers"].unit_instance_id
    )
    distances = sorted(caster.range_to(m) for m in models)
    assert len(distances) == 3
    assert abs(distances[0] - gap) < 1e-9
    assert distances[1] > 6
    eligible = [
        r.unit_instance_id
        for r in placed_alive_rules_unit_views(state=state)
        if r.owner_player_id != "player-a"
        and rules_units_within(
            state,
            bearer.unit_instance_id,
            r.unit_instance_id,
            6.0,
            attacker_model_instance_id=caster.model_id,
        )
    ]
    assert eligible == ([units["flamers"].unit_instance_id] if gap == 6 else [])
    session = formation_session(life)
    r = begin(session)
    active = ("scribes", "daemonettes") if actor == "player-a" else ("belakor", "flamers")
    for i, name in enumerate(active):
        assert r.decision_type == "select_movement_unit", r.decision_type
        assert r.actor_id == actor
        action = choose(session, units[name].unit_instance_id, result_id=f"unit-{i}")
        assert action.decision_type == "select_movement_action"
        r = choose(session, "remain_stationary", result_id=f"stay-{i}")
    from tests.support.section04_fixtures import choose as submit_option

    if actor == "player-a" and eligible:
        assert r.decision_type == "select_mortal_wound_model"
        assert r.actor_id == "player-b"
        assert {o.option_id for o in r.options} == set(units["flamers"].own_model_ids())
        exact_restore(life)
        submit_option(session, r, r.options[0].option_id)
        r = begin(session)
    assert state.current_battle_phase is BattlePhase.SHOOTING, r.decision_type
    exact_restore(life)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="barrage-trigger")).run()
    assert replay.reproduced_exactly
    history = life.decision_controller.event_log.records
    (opened, closed) = [
        i
        for i, e in enumerate(history)
        if e.event_type in ("timing_window_opened", "timing_window_resolved")
        and payload_object(e.payload)["timing_window"] == window.to_payload()
    ]
    middle = [e.event_type for e in history[opened + 1 : closed]]
    rolls = events(life, "movement_area_damage_rolled")
    if actor == "player-a" and eligible:
        assert len(rolls) == 1
        result = payload_object(rolls[0].payload)
        assert result["target_unit_instance_id"] == eligible[0]
        assert result["source_rule_id"] == source.source_id
        assert payload_object(result["ability_damage_source"])["classification"] == "psychic_attack"
        assert not events(life, "attack_sequence_step")
        assert result["source_model_instance_id"] == caster.model_id
        assert (result["d6"], result["mortal_wounds"]) == (5, 3)
        assert middle.count("dice_rolled") == 2
        assert middle.count("d3_roll_resolved") == 1
        assert middle.count("movement_area_damage_resolved") == 1
        assert middle.count("model_destroyed") == 1
    else:
        assert not rolls
        assert "dice_rolled" not in middle


@pytest.mark.parametrize(("seed", "face", "amount"), [("01", 5, 1), ("02", 1, 0), ("13", 6, 1)])
def test_barrage_multi(seed: str, face: int, amount: int) -> None:
    from copy import deepcopy

    from tests.support.section04_fixtures import choose as submit_option
    from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
    from warhammer40k_core.engine.event_log import JsonValue
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    config = replace(_scribes_config("single"), private_rng_seed=seed * 32)
    assert config.army_catalog is not None
    ours, theirs = config.army_muster_requests
    ally = epitome_daemonettes_config(attached=True).army_muster_requests[0]
    roster: list[ArmyMusterRequest] = []
    for req, picks, links in (
        (ours, ours.unit_selections[:1], ()),
        (theirs, (*theirs.unit_selections, *ally.unit_selections), ally.attachment_declarations),
    ):
        reviewed = replace(
            req,
            points_source_package_id=None,
            unit_points=(),
            unit_selections=picks,
            attachment_declarations=links,
        )
        roster.append(
            replace(
                reviewed,
                points_source_package_id=req.points_source_package_id,
                unit_points=calculate_mfm_army_points(
                    catalog=config.army_catalog, request=reviewed
                ).roster_unit_point_values(),
            )
        )
    life, units = formation_model_scene(
        config=replace(config, army_muster_requests=tuple(roster)),
        poses={
            "scribes": (Pose.at(18, 55),),
            "epitome": (Pose.at(24, 55),),
            "daemonettes": tuple(Pose.at(26.2 + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
            "belakor": (Pose.at(11, 55),),
        },
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    group = rules_unit_view_by_id(
        state=state, unit_instance_id=units["daemonettes"].unit_instance_id
    )
    assert group.is_attached_rules_unit
    expected = [group.unit_instance_id, units["belakor"].unit_instance_id]
    session = formation_session(life)
    assert begin(session).decision_type == "select_movement_unit"
    action = choose(session, units["scribes"].unit_instance_id, result_id="unit-0")
    assert action.decision_type == "select_movement_action"
    r = choose(session, "remain_stationary", result_id="stay-0")
    if amount:
        assert r.decision_type == "select_mortal_wound_model"
        assert r.actor_id == "player-b"
        assert {o.option_id for o in r.options} == set(units["daemonettes"].own_model_ids())
        assert not events(life, "movement_area_damage_resolved")
        (first,) = events(life, "movement_area_damage_rolled")
        assert payload_object(first.payload)["targets"] == expected
        restored = exact_restore(life)
        assert restored.decision_controller.queue.pending_requests == (r,)
        if seed == "01":
            from tests.support.section02_consumers import payload_text
            from warhammer40k_core.adapters.access_control import ViewerContext
            from warhammer40k_core.adapters.event_stream import EventStreamCursor

            attacker = ViewerContext.for_player("player-a")
            defender = ViewerContext.for_player("player-b")
            viewers = (attacker, defender)
            before_views = [session.view_for_context(viewer=v) for v in viewers]
            first_request, issued = [view["pending_decision"] for view in before_views]
            assert first_request is not None
            assert issued is not None
            assert len({first_request["request_id"], issued["request_id"], r.request_id}) == 3
            for visible in (first_request, issued):
                assert visible["actor_id"] == "player-b"
                assert visible["decision_type"] == r.decision_type
                assert [o["option_id"] for o in visible["options"]] == [
                    o.option_id for o in r.options
                ]
            checkpoint = session.to_persistence_payload()
            chosen = issued["options"][0]["option_id"]
            for viewer, reason in (
                (attacker, "Viewer does not own"),
                (defender, "stale or unissued"),
            ):
                with pytest.raises(GameLifecycleError, match=reason):
                    session.submit_viewer_option(
                        viewer=viewer,
                        request_id=first_request["request_id"],
                        option_id=chosen,
                        result_id=f"{r.request_id}:section04",
                    )
                assert session.to_persistence_payload() == checkpoint
                assert [session.view_for_context(viewer=v) for v in viewers] == before_views
            accepted = session.submit_viewer_option(
                viewer=defender,
                request_id=issued["request_id"],
                option_id=chosen,
                result_id=f"{r.request_id}:section04",
            )
            assert accepted.status_kind is not LifecycleStatusKind.INVALID
            roll_aliases: set[str] = set()
            for viewer in viewers:
                stream = session.events_since_for_context(EventStreamCursor(), viewer=viewer)[
                    "events"
                ]
                rolled = [
                    payload_object(e["payload"])
                    for e in stream
                    if e["event_type"] == "movement_area_damage_rolled"
                ]
                done = [
                    payload_object(e["payload"])
                    for e in stream
                    if e["event_type"] == "movement_area_damage_resolved"
                ]
                assert [o["target_unit_instance_id"] for o in rolled] == expected
                assert len(done) == 2
                dice = [
                    payload_text(payload_object(e["payload"])["roll_id"])
                    for e in stream
                    if e["event_type"] == "dice_rolled"
                ]
                assert len(dice) == 4
                assert all(x.startswith("view-roll-") for x in dice)
                assert rolled[0]["roll_id"] == dice[0]
                assert rolled[0]["damage_roll_id"] == dice[1]
                assert rolled[1]["roll_id"] == dice[3]
                for row, resolved in zip(rolled, done, strict=True):
                    assert {k: resolved[k] for k in row} == row
                    assert (
                        payload_object(row["ability_damage_source"])["classification"]
                        == "psychic_attack"
                    )
                roll_aliases.update(dice)
            assert len(roll_aliases) == 8
        else:
            submit_option(session, r, r.options[0].option_id)
        begin(session)
    else:
        assert r.decision_type != "select_mortal_wound_model"
    assert state.current_battle_phase is BattlePhase.SHOOTING
    rows = [payload_object(ev.payload) for ev in events(life, "movement_area_damage_resolved")]
    assert [row["target_unit_instance_id"] for row in rows] == expected
    assert [row["target_index"] for row in rows] == [0, 1]
    assert (rows[0]["d6"], rows[0]["mortal_wounds"]) == (face, amount)
    assert rows[0]["roll_id"] == "roll-000001"
    assert rows[0]["damage_roll_id"] == ("roll-000002" if amount else None)
    if face == 1:
        assert rows[0]["application"] is None
        changed = deepcopy(life.to_payload())
        first_result = next(
            e
            for e in changed["decisions"]["event_log"]
            if e["event_type"] == "movement_area_damage_resolved"
        )
        resolved_data = first_result["payload"]
        assert isinstance(resolved_data, dict)
        assert type(resolved_data["target_index"]) is int
        assert resolved_data["target_index"] == 0
        resolved_data["target_index"] = False
        with pytest.raises(GameLifecycleError, match="Movement area damage resolution drift"):
            GameLifecycle.from_payload(changed)

        assert rows[1]["roll_id"] == "roll-000002"
    elif face == 6:
        assert not events(life, "d3_roll_resolved") or rows[1]["d6"] in (4, 5)
        application = payload_object(rows[0]["application"])
        resolutions = application["feel_no_pain_resolutions"]
        assert isinstance(resolutions, list)
        assert len(resolutions) == 1
        assert (
            payload_object(payload_object(resolutions[0])["source"])["source_id"]
            == swallow_energy.SOURCE
        )
        assert rows[1]["roll_id"] == "roll-000004"
    else:
        before = life.to_payload()
        changes: tuple[tuple[str, JsonValue, str], ...] = (
            ("target_index", False, "target order"),
            ("mortal_wounds", 2, "amount"),
            ("ability_damage_source", {}, "classification"),
        )
        for key, value, reason in changes:
            changed = deepcopy(before)
            (event,) = (
                e
                for e in changed["decisions"]["event_log"]
                if e["event_id"] == events(life, "movement_area_damage_rolled")[0].event_id
            )
            data = event["payload"]
            assert isinstance(data, dict)
            data[key] = value
            with pytest.raises(GameLifecycleError, match=f"Movement area damage {reason} drift"):
                GameLifecycle.from_payload(changed)
        from warhammer40k_core.engine.turn_end_hooks import TurnEndHookRegistry

        with pytest.raises(GameLifecycleError, match="Unregistered movement area damage source"):
            TurnEndHookRegistry.empty().validate_history(
                state=state, decisions=life.decision_controller
            )
        for kind in ("movement_area_damage_rolled", "movement_area_damage_resolved"):
            changed = deepcopy(before)
            log = changed["decisions"]["event_log"]
            orphan = deepcopy(next(e for e in log if e["event_type"] == kind))
            orphan["event_id"] = f"event-{len(log) + 1:06d}"
            orphan_data = orphan["payload"]
            assert isinstance(orphan_data, dict)
            orphan_data["source_rule_id"] = "unregistered-source"
            log.append(orphan)
            with pytest.raises(
                GameLifecycleError, match="Unregistered movement area damage source"
            ):
                GameLifecycle.from_payload(changed)
        assert [
            (row["target_index"], row["roll_id"], row["d6"], row["mortal_wounds"]) for row in rows
        ] == [(0, "roll-000001", 5, 1), (1, "roll-000004", 3, 1)]
        assert [row["damage_roll_id"] for row in rows] == ["roll-000002", None]
        for index, row in enumerate(rows):
            application = payload_object(row["application"])
            damage = application["applications"]
            assert isinstance(damage, list)
            assert len(damage) == 1
            applied = payload_object(damage[0])
            assert applied["damage_kind"] == "mortal"
            assert applied["wounds_lost"] == 1
            assert applied["model_instance_id"] == (
                r.options[0].option_id if index == 0 else units["belakor"].own_model_ids()[0]
            )
            resolutions = application["feel_no_pain_resolutions"]
            assert isinstance(resolutions, list)
            assert len(resolutions) == 1
            fnp = payload_object(resolutions[0])
            if index == 0:
                assert fnp["source"] == {
                    "source_id": swallow_energy.SOURCE,
                    "threshold": 4,
                    "attack_condition": "psychic_attack",
                    "mortal_wounds": True,
                }
                rolls = fnp["rolls"]
                assert isinstance(rolls, list)
                assert len(rolls) == 1
                roll = payload_object(rolls[0])
                assert payload_object(roll["roll_state"])["current_total"] == 1
                assert roll["successful"] is False
            else:
                assert fnp["source"] is None
                assert fnp["rolls"] == []
    assert not events(life, "attack_sequence_step")
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="barrage-multi"))
        .run()
        .reproduced_exactly
    )


def test_barrage_first_death_at_movement_end() -> None:
    """Eight prior nonlethal wounds precede the replay checkpoint."""
    from warhammer40k_core.adapters.local_session import LocalGameSession
    from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
    from warhammer40k_core.engine.damage_allocation import (
        MortalWoundApplicationProgress,
        continue_mortal_wound_application,
        model_by_id,
    )
    from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.mission_setup import MissionSetup
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )
    from warhammer40k_core.engine.timing_batch_runtime import (
        TIMING_BATCH_EVENT_TYPE,
        timing_batch_from_event,
    )
    from warhammer40k_core.engine.tournament import current_tournament_muster

    cfg = _scribes_config("single")
    assert cfg.army_catalog is not None
    ours, theirs = cfg.army_muster_requests
    syll = UnitMusterSelection(
        unit_selection_id="syllesske",
        datasheet_id="000001649",
        model_profile_selections=(ModelProfileSelection("000001649:syllesske", 1),),
    )

    assert theirs.warlord_selection is not None
    theirs = replace(
        theirs,
        detachment_selection=ours.detachment_selection,
        force_disposition_id=ours.force_disposition_id,
        warlord_selection=replace(
            theirs.warlord_selection,
            unit_selection_id="syllesske",
            model_profile_id="000001649:syllesske",
        ),
    )
    layout = "take-and-hold-vs-take-and-hold-layout-1"
    mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
    mission = MissionSetup.from_mission_pack(
        mission_pack=mash.mission_pack,
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id=ours.player_id,
        attacker_force_disposition_id=ours.force_disposition_id,
        defender_player_id=theirs.player_id,
        defender_force_disposition_id=theirs.force_disposition_id,
    )

    roster: list[ArmyMusterRequest] = []
    for req, picks in ((ours, ours.unit_selections[:1]), (theirs, (syll,))):
        reviewed = replace(
            req, unit_selections=picks, points_source_package_id=None, unit_points=()
        )
        roster.append(
            replace(
                reviewed,
                points_source_package_id=req.points_source_package_id,
                unit_points=calculate_mfm_army_points(
                    catalog=cfg.army_catalog, request=reviewed
                ).roster_unit_point_values(),
            )
        )
    life, units = formation_model_scene(
        config=replace(
            cfg,
            mission_setup=mission,
            army_muster_requests=tuple(roster),
            private_rng_seed="01" * 32,
        ),
        poses={
            "scribes": (Pose.at(30, 5.25),),
            "syllesske": (Pose.at(23.2, 5.25),),
        },
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    (victim,) = units["syllesske"].own_model_ids()
    target = units["syllesske"].unit_instance_id
    original = state.battlefield_state.unit_placement_by_id(target)
    prior = continue_mortal_wound_application(
        state=state,
        decisions=life.decision_controller,
        request_id="fixture:prior-damage",
        progress=MortalWoundApplicationProgress.start(
            application_id="fixture:prior-damage",
            source_rule_id="fixture:prior-wounds",
            source_context={"source_kind": "fixture"},
            target_unit_instance_id=units["syllesske"].unit_instance_id,
            defender_player_id="player-b",
            mortal_wounds=8,
            spill_over=False,
            priority_model_ids=(victim,),
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=state,
                destroying_player_id="player-a",
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=BattlePhase.MOVEMENT,
                source_step="fixture",
            ),
        ),
    )
    assert prior.request is None
    assert prior.application is not None
    assert model_by_id(state=state, model_instance_id=victim).current_wounds == 1
    assert not events(life, "model_destroyed")

    session = formation_session(life)
    assert begin(session).decision_type == "select_movement_unit"
    assert (
        choose(session, units["scribes"].unit_instance_id, result_id="unit-0").decision_type
        == "select_movement_action"
    )
    request = choose(session, "remain_stationary", result_id="stay-0")
    (hit,) = events(life, "movement_area_damage_resolved")
    row = payload_object(hit.payload)
    assert row["target_unit_instance_id"] == target
    assert row["source_rule_id"] == sorcerous_syphon.BARRAGES_SOURCE
    assert row["mortal_wounds"] != 0, row
    (death,) = events(life, "model_destroyed")
    assert payload_object(death.payload)["model_instance_id"] == victim
    (capture,) = events(life, "return_on_death_pending_created")
    assert payload_object(capture.payload)["model_destroyed_event_id"] == death.event_id
    (roll,) = events(life, "return_on_death_roll_resolved")
    assert death.event_id < hit.event_id < roll.event_id
    assert request.decision_type == "submit_return_on_death_placement", payload_object(roll.payload)
    assert request.actor_id == "player-b"
    assert state.current_battle_phase is BattlePhase.MOVEMENT
    (pending,) = state.pending_return_on_death
    assert pending.source_ability_id == "000001649:delightful-agonies"
    assert pending.destroyed_model_instance_id == victim
    assert payload_object(roll.payload)["pending_id"] == pending.pending_id
    assert payload_object(roll.payload)["success"] is True
    barrage_id = row["occurrence_id"]
    return_id = "return-on-death:" + pending.pending_id
    batches = [
        (e.event_id, payload_object(e.payload)["transition"], timing_batch_from_event(e))
        for e in events(life, TIMING_BATCH_EVENT_TYPE)
    ]
    (deferred,) = [
        k
        for k, step, batch in batches
        if step == "deferred"
        and batch.selected_participant_id == barrage_id
        and any(
            participant.participant_id == return_id
            and participant.player_id == "player-b"
            and participant.source_rule_id == pending.source_rule_id
            for participant in batch.deferred_participants
        )
    ]
    (completed,) = [
        k
        for k, step, batch in batches
        if step == "completed" and batch.completed_participant_ids[-1] == barrage_id
    ]
    (selected,) = [
        k
        for k, step, batch in batches
        if step == "selected" and batch.selected_participant_id == return_id
    ]
    assert hit.event_id < deferred < completed < selected < roll.event_id
    assert not events(life, "attack_sequence_step")
    saved = session.to_persistence_payload()
    resumed = LocalGameSession.from_persistence_payload(saved)
    assert resumed.to_persistence_payload() == saved
    assert begin(resumed) == request
    result = resumed.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="restore",
        payload=validate_json_value(
            {"submission_kind": request.decision_type, "attempted_placement": original.to_payload()}
        ),
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result.message
    begin(resumed)
    after = resumed.lifecycle.state
    assert after is not None
    assert after.battlefield_state is not None
    assert after.current_battle_phase is BattlePhase.SHOOTING
    assert after.battlefield_state.unit_placement_by_id(target) == original
    assert model_by_id(state=after, model_instance_id=victim).current_wounds == 9
    assert len(events(resumed.lifecycle, "movement_area_damage_rolled")) == 1
    assert len(events(resumed.lifecycle, "return_on_death_roll_resolved")) == 1
    exact_restore(resumed.lifecycle)
    assert (
        ReplayRunner.from_payload(resumed.replay_artifact(artifact_id="barrage-return"))
        .run()
        .reproduced_exactly
    )


def test_barrage_and_failed_shock_keep_their_original_roster_after_split() -> None:
    _barrage_split(historical=True)


def test_barrage_and_passed_shock_with_raised_disc_after_split() -> None:
    _barrage_split(historical=False)


def _barrage_split(*, historical: bool) -> None:
    """The same roster under the original and current Scribes visibility inputs."""
    from tests.factions.chaos_daemons.enrapturess import assert_replay, psychic_melee_config, resume
    from tests.factions.chaos_daemons.horror_leaders import BLUE, CASTER, PINK, horror_roster
    from tests.order130_helpers import session_from_casualty_checkpoint
    from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
    from tests.support.section02_consumers import payload_text
    from tests.support.section04_fixtures import declare_shooting, shooting_request
    from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind, UnitPlacement
    from warhammer40k_core.engine.catalog_selected_target_effects import (
        SELECT_CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_DECISION_TYPE,
    )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import PlacementProposalPayload, ProposalKind
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    config = horror_roster(CASTER, PINK, attached=True, seed="06")
    if historical:
        import hashlib
        import json
        from pathlib import Path

        from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord

        # 8a020094, daemons-reviewed-profiles.json /components/0/geometry.
        # Preserve this regression's original visibility and deterministic dice history.
        data = (
            Path(__file__)
            .with_name("fixtures")
            .joinpath("scribes-barrage-8a020094.json")
            .read_bytes()
        )
        assert (
            hashlib.sha256(data).hexdigest()
            == "a7146ce3792e427bf39af359a08dc0b531212b75c29aa7e3398969eef145e69b"
        )
        archived = ModelGeometryCatalogRecord.from_payload(json.loads(data))
        assert archived.model_geometry_id == sorcerous_syphon.MODEL_PROFILE
        assert config.model_geometries is not None
        geometry_ids = tuple(r.model_geometry_id for r in config.model_geometries)
        assert geometry_ids.count(archived.model_geometry_id) == 1
        config = replace(
            config,
            model_geometries=tuple(
                archived if r.model_geometry_id == archived.model_geometry_id else r
                for r in config.model_geometries
            ),
        )
    assert config.army_catalog is not None
    ours, opp = config.army_muster_requests
    extra = UnitMusterSelection(
        unit_selection_id="scribes",
        datasheet_id=sorcerous_syphon.DATASHEET,
        model_profile_selections=(ModelProfileSelection(sorcerous_syphon.MODEL_PROFILE, 1),),
    )
    enemy = replace(
        ours,
        player_id=opp.player_id,
        army_id=opp.army_id,
        force_disposition_id=opp.force_disposition_id,
        detachment_selection=opp.detachment_selection,
    )
    attacker = psychic_melee_config(friendly=False).army_muster_requests[0]
    shooting = replace(
        attacker,
        points_source_package_id=None,
        unit_points=(),
        unit_selections=(*attacker.unit_selections, extra),
    )
    shooting = replace(
        shooting,
        points_source_package_id=attacker.points_source_package_id,
        unit_points=calculate_mfm_army_points(
            catalog=config.army_catalog, request=shooting
        ).roster_unit_point_values(),
    )
    life, units = formation_model_scene(
        config=replace(config, army_muster_requests=(shooting, enemy)),
        poses={
            "leader": (Pose.at(26.9, 55.7),),
            "guard": tuple(Pose.at(29 + i * 1.4, y) for y in (55, 56.4) for i in range(5)),
            "caster": (Pose.at(40.5, 55),),
            "scribes": (Pose.at(35.9, 52.2),),
        },
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    guard = units["guard"]
    first, *others = guard.own_model_ids()
    slot = state.battlefield_state.model_placement_by_id(first)
    uid = rules_unit_view_by_id(
        state=state, unit_instance_id=guard.unit_instance_id
    ).unit_instance_id
    destroy_models_with_recorded_mortal_wounds(
        state=state,
        decisions=life.decision_controller,
        unit_instance_id=uid,
        model_instance_ids=tuple(others),
        application_id="prior-attrition",
        destroying_player_id="player-a",
    )
    s = session_from_casualty_checkpoint(exact_restore(life))
    q = begin(s)
    for i, name in enumerate(("scribes", "caster")):
        assert q.decision_type == "select_movement_unit"
        action = choose(s, units[name].unit_instance_id, result_id=f"unit-{i}")
        assert action.decision_type == "select_movement_action"
        q = choose(s, "remain_stationary", result_id=f"stay-{i}")
    assert q.decision_type == "select_shooting_unit"
    (barrage,) = events(s.lifecycle, "movement_area_damage_rolled")
    row = payload_object(barrage.payload)
    assert row["targets"] == [uid]
    assert (row["d6"], row["mortal_wounds"]) == (1, 0)
    q = shooting_request(s, units["caster"].unit_instance_id)
    (weapon,) = [
        w for w in weapon_rows(q) if w["weapon_profile_id"] == "000001462:arcane-fireball:1"
    ]
    declare_shooting(s, q, [weapon], [uid])
    q = begin(s)
    assert q.decision_type == SELECT_CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_DECISION_TYPE
    (storm,) = q.options
    q = choose(s, storm.option_id, result_id="storm")
    assert q.decision_type == "submit_catalog_model_materialization_placement"
    assert q.actor_id == "player-b"
    ids = payload_object(q.payload)["model_instance_ids"]
    assert isinstance(ids, list)
    blues = tuple(payload_text(mid) for mid in ids)
    assert len(blues) == 2
    proposal = PlacementProposalPayload(
        proposal_request_id=q.request_id,
        proposal_kind=ProposalKind.MODEL_MATERIALIZATION,
        unit_instance_id=guard.unit_instance_id,
        placement_kind=BattlefieldPlacementKind.SPLIT_UNIT,
        attempted_placement=UnitPlacement(
            army_id=slot.army_id,
            player_id=slot.player_id,
            unit_instance_id=guard.unit_instance_id,
            model_placements=tuple(
                replace(slot, model_instance_id=mid, pose=Pose.at(29 + 1.4 * j, 55))
                for j, mid in enumerate(blues)
            ),
        ),
    )
    status = s.submit_parameterized_payload(
        request_id=q.request_id,
        result_id="split-0",
        payload=validate_json_value(proposal.to_payload()),
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    (handoff,) = events(s.lifecycle, "catalog_unit_datasheet_replaced")
    change = payload_object(handoff.payload)
    assert change["replacement_datasheet_id"] == BLUE
    assert change["retained_model_instance_ids"] == list(blues)
    current = s.lifecycle.state
    assert current is not None
    from warhammer40k_core.engine.phase import GameLifecycleError

    if historical:
        (shock,) = current.battle_shocked_unit_states
        assert shock.unit_instance_id == uid
        assert shock.model_instance_ids == (
            *guard.own_model_ids(),
            *units["leader"].own_model_ids(),
        )
        q = begin(s)
        assert q.decision_type == "select_mortal_wound_model"
        assert q.actor_id == "player-b"
        assert {o.option_id for o in q.options} == set(blues)
        from warhammer40k_core.engine.lifecycle import GameLifecycle

        # Substituting the new roster into an older status loses its ownership proof.
        exact_restore(s.lifecycle)
        changed = s.lifecycle.to_payload()
        changed["state"]["battle_shocked_unit_states"][0]["model_instance_ids"] = [
            *blues,
            *units["leader"].own_model_ids(),
        ]
        with pytest.raises(GameLifecycleError, match="Battle-shock state rows lack exact event"):
            GameLifecycle.from_payload(changed)
        s = resume(s)
        assert choose(s, blues[0], result_id="terror").decision_type == "select_shooting_unit"
        current = s.lifecycle.state
        assert current is not None
        assert current.battle_shocked_unit_states == [shock]
        survivor = rules_unit_view_by_id(state=current, unit_instance_id=uid)
        assert {m.model_instance_id for m in survivor.alive_models()} == {
            blues[1],
            *units["leader"].own_model_ids(),
        }
    else:
        (result,) = events(s.lifecycle, "battle_shock_test_resolved")
        resolved = payload_object(payload_object(result.payload)["battle_shock_result"])
        assert (resolved["total"], resolved["leadership_target"], resolved["passed"]) == (
            7,
            7,
            True,
        )
        assert not current.battle_shocked_unit_states
        assert not events(s.lifecycle, "chaos_daemons_daemonic_terror_mortal_wounds_pending")
        assert begin(s).decision_type == "select_shooting_unit"
        survivor = rules_unit_view_by_id(state=current, unit_instance_id=uid)
        assert {m.model_instance_id for m in survivor.alive_models()} == {
            *blues,
            *units["leader"].own_model_ids(),
        }
        exact_restore(s.lifecycle)
    assert len(events(s.lifecycle, "catalog_model_materialization_roll_resolved")) == 1
    assert_replay(s)

    # Surviving replacements do not erase the paid Pink casualties.
    from warhammer40k_core.engine.secondary_model_destruction_history import (
        secondary_model_destructions_for_boundary,
        validate_secondary_model_destruction_boundary_history,
    )

    assert choose(s, "complete_shooting_phase", result_id="close").decision_type == (
        "select_charging_unit"
    )
    for game in (s.lifecycle, exact_restore(s.lifecycle)):
        boundary = game.state
        assert boundary is not None
        movement, shooting_record = boundary.objective_control_records
        assert (movement.phase, shooting_record.phase) == ("movement", "shooting")
        paid = {m.model_instance_id: m.initial_wounds for m in guard.own_models}
        assert len(paid) == 10
        for record, expected in (
            (movement, {mid: paid[mid] for mid in others}),
            (shooting_record, {**paid, blues[0]: 1} if historical else paid),
        ):
            history = secondary_model_destructions_for_boundary(state=boundary, record=record)
            losses = [m for row in history for m in row.destroyed_models]
            assert len(losses) == len(expected)
            assert {m.model_instance_id: m.starting_wounds for m in losses} == expected
            assert all(
                row.departure.affected_component_unit_instance_ids == (guard.unit_instance_id,)
                for row in history
            )
            validate_secondary_model_destruction_boundary_history(
                state=boundary, record=record, history=history
            )
            with pytest.raises(GameLifecycleError, match="duplicates an occurrence"):
                validate_secondary_model_destruction_boundary_history(
                    state=boundary, record=record, history=(*history, history[0])
                )
    assert_replay(s)
