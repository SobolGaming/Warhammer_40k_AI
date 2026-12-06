"""Native two-round progression with two separate October MFM detachments."""

from time import monotonic

from tests.factions.emperors_children.court_spectacle_v995 import (
    phase_progression_evidence,
    submit_standard_smoke_decision,
)
from tests.factions.emperors_children.mercurial_coterie_v995 import (
    COTERIE,
    MERCURIAL,
    mercurial_coterie_config,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.battle_round_hooks import (
    SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE,
)
from warhammer40k_core.engine.phase import GameLifecycleStage, LifecycleStatusKind


def test_mercurial_and_coterie_play_two_rounds_on_official_layout() -> None:
    session = LocalGameSession()
    session.start(mercurial_coterie_config())

    deadline = monotonic() + 300
    for _ in range(800):
        assert monotonic() < deadline, "Two-round smoke exceeded 300 seconds."
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round == 3:
            break

        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        assert status.decision_request is not None
        request = status.decision_request
        if request.decision_type == SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE:
            result = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"coterie-pledge:{request.request_id}",
                payload={"submission_kind": request.decision_type, "quantity": 1},
            )
        else:
            result = submit_standard_smoke_decision(session, status, request)
        assert result.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }, result.to_payload()
    else:
        raise AssertionError("Two-round smoke exceeded its decision budget.")

    phase_progression_evidence(session, rounds=2)
    assert tuple(army.detachment_selection.detachment_ids for army in state.army_definitions) == (
        (MERCURIAL,),
        (COTERIE,),
    )
    assert all(len(army.units) == 13 for army in state.army_definitions)
