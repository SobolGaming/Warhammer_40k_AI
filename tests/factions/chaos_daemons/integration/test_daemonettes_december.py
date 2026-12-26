"""Daemonettes and Pink Horror bearer bonuses from the December v1008 profiles."""

import pytest

from tests.factions.chaos_daemons.december import december_definitions
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section11_fixtures import begin, choose, roll
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike, unit_has_fights_first
from warhammer40k_core.geometry.pose import Pose

SHEET = "000001142"
PINK = "000002584"
ICON = "daemonic-icon"
INSTRUMENT = "instrument-of-chaos"
UNIT = "own:daemons"


def _session(
    phase: BattlePhase, *, lost: str | None = None, sheet: str = SHEET
) -> LocalGameSession:
    d = december_definitions()
    battle = scene(
        d,
        (
            selection(d, sheet, "daemons", equipment=(ICON, INSTRUMENT)),
            selection(d, "000002582", "spare"),
        ),
        (selection(d, "000001117", "target"),),
        phase=phase,
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    unit = battle.units[UNIT]
    assert unit_has_deep_strike(unit)
    assert unit_has_fights_first(unit) is (sheet == SHEET)
    assert not unit_has_fights_first(battle.units["foe:target"])
    assert len(unit.own_models) == 10
    bearers: dict[str, str] = {}
    for suffix in (ICON, INSTRUMENT):
        (model,) = (m for m in unit.own_models if f"{sheet}:{suffix}" in m.wargear_ids)
        assert model.model_profile_id == (
            SHEET + ":daemonettes" if sheet == SHEET else PINK + ":pink-horror"
        )
        bearers[suffix] = model.model_instance_id
    assert bearers[ICON] != bearers[INSTRUMENT]
    weapons = (
        {SHEET + ":slashing-claws"}
        if sheet == SHEET
        else {PINK + ":pink-claws", PINK + ":coruscating-pink-flames"}
    )
    assert all(weapons.issubset(m.wargear_ids) for m in unit.own_models)
    spacing = 1.1 if sheet == SHEET else 1.4
    locate(
        battle, UNIT, tuple(Pose.at(10 + i % 2 * spacing, 10 + i // 2 * spacing) for i in range(10))
    )
    locate(battle, "own:spare", (Pose.at(38, 29),))
    locate(battle, "foe:target", (Pose.at(13 if phase == BattlePhase.FIGHT else 17, 10),))
    anchor(battle)
    if lost is not None:
        # Both branches have four survivors. Only the identity of the lost bearer changes.
        ordinary = tuple(
            m.model_instance_id
            for m in unit.own_models
            if m.model_instance_id not in bearers.values()
        )
        destroy_models_with_recorded_mortal_wounds(
            state=battle.state,
            decisions=battle.session.lifecycle.decision_controller,
            unit_instance_id=UNIT,
            model_instance_ids=(*ordinary[-5:], bearers[lost]),
            application_id="gear",
            destroying_player_id="opponent",
        )
    return session_from_casualty_checkpoint(battle.session.lifecycle)


def _resume(session: LocalGameSession) -> LocalGameSession:
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    return restored


@pytest.mark.parametrize("sheet", [SHEET, PINK], ids=["daemonettes", "pink"])
@pytest.mark.parametrize("lost", [ICON, INSTRUMENT])
@pytest.mark.parametrize("phase", [BattlePhase.COMMAND, BattlePhase.CHARGE])
def test_only_the_surviving_bearer_grants_its_bonus(
    phase: BattlePhase, lost: str, sheet: str
) -> None:
    session = _session(phase, lost=lost, sheet=sheet)
    pending = begin(session)
    assert pending.actor_id == "owner"
    session = _resume(session)
    if phase == BattlePhase.COMMAND:
        assert pending.decision_type == "submit_stratagem_target_proposal"
        status = session.submit_parameterized_payload(
            request_id=pending.request_id,
            payload=stratagem_decline_payload(),
            result_id="decline-bravery",
        )
        assert status.status_kind != LifecycleStatusKind.INVALID, status
        (event,) = events(session, "battle_shock_test_resolved")
        result = event["battle_shock_result"]
        assert isinstance(result, dict)
        assert result["leadership_target"] == (7 if lost == ICON else 6)
    else:
        assert pending.decision_type == "select_charging_unit"
        choose(session, UNIT, result_id="charge")
        charge = roll(session)
        unmodified = charge.request.resolve_roll(charge.roll_state).unmodified.value
        assert charge.value == unmodified + int(lost != INSTRUMENT)
        assert len(charge.request.roll_modifiers) == int(lost != INSTRUMENT)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="bearer"))
        .run()
        .reproduced_exactly
    )


def test_horrifying_beauty_precedes_native_fights_first_activation() -> None:
    session = _session(BattlePhase.FIGHT)
    request = begin(session)
    (event,) = events(session, "battle_shock_test_resolved")
    assert event["target_unit_instance_id"] == "foe:target"
    assert f"{SHEET}:horrifying-beauty" in str(event["batch_id"])
    assert request.actor_id == "owner"
    proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert proposal.proposal_kind == ProposalKind.PILE_IN
    assert proposal.unit_instance_id == UNIT
    assert (
        ReplayRunner.from_payload(_resume(session).replay_artifact(artifact_id="beauty"))
        .run()
        .reproduced_exactly
    )
