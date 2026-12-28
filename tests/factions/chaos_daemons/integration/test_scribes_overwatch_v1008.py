"""Only a legally reachable Lone Operative needs a visibility query for Overwatch."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import formation_scene, formation_session
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
from tests.fire_overwatch_helpers import decline_overwatch
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    sorcerous_syphon,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.lone_operative import lone_operative_profile_for_rules_unit
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stratagems import StratagemTargetBinding, StratagemTargetKind
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.physical_visibility import resolve_physical_visibility
from warhammer40k_core.geometry.pose import Pose


def _opposing_warlords() -> GameConfig:
    cfg = epitome_daemonettes_config(attached=False)
    ours, theirs = cfg.army_muster_requests
    assert ours.warlord_selection is not None
    assert cfg.army_catalog is not None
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

    cost = calculate_mfm_army_points(catalog=cfg.army_catalog, request=bare)
    priced = replace(
        bare,
        unit_points=cost.roster_unit_point_values(),
        points_source_package_id=ours.points_source_package_id,
    )
    return replace(cfg, army_muster_requests=(priced, theirs))


@pytest.mark.parametrize("gap", [12.0, 12.01])
def test_overwatch_lone_operative_at_flying_base_boundary(gap: float) -> None:
    life, u = formation_scene(
        config=_opposing_warlords(),
        origins={
            "belakor": Pose.at(40.5, 55),
            "scribes": Pose.at(40.5 - (100 + 60) / 50.8 - gap, 55),
        },
        battle_phase=BattlePhase.COMMAND,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    source = u["belakor"].unit_instance_id
    target = u["scribes"].unit_instance_id
    (shooter,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=source)
    (caster,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=target)
    assert caster.rules_distance_subjects() == (caster,)
    assert abs(shooter.range_to(caster) - gap) <= 1e-10
    profile = lone_operative_profile_for_rules_unit(
        rules_unit_view_by_id(state=state, unit_instance_id=target)
    )
    assert profile is not None
    assert profile.source_id == "40k-app:v1008:chaos-daemons:the-blue-scribes:lone-operative"
    assert profile.range_inches == 12
    session = formation_session(life)
    q = begin(session)
    assert q.decision_type == "resolve_sequencing_order"
    (commander,) = [
        o.option_id for o in q.options if ":belakor:strategic-commander:" in o.option_id
    ]
    q = choose(session, commander, result_id="commander")
    assert q.decision_type == "select_faction_rule_battle_round_option"
    (aura,) = [o.option_id for o in q.options if o.label == "Wreathed in Shadows (Aura, Psychic)"]
    q = choose(session, aura, result_id="shadows")
    assert q.decision_type == "select_movement_unit"
    assert state.command_point_total("player-b") == 2
    action = choose(session, target, result_id="unit-0")
    assert action.decision_type == "select_movement_action"
    request = choose(session, "remain_stationary", result_id="stay-0")
    assert request.decision_type == "submit_stratagem_target_proposal"
    assert request.actor_id == "player-b"
    offer = payload_object(payload_object(request.payload)["proposal_request"])
    assert (
        payload_object(payload_object(offer["catalog_record"])["definition"])["handler_id"]
        == "core:fire-overwatch"
    )
    proposal = {
        key: offer[key]
        for key in ("proposal_kind", "context", "catalog_record", "effect_selection")
    }
    proposal["target_binding"] = validate_json_value(
        StratagemTargetBinding(
            target_kind=StratagemTargetKind.FRIENDLY_UNIT,
            target_player_id="player-b",
            target_unit_instance_id=source,
        ).to_payload()
    )
    session = resume(session)
    checkpoint = session.to_persistence_payload()
    cache = resolve_physical_visibility.cache_info()
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="overwatch",
        payload=validate_json_value({"proposal": proposal}),
    )
    after = session.lifecycle.state
    assert after is not None
    if gap > 12:
        assert status.status_kind is LifecycleStatusKind.INVALID
        assert status.payload == {"invalid_reason": "fire_overwatch_no_legal_shooting_declaration"}
        assert resolve_physical_visibility.cache_info() == cache
        assert session.to_persistence_payload() == checkpoint
        assert after.command_point_total("player-b") == 2
        assert decline_overwatch(session, request).status_kind is not LifecycleStatusKind.INVALID
    else:
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        assert after.command_point_total("player-b") == 1
        pending = begin(session)
        if pending.decision_type == "select_shooting_unit_grant":
            pending = choose(session, "decline_shooting_unit_grant", result_id="decline-grant")
        assert pending.decision_type == "submit_shooting_declaration"
        candidates = payload_object(payload_object(pending.payload)["proposal_request"])[
            "target_candidates"
        ]
        assert isinstance(candidates, list)
        legal = [payload_object(c) for c in candidates if payload_object(c)["is_legal"]]
        assert legal
        assert all(c["target_unit_instance_id"] == target for c in legal)
        assert all(c["shooting_types"] == ["snap"] for c in legal)
    assert_replay(session)
