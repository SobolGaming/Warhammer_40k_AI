"""One native Fall Back and one penalty from two v1008 Bane bearers."""

import json
from dataclasses import replace
from typing import cast

from tests.movement_submission_helpers import straight_line_witness_for_unit
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
from tests.support.cavalcade_detachment_fixtures import grant_cp
from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section09_fixtures import finish_hazard_choices
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.battle_shock import BattleShockResult, BattleShockResultPayload
from warhammer40k_core.engine.catalog_desperate_escape import forced_desperate_escape_rule_ids
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.army_rule import (
    unit_within_shadow_of_chaos,
)
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    STRATAGEM_DECISION_TYPE,
    STRATAGEM_TARGET_PROPOSAL_DECISION_TYPE,
    stratagem_decline_payload,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11,
    mfm_2026_12,
)

TARGET = "foe:enemy"
LETTERS = "000001114"


def _decline_paid(
    session: LocalGameSession, request: DecisionRequest, stage: str
) -> DecisionRequest:
    for index in range(4):
        if request.decision_type == STRATAGEM_TARGET_PROPOSAL_DECISION_TYPE:
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                payload=stratagem_decline_payload(),
                result_id=f"{stage}:decline-param:{index}",
            )
        elif request.decision_type == STRATAGEM_DECISION_TYPE:
            status = session.submit_option(
                request_id=request.request_id,
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
                result_id=f"{stage}:decline-finite:{index}",
            )
        else:
            return request
        assert status.status_kind is not LifecycleStatusKind.INVALID, status
        request = begin(session)
    raise AssertionError("Unexpected fourth paid window")


