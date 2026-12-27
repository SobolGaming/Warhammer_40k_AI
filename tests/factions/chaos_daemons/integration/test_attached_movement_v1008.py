"""December attachment fixtures. Provisional heights, scoped Leader grants only."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.chaos_daemons.december_game import december_config, exact_restore
from tests.movement_witness_membership_helpers import (
    proposal_json,
    public_models,
    public_movement_proposal,
    quiet_choice,
)
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import CatalogAbilitySupport, DatasheetDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.range_profiles import RangeProfileKind
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.core.weapon_profiles import WeaponKeyword
from warhammer40k_core.engine.ability_instance_selection import (
    selected_weapon_profile,
    weapon_instance_selection_requests,
)
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    ArmyMusterRequest,
    EnhancementAssignment,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import (
    ArmyPointsError,
    calculate_mfm_army_points,
    mfm_roster_unit_point_values,
    validate_current_mfm_points,
)
from warhammer40k_core.engine.damage_allocation import DamageKind, apply_damage_to_model
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListError,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.engine.tracked_targets import (
    apply_select_tracked_target_decision,
    tracked_target_reroll_permission_context_for_unit,
)
from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedContext
from warhammer40k_core.engine.weapon_abilities import (
    devastating_wounds_resolution,
    lethal_hits_applies,
    sustained_hits_generated_hits,
)
from warhammer40k_core.engine.weapon_instances import equipped_weapon_profile_instances_for_model
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

_MANIFESTATION = "40k-app:v1008:66133c6d0ff2372057e57b1a6b869a1c026219359024906c1b0ef675ae9423a1"
_POX_FNP = "40k-app:v1008:c84ecc8420a0ddcbfe9b5290fdb516eb3f9d97c2c7c95955b70e2e574ae6d7bf"


_GRANTS = {
    "exalted-flamer": (
        "40k-app:v1008:ed10076410d32dd7105ebdb0bcc2c1a51a02c2a675008220c71d15a44c745386",
        WeaponKeyword.ASSAULT,
    ),
    "fateskimmer": (
        "40k-app:v1008:55002f9051bbd0afd3df7fd9e8133d798605ef66f7a4401ec7729625f3224ef2",
        WeaponKeyword.LETHAL_HITS,
    ),
    "skulltaker": (
        "40k-app:v1008:f775d2995348f1f661889b983804261dbfda2e4eb13dfa2833d610c262035f59",
        WeaponKeyword.DEVASTATING_WOUNDS,
    ),
    "spoilpox-scrivener": (
        "40k-app:v1008:d1fbde9593acfab2cd8c517583f76a440322b5cf3274c5e14c0023d640c64adf",
        WeaponKeyword.SUSTAINED_HITS,
    ),
}


def _pair(key: str, rival: str | None = None) -> tuple[GameConfig, set[str]]:
    raw = (Path(__file__).parents[3] / "data" / "daemon-attachments-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "5c352c0ff621fa220f4f5a8652cc4c3468a9a988370559ba54613bb667283656"
    )
    data = json.loads(raw)
    role = data[key]
    request = ArmyMusterRequest.from_payload(role["request"])
    overlay = data[request.source_package_id]
    cfg = december_config()
    stock = cfg.army_catalog
    assert stock is not None
    assert cfg.model_geometries is not None
    sheets = tuple(DatasheetDefinition.from_payload(v) for v in overlay["sheets"])
    descriptors = [
        a
        for sheet in sheets
        for a in sheet.abilities
        if a.support is not CatalogAbilitySupport.UNSUPPORTED
    ]
    expected = {
        source
        for name, (source, _) in _GRANTS.items()
        if data[name]["request"]["source_package_id"] == request.source_package_id
    }
    if key == "karanak":
        expected.add(
            "40k-app:v1008:9c9c54ab3d1ab1e9747d4b3c42c6400f09dc1d5ee3b0d72494b5b32f3e3454af"
        )
    grants = [d for d in descriptors if d.support is CatalogAbilitySupport.GENERIC_RULE_IR]
    assert sorted(d.source_id for d in grants) == sorted(expected)
    descriptors = [d for d in descriptors if d not in grants]
    if key in ("poxbringer", "tormentbringer", "fateskimmer"):
        (fnp,) = descriptors
        assert fnp.support is CatalogAbilitySupport.DESCRIPTOR_ONLY
        assert fnp.source_id == _POX_FNP
        assert fnp.ability_id == "core-feel-no-pain"
        assert fnp.parameter_tokens == ("5+",)
    elif key in ("exalted-flamer", "sloppity-bilepiper", "spoilpox-scrivener", "tranceweaver"):
        (restriction,) = descriptors
        assert restriction.support is CatalogAbilitySupport.DESCRIPTOR_ONLY
        assert restriction.source_id == _MANIFESTATION
        assert restriction.rule_ir_payload == {
            "mustering_enhancement": "forbidden",
            "mustering_warlord": "forbidden",
        }
    else:
        assert not descriptors
    # This pinned package supplies an attached Tormentbringer instead of the
    # standalone stock variant. Keep every other stock datasheet unchanged.
    stock_sheets = stock.datasheets
    stock_geometry = cfg.model_geometries
    if request.source_package_id == data["tormentbringer"]["request"]["source_package_id"]:
        overlap = {sheet.datasheet_id for sheet in stock_sheets} & {
            sheet.datasheet_id for sheet in sheets
        }
        assert overlap == {"000004100"}
        (solo,) = (sheet for sheet in stock_sheets if sheet.datasheet_id == "000004100")
        (standalone,) = solo.model_profiles
        stock_geometry = tuple(
            row for row in stock_geometry if row.model_profile_id != standalone.model_profile_id
        )
        assert len(stock_geometry) + 1 == len(cfg.model_geometries)
        stock_sheets = tuple(sheet for sheet in stock_sheets if sheet.datasheet_id != "000004100")
    catalog = replace(
        stock,
        catalog_id=request.catalog_id,
        source_package_id=request.source_package_id,
        datasheets=stock_sheets + sheets,
        wargear=stock.wargear + tuple(Wargear.from_payload(v) for v in overlay["gear"]),
    )
    pack = prices.source_package()
    allowance = pack.faction_by_id("chaos-daemons").unit_by_id(key).leader_allowance
    assert allowance is not None
    assert role["body"] in allowance.allowed_bodyguard_unit_ids
    priced = mfm_roster_unit_point_values(catalog=catalog, request=request, source_package=pack)
    assert sorted(priced, key=lambda v: v.unit_selection_id) == sorted(
        request.unit_points, key=lambda v: v.unit_selection_id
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
    geometry = tuple(ModelGeometryCatalogRecord.from_payload(v) for v in overlay["geometry"])
    paired = replace(
        cfg,
        army_catalog=catalog,
        model_geometries=stock_geometry + geometry,
        army_muster_requests=(request, replace(request, army_id="cav", player_id="player-b")),
        mission_setup=mission,
    )
    if rival is not None:
        second_role = data[rival]
        paired = _with_competing_leader(
            paired,
            ArmyMusterRequest.from_payload(second_role["request"]),
            set(second_role["sources"]),
        )
    return paired, set(role["sources"])


def _with_competing_leader(
    cfg: GameConfig, challenger: ArmyMusterRequest, other_sources: set[str]
) -> GameConfig:
    """Both candidates can lead Plaguebearers. Only one may join this squad."""
    catalog = cfg.army_catalog
    assert catalog is not None
    first, second = cfg.army_muster_requests
    rival = challenger.unit_selections[-1].unit_selection_id
    assert challenger.source_package_id == first.source_package_id
    assert first.unit_selections[:2] == challenger.unit_selections[:2]
    leaders = (first.unit_selections[-1], challenger.unit_selections[-1])
    request = replace(
        first,
        unit_selections=(
            *first.unit_selections[:2],
            *sorted(leaders, key=lambda x: x.unit_selection_id),
        ),
        unit_points=(
            *first.unit_points[:2],
            *sorted(
                (first.unit_points[-1], challenger.unit_points[-1]),
                key=lambda x: x.unit_selection_id,
            ),
        ),
    )
    declarations = first.attachment_declarations + challenger.attachment_declarations
    for order in (declarations, declarations[::-1]):
        duplicate = replace(request, attachment_declarations=order)
        report = validate_roster_legality(
            catalog=catalog, request=duplicate, model_geometries=cfg.model_geometries
        )
        assert [v.violation_code for v in report.violations] == ["attachment_declaration_invalid"]
        with pytest.raises(ArmyMusteringError, match="exceeds one Leader"):
            muster_army(catalog=catalog, request=duplicate, model_geometries=cfg.model_geometries)
    alternate = replace(request, attachment_declarations=challenger.attachment_declarations)
    other_army = muster_army(
        catalog=catalog, request=alternate, model_geometries=cfg.model_geometries
    )
    (formation,) = other_army.attached_units
    assert set(formation.attachment_source_ids) == other_sources
    assert formation.leader_unit_instance_ids == (first.army_id + ":" + rival,)
    return replace(cfg, army_muster_requests=(request, second))


def _check_manifestation(cfg: GameConfig) -> None:
    """Remove the Supreme Commander to isolate the leader's own restriction."""
    catalog = cfg.army_catalog
    assert catalog is not None
    roster = cfg.army_muster_requests[0]
    commander, body, bearer = roster.unit_selections
    assert roster.warlord_selection is not None
    assert roster.warlord_selection.unit_selection_id == commander.unit_selection_id
    profile = bearer.model_profile_selections[0].model_profile_id
    chosen = replace(
        roster.warlord_selection,
        unit_selection_id=bearer.unit_selection_id,
        model_profile_id=profile,
    )
    warlord = replace(
        roster,
        warlord_selection=chosen,
        unit_selections=(body, bearer),
        unit_points=tuple(
            x for x in roster.unit_points if x.unit_selection_id != commander.unit_selection_id
        ),
    )
    # Use the exact priced Everstave while retaining the legal Warlord.
    pick = EnhancementAssignment(
        profile,
        1,
        "000008438005",
        bearer.unit_selection_id,
        "player-army-list:monster-mash:enhancement",
    )
    draft = replace(
        roster,
        points_source_package_id=None,
        unit_points=(),
        detachment_selection=replace(
            roster.detachment_selection, enhancement_ids=(pick.enhancement_id,)
        ),
        enhancement_assignments=(pick,),
    )
    (line,) = calculate_mfm_army_points(
        catalog=catalog, request=draft
    ).roster_enhancement_point_values()
    assert line.points == 25
    enhanced = replace(
        draft,
        points_source_package_id=roster.points_source_package_id,
        unit_points=roster.unit_points,
        enhancement_assignments=(replace(pick, source_id=line.source_id),),
        enhancement_point_values=(line,),
    )
    for bad, code in (
        (warlord, "warlord_forbidden"),
        (enhanced, "enhancement_datasheet_forbidden"),
    ):
        report = validate_roster_legality(
            catalog=catalog, request=bad, model_geometries=cfg.model_geometries
        )
        assert [
            (v.violation_code, v.unit_selection_id, v.source_id) for v in report.violations
        ] == [(code, bearer.unit_selection_id, _MANIFESTATION)]
        with pytest.raises(ArmyMusteringError, match=code):
            muster_army(catalog=catalog, request=bad, model_geometries=cfg.model_geometries)


