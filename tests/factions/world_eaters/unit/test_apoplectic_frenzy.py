"""Native Movement and Charge evidence for the v995 Apoplectic Frenzy card."""

from dataclasses import replace

import pytest
from tests.normal_move_occurrence_helpers import move_witness
from tests.support.faction_batch01 import Scene, anchor, events, locate, request, scene
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import pending
from tests.support.section11_fixtures import begin
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.charge_effects import (
    CHARGE_AFTER_ADVANCE_EFFECT_KIND,
    charge_after_advance_allowed_by_effects,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.effects import EffectExpiration
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.berzerker_warband.stratagems import (  # noqa: E501
    runtime_contribution,
)
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    ProposalKind,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.player_army_list import PlayerArmyList, load_player_army_list
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    StratagemTargetKind,
    StratagemTargetSpec,
    stratagem_window_context_from_request,
)
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

SOLO = "own:khorne-berzerkers-1"
BODYGUARD = "own:khorne-berzerkers-2"
ATTACHED = "attached-unit:own:khorne-berzerkers-2"
LEADER = "own:lord-invocatus"
OTHER = "own:eightbound-1"
NEAR = "foe:eightbound-1"
FAR = "foe:eightbound-2"
OFFER_PREFIX = f"use-stratagem:{source.APOPLECTIC_FRENZY_STRATAGEM_ID}:"


def test_frenzy_source_target_is_the_friendly_khorne_berzerkers_unit() -> None:
    (record,) = tuple(
        record
        for record in runtime_contribution().stratagem_records
        if record.definition.stratagem_id == source.APOPLECTIC_FRENZY_STRATAGEM_ID
    )
    assert record.definition.target_spec == StratagemTargetSpec(
        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
        required_keywords=("KHORNE BERZERKERS",),
        required_faction_keywords=(),
    )


@pytest.fixture(scope="module")
def v995() -> tuple[PlayerArmyList, Section02Definitions]:
    roster = load_player_army_list(ROSTER_PATH)
    package = build_catalog_package(roster, retained_source_rows(roster))
    # The component fixture uses Take and Hold for its first player.
    catalog = replace(
        package.army_catalog,
        detachments=tuple(
            replace(d, force_disposition_ids=(*d.force_disposition_ids, "take-and-hold"))
            if d.detachment_id == source.BERZERKER_WARBAND_ID
            and "take-and-hold" not in d.force_disposition_ids
            else d
            for d in package.army_catalog.detachments
        ),
    )
    return roster, Section02Definitions(replace(package, army_catalog=catalog), 0.0)