def _position_bearers(count: int, *, x: float, direction: int) -> tuple[Pose, ...]:
    return tuple(
        Pose.at(x + direction * 1.5 * (index % 5), 10.55 - 1.5 * (index // 5))
        for index in range(count)
    )


def test_rule_inventory_is_order_independent_without_deduplicating_source_rows() -> None:
    sources: tuple[dict[str, JsonValue], ...] = (
        {"effect_id": "a", "source_rule_id": "z", "forcing_unit_instance_id": "first"},
        {"effect_id": "b", "source_rule_id": "a", "forcing_unit_instance_id": "other"},
        {"effect_id": "a", "source_rule_id": "z", "forcing_unit_instance_id": "second"},
    )
    assert forced_desperate_escape_rule_ids(sources) == ("a", "z")
    assert forced_desperate_escape_rule_ids(reversed(sources)) == ("a", "z")
    assert tuple(row["forcing_unit_instance_id"] for row in sources) == ("first", "other", "second")


def test_two_bearers_keep_native_sources_but_apply_one_penalty_and_replay() -> None:
    catalog, geometry = mfm_2026_12.roster_catalog("monster-mash")
    # Admit Cavalcade in both test dispositions without changing any rule/effect text.
    fixture_catalog = replace(
        catalog,
        detachments=tuple(
            replace(
                row,
                force_disposition_ids=tuple(
                    dict.fromkeys((*row.force_disposition_ids, "take-and-hold", "purge-the-foe"))
                ),
            )
            if row.detachment_id == "cavalcade-of-chaos"
            else row
            for row in catalog.detachments
        ),
    )
    definitions = Section02Definitions(
        replace(
            chaos_daemons_monster_mash_2026_11.catalog_package(),
            army_catalog=fixture_catalog,
            model_geometries=geometry,
        ),
        0.0,
    )
    battle = scene(
        definitions,
        (selection(definitions, LETTERS, "left"), selection(definitions, LETTERS, "right")),
        (selection(definitions, "000001125", "enemy"),),
        phase=BattlePhase.COMMAND,
        active="opponent",
        seed="v995:inescapable-manifestations",
        rng_seed_label="v995:inescapable-hazard-2",
    )
    left, right = "own:left", "own:right"
    locate(
        battle, left, _position_bearers(len(battle.units[left].own_models), x=29.15, direction=-1)
    )
    locate(
        battle, right, _position_bearers(len(battle.units[right].own_models), x=30.85, direction=1)
    )
    locate(
        battle,
        TARGET,
        tuple(
            Pose.at(30 + index * 2.5, 12.5) for index in range(len(battle.units[TARGET].own_models))
        ),
    )
    assert not unit_within_shadow_of_chaos(
        state=battle.state, player_id="owner", unit_instance_id=TARGET
    )
    grant_cp(battle.state, player_id="owner", amount=1)
    anchor(battle)
    destroy_models_with_recorded_mortal_wounds(
        state=battle.state,
        decisions=battle.session.lifecycle.decision_controller,
        unit_instance_id=TARGET,
        model_instance_ids=battle.units[TARGET].own_model_ids()[1:],
        application_id="inescapable:prior-enemy-casualties",
        destroying_player_id="owner",
    )
    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    pick = _decline_paid(session, begin(session), "command")
    assert pick.decision_type == "select_movement_unit"
    assert pick.actor_id == "opponent"
    state = session.lifecycle.state
    assert state is not None
    assert TARGET in state.battle_shocked_unit_ids
    (shock,) = events(session, "battle_shock_test_resolved")
    outcome = BattleShockResult.from_payload(
        cast(BattleShockResultPayload, shock["battle_shock_result"])
    )
    assert outcome.request.unit_instance_id == TARGET
    assert not outcome.passed
    assert set(
        current_physically_engaged_enemy_rules_unit_ids(state=state, unit_instance_id=TARGET)
    ) == {left, right}

    select = choose(session, TARGET, result_id="bane:select")
    assert select.decision_type == "select_movement_action"
    proposal = _decline_paid(
        session, choose(session, "fall_back:desperate_escape", result_id="bane:fall-back"), "move"
    )
    assert proposal.decision_type == "submit_movement_proposal"
    move = MovementProposalRequest.from_decision_request_payload(proposal.payload)
    context = move.context
    assert context is not None
    sources = cast(list[dict[str, JsonValue]], context["forced_desperate_escape_sources"])
    assert len(sources) == 2
    forcing_units: set[str] = set()
    for row in sources:
        forcing_unit = row["forcing_unit_instance_id"]
        assert isinstance(forcing_unit, str)
        forcing_units.add(forcing_unit)
    assert forcing_units == {left, right}
    assert all(row["ability_id"] == f"{LETTERS}:bane-of-cowards" for row in sources)
    assert context["forced_desperate_escape_source_rule_ids"] == [sources[0]["source_rule_id"]]
    assert (
        sources[0]["desperate_escape_roll_modifiers"]
        == sources[1]["desperate_escape_roll_modifiers"]
    )

    pending = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(pending)
    assert restored.to_persistence_payload() == pending
    assert begin(restored) == proposal
    witness = straight_line_witness_for_unit(
        restored.lifecycle, unit_instance_id=TARGET, dy=5.0, include_midpoint=False
    )
    status = restored.submit_parameterized_payload(
        request_id=proposal.request_id,
        result_id="bane:path",
        payload=validate_json_value(
            MovementProposalPayload(
                proposal_request_id=move.request_id,
                proposal_kind=move.proposal_kind,
                unit_instance_id=TARGET,
                movement_phase_action="fall_back",
                movement_mode="fall_back",
                fall_back_mode="desperate_escape",
                witness=witness,
            ).to_payload()
        ),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    finish_hazard_choices(restored, status)
    (hazard,) = events(restored, "desperate_escape_roll_resolved")
    roll = cast(dict[str, JsonValue], hazard["desperate_escape_roll"])
    assert roll["roll_modifiers"] == sources[0]["desperate_escape_roll_modifiers"]
    (modifier,) = cast(list[dict[str, JsonValue]], roll["roll_modifiers"])
    assert modifier["operand"] == -1
    raw = cast(dict[str, JsonValue], roll["roll_state"])["current_total"]
    assert type(raw) is int
    assert roll["value"] == max(1, raw - 1)
    (completed,) = events(restored, "movement_activation_completed")
    assert completed["unit_instance_id"] == TARGET
    (forced_shock,) = events(restored, "forced_desperate_escape_battle_shock_resolved")
    assert forced_shock["source_rule_ids"] == context["forced_desperate_escape_source_rule_ids"]
    final = json.loads(json.dumps(restored.to_persistence_payload()))
    assert LocalGameSession.from_persistence_payload(final).to_persistence_payload() == final
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="bane-native-double")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()