def _check_hound_prices(cfg: GameConfig) -> None:
    catalog = cfg.army_catalog
    assert catalog is not None
    request = cfg.army_muster_requests[0]
    (body,) = (u for u in request.unit_selections if u.unit_selection_id == "body")
    (pack,) = (p for p in body.model_profile_selections if p.model_count == 4)
    source = prices.source_package()
    record = source.faction_by_id("chaos-daemons").unit_by_id("flesh-hounds")
    lower, upper = record.cost_bracket_for_unit_number(1).rows
    for size in range(4, 12):
        models = tuple(
            replace(p, model_count=size - 1) if p == pack else p
            for p in body.model_profile_selections
        )
        selection = replace(body, model_profile_selections=models)
        draft = replace(
            request,
            unit_selections=tuple(selection if u == body else u for u in request.unit_selections),
            unit_points=(),
            points_source_package_id=None,
        )
        if size in (4, 11):
            with pytest.raises(ArmyPointsError, match="invalid model profile selections"):
                calculate_mfm_army_points(catalog=catalog, request=draft)
            continue
        points = calculate_mfm_army_points(catalog=catalog, request=draft)
        (line,) = (v for v in points.unit_lines if v.unit_selection_id == "body")
        assert (line.model_count, line.base_points) == (size, 80 if size == 5 else 150)
        assert (lower.source_id in line.source_ids) == (size == 5)
        assert (upper.source_id in line.source_ids) == (size > 5)
        if size == 6:
            stale = replace(request, unit_selections=draft.unit_selections)
            with pytest.raises(ArmyPointsError, match="differ from the selected MFM rows"):
                validate_current_mfm_points(catalog=catalog, request=stale)
            validate_current_mfm_points(
                catalog=catalog,
                request=replace(stale, unit_points=points.roster_unit_point_values()),
            )


