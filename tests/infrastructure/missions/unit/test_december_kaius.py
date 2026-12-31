"""Mandatory Kaius Support using the December matched-play card and registered prices."""

import json
from copy import deepcopy
from dataclasses import replace
from typing import Any

import pytest

from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.psychic_modifier_helpers import pending_request
from tests.support.december_deployment import mirrored_support_config
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section12_fixtures import events, melee_payload, submit_move
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    ArmyMusterRequest,
    WarlordSelection,
    muster_army,
)
from warhammer40k_core.engine.army_points import (
    ArmyPointsError,
    calculate_mfm_army_points,
    validate_current_mfm_points,
)
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import ultramarines_v1008 as stock

_PREFIX = "draft-sheet:40k-app:v1008:"
_KAIUS = _PREFIX + "ultramarines/units/kaius-konorius"
_PRICE = "gw-11e-mfm-2026-12:faction:space-marines:unit:ultramarines-kaius-konorius"
_SQUADS: dict[str, list[tuple[tuple[int, ...], int]]] = {
    "space-marines/units/assault-intercessor-squad": [((4, 1), 80), ((9, 1), 160)],
    "space-marines/units/bladeguard-veteran-squad": [((2, 1), 95), ((5, 1), 190)],
    "space-marines/units/sternguard-veteran-squad": [((4, 1), 105), ((9, 1), 210)],
    "ultramarines/units/victrix-honour-guard": [
        ((n - a - b, a, b), cost + 15 * b)
        for n, cost in ((3, 120), (6, 250))
        for a in (0, 1)
        for b in (0, 1)
    ],
}


def _request(cat: ArmyCatalog, route: str, counts: tuple[int, ...]) -> ArmyMusterRequest:
    support = cat.datasheet_by_id(_KAIUS)
    (profile,) = support.model_profiles
    body = cat.datasheet_by_id(_PREFIX + route)
    request = ArmyMusterRequest(
        "army-a",
        "player-a",
        cat.catalog_id,
        cat.source_package_id,
        cat.ruleset_id,
        DetachmentSelection("space-marines", ("gladius-task-force",)),
        "take-and-hold",
        (
            UnitMusterSelection(
                "support", _KAIUS, (ModelProfileSelection(profile.model_profile_id, 1),)
            ),
            UnitMusterSelection(
                "squad",
                body.datasheet_id,
                tuple(
                    ModelProfileSelection(p.model_profile_id, n)
                    for p, n in zip(body.model_profiles, counts, strict=True)
                    if n
                ),
            ),
        ),
        attachment_declarations=(AttachmentDeclaration("support", "squad"),),
        warlord_selection=WarlordSelection(
            profile.model_profile_id, 1, "support", support.source_ids[0]
        ),
        roster_legality_required=True,
    )
    bill = calculate_mfm_army_points(catalog=cat, request=request)
    return replace(
        request,
        unit_points=bill.roster_unit_point_values(),
        points_source_package_id=prices.roster_prices("space-marines").source_package_id,
    )


@pytest.mark.parametrize(
    ("route", "counts", "cost"),
    [(route, n, cost) for route, rows in _SQUADS.items() for n, cost in rows],
)
def test_kaius_joins_exact_physical_squad(route: str, counts: tuple[int, ...], cost: int) -> None:
    cat, geo = stock.kaius_stock()
    req = _request(cat, route, counts)
    lines = {x.unit_selection_id: x for x in req.unit_points}
    assert lines["support"].points == 100
    assert lines["support"].source_id.split(";")[0] == _PRICE
    assert lines["squad"].points == cost
    validate_current_mfm_points(catalog=cat, request=req)
    army = muster_army(catalog=cat, request=req, model_geometries=geo)
    assert army.roster_legality_report.is_legal
    if route == _VICTRIX:
        (blades,) = [w for w in cat.wargear if w.name == "blades of honour"]
        assert (
            sum(blades.wargear_id in m.wargear_ids for u in army.units for m in u.own_models)
            == counts[1]
        )
    (group,) = army.attached_units
    assert group.support_unit_instance_ids == ("army-a:support",)
    assert group.bodyguard_unit_instance_id == "army-a:squad"
    assert not group.leader_unit_instance_ids
    assert sum(len(u.own_models) for u in army.units) == 1 + sum(counts)
    assert ArmyDefinition.from_payload(army.to_payload()) == army


