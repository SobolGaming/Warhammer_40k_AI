"""September v1.2 Stratagem costs, triggers and turn ownership."""

from collections.abc import Callable
from dataclasses import replace

import pytest

from tests.support.faction_batch01 import anchor, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section11_fixtures import begin
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.cavalcade_of_chaos import (  # noqa: E501
    stratagems as cavalcade,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.daemonic_incursion import (  # noqa: E501
    stratagems as incursion,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.shadow_legion import (  # noqa: E501
    stratagems as shadow,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    StratagemEligibilityContext,
)
from warhammer40k_core.engine.stratagems_generic_metadata import stratagem_turn_unavailable_reason
from warhammer40k_core.engine.timing_windows import TimingTriggerKind as Trigger
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_daemonic_incursion_ir_support_2026_27 import (  # noqa: E501
    DRAUGHT_OF_TERROR_STRATAGEM_ID,
)


@pytest.mark.parametrize(
    ("contribute", "name", "phase", "trigger", "cp", "own_turn_reason", "opponent_turn_reason"),
    [
        pytest.param(
            cavalcade.runtime_contribution,
            "From Beyond the Veil",
            BattlePhase.MOVEMENT,
            Trigger.END_PHASE,
            2,
            None,
            None,
            id="veil",
        ),
        pytest.param(
            incursion.runtime_contribution,
            "Warp Surge",
            BattlePhase.CHARGE,
            Trigger.DURING_PHASE,
            1,
            None,
            "stratagem_requires_own_turn",
            id="warp-surge",
        ),
        pytest.param(
            incursion.runtime_contribution,
            "Draught of Terror",
            BattlePhase.SHOOTING,
            Trigger.DURING_PHASE,
            1,
            None,
            "stratagem_requires_own_turn",
            id="draught-shooting",
        ),
        pytest.param(
            incursion.runtime_contribution,
            "Draught of Terror",
            BattlePhase.FIGHT,
            Trigger.DURING_PHASE,
            1,
            None,
            None,
            id="draught-fight",
        ),
        pytest.param(
            shadow.runtime_contribution,
            "CHANNELLED WRATH",
            BattlePhase.FIGHT,
            Trigger.DURING_PHASE,
            1,
            None,
            None,
            id="channelled-wrath",
        ),
        pytest.param(
            shadow.runtime_contribution,
            "ENCROACHING DARKNESS",
            BattlePhase.SHOOTING,
            Trigger.DURING_PHASE,
            1,
            None,
            "stratagem_requires_own_turn",
            id="encroaching-darkness",
        ),
        pytest.param(
            shadow.runtime_contribution,
            "DEATH DENIED",
            BattlePhase.COMMAND,
            Trigger.START_PHASE,
            1,
            None,
            "stratagem_requires_own_turn",
            id="death-denied",
        ),
        pytest.param(
            shadow.runtime_contribution,
            "BINDING SHADOW",
            BattlePhase.FIGHT,
            Trigger.END_PHASE,
            1,
            "stratagem_requires_opponent_turn",
            None,
            id="binding-shadow",
        ),
    ],
)
def test_detachment_stratagem_cost_and_window(
    contribute: Callable[[], RuntimeContentContribution],
    name: str,
    phase: BattlePhase,
    trigger: Trigger,
    cp: int,
    own_turn_reason: str | None,
    opponent_turn_reason: str | None,
) -> None:
    (definition,) = (
        record.definition
        for record in contribute().stratagem_records
        if record.definition.name == name and record.definition.timing.phase is phase
    )
    assert definition.command_point_cost == cp
    assert definition.timing.trigger_kind is trigger
    for active_player_id, expected in (
        ("owner", own_turn_reason),
        ("opponent", opponent_turn_reason),
    ):
        context = StratagemEligibilityContext(
            game_id="v995-detachment-stratagem",
            player_id="owner",
            battle_round=2,
            phase=phase,
            active_player_id=active_player_id,
            trigger_kind=trigger,
        )
        assert stratagem_turn_unavailable_reason(definition=definition, context=context) == expected


@pytest.mark.parametrize("choice", ["accept", "decline", "invalid"])
def test_draught_of_terror_viewer_submission_and_replay(choice: str) -> None:
    package = chaos_daemons_monster_mash_2026_11.catalog_package()
    catalog = package.army_catalog
    # The small component fixture uses the opposing Purge the Foe deployment side.
    # Only the owner's Stratagem is evaluated in this checkpoint.
    detachments = tuple(
        replace(
            detachment, force_disposition_ids=(*detachment.force_disposition_ids, "purge-the-foe")
        )
        if detachment.detachment_id == "daemonic-incursion"
        else detachment
        for detachment in catalog.detachments
    )
    definitions = Section02Definitions(
        replace(package, army_catalog=replace(catalog, detachments=detachments)), 0
    )
    battle = scene(
        definitions,
        (selection(definitions, "000001125", "flamers"),),
        (selection(definitions, "000001125", "enemy"),),
        phase=BattlePhase.SHOOTING,
        seed="v995-draught-of-terror",
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="v995-draught-of-terror:fixture-cp",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    anchor(battle)
    initial_offer = begin(battle.session)
    assert initial_offer.decision_type == "use_stratagem"
    viewer = ViewerContext.for_player("owner")
    checkpoint = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(checkpoint)
    assert session.to_persistence_payload() == checkpoint
    offer = session.view_for_context(viewer=viewer)["pending_decision"]
    assert offer is not None
    assert offer == battle.session.view_for_context(viewer=viewer)["pending_decision"]
    (use_option,) = (
        option["option_id"]
        for option in offer["options"]
        if option["option_id"].startswith(f"use-stratagem:{DRAUGHT_OF_TERROR_STRATAGEM_ID}:")
    )
    assert "own:flamers" in use_option
    assert "foe:enemy" not in use_option
    state = session.lifecycle.state
    assert state is not None
    if choice == "invalid":
        with pytest.raises(DecisionError, match="option"):
            session.submit_viewer_option(
                viewer=viewer,
                request_id=offer["request_id"],
                option_id=use_option.replace("own:flamers", "foe:enemy"),
                result_id="v995:invalid-target",
            )
        assert session.to_persistence_payload() == checkpoint
        assert state.command_point_total("owner") == 1
    session.submit_viewer_option(
        viewer=viewer,
        request_id=offer["request_id"],
        option_id=use_option if choice == "accept" else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id=f"v995:{choice}:draught",
    )
    uses = tuple(
        use
        for use in state.stratagem_use_records
        if use.stratagem_id == DRAUGHT_OF_TERROR_STRATAGEM_ID
    )
    if choice == "accept":
        (use,) = uses
        assert use.targeted_unit_instance_ids == ("own:flamers",)
        assert state.command_point_total("owner") == 0
    else:
        assert not uses
        assert state.command_point_total("owner") == 1
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id=f"v995-{choice}-draught")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()