def _check_tier_prices(cfg: GameConfig) -> None:
    """Two Hellflayers must cost 160, including in a pre-priced second army."""
    catalog = cfg.army_catalog
    assert catalog is not None
    first, single = cfg.army_muster_requests
    leader, body, rider = single.unit_selections
    (profile,) = body.model_profile_selections
    pair = replace(body, model_profile_selections=(replace(profile, model_count=2),))
    units = (leader, pair, rider)
    draft = replace(single, unit_selections=units)
    priced = mfm_roster_unit_point_values(catalog=catalog, request=draft)
    correct = replace(draft, unit_points=tuple(reversed(priced)))
    old = next(p for p in single.unit_points if p.unit_selection_id == "body")
    line = next(p for p in priced if p.unit_selection_id == "body")
    assert (old.points, line.points) == (80, 160)
    assert old.source_id != line.source_id
    original = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    imported = replace(
        original,
        units=tuple(PlayerArmyListUnit(s, p.points) for s, p in zip(units, priced, strict=True)),
        declared_total_points=sum(p.points for p in priced),
        attachment_declarations=single.attachment_declarations,
        enhancement_assignments=(),
    )
    result = army_muster_request_from_player_army_list(
        catalog=catalog, army_list=imported, army_id=single.army_id, player_id=single.player_id
    )
    assert result == replace(correct, unit_points=priced)
    lower = replace(
        imported,
        units=tuple(
            replace(u, declared_points=80) if u.selection == pair else u for u in imported.units
        ),
        declared_total_points=imported.declared_total_points - 80,
    )
    with pytest.raises(PlayerArmyListError, match="declared unit points"):
        army_muster_request_from_player_army_list(
            catalog=catalog, army_list=lower, army_id=single.army_id, player_id=single.player_id
        )
    valid = replace(cfg, army_muster_requests=(first, correct))
    bad = replace(
        correct,
        unit_points=tuple(replace(p, points=80) if p == line else p for p in correct.unit_points),
    )
    rejected = LocalGameSession()
    rejected.start(
        GameConfig.from_payload(replace(cfg, army_muster_requests=(first, bad)).to_payload())
    )
    with pytest.raises(GameLifecycleError, match="MUSTER_ARMIES") as failure:
        rejected.advance_until_decision_or_terminal()
    assert isinstance(failure.value.__cause__, ArmyMusteringError)
    assert "source_backed_points_invalid" in str(failure.value.__cause__)
    assert rejected.lifecycle.state is not None
    assert not rejected.lifecycle.state.army_definitions
    with pytest.raises(ArmyMusteringError, match="must belong"):
        replace(correct, points_source_package_id="unrelated")
    balanced = replace(
        bad,
        unit_points=tuple(
            replace(p, points=p.points + 80)
            if p.unit_selection_id == leader.unit_selection_id
            else p
            for p in bad.unit_points
        ),
    )
    assert sum(p.points for p in balanced.unit_points) == sum(p.points for p in priced)
    for wrong in (
        balanced,
        replace(bad, roster_legality_required=False),
        replace(bad, points_source_package_id=None),
    ):
        with pytest.raises(ArmyMusteringError, match="source_backed_points_invalid"):
            muster_army(catalog=catalog, request=wrong, model_geometries=cfg.model_geometries)
    for stale in (
        replace(line, source_id=old.source_id),
        replace(line, source_id=line.source_id + ":stale"),
        old,
    ):
        changed = replace(
            correct, unit_points=tuple(stale if p == line else p for p in correct.unit_points)
        )
        before = changed.to_payload()
        report = validate_roster_legality(
            catalog=catalog, request=changed, model_geometries=cfg.model_geometries
        )
        assert [v.violation_code for v in report.violations] == ["source_backed_points_invalid"]
        with pytest.raises(ArmyMusteringError, match="source_backed_points_invalid"):
            muster_army(catalog=catalog, request=changed, model_geometries=cfg.model_geometries)
        assert changed.to_payload() == before
    session = LocalGameSession()
    session.start(valid)
    pending = session.advance_until_decision_or_terminal().decision_request
    assert pending is not None
    assert pending.decision_type == "select_secondary_missions"
    checkpoint = exact_restore(session.lifecycle).to_payload()
    assert checkpoint["config"] is not None
    checkpoint["config"]["army_muster_requests"][1] = bad.to_payload()
    stored = next(
        army for army in checkpoint["state"]["army_definitions"] if army["army_id"] == bad.army_id
    )
    stored["unit_points"] = bad.to_payload()["unit_points"]
    with pytest.raises(GameLifecycleError, match="army muster requests are invalid"):
        GameLifecycle.from_payload(checkpoint)
    session.submit_option(
        request_id=pending.request_id, result_id="tier", option_id=pending.options[0].option_id
    )
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="tier")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == 1


