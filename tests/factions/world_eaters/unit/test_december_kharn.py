"""Berzerker Frenzy in the attached December Vehicle Zerkers formation."""

from dataclasses import replace

import pytest
from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture
from tests.factions.world_eaters.unit.berzerkers_v995_roster_source_scenarios import (
    place_rule_test_unit,
)
from tests.factions.world_eaters.vehicle_zerkers import config_for_vehicles
from tests.factions.world_eaters.world_eaters_helpers import _runtime_content_bundle
from tests.shared.category_migration.return_on_death import _placement_result

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage
from warhammer40k_core.engine.return_on_death import (
    RETURN_ON_DEATH_FAILED_ROLL_EVENT_TYPE,
    RETURN_ON_DEATH_ROLL_RESOLVED_EVENT_TYPE,
    SUBMIT_RETURN_ON_DEATH_PLACEMENT_DECISION_TYPE,
    apply_return_on_death_placement_decision,
    invalid_return_on_death_placement_status,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import TurnEndRequestContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

SOURCE = "faction-app:world-eaters:datasheet:kharn-the-betrayer"
FRENZY = "000002622:berzerker-frenzy"
LEADER = "vehicles-a:kharn-the-betrayer"
GUARD = "vehicles-a:khorne-berzerkers-1"


@pytest.mark.parametrize(("seed", "roll"), [("10", 1), ("01", 2)])
def test_attached_kharn_first_destruction_only(seed: str, roll: int) -> None:
    config = replace(config_for_vehicles(), private_rng_seed=seed * 32)
    assert config.army_catalog is not None
    (card,) = (o for o in mfm_2026_12.source_audit().observations if o.source_id == SOURCE)
    assert card.app_version == "1008"
    sheet = config.army_catalog.datasheet_by_id("000002622")
    (ability,) = (a for a in sheet.abilities if a.ability_id == FRENZY)
    assert ability.source_id == SOURCE
    assert ability.effect_description == (
        "The first time this model is destroyed, at the end of the phase, roll one D6: on a 2+, "
        "set this model back up on the battlefield as close as possible to where it was "
        "destroyed and not within Engagement Range of one or more enemy units, with 3 wounds "
        "remaining."
    )
    assert ability.effect_description in card.operative_text

    session = LocalGameSession()
    session.start(config)
    assert session.advance_until_decision_or_terminal().decision_request is not None
    state = session.lifecycle.state
    assert state is not None
    runtime = _runtime_content_bundle(session.lifecycle)
    # Keep the submitted attachment and both mustered armies. Isolate the
    # phase-end rule from attacks with the rule-destruction fixture.
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    state.active_player_id = "player-b"
    assert any(
        record.bodyguard_unit_instance_id == GUARD and record.leader_unit_instance_ids == (LEADER,)
        for record in state.starting_attached_unit_records
    )
    place_rule_test_unit(state, unit_id=LEADER, positions=((38.1, 50),))
    place_rule_test_unit(
        state,
        unit_id=GUARD,
        positions=tuple((38.1 + 1.6 * (i % 4), 50 + 1.6 * (i // 4)) for i in range(1, 11)),
    )
    assert state.battlefield_state is not None
    original = state.battlefield_state.unit_placement_by_id(LEADER)
    (model,) = original.model_placements
    decisions = DecisionController()
    context = TurnEndRequestContext(
        state=state,
        decisions=decisions,
        completed_phase=BattlePhase.SHOOTING,
        trigger_kind=TimingTriggerKind.END_PHASE,
        ruleset_descriptor=config.ruleset_descriptor,
        army_catalog=config.army_catalog,
        runtime_modifier_registry=runtime.runtime_modifier_registry,
    )
    registry = runtime.turn_end_hook_registry

    def destroy(model_id: str) -> None:
        destroy_rule_model_for_fixture(
            state=state,
            decisions=decisions,
            model_id=model_id,
            destroying_player_id="player-b",
            source_unit_id=None,
            source_model_id=None,
        )

    destroy(state.army_definitions[0].source_unit_by_id(GUARD).own_models[-1].model_instance_id)
    assert registry.candidates_for(context) == ()
    destroy(model.model_instance_id)
    (candidate,) = registry.candidates_for(context)
    assert candidate.participant.source_rule_id == SOURCE
    assert candidate.participant.player_id == "player-a"
    assert not state.pending_return_on_death
    # Reconstruct the actual destruction prefix, including its RNG history.
    restored = GameState.from_payload(state.to_payload())
    rebuilt = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(restored.army_definitions)
    )
    resumed = replace(
        context,
        state=restored,
        decisions=DecisionController.from_payload(decisions.to_payload()),
        runtime_modifier_registry=rebuilt.runtime_modifier_registry,
    )
    request = registry.next_request_for(context)
    assert rebuilt.turn_end_hook_registry.next_request_for(resumed) == request
    assert resumed.decisions.to_payload() == decisions.to_payload()
    assert restored.to_payload() == state.to_payload()
    (pending,) = state.pending_return_on_death
    assert pending.source_ability_id == FRENZY
    assert pending.destroyed_unit_instance_id == LEADER
    assert pending.destroyed_model_instance_id == model.model_instance_id
    assert pending.trigger_phase == "shooting"
    assert pending.success_threshold == 2
    assert pending.wounds_remaining == 3
    (outcome,) = (
        e.payload
        for e in decisions.event_log.records
        if e.event_type == RETURN_ON_DEATH_ROLL_RESOLVED_EVENT_TYPE
    )
    assert isinstance(outcome, dict)
    rolled = outcome["roll_state"]
    assert isinstance(rolled, dict)
    assert rolled["current_total"] == roll
    assert outcome["success"] is (roll >= 2)
    if roll == 1:
        assert request is None
        assert pending.resolved
        assert any(
            e.event_type == RETURN_ON_DEATH_FAILED_ROLL_EVENT_TYPE
            for e in decisions.event_log.records
        )
    else:
        assert isinstance(request, DecisionRequest)
        assert request.decision_type == SUBMIT_RETURN_ON_DEATH_PLACEMENT_DECISION_TYPE
        assert not pending.resolved
        decisions.request_decision(request)
        displaced = replace(original, model_placements=(replace(model, pose=Pose.at(36, 50)),))
        assert (
            invalid_return_on_death_placement_status(
                state=state,
                request=request,
                result=_placement_result(request=request, placement=displaced),
                ruleset_descriptor=config.ruleset_descriptor,
            )
            is not None
        )
        result = _placement_result(request=request, placement=original)
        decisions.submit_result(result)
        resolved = apply_return_on_death_placement_decision(
            state=state,
            decisions=decisions,
            request=request,
            result=result,
            ruleset_descriptor=config.ruleset_descriptor,
        )
        assert resolved.resolved
        assert state.battlefield_state.unit_placement_by_id(LEADER) == original
        assert state.army_definitions[0].source_unit_by_id(LEADER).own_models[0].current_wounds == 3
        state.battle_round = 2
        destroy(model.model_instance_id)
    assert not state.army_definitions[0].source_unit_by_id(LEADER).own_models[0].is_alive
    assert registry.candidates_for(context) == ()
    restored = GameState.from_payload(state.to_payload())
    assert restored.to_payload() == state.to_payload()
    assert [p.consumed_key() for p in restored.pending_return_on_death if p.resolved] == [
        pending.consumed_key()
    ]
    after = replace(
        context, state=restored, decisions=DecisionController.from_payload(decisions.to_payload())
    )
    assert registry.candidates_for(after) == ()
