"""Both ordinary Butchers squads declare Deep Strike and arrive through public choices."""

from dataclasses import replace

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import SETUP, assert_exact_replay
from tests.psychic_modifier_helpers import pending_request
from tests.support.faction_batch01 import events

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import WarlordSelection
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    ModelPlacement,
    UnitPlacement,
)
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.list_validation import DetachmentSelection, UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.movement_proposals import (
    PLACEMENT_PROPOSAL_DECISION_TYPE,
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.reserves import ReserveKind, ReserveOrigin, ReserveStatus
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_butchers_v1008 as source,
)

A = "player-a"
B = "player-b"

FRONT = "army-alpha:terminators"

UID = "000002629"
DET = "butchers-of-khorne"


def configuration() -> GameConfig:
    cat, geo = prices.roster_catalog("berzerkers", detachment_id=DET)
    page, _ = source.source_audit().observations
    assert page.app_version == "1008"
    assert page.source_id == source.SHEET
    assert "CORE ABILITIES\nDEEP STRIKE\nFACTION ABILITIES" in page.operative_text
    base = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    units = {u.selection.unit_selection_id: u for u in base.units}
    lord = units["angron"]
    front = PlayerArmyListUnit(
        UnitMusterSelection(
            "terminators",
            UID,
            (
                ModelProfileSelection(UID + ":terminator-champion", 1),
                ModelProfileSelection(UID + ":chaos-terminators", 4),
            ),
        ),
        175,
    )
    a = replace(
        base,
        army_list_id="avalanche-ordinary-a",
        units=(lord, front),
        declared_total_points=525,
        detachment_selection=DetachmentSelection("world-eaters", (DET,)),
        force_disposition_id="take-and-hold",
        enhancement_assignments=(),
        attachment_declarations=(),
        dedicated_transport_manifests=(),
        provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
    )
    other = replace(lord, selection=replace(lord.selection, unit_selection_id="other"))
    b = replace(
        a,
        army_list_id="arrival-ordinary-b",
        units=(other, front),
        warlord_selection=WarlordSelection(
            other.selection.model_profile_selections[0].model_profile_id,
            1,
            "other",
            "ordinary-avalanche:warlord",
        ),
    )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=cat, army_list=roster, army_id=aid, player_id=pid
        )
        for roster, aid, pid in ((a, "army-alpha", A), (b, "army-beta", B))
    )
    layout = "take-and-hold-vs-take-and-hold-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id="player-a",
        defender_player_id="player-b",
        attacker_force_disposition_id="take-and-hold",
        defender_force_disposition_id="take-and-hold",
    )
    # Retain the declaration fixture's Take and Hold zones and open board.
    mission = replace(
        mission,
        battlefield_layout_id=None,
        terrain_layout_id="butchers-open",
        deployment_map_id="butchers-open",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    return GameConfig(
        game_id="butchers-deep-strike",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        mission_setup=mission,
        army_catalog=cat,
        model_geometries=geo,
        army_muster_requests=requests,
        player_ids=("player-a", "player-b"),
        turn_order=(B, A),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
    )


def state_of(game: LocalGameSession) -> GameState:
    state = game.lifecycle.state
    assert state is not None
    return state


SQUAD = {A: FRONT, B: "army-beta:terminators"}


def pose(_index: int, player: str, _model: str) -> Pose:
    return Pose.at(5, 55) if player == A else Pose.at(39, 5)


def arrival(g: LocalGameSession, q: DecisionRequest, error: str | None = None) -> None:
    req = MovementProposalRequest.from_decision_request_payload(q.payload)
    actor = q.actor_id
    assert actor is not None
    uid = SQUAD[actor]
    army = uid.split(":")[0]
    assert req.unit_instance_id == uid
    assert BattlefieldPlacementKind.DEEP_STRIKE in req.placement_kinds
    assert req.context is not None
    assert req.context["component_unit_instance_ids"] == [uid]
    ids = req.context["model_instance_ids"]
    assert isinstance(ids, list)
    owner = state_of(g).army_definition_for_player(actor)
    assert owner is not None
    assert len(ids) == 5
    assert set(ids) == {m.model_instance_id for m in owner.unit_by_id(uid).own_models}
    x, y = (9, 33) if actor == A else (35, 27)
    if error == "reserve_enemy_distance":
        x, y = (39, 10) if actor == A else (5, 50)
    models = tuple(
        ModelPlacement(
            army,
            actor,
            uid,
            m,
            Pose.at(x + 2 * (i % 2), y + (1 if actor == A else -1) * 2 * (i // 2)),
        )
        for i, m in enumerate(ids)
        if isinstance(m, str)
    )
    assert len(models) == 5
    attempted = UnitPlacement(army, actor, uid, models)
    payload = PlacementProposalPayload(
        proposal_request_id=req.request_id,
        proposal_kind=req.proposal_kind,
        unit_instance_id=uid,
        placement_kind=BattlefieldPlacementKind.DEEP_STRIKE,
        attempted_placement=attempted,
    )
    prior = state_of(g).reserve_state_for_unit(uid)
    assert prior is not None
    assert prior.status is ReserveStatus.IN_RESERVES
    assert prior.reserve_origin is ReserveOrigin.DECLARE_BATTLE_FORMATIONS
    assert prior.reserve_kind is ReserveKind.DEEP_STRIKE
    assert prior.player_id == actor
    before = prior.to_payload()
    board = state_of(g).battlefield_state
    assert board is not None
    positions = board.to_payload()
    n = len(events(g, "reinforcement_unit_arrived"))
    result_id = q.request_id + ":place"
    r = g.submit_parameterized_payload(
        request_id=q.request_id,
        result_id=result_id,
        payload=validate_json_value(payload.to_payload()),
    )
    s = state_of(g)
    reserve = s.reserve_state_for_unit(uid)
    assert reserve is not None
    assert s.battlefield_state is not None
    if error:
        assert r.status_kind is LifecycleStatusKind.INVALID, r
        assert isinstance(r.payload, dict)
        violations = r.payload["violations"]
        assert isinstance(violations, list)
        codes: set[str] = set()
        for violation in violations:
            assert isinstance(violation, dict)
            code = violation["violation_code"]
            assert isinstance(code, str)
            codes.add(code)
        assert codes == {error}
        assert s.battlefield_state.to_payload() == positions
        assert reserve.to_payload() == before
        assert len(events(g, "reinforcement_unit_arrived")) == n
        return
    assert r.status_kind is not LifecycleStatusKind.INVALID, r
    assert reserve.status is ReserveStatus.ARRIVED
    assert reserve.arrived_battle_round == 2
    assert s.battlefield_state.unit_placement_by_id(uid) == attempted
    log = events(g, "reinforcement_unit_arrived")
    assert len(log) == n + 1
    row = log[-1]
    assert row["player_id"] == row["active_player_id"] == actor
    assert row["unit_instance_id"] == uid
    assert row["component_unit_instance_ids"] == [uid]
    assert row["placement_kind"] == "deep_strike"
    assert row["battle_round"] == 2
    assert row["request_id"] == q.request_id
    assert row["result_id"] == result_id


def action(g: LocalGameSession, q: DecisionRequest, option: str) -> None:
    result = g.submit_option(
        request_id=q.request_id, result_id=q.request_id + ":we", option_id=option
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result


def test_ordinary_terminator_arrivals() -> None:
    cfg = configuration()
    assert cfg.ruleset_descriptor.mission_policy.reserves_arrival_blocked_battle_rounds == (1,)
    game = LocalGameSession()
    game.start(cfg)
    choices = ContinuationChoices()
    blocked: set[str] = set()
    arrived: set[str] = set()
    for _ in range(60):
        q = pending_request(game)
        family = q.decision_type
        actor = q.actor_id
        assert actor is not None
        s = state_of(game)
        unit = SQUAD[actor]
        opts = [x.option_id for x in q.options]

        assert s.battle_round <= 2
        if family == "submit_deployment_placement":
            r = game.submit_parameterized_payload(
                request_id=q.request_id,
                result_id=q.request_id + ":deploy",
                payload=deployment_placement_payload_for_request(
                    game.lifecycle, request=q, pose_factory=pose
                ),
            )
            assert r.status_kind is not LifecycleStatusKind.INVALID, r
            continue
        if family == PLACEMENT_PROPOSAL_DECISION_TYPE:
            assert s.battle_round == 2
            assert actor not in arrived
            assert blocked == set(SQUAD)
            fork = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
            arrival(fork, pending_request(fork), "reserve_enemy_distance")
            arrival(game, q)
            arrived.add(actor)
            if arrived == set(SQUAD):
                break
            continue
        if q.is_parameterized_submission_request():
            r = game.submit_parameterized_payload(
                request_id=q.request_id,
                result_id=q.request_id + ":decline",
                payload=choices.generate_payload(request=q),
            )
            assert r.status_kind is not LifecycleStatusKind.INVALID, r
            continue
        if family == "select_reserve_declaration" and s.reserve_state_for_unit(unit) is None:
            option = "declare_deep_strike:" + unit
        elif family in SETUP:
            option = SETUP[family]
        elif family in ("select_deployment_unit", "resolve_sequencing_order"):
            option = opts[0]
        elif family == "select_movement_unit" and unit in opts:
            option = unit
        elif (
            family == "select_movement_action"
            and isinstance(q.payload, dict)
            and q.payload["unit_instance_id"] == unit
        ):
            option = next(x for x in ("ingress:deep_strike", "ingress") if x in opts)
            if s.battle_round == 1:
                fork = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
                action(fork, pending_request(fork), option)
                rq = pending_request(fork)
                assert rq.decision_type == PLACEMENT_PROPOSAL_DECISION_TYPE, rq.decision_type
                arrival(fork, rq, "reserve_arrival_battle_round_forbidden")
                blocked.add(actor)
                option = "remain_stationary"
        else:
            option = choices.choose_option(request=q)
        action(game, q, option)
    assert arrived == set(SQUAD)
    assert all(a.roster_legality_report.is_legal for a in state_of(game).army_definitions)
    declarations = events(game, "reserve_unit_declared")
    assert len(declarations) == 2
    assert all(
        sum(row["component_unit_instance_ids"] == [uid] for row in declarations) == 1
        for uid in SQUAD.values()
    )
    assert len(events(game, "reinforcement_unit_arrived")) == 2
    assert_exact_replay(game)
    saved = game.to_persistence_payload()
    assert isinstance(saved, dict)
    print(
        "Both owners, four rejected forks, two legal arrivals, exact replay",
        saved["event_log_hash"],
    )