def test_kaius_cannot_stand_alone_or_change_source() -> None:
    cat, geo = stock.kaius_stock()
    assert ArmyCatalog.from_payload(cat.to_payload()) == cat
    support = cat.datasheet_by_id(_KAIUS)
    (eligibility,) = support.attachment_eligibilities
    assert {t.bodyguard_datasheet_id for t in eligibility.targets} == {_PREFIX + k for k in _SQUADS}
    assert all(len(set(t.source_ids)) == 2 for t in eligibility.targets)
    req = _request(cat, "space-marines/units/bladeguard-veteran-squad", (2, 1))
    with pytest.raises(ArmyMusteringError, match="Support units must"):
        muster_army(
            catalog=cat, request=replace(req, attachment_declarations=()), model_geometries=geo
        )
    with pytest.raises(ArmyPointsError, match="Roster points differ"):
        validate_current_mfm_points(
            catalog=cat,
            request=replace(
                req,
                unit_points=tuple(
                    replace(x, points=99) if x.unit_selection_id == "support" else x
                    for x in req.unit_points
                ),
            ),
        )


def test_kaius_preserves_full_price_source_and_matched_play_scope() -> None:
    from warhammer40k_core.engine.army_points import catalog_with_mfm_attachment_allowances

    cat, _ = stock.kaius_stock()
    ledger = prices.roster_prices("space-marines")
    unit = ledger.faction_by_id("space-marines").unit_by_id("kaius-konorius")
    allowance = unit.support_allowance
    assert allowance is not None
    original = allowance.allowed_bodyguard_unit_ids
    assert set(original) == {r.split("/")[-1] for r in _SQUADS} | {"vanguard-veteran-squad"}
    scoped = catalog_with_mfm_attachment_allowances(
        catalog=cat, faction_id="space-marines", source_package=ledger
    )
    assert original == allowance.allowed_bodyguard_unit_ids
    (prior,) = cat.datasheet_by_id(_KAIUS).attachment_eligibilities
    (current,) = scoped.datasheet_by_id(_KAIUS).attachment_eligibilities
    assert len(current.targets) == 4
    for t in prior.targets:
        recipient = current.target_for_bodyguard_datasheet_id(t.bodyguard_datasheet_id)
        assert recipient is not None
        assert set(recipient.source_ids) == set(t.source_ids) | {allowance.source_id}
    assert scoped == catalog_with_mfm_attachment_allowances(
        catalog=scoped, faction_id="space-marines", source_package=ledger
    )


