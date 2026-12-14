"""December Kairos cost modifiers on opposite sides of a single Epic Challenge."""

import pytest

from tests.epic_challenge_helpers import epic_proposal, epic_request, submit_epic
from tests.factions.chaos_daemons.december import december_definitions
from tests.support.faction_batch01 import anchor, locate, scene, selection
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.faction_content.bundle import COMMAND_POLICY
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierContext
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("accept", [True, False])
def test_kairos_opposing_cost_choice(accept: bool) -> None:
    definitions = december_definitions()
    fixture = scene(
        definitions,
        (selection(definitions, "000001117", "caster"),),
        (selection(definitions, "000001117", "watcher"),),
        phase=BattlePhase.FIGHT,
        active="opponent",
        seed="kairos",
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    locate(fixture, "own:caster", (Pose.at(10, 10),))
    locate(fixture, "foe:watcher", (Pose.at(14.3, 10),))
    fixture.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    anchor(fixture)
    session = fixture.session
    request = epic_request(session, player="owner")
    proposal = epic_proposal(
        request, model_id=fixture.units["own:caster"].own_models[0].model_instance_id
    )
    submit_epic(session, request, proposal)
    decision = begin(session)
    assert decision.decision_type == "select_stratagem_cost_modifier_option", decision
    assert decision.actor_id == "opponent"
    assert len(decision.options) == 2
    choice = next(o for o in decision.options if ("decline" in o.option_id) != accept)
    saved = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    choose(session, choice.option_id, result_id="kairos-cost")
    state = session.lifecycle.state
    assert state is not None
    (use,) = state.stratagem_use_records
    assert use.command_point_cost == int(accept)
    assert state.command_point_total("owner") == 1 - int(accept)
    assert COMMAND_POLICY.tactical_source_rule_id + ":owner" in use.command_point_modifier_ids
    assert len(use.command_point_modifier_ids) == 1 + int(accept)
    context = StratagemCostModifierContext(
        state,
        proposal.catalog_record.definition,
        proposal.context,
        proposal.target_binding,
        proposal.effect_selection,
        1,
    )
    costs = session.lifecycle._require_runtime_content_bundle().stratagem_cost_modifier_registry  # pyright: ignore[reportPrivateUsage]
    assert costs.modified_command_point_cost(context) == 1
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="kairos"))
        .run()
        .reproduced_exactly
    )
