"""Core 21.03, 24.32 and 24.35. Native FLY model with a constructed Walker grant."""

from dataclasses import replace

import pytest

from tests.support.section02_fixtures import Section02Definitions
from tests.support.section03_fixtures import native_state
from tests.support.section03_session import movement_session
from tests.support.section09_fixtures import add_unit, attach_mission, begin, events, propose
from tests.support.section11_fixtures import (
    modifier,
    roll,
    select,
    session_for,
    state_case,
    targets,
    witness,
)
from tests.support.section11_fixtures import (
    propose as charge_proposal,
)
from tests.support.section21_fixtures import LORD, SERPENT
from warhammer40k_core.core.ruleset_descriptor import MovementMode, RulesetDescriptor
from warhammer40k_core.engine.battlefield_state import ModelDisplacementKind
from warhammer40k_core.engine.movement_legality import MovementLegalityContext
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.geometry.pose import Pose


def _walker(unit: UnitInstance) -> UnitInstance:
    (model,) = unit.own_models
    assert "FLY" in model.keywords
    keys = model.keyword_assignment
    return replace(
        unit,
        own_models=(
            replace(
                model,
                keyword_assignment=replace(keys, keywords=(*keys.keywords, "SUPER_HEAVY_WALKER")),
            ),
        ),
    )


@pytest.mark.parametrize("action", ["normal_move", "advance", "fall_back"])
def test_flight_preserves_walker_choice_and_mandatory_roll(
    section21_definitions: Section02Definitions, action: str
) -> None:
    d = section21_definitions
    unit = _walker(d.unit(SERPENT))
    enemy = d.unit(LORD, army_id="enemy", identity="target")
    state = native_state(
        d,
        unit,
        (Pose.at(10, 10),),
        enemy=enemy,
        enemy_poses=(Pose.at(10, 13) if action == "fall_back" else Pose.at(35, 10),),
    )
    attach_mission(state)
    add_unit(state, d.unit(LORD, identity="spare"), (Pose.at(10, 35),))
    session = movement_session(d, state)
    selection = begin(session)
    request = session.submit_option(
        request_id=selection.request_id, result_id="s21:unit", option_id=unit.unit_instance_id
    ).decision_request
    assert request is not None
    options = [
        o
        for o in request.options
        if isinstance(o.payload, dict)
        and o.payload.get("movement_phase_action") == action
        and o.payload.get("movement_mode") == "fly_take_to_skies"
        and (action != "fall_back" or o.payload.get("fall_back_mode") == "ordered_retreat")
    ]
    assert len(options) == 2
    selected = next(o for o in options if o.option_id.endswith(":move_keywords"))
    path = session.submit_option(
        request_id=request.request_id, result_id="s21:mode", option_id=selected.option_id
    ).decision_request
    assert path is not None
    assert not events(session, "unit_move_completed_mortal_wounds_rolled")
    status = propose(
        session, path, unit, (Pose.at(10, 8) if action == "fall_back" else Pose.at(12, 10),)
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    (rolled,) = events(session, "unit_move_completed_mortal_wounds_rolled")
    assert rolled["target_unit_instance_id"] == unit.unit_instance_id
    assert rolled["source_rule_id"] == "gw-11e-core-super-heavy-walker:super-heavy-walker"
    assert "MOBILE" not in unit.own_models[0].keywords


def test_flying_charge_has_no_walker_grant_or_roll(
    section21_definitions: Section02Definitions,
) -> None:
    state, unit, enemy = state_case(
        section21_definitions, datasheet=SERPENT, gap=5, seed="s21-charge"
    )
    unit = _walker(unit)
    state.army_definitions[:] = [
        replace(
            a,
            units=tuple(
                unit if u.unit_instance_id == unit.unit_instance_id else u for u in a.units
            ),
        )
        for a in state.army_definitions
    ]
    modifier(state, unit.unit_instance_id, 12)
    session = session_for(section21_definitions, state)
    request = select(session, unit, skies=True)
    assert request.decision_type == "select_charge_targets"
    assert roll(session).movement_budget.maximum_distance_inches == 10
    ids = (enemy.unit_instance_id,)
    targets(session, ids)
    status = charge_proposal(
        session, unit.unit_instance_id, ids, witness(state, unit.unit_instance_id, 5)
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    assert not events(session, "unit_move_completed_mortal_wounds_rolled")
    assert not any(
        isinstance(r.result.payload, dict) and "move_keyword_choice" in r.result.payload
        for r in session.lifecycle.decision_controller.records
    )
    assert events(session, "move_rule_candidates_observed")


@pytest.mark.parametrize(
    ("mode", "kind", "flight", "height"),
    [
        (MovementMode.FLY_TAKE_TO_SKIES, ModelDisplacementKind.NORMAL_MOVE, False, 4),
        (MovementMode.NORMAL, ModelDisplacementKind.TRIGGERED_MOVE, True, 4),
        (MovementMode.CHARGE, ModelDisplacementKind.CHARGE_MOVE, True, None),
        (MovementMode.PILE_IN, ModelDisplacementKind.PILE_IN, False, None),
        (MovementMode.CONSOLIDATE, ModelDisplacementKind.CONSOLIDATE, False, None),
        (MovementMode.NORMAL, ModelDisplacementKind.SURGE_MOVE, False, None),
        (MovementMode.NORMAL, ModelDisplacementKind.SCOUT_MOVE, False, None),
    ],
)
def test_walker_terrain_permission_requires_eligible_move(
    mode: MovementMode, kind: ModelDisplacementKind, flight: bool, height: int | None
) -> None:
    context = MovementLegalityContext.from_keywords(
        keywords=("VEHICLE", "FLY", "SUPER_HEAVY_WALKER"),
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh(),
        movement_mode=mode,
        movement_phase_action=None,
        displacement_kind=kind,
        take_to_the_skies=flight,
    )
    assert context.capabilities.horizontal_terrain_transit_height_inches == height