@pytest.mark.parametrize(
    "key",
    [
        "bloodmaster",
        "skulltaker",
        "sloppity-bilepiper",
        "spoilpox-scrivener",
        "tranceweaver",
        "exalted-flamer",
        "karanak",
        "poxbringer",
        "tormentbringer",
        "fateskimmer",
    ],
)
def test_attached_normal_move(key: str) -> None:
    rival = {
        "sloppity-bilepiper": "spoilpox-scrivener",
        "spoilpox-scrivener": "sloppity-bilepiper",
    }.get(key)
    cfg, sources = _pair(key, rival)
    assert not cfg.allow_legacy_non_strict_rosters
    if key == "tormentbringer":
        _check_tier_prices(cfg)
    if key == "karanak":
        _check_hound_prices(cfg)
    if key == "exalted-flamer":
        _check_manifestation(cfg)
    session = LocalGameSession()
    session.start(cfg)
    # Deployment strides leave clearance for each typed oval. Heights are provisional.
    round_formation = (4, 1.65, 1.65, 11)
    columns, dx, dy, count = {
        "bloodmaster": round_formation,
        "skulltaker": round_formation,
        "sloppity-bilepiper": round_formation,
        "spoilpox-scrivener": round_formation,
        "tranceweaver": round_formation,
        "poxbringer": round_formation,
        "karanak": (3, 3.0, 2.0, 6),
        "exalted-flamer": (2, 2.5, 2.5, 4),
        "tormentbringer": (2, 5.0, 4.0, 2),
        "fateskimmer": (4, 3.15, 2.75, 4),
    }[key]

    def pose(i: int, owner: str, model: str) -> Pose:
        first = owner == "player-a"
        if ":belakor:" in model:
            return Pose.at(3 if first else 41, 57 if first else 3)
        if rival is not None and f":{rival}:" in model:
            return Pose.at(9, 54)
        x = 23 if key == "karanak" else 25
        return Pose.at(x + dx * (i % columns), (54 if first else 2) + dy * (i // columns))

    selected = placed = 0
    for i in range(40):
        req = session.advance_until_decision_or_terminal().decision_request
        assert req is not None
        kind = req.decision_type
        if kind == "select_deployment_unit":
            selected += 1
        if kind == "submit_movement_proposal":
            break
        if kind == "submit_deployment_placement":
            payload = deployment_placement_payload_for_request(
                session.lifecycle, request=req, pose_factory=pose
            )
            status = session.submit_parameterized_payload(
                request_id=req.request_id, result_id=f"place-{i}", payload=payload
            )
            placed += 1
        elif kind == "select_tracked_target":
            assert key == "karanak"
            enemy = "cav" if req.actor_id == "player-a" else "mash"
            status = session.submit_option(
                request_id=req.request_id,
                result_id=f"track-{i}",
                option_id=f"attached-unit:{enemy}:body",
            )
        elif kind in ("select_movement_unit", "select_movement_action"):
            assert req.actor_id == "player-a"
            option = "attached-unit:mash:body" if kind == "select_movement_unit" else "normal_move"
            status = session.submit_option(
                request_id=req.request_id, result_id=f"move-{i}", option_id=option
            )
        else:
            quiet_choice(session, req)
            continue
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    else:
        pytest.fail("No attached movement proposal")
    assert selected == placed == 4 + int(rival is not None)
    assert req.actor_id == "player-a"
    state = session.lifecycle.state
    assert state is not None
    assert len(state.army_definitions) == 2
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
        (pair,) = army.attached_units
        assert set(pair.attachment_source_ids) == sources
        assert pair.leader_unit_instance_ids == (army.army_id + ":" + key,)
        assert pair.bodyguard_unit_instance_id == army.army_id + ":body"
        if key == "poxbringer":
            (leader,) = army.unit_by_id(pair.leader_unit_instance_ids[0]).own_models
            (grant,) = state.feel_no_pain_sources_for_model(
                model_instance_id=leader.model_instance_id
            )
            assert grant.threshold == 5
            assert grant.source_id.startswith(_POX_FNP + ":")
            assert grant.source_id.endswith(":" + leader.model_instance_id + ":feel-no-pain")
            for guard in army.unit_by_id(pair.bodyguard_unit_instance_id).own_model_ids():
                assert not state.feel_no_pain_sources_for_model(model_instance_id=guard)
    before = public_models(session, "player-a")
    moved = {
        m for m, row in before.items() if row["rules_unit_instance_id"] == "attached-unit:mash:body"
    }
    assert len(moved) == count
    assert {before[m]["unit_instance_id"] for m in moved} == {"mash:body", "mash:" + key}
    restored = LocalGameSession(exact_restore(session.lifecycle))
    assert restored.advance_until_decision_or_terminal().decision_request == req
    if rival is not None:
        (idle,) = [r for r in before.values() if r["unit_instance_id"] == "mash:" + rival]
        assert idle["rules_unit_instance_id"] == "mash:" + rival
        stale = session.lifecycle.to_payload()
        assert stale["config"] is not None
        stale["config"]["army_muster_requests"][0]["attachment_declarations"][0][
            "source_unit_selection_id"
        ] = rival
        with pytest.raises(GameLifecycleError, match="Starting Attached Unit muster mapping drift"):
            GameLifecycle.from_payload(stale)
    proposal = public_movement_proposal(session, req, dx=1.0)
    if key == "skulltaker":
        saved = json.loads(json.dumps(session.to_persistence_payload()))
        for missing in ("mash:body", "mash:" + key):
            paths = tuple(
                p
                for p in proposal.witness.model_paths
                if before[p[0]]["unit_instance_id"] != missing
            )
            partial = replace(proposal, witness=replace(proposal.witness, model_paths=paths))
            refused = session.submit_parameterized_payload(
                request_id=req.request_id,
                result_id="omit-" + missing,
                payload=proposal_json(partial),
            )
            assert refused.status_kind is LifecycleStatusKind.INVALID
            assert isinstance(refused.payload, dict)
            diagnostic = refused.payload["proposal_validation"]
            assert isinstance(diagnostic, dict)
            assert diagnostic["violations"] == [
                {
                    "violation_code": "movement_witness_model_inventory_mismatch",
                    "message": "Movement witness must match every placed rules-unit model.",
                    "field": "witness",
                }
            ]
            assert session.to_persistence_payload() == saved
            assert all(
                session.view(viewer_player_id=p) == restored.view(viewer_player_id=p)
                for p in cfg.player_ids
            )
    result = session.submit_parameterized_payload(
        request_id=req.request_id, result_id="complete", payload=proposal_json(proposal)
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID
    assert session.decision_record_count() == 19 + 2 * int(rival is not None) + 4 * int(
        key == "karanak"
    )
    after = public_models(session, "player-a")
    assert set(before) == set(after)
    other = public_models(session, "player-b")
    assert set(other) == set(after)
    assert all(other[m]["pose"] == row["pose"] for m, row in after.items())
    for model, row in before.items():
        initial = row["pose"]
        last = after[model]["pose"]
        assert initial is not None
        assert last is not None
        start = initial["position"]
        end = last["position"]
        assert abs(end["x_inches"] - start["x_inches"] - int(model in moved)) < 1e-8
        assert end["y_inches"] == start["y_inches"]
    final = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    assert all(
        final.view(viewer_player_id=p) == session.view(viewer_player_id=p) for p in cfg.player_ids
    )
    if key in _GRANTS or key == "sloppity-bilepiper":
        _check_weapon_grant(final, key)
    if key == "karanak":
        _check_prey(final)
        _check_reselection(final)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="attached-" + key)).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count()


def _check_weapon_grant(game: LocalGameSession, key: str) -> None:
    """Query actual equipped profiles after restore and after a separate source casualty."""
    state = game.lifecycle.state
    assert state is not None
    catalog = game.lifecycle.config.army_catalog
    assert catalog is not None
    registry = runtime_content_bundle(game.lifecycle).runtime_modifier_registry
    a, b = state.army_definitions
    (group,) = a.attached_units
    leader = a.unit_by_id(group.leader_unit_instance_ids[0])
    guard = a.unit_by_id(group.bodyguard_unit_instance_id)
    (bearer,) = leader.own_models
    # Sloppity leads instead of the also-deployed Scrivener in the rival branch.
    idle = key == "sloppity-bilepiper"
    source, keyword = _GRANTS["spoilpox-scrivener" if idle else key]
    lost = GameState.from_payload(state.to_payload())
    uid = "attached-unit:" + guard.unit_instance_id
    assert apply_damage_to_model(
        state=lost,
        target_unit_instance_id=uid,
        model_instance_id=bearer.model_instance_id,
        damage=bearer.current_wounds,
        damage_kind=DamageKind.NORMAL,
    ).destroyed
    lost = GameState.from_payload(lost.to_payload())
    affected: set[str] = set()
    for model in (*guard.own_models, bearer):
        for weapon in equipped_weapon_profile_instances_for_model(
            model=model, army_catalog=catalog
        ):
            profile = weapon.weapon_profile
            ranged = profile.range_profile.kind is RangeProfileKind.DISTANCE
            ctx = WeaponProfileModifierContext(
                state=state,
                source_phase=BattlePhase.SHOOTING if ranged else BattlePhase.FIGHT,
                attacking_unit_instance_id=uid,
                attacker_model_instance_id=model.model_instance_id,
                target_unit_instance_id="attached-unit:" + b.army_id + ":body",
                weapon_profile=profile,
            )
            grant = registry.modified_weapon_profile(ctx)
            if model != bearer:
                assert registry.modified_weapon_profile(replace(ctx, state=lost)) == profile
            if idle or ranged != (keyword is WeaponKeyword.ASSAULT):
                assert grant == profile
                continue
            affected.add(model.model_instance_id)
            assert grant.keywords.count(keyword) == 1
            (entry,) = [x for x in grant.ability_sources if source in x.source_id]
            assert entry.source_instance_id == leader.unit_instance_id
            if keyword is WeaponKeyword.SUSTAINED_HITS:
                assert sustained_hits_generated_hits(grant, critical_hit=True) == 2
                assert sustained_hits_generated_hits(grant, critical_hit=False) == 1
                assert lethal_hits_applies(grant, target_keywords=()) == lethal_hits_applies(
                    profile, target_keywords=()
                )
            elif keyword is WeaponKeyword.LETHAL_HITS:
                assert lethal_hits_applies(grant, target_keywords=())
            elif keyword is WeaponKeyword.DEVASTATING_WOUNDS:
                if model != bearer:
                    assert devastating_wounds_resolution(grant) is not None
                else:
                    with pytest.raises(GameLifecycleError, match="controlling-player selection"):
                        devastating_wounds_resolution(grant)
                    assert grant.abilities == profile.abilities
                    (request,) = weapon_instance_selection_requests(
                        grant, actor_id=a.player_id, request_id="duplicate"
                    )
                    choices = tuple(o.option_id for o in request.options)
                    assert len(set(choices)) == 2
                    assert entry.instance_id in choices
                    for invalid in ((), choices):
                        with pytest.raises(GameLifecycleError, match="exactly one"):
                            selected_weapon_profile(grant, invalid)
                    for choice in choices:
                        chosen = selected_weapon_profile(grant, (choice,))
                        assert devastating_wounds_resolution(chosen) is not None
                        assert {x.instance_id for x in chosen.ability_sources} & set(choices) == {
                            choice
                        }
    assert affected == (set() if idle else {*guard.own_model_ids(), bearer.model_instance_id})


def _can_reroll(
    state: GameState,
    player: str,
    unit: str,
    model: str,
    target: str,
    kind: str = "melee",
    roll: str = "attack_sequence.wound",
) -> bool:
    return (
        tracked_target_reroll_permission_context_for_unit(
            state=state,
            player_id=player,
            unit_instance_id=unit,
            model_instance_id=model,
            target_unit_instance_id=target,
            roll_type=roll,
            timing_window=roll,
            attack_kind=kind,
        )
        is not None
    )


def _check_prey(game: LocalGameSession) -> None:
    state = game.lifecycle.state
    assert state is not None
    assert len(state.tracked_target_records) == 2
    for army in state.army_definitions:
        owner = army.player_id
        (prey,) = [r for r in state.tracked_target_records if r.owner_player_id == owner]
        leader = army.unit_by_id(army.army_id + ":karanak")
        body = army.unit_by_id(army.army_id + ":body")
        group = "attached-unit:" + body.unit_instance_id
        (bearer,) = leader.own_models
        assert prey.source_unit_instance_id == leader.unit_instance_id
        assert prey.source_model_instance_id == bearer.model_instance_id
        target = prey.target_unit_instance_id
        lost = GameState.from_payload(state.to_payload())
        assert apply_damage_to_model(
            state=lost,
            target_unit_instance_id=group,
            model_instance_id=bearer.model_instance_id,
            damage=bearer.current_wounds,
            damage_kind=DamageKind.NORMAL,
        ).destroyed
        for actor in (bearer, *body.own_models):
            mid = actor.model_instance_id
            assert _can_reroll(state, owner, group, mid, target)
            assert not _can_reroll(state, owner, group, mid, target, "ranged")
            assert not _can_reroll(state, owner, group, mid, target, roll="attack_sequence.hit")
            assert not _can_reroll(state, owner, group, mid, group)
            assert not _can_reroll(lost, owner, group, mid, target)
        outsider = army.unit_by_id(army.army_id + ":belakor").own_model_ids()[0]
        assert not _can_reroll(state, owner, group, outsider, target)
        assert not _can_reroll(
            state, owner, leader.unit_instance_id, body.own_model_ids()[0], target
        )


def _check_reselection(game: LocalGameSession) -> None:
    # Separate damage branch at the restored checkpoint.
    live = game.lifecycle.state
    assert live is not None
    state = GameState.from_payload(live.to_payload())
    a, b = state.army_definitions
    group = "attached-unit:cav:body"
    (prey,) = [r for r in state.tracked_target_records if r.owner_player_id == a.player_id]
    assert prey.target_unit_instance_id == group
    for unit in ("cav:body", "cav:karanak"):
        for model in b.unit_by_id(unit).own_models:
            assert apply_damage_to_model(
                state=state,
                target_unit_instance_id=group,
                model_instance_id=model.model_instance_id,
                damage=model.current_wounds,
                damage_kind=DamageKind.NORMAL,
            ).destroyed
    assert state.current_battle_phase is not None
    decisions = DecisionController()
    hooks = runtime_content_bundle(game.lifecycle).unit_destroyed_hook_registry
    hooks.resolve(
        UnitDestroyedContext(
            state=state,
            decisions=decisions,
            completed_phase=state.current_battle_phase,
            model_destroyed_event_id="event:last-prey",
            model_destroyed_payload={
                "game_id": state.game_id,
                "battle_round": state.battle_round,
                "phase": state.current_battle_phase.value,
                "destroying_player_id": a.player_id,
                "target_unit_instance_id": group,
                "model_instance_id": b.unit_by_id("cav:karanak").own_model_ids()[0],
            },
            destroying_player_id=a.player_id,
            destroyed_unit_instance_id=group,
            destroyed_player_id=b.player_id,
            sequencing_active_player_id=a.player_id,
        )
    )
    (request,) = decisions.queue.pending_requests
    assert request.decision_type == "select_tracked_target"
    assert request.actor_id == a.player_id
    assert [o.option_id for o in request.options] == ["cav:belakor"]
    result = DecisionResult.for_request(
        request=request, result_id="replace-prey", selected_option_id="cav:belakor"
    )
    pending = decisions.to_payload()
    before = state.to_payload()
    recorded = decisions.submit_result(result)
    replacement = apply_select_tracked_target_decision(
        state=state, request=request, result=result, decisions_event_log=decisions.event_log
    )
    assert replacement.active
    assert replacement.source_model_instance_id == prey.source_model_instance_id
    assert replacement.source_rule_id == prey.source_rule_id
    assert replacement.source_ability_id == prey.source_ability_id
    assert replacement.source_clause_id != prey.source_clause_id
    assert not next(r for r in state.tracked_target_records if r.record_id == prey.record_id).active
    # Replay the recorded replacement against the restored pending component.
    restored = GameState.from_payload(before)
    controller = DecisionController.from_payload(pending)
    replayed = controller.submit_result(DecisionResult.from_payload(recorded.result.to_payload()))
    assert replayed == recorded
    assert (
        apply_select_tracked_target_decision(
            state=restored,
            request=replayed.request,
            result=replayed.result,
            decisions_event_log=controller.event_log,
        )
        == replacement
    )
    assert controller.to_payload() == decisions.to_payload()
    assert restored.to_payload() == state.to_payload()
    assert replacement.source_unit_instance_id == prey.source_unit_instance_id
    assert replacement.target_unit_instance_id == "cav:belakor"
    state = GameState.from_payload(state.to_payload())

    hound = a.unit_by_id("mash:body").own_model_ids()[0]
    assert _can_reroll(state, a.player_id, "attached-unit:mash:body", hound, "cav:belakor")
    assert not _can_reroll(state, a.player_id, "attached-unit:mash:body", hound, group)
