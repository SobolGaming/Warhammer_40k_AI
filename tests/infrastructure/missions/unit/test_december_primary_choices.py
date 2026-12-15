"""Use the actual choice producers, past and current, and validate their persisted evidence."""

from dataclasses import replace

import pytest

from tests.phase17n_primary_mission_helpers import (
    phase17n_consecrate_pending_fixture,
    phase17n_locate_pending_fixture,
    phase17n_punishment_pending_fixture,
)
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.mission_action_policies import (
    primary_mission_choice_rule_for_id,
    primary_rule_pack,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.primary_mission_choice_payloads import PrimaryMissionChoiceData
from warhammer40k_core.engine.primary_mission_choices import (
    CONSECRATE_CHOICE_RULE_ID,
    LOCATE_AND_DENY_CHOICE_RULE_ID,
    PUNISHMENT_CHOICE_RULE_ID,
    apply_primary_mission_choice,
    locate_and_deny_start_battle_binding,
)
from warhammer40k_core.engine.primary_mission_state_validation import (
    validate_primary_mission_progress_state,
)
from warhammer40k_core.rules.mission_pack_import import (
    stage4_pickup_mission_packs,
    warhammer_event_companion_2026_07_mission_pack,
)


@pytest.mark.parametrize(
    "rule", [PUNISHMENT_CHOICE_RULE_ID, CONSECRATE_CHOICE_RULE_ID, LOCATE_AND_DENY_CHOICE_RULE_ID]
)
def test_reviewed_primary_choice_sources(rule: str) -> None:
    july = warhammer_event_companion_2026_07_mission_pack()
    december = current_tournament_mission_pack()
    original = primary_mission_choice_rule_for_id(rule)
    for pack in (july, december, *stage4_pickup_mission_packs()):
        expected = december.source_id if pack is december else july.source_id
        assert primary_mission_choice_rule_for_id(rule, pack=pack) == replace(
            original, source_package_id=expected, source_id=f"{expected}:primary-choice-rule:{rule}"
        )
    with pytest.raises(GameLifecycleError, match="no registered"):
        primary_mission_choice_rule_for_id(rule, pack=replace(december))


@pytest.mark.parametrize(
    "rule", [PUNISHMENT_CHOICE_RULE_ID, CONSECRATE_CHOICE_RULE_ID, LOCATE_AND_DENY_CHOICE_RULE_ID]
)
@pytest.mark.parametrize("december", [True, False])
def test_choice_result_authenticates_only_the_assigned_release(rule: str, december: bool) -> None:
    july = warhammer_event_companion_2026_07_mission_pack()
    current = current_tournament_mission_pack()
    pack, other = (current, july) if december else (july, current)
    if rule == PUNISHMENT_CHOICE_RULE_ID:
        state, decisions, request = phase17n_punishment_pending_fixture(mission_pack=pack)
    elif rule == CONSECRATE_CHOICE_RULE_ID:
        state, decisions, request = phase17n_consecrate_pending_fixture(mission_pack=pack)
        (designation,) = state.primary_mission_progress_state.consecration_designations
        assert (
            designation.source_rule_id
            == f"{pack.source_id}:primary-state-rule:{designation.source_descriptor_id}"
        )
    else:
        state, decisions, request = phase17n_locate_pending_fixture(mission_pack=pack)
        assert (
            locate_and_deny_start_battle_binding(state.mission_setup).source_id
            == f"{pack.source_id}:primary-choice-rule:{rule}"
        )
    setup = state.mission_setup
    assert setup is not None
    with pytest.raises(GameLifecycleError, match="source identity drifted"):
        primary_rule_pack(replace(setup, source_version=other.source_version))
    choice = PrimaryMissionChoiceData.from_payload(request.payload)
    assert choice.source_rule_id == f"{pack.source_id}:primary-choice-rule:{rule}"
    option = next(
        o
        for o in request.options
        if PrimaryMissionChoiceData.from_payload(o.payload).selected_target_ids
    )
    result = DecisionResult.for_request(
        request=request,
        result_id=f"{request.request_id}:result",
        selected_option_id=option.option_id,
    )
    decisions.submit_result(result)
    assert apply_primary_mission_choice(
        state=state, decisions=decisions, request=request, result=result
    )
    progress = validate_primary_mission_progress_state(
        state, event_records=decisions.event_log.records, decision_records=decisions.records
    )
    if rule == PUNISHMENT_CHOICE_RULE_ID:
        (selection,) = progress.condemned_selections
        assert selection.source_rule_id == choice.source_rule_id
    else:
        assert progress.markers
        assert all(m.source_rule_id == choice.source_rule_id for m in progress.markers)
    state.mission_setup = replace(
        setup,
        mission_pack_id=other.mission_pack_id,
        source_id=other.source_id,
        source_version=other.source_version,
    )
    with pytest.raises(GameLifecycleError, match="source"):
        validate_primary_mission_progress_state(state)


def test_chapter_approved_without_companion_choices_has_no_active_rule() -> None:
    from tests.phase11c_command_phase_helpers import battle_state
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.primary_mission_choices import (
        locate_and_deny_setup_choice_request,
        pending_consecration_designations,
        punishment_timing_candidates,
    )
    from warhammer40k_core.rules.mission_pack_import import chapter_approved_2026_27_mission_pack

    state = battle_state()
    setup = state.mission_setup
    assert setup is not None
    pack = chapter_approved_2026_27_mission_pack()
    assert primary_rule_pack(setup) is pack
    decisions = DecisionController()
    assert locate_and_deny_setup_choice_request(state=state, decisions=decisions) is None
    assert punishment_timing_candidates(state=state, decisions=decisions) == ()
    assert pending_consecration_designations(state=state) == ()
    assert not decisions.event_log.records
    with pytest.raises(GameLifecycleError, match="no registered"):
        primary_mission_choice_rule_for_id(PUNISHMENT_CHOICE_RULE_ID, pack=pack)