@pytest.mark.parametrize("route", sorted(_SQUADS))
def test_kaius_support_deploys_and_replays(route: str) -> None:
    from tests.deployment_submission_helpers import deployment_placement_payload_for_request
    from warhammer40k_core.engine.army_points import catalog_with_mfm_attachment_allowances
    from warhammer40k_core.engine.replay import ReplayArtifact
    from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit

    original, geo = stock.kaius_stock()
    cat = catalog_with_mfm_attachment_allowances(
        catalog=original,
        faction_id="space-marines",
        source_package=prices.roster_prices("space-marines"),
    )
    counts, _ = _SQUADS[route][0]
    first = _request(cat, route, counts)

    cfg = mirrored_support_config(first, cat, geo, "kaius-attachment")
    session = LocalGameSession()
    session.start(cfg)
    body: list[str] = []

    def place(_index: int, actor: str, model: str) -> Pose:
        if ":support:" in model:
            x, y = 3.0, 54.0
        else:
            slot = body.index(model)
            x, y = 5 + 1.8 * (slot // 2), 52 + 2 * (slot % 2)
        return Pose.at(x, y) if actor == "player-a" else Pose.at(44 - x, 60 - y)

    for i, kind in enumerate(
        ("select_secondary_missions",) * 2
        + ("select_deployment_unit", "submit_deployment_placement") * 2
    ):
        req = session.advance_until_decision_or_terminal().decision_request
        assert req is not None
        assert req.decision_type == kind
        if kind == "submit_deployment_placement":
            state = session.lifecycle.state
            assert state is not None
            body = sorted(
                m.model_instance_id
                for a in state.army_definitions
                if a.player_id == req.actor_id
                for u in a.units
                if u.datasheet_id != _KAIUS
                for m in u.own_models
            )
            assert len(body) == sum(counts)
            result = session.submit_parameterized_payload(
                request_id=req.request_id,
                result_id=f"support:{i}",
                payload=deployment_placement_payload_for_request(
                    session.lifecycle, request=req, pose_factory=place
                ),
            )
        else:
            option = (
                "fixed:assassination:bring_it_down"
                if kind == "select_secondary_missions"
                else req.options[0].option_id
            )
            result = session.submit_option(
                request_id=req.request_id, result_id=f"support:{i}", option_id=option
            )
        assert result.status_kind is not LifecycleStatusKind.INVALID
    current = session.lifecycle.state
    assert current is not None
    for army in current.army_definitions:
        models = present_geometry_models_for_rules_unit(
            state=current, unit_instance_id=army.army_id + ":squad"
        )
        assert len(models) == sum(counts) + 1
    saved: dict[str, Any] = json.loads(json.dumps(session.to_persistence_payload()))
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
    replay = ReplayRunner(ReplayArtifact.from_payload(saved["replay_artifact"])).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == saved["event_log_hash"]


def test_only_reviewed_recipient_links_are_removed() -> None:
    from pathlib import Path

    from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError

    path = Path(__file__).parents[4] / "data/source_audits/december_v1008/roadmap_r41/packages.json"
    edges = json.loads(path.read_bytes())["delta"]["excluded_link_provenance"]
    faction = prices.roster_prices("space-marines").faction_by_id("space-marines")
    excluded = "vanguard-veteran-squad"
    checked: set[str] = set()
    for edge in edges.values():
        if (
            edge["link_sha256"]
            != "19426d13109167296c353a1ee68804b4ccb42273e00b0900a70baf9d7dcef202"
        ):
            continue
        unit = faction.unit_by_id(edge["route"].split("/")[-1])
        allowance = {"Leads": unit.leader_allowance, "Supports": unit.support_allowance}[
            edge["relationship"]
        ]
        assert allowance is not None
        original = allowance.allowed_bodyguard_unit_ids
        assert original.count(excluded) == 1
        assert prices.matched_play_bodyguard_ids(allowance) == tuple(
            x for x in original if x != excluded
        )
        drift = replace(
            allowance,
            allowed_bodyguard_unit_ids=original[::-1],
            allowed_bodyguard_names=allowance.allowed_bodyguard_names[::-1],
        )
        with pytest.raises(SourcePackageArtifactError, match="attachment targets changed"):
            prices.matched_play_bodyguard_ids(drift)
        assert (
            prices.matched_play_bodyguard_ids(replace(allowance, source_id="separate-source"))
            == original
        )
        checked.add(allowance.source_id)
    assert len(checked) == 13


def test_missing_matched_play_recipient_still_blocks_overlay() -> None:
    from warhammer40k_core.engine.army_points import catalog_with_mfm_attachment_allowances

    cat, _ = stock.kaius_stock()
    missing = _PREFIX + "space-marines/units/sternguard-veteran-squad"
    sheets = tuple(
        replace(s, attachment_eligibilities=()) for s in cat.datasheets if s.datasheet_id != missing
    )
    (det,) = cat.detachments
    reduced = replace(
        cat,
        datasheets=sheets,
        detachments=(replace(det, unit_datasheet_ids=tuple(s.datasheet_id for s in sheets)),),
    )
    with pytest.raises(ArmyPointsError, match="did not resolve to one bodyguard"):
        catalog_with_mfm_attachment_allowances(
            catalog=reduced,
            faction_id="space-marines",
            source_package=prices.roster_prices("space-marines"),
        )


_VICTRIX = "ultramarines/units/victrix-honour-guard"


def _victrix_config(counts: tuple[int, ...]) -> GameConfig:
    cat, geo = stock.kaius_stock()
    a = replace(_request(cat, _VICTRIX, counts), army_id="army-alpha")
    b = _request(cat, _VICTRIX, (3, 0, 0))
    names = {"squad": "guard", "support": "hero"}
    assert b.warlord_selection is not None
    b = replace(
        b,
        army_id="army-beta",
        player_id="player-b",
        unit_selections=tuple(
            replace(u, unit_selection_id=names[u.unit_selection_id]) for u in b.unit_selections
        ),
        unit_points=tuple(
            replace(u, unit_selection_id=names[u.unit_selection_id]) for u in b.unit_points
        ),
        warlord_selection=replace(b.warlord_selection, unit_selection_id="hero"),
        attachment_declarations=(AttachmentDeclaration("hero", "guard"),),
    )
    return replace(
        mirrored_support_config(a, cat, geo, "victrix"),
        private_rng_seed="b4" * 32,
        army_muster_requests=(a, b),
    )


@pytest.mark.parametrize("counts", [(2, 1, 0), (1, 1, 1)])
def test_victrix_champion_owns_twin_linked_choice(counts: tuple[int, ...]) -> None:
    """Recorded Fight fixture, without a synthetic weapon or a granted reroll."""
    cfg = _victrix_config(counts)
    cat = cfg.army_catalog
    assert cat is not None
    (weapon,) = [w for w in cat.wargear if w.name == "blades of honour"]
    army = muster_army(
        catalog=cat, request=cfg.army_muster_requests[0], model_geometries=cfg.model_geometries
    )
    models = army.source_unit_by_id("army-alpha:squad").own_models
    assert army.roster_legality_report.is_legal
    (champion,) = [m for m in models if weapon.wargear_id in m.wargear_ids]
    (support,) = army.source_unit_by_id("army-alpha:support").own_models
    assert weapon.wargear_id not in support.wargear_ids
    assert (
        champion.model_profile_id
        == "draft-model:4ec0c056a1e2aacb5a6e3a3983847f0a38205102d3c02c3013830165258fb215"
    )
    profile = "draft-profile:4fe0c4e3f6b96edcb5ccb4aff945af0396dceab62741907f525eaea8e0d66b89"
    target = "attached-unit:army-beta:guard"
    rest = iter((Pose.at(2.4, 1.2), Pose.at(2.4, 4.8)))
    pos = {
        "support": (Pose.at(2.4, 3),),
        "squad": tuple(
            Pose.at(4.2, 3) if weapon.wargear_id in m.wargear_ids else next(rest) for m in models
        ),
        "guard": (Pose.at(6.2, 3), Pose.at(8, 1.2), Pose.at(8, 4.8)),
        "hero": (Pose.at(8, 3),),
    }
    life, _ = fight_lifecycle(
        config=cfg,
        alpha_unit_ids=("support", "squad"),
        enemy_unit_ids=("hero", "guard"),
        origins={},
        game_id="victrix",
        poses_by_unit_key=pos,
        prepare_formations=True,
        record_deployment=True,
        turn_player_id="player-a",
    )
    s = session_from_casualty_checkpoint(life)
    initial = s.decision_record_count()
    for _ in range(2):
        assert pending_request(s).decision_type == "submit_movement_proposal"
        submit_move(s)
    activation = pending_request(s)
    assert activation.decision_type == "select_fight_activation"
    s.submit_option(
        request_id=activation.request_id,
        result_id="victrix-2",
        option_id="fight:normal:attached-unit:army-alpha:squad",
    )
    q = pending_request(s)
    assert q.decision_type == "submit_melee_declaration"
    (row,) = [r for r in weapon_rows(q) if r["wargear_id"] == weapon.wargear_id]
    assert row["model_instance_id"] == champion.model_instance_id
    assert row["weapon_profile_id"] == profile
    assert row["engaged_target_unit_instance_ids"] == [target]
    declaration = payload_object(melee_payload(q, attack=False))
    declaration["declarations"] = [
        {
            "attacker_model_instance_id": champion.model_instance_id,
            "wargear_id": weapon.wargear_id,
            "weapon_profile_id": profile,
            "weapon_instance_id": row["weapon_instance_id"],
            "selected_weapon_ability_ids": [],
            "target_allocations": [{"target_unit_instance_id": target}],
        }
    ]
    s.submit_parameterized_payload(
        request_id=q.request_id, result_id="victrix-3", payload=declaration
    )
    request = pending_request(s)
    assert request.decision_type == "select_dice_reroll"
    ids = [option.option_id for option in request.options]
    assert ids == ["decline", "reroll:0"]
    data = payload_object(request.payload)
    assert data["roll_type"] == "attack_sequence.wound"
    assert data["source_rule_id"] == "weapon-ability:twin-linked"
    assert payload_object(data["permission"])["owning_player_id"] == "player-a"
    ctx = payload_object(data["attack_context"])
    assert (ctx["phase"], ctx["unit_instance_id"], ctx["target_unit_instance_id"]) == (
        "fight",
        "attached-unit:army-alpha:squad",
        target,
    )
    src = payload_object(ctx["source_payload"])
    assert src["weapon_profile_id"] == profile
    assert src["attacker_model_instance_id"] == champion.model_instance_id
    sources = src["weapon_source_ids"]
    assert isinstance(sources, list)
    assert "40k-app:v1008:" + profile.split(":")[1] in sources
    fake = deepcopy(s.lifecycle.to_payload())
    (queued,) = fake["decisions"]["queue"]["pending_requests"]
    bad = payload_object(payload_object(queued["payload"])["attack_context"])
    payload_object(bad["source_payload"])["attacker_model_instance_id"] = support.model_instance_id
    # Keep the issued record consistent so restoration must recheck the bearer.
    (issued,) = [
        event
        for event in fake["decisions"]["event_log"]
        if event["event_type"] == "decision_requested"
        and payload_object(event["payload"])["request_id"] == request.request_id
    ]
    payload_object(issued["payload"])["payload"] = deepcopy(queued["payload"])
    with pytest.raises(GameLifecycleError, match="Wound reroll request differs"):
        GameLifecycle.from_payload(fake)
    with pytest.raises(DecisionError, match="finite action space"):
        s.submit_option(request_id=request.request_id, result_id="invalid", option_id="reroll:1")
    assert pending_request(s) == request
    prefix = s.decision_record_count()
    print("PREFIX", counts, initial, prefix, flush=True)
    for choice in ids:
        game = LocalGameSession.from_persistence_payload(s.to_persistence_payload())
        assert pending_request(game) == request
        status = game.submit_option(
            request_id=request.request_id, result_id="resolve-" + choice, option_id=choice
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        assert len(events(game, "dice_reroll_resolved")) == int(choice == "reroll:0")
        saved = game.to_persistence_payload()
        assert isinstance(saved, dict)
        with pytest.raises(GameLifecycleError, match="does not match"):
            game.submit_option(
                request_id=request.request_id, result_id="expired", option_id="reroll:0"
            )
        assert game.to_persistence_payload() == saved
        restored = LocalGameSession.from_persistence_payload(saved)
        assert restored.to_persistence_payload() == saved
        replay = ReplayRunner.from_payload(
            restored.replay_artifact(artifact_id="victrix-" + choice)
        ).run()
        assert replay.reproduced_exactly, replay.diagnostics
        assert (
            replay.reproduced_decision_count
            == restored.decision_record_count() - initial
            > prefix - initial
        )
        final_state = restored.lifecycle.state
        assert final_state is not None

        assert replay.final_event_log_hash == saved["event_log_hash"]
        print(
            "EXACT",
            choice,
            replay.reproduced_decision_count,
            replay.final_event_log_hash,
            flush=True,
        )
