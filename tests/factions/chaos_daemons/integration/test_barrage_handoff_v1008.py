"""Carry the opposing formation across end-of-Movement damage and Shooting start."""

from copy import deepcopy
from dataclasses import replace
from itertools import combinations
from math import isclose

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
from tests.support.faction_batch01 import events
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.faction_content.feel_no_pain_sources import (
    feel_no_pain_sources_for_damage,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    sorcerous_syphon,
    swallow_energy,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.rules_unit_geometry import (
    placed_alive_geometry_models_for_component_unit as physical,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose


def _opposing_scribes(attached: bool) -> GameConfig:
    """Keep both detachments and their mission. Oppose the Scribes with only the Slaanesh pair."""
    cfg = epitome_daemonettes_config(attached=attached)
    catalog = cfg.army_catalog
    assert catalog is not None
    ours, theirs = cfg.army_muster_requests
    assert ours.warlord_selection is not None
    assert ours.points_source_package_id == theirs.points_source_package_id is not None
    scribes = UnitMusterSelection(
        unit_selection_id="scribes",
        datasheet_id=sorcerous_syphon.DATASHEET,
        model_profile_selections=(ModelProfileSelection(sorcerous_syphon.MODEL_PROFILE, 1),),
    )
    bare = replace(
        ours,
        unit_selections=(scribes,),
        attachment_declarations=(),
        warlord_selection=replace(
            ours.warlord_selection,
            unit_selection_id="scribes",
            model_profile_id=sorcerous_syphon.MODEL_PROFILE,
        ),
        unit_points=(),
        points_source_package_id=None,
    )
    opp = replace(
        theirs,
        unit_selections=ours.unit_selections,
        warlord_selection=ours.warlord_selection,
        attachment_declarations=ours.attachment_declarations,
        unit_points=(),
        points_source_package_id=None,
    )

    def priced(req: ArmyMusterRequest) -> ArmyMusterRequest:
        cost = calculate_mfm_army_points(catalog=catalog, request=req)
        return replace(
            req,
            unit_points=cost.roster_unit_point_values(),
            points_source_package_id=ours.points_source_package_id,
        )

    return replace(cfg, army_muster_requests=(priced(bare), priced(opp)))


@pytest.mark.parametrize("attached", [True, False], ids=["protected", "separate"])
def test_barrage_then_fascination(attached: bool) -> None:
    cfg = _opposing_scribes(attached)
    gap = 2.5
    life, u = formation_model_scene(
        config=cfg,
        poses={
            "scribes": (Pose.at(27.8 - 135 / 50.8 - gap, 55),),
            "epitome": (Pose.at(27.8, 55),),
            "daemonettes": tuple(Pose.at(30 + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
        },
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    models = {
        key: physical(state=state, component_unit_instance_id=v.unit_instance_id)
        for key, v in u.items()
    }
    assert not any(
        a.base_overlaps(b)
        for a, b in combinations([m for group in models.values() for m in group], 2)
    )
    (caster,) = models["scribes"]
    (leader,) = models["epitome"]
    assert isclose(caster.range_to(leader), gap, abs_tol=1e-10, rel_tol=0)

    guards = u["daemonettes"].unit_instance_id
    group = rules_unit_view_by_id(state=state, unit_instance_id=guards)
    assert group.is_attached_rules_unit is attached
    targets = [group.unit_instance_id] if attached else [guards, u["epitome"].unit_instance_id]
    near, far = (
        [m.model_id for m in models["daemonettes"] if (caster.range_to(m) <= 6) == close]
        for close in (True, False)
    )
    assert len(near) == 2
    assert len(far) == 8
    session = formation_session(life)
    assert begin(session).decision_type == "select_movement_unit"
    action = choose(session, u["scribes"].unit_instance_id, result_id="unit-0")
    assert action.decision_type == "select_movement_action"
    pending = choose(session, "remain_stationary", result_id="stay-0")
    (opening,) = events(session, "movement_area_damage_rolled")
    assert opening["source_rule_id"] == sorcerous_syphon.BARRAGES_SOURCE
    assert opening["source_model_instance_id"] == caster.model_id
    assert opening["targets"] == targets
    assert opening["d6"] == (2 if attached else 4)
    assert opening["mortal_wounds"] == (1 if attached else 2)
    assert payload_object(opening["ability_damage_source"])["classification"] == "psychic_attack"
    # An out-of-range guard can take the formation's wound. When separate,
    # lose both nearby guards before resolving the independent character.
    choices = [far[-1]] if attached else near
    for i, mid in enumerate(choices):
        assert pending.decision_type == "select_mortal_wound_model"
        assert pending.actor_id == "player-b"
        assert {o.option_id for o in pending.options} == set(near + far) - set(choices[:i])
        assert events(session, "movement_area_damage_rolled") == [opening]
        assert not events(session, "movement_area_damage_resolved")
        if i == len(choices) - 1:
            session = resume(session)
            live = session.lifecycle.state
            assert live is not None
            grants = [
                g
                for g in feel_no_pain_sources_for_damage(state=live, model_instance_id=mid)
                if g.source_id == swallow_energy.SOURCE
            ]
            assert [g.threshold for g in grants] == ([4] if attached else [])
        pending = choose(session, mid, result_id=f"apply-{i}")
    rows = events(session, "movement_area_damage_resolved")
    assert [row["target_unit_instance_id"] for row in rows] == targets
    assert all(row["targets"] == targets and row["target_index"] == i for i, row in enumerate(rows))
    allocations = events(session, "mortal_wound_model_allocated")
    first = payload_object(rows[0]["application"])
    if attached:
        assert [a["selected_model_id"] for a in allocations] == choices
        saves = first["feel_no_pain_resolutions"]
        assert isinstance(saves, list)
        (save,) = saves
        source = payload_object(payload_object(save)["source"])
        assert source["source_id"] == swallow_energy.SOURCE
        assert source["threshold"] == 4
        rolls = payload_object(save)["rolls"]
        assert isinstance(rolls, list)
        (roll,) = rolls
        raw = payload_object(payload_object(payload_object(roll)["roll_state"])["original_result"])
        assert raw["source"] == "rng"
        assert payload_object(raw["spec"])["actor_id"] == "player-b"
        face = raw["total"]
        assert type(face) is int
        assert face == 3
        assert first["ignored_mortal_wounds"] == 0
        assert payload_object(roll)["successful"] is False
        state_after = session.lifecycle.state
        assert state_after is not None
        alive = physical(state=state_after, component_unit_instance_id=guards)
        assert {m.model_id for m in alive} == set(near + far) - {far[-1]}
        assert allocations[0]["feel_no_pain_sources"] == [source]
        assert allocations[0]["feel_no_pain_decline_allowed"] is False
    else:
        state_after = session.lifecycle.state
        assert state_after is not None
        alive = physical(state=state_after, component_unit_instance_id=guards)
        assert {m.model_id for m in alive} == set(far)
        assert all(caster.range_to(m) > 6 for m in alive)
        assert rows[1]["d6"] == 3
        assert rows[1]["mortal_wounds"] == 1
        assert [a["selected_model_id"] for a in allocations] == [*near, leader.model_id]
        assert all(a["feel_no_pain_sources"] == [] for a in allocations)
        for row in rows:
            application = payload_object(row["application"])
            assert application["ignored_mortal_wounds"] == 0
            assert application["feel_no_pain_resolutions"] == [
                {
                    "source": None,
                    "requested_wounds": 1,
                    "ignored_wounds": 0,
                    "remaining_wounds": 1,
                    "rolls": [],
                }
                for a in allocations
                if a["target_unit_instance_id"] == row["target_unit_instance_id"]
            ]
        assert allocations[-1]["selection_disposition"] == "sole_legal_model"
    assert pending.decision_type == "select_faction_rule_shooting_phase_start_option"
    assert pending.actor_id == "player-b"
    assert [o.option_id for o in pending.options] == [
        "decline",
        f"disrupt:{leader.model_id}:{u['scribes'].unit_instance_id}",
    ]
    # An independent Epitome may still act after suffering a wound. Finish
    # resolving the opposing phase-start choice from the actual checkpoint.
    session = resume(session)
    disruption_id = "40k-app:v1008:chaos-daemons:contorted-epitome:000001647:horrible-fascination"
    assert payload_object(pending.payload)["source_rule_id"] == disruption_id
    before = events(session, "dice_rolled")
    picked = pending.options[0 if attached else 1]
    status = session.submit_option(
        request_id=pending.request_id, option_id=picked.option_id, result_id="response"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    assert events(session, "movement_area_damage_resolved") == rows
    effects = events(session, "shooting_disruption_resolved")
    if attached:
        assert effects == []
        assert events(session, "dice_rolled") == before
    else:
        (effect,) = effects
        assert effect["source_rule_id"] == disruption_id
        assert effect["target_unit_instance_id"] == u["scribes"].unit_instance_id
        assert effect["source_model_instance_id"] == leader.model_id
        die = events(session, "dice_rolled")[len(before)]
        assert die["roll_id"] == effect["roll_id"]
        assert die["values"] == [effect["d6"]]
        assert die["source"] == "rng"
        assert effect["d6"] == 3
        persisted = payload_object(effect["persisting_effect"])
        assert persisted["target_unit_instance_ids"] == [u["scribes"].unit_instance_id]
        assert (
            payload_object(persisted["effect_payload"])["effect_kind"]
            == "attacking_unit_hit_penalty"
        )
        assert payload_object(die["spec"])["actor_id"] == leader.model_id
    assert_replay(session)

    if attached:
        _assert_protection_source(session.lifecycle, disruption_id)


def _assert_protection_source(lifecycle: GameLifecycle, unrelated_source: str) -> None:
    # Change both copies together. Matching the area result to the terminal
    # application alone cannot authenticate the grant on the casualty.
    changed = deepcopy(lifecycle.to_payload())
    events_to_check = {
        "mortal_wound_model_destructions_finalized",
        "movement_area_damage_resolved",
    }
    for event in changed["decisions"]["event_log"]:
        if event["event_type"] not in events_to_check:
            continue
        events_to_check.remove(event["event_type"])
        application = payload_object(payload_object(event["payload"])["application"])
        resolutions = application["feel_no_pain_resolutions"]
        assert isinstance(resolutions, list)
        (resolution,) = resolutions
        protection = payload_object(resolution)
        rolls = protection["rolls"]
        assert isinstance(rolls, list)
        (roll,) = rolls
        for record in (protection, payload_object(roll)):
            source = payload_object(record["source"])
            assert source["source_id"] == swallow_energy.SOURCE
            source["source_id"] = unrelated_source
    assert not events_to_check
    with pytest.raises(
        GameLifecycleError, match="Mortal-wound destruction completion binding drift"
    ):
        GameLifecycle.from_payload(changed)