def _battle(
    v995: tuple[PlayerArmyList, Section02Definitions],
    *,
    cp: int,
    phase: BattlePhase = BattlePhase.MOVEMENT,
    active: str = "owner",
) -> Scene:
    roster, definitions = v995
    selections = {row.selection.unit_selection_id: row.selection for row in roster.units}
    battle = scene(
        definitions,
        tuple(selections[unit.split(":")[-1]] for unit in (SOLO, BODYGUARD, LEADER, OTHER)),
        (selections["eightbound-1"], selections["eightbound-2"]),
        attachments=tuple(
            declaration
            for declaration in roster.attachment_declarations
            if declaration.source_unit_selection_id == "lord-invocatus"
        ),
        detachment_id_by_faction={source.WORLD_EATERS_FACTION_ID: source.BERZERKER_WARBAND_ID},
        phase=phase,
        active=active,
        seed="apoplectic-frenzy",
    )
    for unit, y in ((BODYGUARD, 10.0), (SOLO, 21.0)):
        locate(
            battle, unit, tuple(Pose.at(10 + 1.5 * (i % 2), y + 1.5 * (i // 2)) for i in range(10))
        )
    locate(battle, LEADER, (Pose.at(7.0, 12.25),))
    locate(battle, OTHER, tuple(Pose.at(39.0, 10 + 1.8 * i) for i in range(3)))
    locate(battle, NEAR, tuple(Pose.at(16.5, 10 + 1.8 * i) for i in range(3)))
    locate(battle, FAR, tuple(Pose.at(45.0, 10 + 1.8 * i) for i in range(3)))
    if cp:
        battle.state.gain_command_points(
            player_id="owner",
            amount=cp,
            source_id="fixture:apoplectic-frenzy",
            source_kind=CommandPointSourceKind.OTHER,
            cap_exempt=True,
        )
    anchor(battle)
    return battle


def _options(offer: DecisionRequest) -> tuple[str, ...]:
    return tuple(
        option.option_id for option in offer.options if option.option_id.startswith(OFFER_PREFIX)
    )


def _choose(session: LocalGameSession, option: str) -> DecisionRequest:
    current = pending(session)
    return request(
        session.submit_option(
            request_id=current.request_id,
            result_id=f"{current.request_id}:frenzy",
            option_id=option,
        )
    )


def _action(session: LocalGameSession, unit: str, action: str) -> DecisionRequest:
    assert pending(session).decision_type == "select_movement_unit"
    assert _choose(session, unit).decision_type == "select_movement_action"
    return _choose(session, action)


def _move(session: LocalGameSession, current: DecisionRequest, unit: str) -> DecisionRequest:
    if current.decision_type == "use_stratagem":
        assert not _options(current)
        current = _choose(session, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    assert current.decision_type == "submit_movement_proposal"
    proposal = MovementProposalRequest.from_decision_request_payload(current.payload)
    assert proposal.unit_instance_id == unit
    assert proposal.movement_phase_action is not None
    assert proposal.context is not None
    mode = proposal.context["movement_mode"]
    assert isinstance(mode, str)
    return request(
        session.submit_parameterized_payload(
            request_id=current.request_id,
            result_id=f"{current.request_id}:frenzy-move",
            payload=validate_json_value(
                MovementProposalPayload(
                    current.request_id,
                    proposal.proposal_kind,
                    unit,
                    proposal.movement_phase_action,
                    move_witness(session, unit, 0.5),
                    movement_mode=mode,
                ).to_payload()
            ),
        )
    )


def _finish_movement(session: LocalGameSession) -> DecisionRequest:
    current = pending(session)
    if current.decision_type == "start_mission_action":
        current = _choose(session, "continue_to_shooting")
    if current.decision_type == "use_stratagem":
        assert not _options(current)
        current = _choose(session, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    assert current.decision_type == "select_shooting_unit"
    return _choose(session, "complete_shooting_phase")


@pytest.mark.integration
def test_frenzy_offers_before_roll_and_decline_preserves_cp(
    v995: tuple[PlayerArmyList, Section02Definitions],
) -> None:
    battle = _battle(v995, cp=2)
    session = battle.session
    begin(session)
    normal = _action(session, ATTACHED, "normal_move")
    assert normal.decision_type == "submit_movement_proposal"
    _move(session, normal, ATTACHED)
    ineligible = _action(session, OTHER, "advance")
    assert not _options(ineligible)
    _move(session, ineligible, OTHER)

    offer = _action(session, SOLO, "advance")
    assert _options(offer) == (f"{OFFER_PREFIX}target:{SOLO}",)
    assert len(events(session, "advance_roll_requested")) == 1
    assert (
        battle.state.advanced_unit_state_for_unit(
            player_id="owner", battle_round=1, unit_instance_id=SOLO
        )
        is None
    )
    following = _choose(session, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    assert not _options(following)
    _move(session, following, SOLO)
    assert battle.state.command_point_total("owner") == 2
    assert not battle.state.stratagem_use_records
    assert not events(session, "generic_stratagem_charge_after_advance_registered")
    assert not charge_after_advance_allowed_by_effects(state=battle.state, unit_instance_id=SOLO)
    charge = _finish_movement(session)
    assert charge.decision_type == "select_charging_unit"
    assert {option.option_id for option in charge.options} == {ATTACHED, "complete_charge_phase"}


@pytest.mark.integration
def test_frenzy_grants_attached_unit_a_legal_charge_until_turn_end(
    v995: tuple[PlayerArmyList, Section02Definitions],
) -> None:
    battle = _battle(v995, cp=3)
    begin(battle.session)
    offer = _action(battle.session, ATTACHED, "advance")
    assert offer.actor_id == "owner"
    assert _options(offer) == (f"{OFFER_PREFIX}target:{ATTACHED}",)
    context = stratagem_window_context_from_request(offer)
    assert context.phase is BattlePhase.MOVEMENT
    assert context.trigger_kind is TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_ADVANCE
    assert context.active_player_id == context.player_id == "owner"
    assert not events(battle.session, "advance_roll_requested")
    checkpoint = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(checkpoint)
    assert session.to_persistence_payload() == checkpoint
    with pytest.raises(DecisionError, match="option"):
        _choose(session, f"{OFFER_PREFIX}target:{SOLO}")
    assert pending(session) == offer

    proposal = _choose(session, _options(offer)[0])
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == 2
    (use,) = state.stratagem_use_records
    assert use.stratagem_id == source.APOPLECTIC_FRENZY_STRATAGEM_ID
    assert use.source_id == source.APOPLECTIC_FRENZY_SOURCE_ID
    assert use.targeted_unit_instance_ids == (ATTACHED,)
    assert use.command_point_cost == 1
    (effect,) = tuple(
        effect
        for effect in state.persisting_effects
        if effect.source_rule_id == use.source_id
        and isinstance(effect.effect_payload, dict)
        and effect.effect_payload.get("effect_kind") == CHARGE_AFTER_ADVANCE_EFFECT_KIND
    )
    assert effect.target_unit_instance_ids == (ATTACHED,)
    assert effect.expiration == EffectExpiration.end_turn(battle_round=1, player_id="owner")
    _move(session, proposal, ATTACHED)
    later = _action(session, SOLO, "advance")
    assert not _options(later)
    _move(session, later, SOLO)
    _action(session, OTHER, "remain_stationary")
    charge = _finish_movement(session)
    assert charge.decision_type == "select_charging_unit"
    assert {option.option_id for option in charge.options} == {
        ATTACHED,
        OTHER,
        "complete_charge_phase",
    }
    assert charge_after_advance_allowed_by_effects(state=state, unit_instance_id=ATTACHED)

    declaration = session.fork()
    targets = _choose(declaration, ATTACHED)
    if targets.decision_type == "use_stratagem":
        assert not _options(targets)
        targets = _choose(declaration, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    assert targets.decision_type == "select_charge_targets"
    (legal_target,) = tuple(
        option for option in targets.options if option.option_id.startswith("charge-targets:")
    )
    assert isinstance(legal_target.payload, dict)
    assert legal_target.payload["target_ids"] == [NEAR]
    move = _choose(declaration, legal_target.option_id)
    assert move.decision_type == "submit_movement_proposal"
    assert (
        MovementProposalRequest.from_decision_request_payload(move.payload).proposal_kind
        is ProposalKind.CHARGE_MOVE
    )
    (selected,) = events(declaration, "charge_targets_selected")
    assert (selected["unit_instance_id"], selected["target_ids"]) == (ATTACHED, [NEAR])

    current = _choose(session, "complete_charge_phase")
    while state.effective_active_player_id() == "owner":
        assert current.decision_type == "select_fight_activation"
        current = _choose(session, "complete_fight_phase")
    assert not charge_after_advance_allowed_by_effects(state=state, unit_instance_id=ATTACHED)
    assert effect not in state.persisting_effects
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="apoplectic-frenzy")
    ).run()
    assert replay.reproduced_exactly, replay


@pytest.mark.integration
def test_frenzy_requires_cp_and_own_movement(
    v995: tuple[PlayerArmyList, Section02Definitions],
) -> None:
    poor = _battle(v995, cp=0)
    begin(poor.session)
    advance = _action(poor.session, ATTACHED, "advance")
    assert advance.decision_type == "submit_movement_proposal"
    assert not poor.state.stratagem_use_records

    shooting = _battle(v995, cp=2, phase=BattlePhase.SHOOTING)
    current = begin(shooting.session)
    assert not _options(current)
    if current.decision_type == "use_stratagem":
        current = _choose(shooting.session, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    assert current.decision_type == "select_shooting_unit"
    assert not shooting.state.stratagem_use_records

    opponent = _battle(v995, cp=2, active="opponent")
    assert begin(opponent.session).actor_id == "opponent"
    advance = _action(opponent.session, NEAR, "advance")
    assert advance.decision_type == "submit_movement_proposal"
    assert opponent.state.command_point_total("owner") == 2
    assert not opponent.state.stratagem_use_records
