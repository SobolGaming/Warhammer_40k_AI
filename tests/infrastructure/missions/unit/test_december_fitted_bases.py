"""Exercise physical equipment on registered December prices with strict native setup."""

import hashlib
import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.support.december_deployment import mirrored_support_config
from tests.support.faction_batch01 import events as event_rows
from tests.support.section04_fixtures import shooting_payload, weapon_rows
from warhammer40k_core.adapters.local_session import (
    LocalGameSession,
    LocalGameSessionPersistenceError,
)
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine import missions
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import (
    ArmyPointsError,
    calculate_mfm_army_points,
    validate_current_mfm_points,
)
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import UnitMusterSelection, resolve_wargear_selections
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.phases.shooting_validation import _battlefield_scenario
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.unit_factory import (
    UnitFactory,
    UnitFactoryError,
    profile_wargear_loadouts,
)
from warhammer40k_core.geometry.base import (
    CircularBase,
    OvalBase,
    base_distance,
    bases_within_distance,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.necron_constructs_v1008 import (
    construct_geometry,
)

_DATA = Path(__file__).parents[3] / "data"


def _load(file: str, digest: str) -> dict[str, Any]:
    raw = (_DATA / file).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == digest
    record: dict[str, Any] = json.loads(raw)
    return record


_INPUT = _load(
    "december-fitted-bases.json", "20b22d0dbdb26208aab277ba86f25938ab19aafd1907899d98e19953216b7beb"
)
_NAVY = _load(
    "december-breachers-price.json",
    "47098efa55d6f97a133a97bb4aaa0f06a8821f5aa3d5c990f9f72c5d9d0257b7",
)


def _config(case: str) -> GameConfig:
    record = _INPUT["cases"][case]
    key = record["key"]
    spec = _INPUT["routes"][key]
    source = _NAVY if key == "imperial-navy-breachers" else spec
    layout = spec["layout"]
    requests: list[dict[str, Any]] = []
    for suffix, side in zip(("a", "b"), record["sides"], strict=True):
        request = deepcopy(source["request"])
        request.update(player_id="player-" + suffix, army_id="army-" + suffix)
        if "pick" in side:
            request["unit_selections"][1] = side["pick"]
        requests.append(request)
    disposition = requests[0]["force_disposition_id"]
    setup = MissionSetup.from_mission_pack(
        mission_pack=missions.current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id="player-a",
        defender_player_id="player-b",
        attacker_force_disposition_id=disposition,
        defender_force_disposition_id=disposition,
    )
    descriptor = runtime_ruleset_descriptor_for_mission_setup(setup, rules_overlay_ids=())
    payload = deepcopy(_INPUT["common"])
    payload.update(
        game_id="fit-" + key,
        army_catalog=source["catalog"],
        model_geometries=[_INPUT["geometries"][i] for i in spec["shapes"]],
        army_muster_requests=requests,
        mission_setup=setup.to_payload(),
        ruleset_descriptor=descriptor.to_payload(),
    )
    cfg = GameConfig.from_payload(payload)
    assert not cfg.allow_legacy_non_strict_rosters
    priced: list[ArmyMusterRequest] = []
    for req, side in zip(cfg.army_muster_requests, record["sides"], strict=True):
        assert req.roster_legality_required
        bill = calculate_mfm_army_points(catalog=cfg.army_catalog, request=req)
        assert [line.model_count for line in bill.unit_lines] == [1, side["n"]]
        lines = tuple(line.roster_unit_point_value() for line in bill.unit_lines)
        assert [x.points for x in lines] == spec["cost"]
        assert [x.source_id.split(";")[0] for x in lines] == [spec["commander"], spec["primary"]]
        actual = replace(
            req,
            unit_points=lines,
            points_source_package_id=prices.source_package().source_package_id,
        )
        validate_current_mfm_points(catalog=cfg.army_catalog, request=actual)
        for i, x in enumerate(lines):
            bad = replace(x, source_id=lines[1 - i].source_id)
            if key == "imperial-navy-breachers":
                bad = replace(
                    x,
                    source_id=x.source_id.replace(
                        ":unit:units-", ":unit:every-model-has-the-imperium-keyword-"
                    ),
                    points=(75, 90)[i],
                )
            wrong = replace(actual, unit_points=(*lines[:i], bad, *lines[i + 1 :]))
            with pytest.raises(ArmyPointsError, match="Roster points differ"):
                validate_current_mfm_points(catalog=cfg.army_catalog, request=wrong)
        priced.append(actual)
    return replace(cfg, army_muster_requests=tuple(priced))


def _start_fitted(cfg: GameConfig) -> LocalGameSession:
    session = LocalGameSession()
    session.start(cfg)
    req = session.advance_until_decision_or_terminal().decision_request
    assert req is not None
    assert req.decision_type == "select_secondary_missions"
    status = session.submit_option(
        request_id=req.request_id, result_id="muster", option_id="fixed:assassination:bring_it_down"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    return session


@pytest.mark.parametrize("case", sorted(_INPUT["cases"]))
def test_registered_equipment_fits_physical_bearer(case: str) -> None:
    cfg = _config(case)
    session = _start_fitted(cfg)
    record = _INPUT["cases"][case]
    spec = _INPUT["routes"][record["key"]]
    assert session.lifecycle.state is not None
    pairs: list[tuple[str, str]] = []
    assert cfg.army_catalog is not None
    for army, side in zip(session.lifecycle.state.army_definitions, record["sides"], strict=True):
        (unit,) = [
            u for u in army.units if u.datasheet_id == "draft-sheet:40k-app:v1008:" + spec["route"]
        ]
        assert (
            len(unit.own_models) == len({m.model_instance_id for m in unit.own_models}) == side["n"]
        )
        sheet = cfg.army_catalog.datasheet_by_id(unit.datasheet_id)
        (request,) = (r for r in cfg.army_muster_requests if r.army_id == army.army_id)
        (selection,) = (r for r in request.unit_selections if r.datasheet_id == unit.datasheet_id)
        by_id = {m.model_instance_id: m for m in unit.own_models}
        for choice in selection.wargear_selections:
            assert choice.bearer_assignments
            for bearer in choice.bearer_assignments:
                prefix = f"{army.army_id}:source-one:{choice.model_profile_id}"
                identity = f"{prefix}:{bearer.model_ordinal:03d}"
                assert (
                    by_id[identity].wargear_ids.count(bearer.wargear_id) == bearer.selection_count
                )
        expected = {f"{army.army_id}:source-one:{spec['model']}:{i:03d}" for i in side["fit"]}
        plain = next(
            m
            for m in unit.own_models
            if m.model_profile_id == spec["model"] and m.model_instance_id not in expected
        )
        limit = 9.0 if spec["ordinary"] == 25 else 8.75
        for m in unit.own_models:
            if m.model_profile_id != spec["model"]:
                (profile,) = (
                    x for x in sheet.model_profiles if x.model_profile_id == m.model_profile_id
                )
                assert m.base_size == profile.base_size
                continue
            active = m.model_instance_id in expected
            dims = m.base_size.to_payload()
            assert [
                dims["length_mm"] or dims["diameter_mm"],
                dims["width_mm"] or dims["diameter_mm"],
            ] == (spec["selected"] if active else [spec["ordinary"]] * 2)
            assert (
                bases_within_distance(
                    m.geometry.base_shape(), Pose.at(0, 0), CircularBase(0.5), Pose.at(10, 0), limit
                )
                == active
            )
            if active:
                target = CircularBase(0.5)
                left = base_distance(m.geometry.base_shape(), Pose.at(0, 0), target, Pose.at(10, 0))
                right = base_distance(
                    plain.geometry.base_shape(), Pose.at(0, 0), target, Pose.at(10, 0)
                )
                assert left <= limit < right
                pairs.append((m.model_instance_id, plain.model_instance_id))
        assert expected == {fitted for fitted, _ in pairs if fitted in by_id}
    assert len(session.lifecycle.decision_controller.records) == 1
    saved: dict[str, Any] = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(deepcopy(saved)).to_persistence_payload() == saved
    )
    replay = ReplayRunner(ReplayArtifact.from_payload(deepcopy(saved["replay_artifact"]))).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == saved["event_log_hash"]
    altered = deepcopy(saved)
    models = {
        m["model_instance_id"]: m
        for a in altered["lifecycle"]["state"]["army_definitions"]
        for u in a["units"]
        for m in u["own_models"]
    }
    fitted_id, ordinary = pairs[0]
    for attr in ("base_size", "geometry"):
        models[fitted_id][attr] = deepcopy(models[ordinary][attr])
    with pytest.raises(GameLifecycleError, match="army definitions do not match config"):
        GameLifecycle.from_payload(altered["lifecycle"])
    with pytest.raises(LocalGameSessionPersistenceError, match="content hash does not match"):
        LocalGameSession.from_persistence_payload(altered)
    assert session.to_persistence_payload() == saved


@pytest.mark.parametrize("key", ["neophyte-hybrids", "cthonian-beserks"])
def test_fitted_equipment_refuses_illegal_heavy_weapon_combinations(key: str) -> None:
    cfg = _config(key)
    assert cfg.army_catalog is not None
    assert cfg.model_geometries is not None
    factory = UnitFactory(cfg.army_catalog, cfg.model_geometries)
    invalid = _INPUT["routes"][key]["invalid"]
    assert len(invalid) == 4
    for raw in invalid:
        sheet = cfg.army_catalog.datasheet_by_id(raw["datasheet_id"])
        with pytest.raises((UnitFactoryError, ListValidationError)):
            factory.instantiate_unit(
                army_id="army-a", selection=UnitMusterSelection.from_payload(raw), datasheet=sheet
            )


@pytest.mark.parametrize("key", sorted(_INPUT["routes"]))
def test_fitted_bases_follow_eligibility_and_physical_quota(key: str) -> None:
    cfg = _config(key)
    assert cfg.army_catalog is not None
    assert cfg.model_geometries is not None
    factory = UnitFactory(cfg.army_catalog, cfg.model_geometries)
    unit = cfg.army_muster_requests[0].unit_selections[1]
    sheet = cfg.army_catalog.datasheet_by_id(unit.datasheet_id)
    spec = _INPUT["routes"][key]

    def check(pick: UnitMusterSelection, ordinals: tuple[int, ...] | None) -> None:
        if ordinals is None:
            with pytest.raises((UnitFactoryError, ListValidationError)):
                factory.instantiate_unit(army_id="army-a", selection=pick, datasheet=sheet)
            return
        result = factory.instantiate_unit(army_id="army-a", selection=pick, datasheet=sheet)
        assert type(result).from_payload(result.to_payload()) == result
        assert len(result.own_models) == sum(p.model_count for p in pick.model_profile_selections)
        assert {
            m.model_instance_id
            for m in result.own_models
            if m.base_size.to_payload()["diameter_mm"] != spec["ordinary"]
        } == {f"army-a:source-one:{spec['model']}:{i:03d}" for i in ordinals}

    choice = unit.wargear_selections[-1]
    unselected = next(
        g.wargear_id for g in cfg.army_catalog.wargear if g.wargear_id not in choice.wargear_ids
    )
    stale = replace(choice.bearer_assignments[0], wargear_id=unselected)
    with pytest.raises(
        ListValidationError, match="bearer assignment references unselected wargear"
    ):
        replace(choice, bearer_assignments=(stale,))
    other = cfg.army_muster_requests[0].unit_selections[0].model_profile_selections[0]
    misplaced = replace(choice, model_profile_id=other.model_profile_id)
    check(replace(unit, wargear_selections=(*unit.wargear_selections[:-1], misplaced)), None)
    check(replace(unit, wargear_selections=()), None if key == "imperial-navy-breachers" else ())
    if key == "imperial-navy-breachers":
        shield, special = unit.wargear_selections
        with pytest.raises(ListValidationError, match="must cover every selected wargear ID"):
            replace(shield, bearer_assignments=shield.bearer_assignments[:1])
        for single in (shield, special):
            check(replace(unit, wargear_selections=(single,)), None)
        overlap = replace(
            special, bearer_assignments=(replace(special.bearer_assignments[0], model_ordinal=1),)
        )
        check(replace(unit, wargear_selections=(shield, overlap)), None)
        return
    (weapon,) = unit.wargear_selections
    slot = weapon.bearer_assignments[0]
    (role,) = (
        p for p in unit.model_profile_selections if p.model_profile_id == weapon.model_profile_id
    )
    last = role.model_count

    def equipped(count: int, *positions: int) -> UnitMusterSelection:
        profiles = tuple(
            replace(p, model_count=count) if p == role else p for p in unit.model_profile_selections
        )
        option = replace(
            weapon, bearer_assignments=tuple(replace(slot, model_ordinal=i) for i in positions)
        )
        return replace(unit, model_profile_selections=profiles, wargear_selections=(option,))

    check(equipped(last, last), (last,))
    if key in ("neophyte-hybrids", "cthonian-beserks"):
        check(equipped(last, 1, last), (1, last))
        check(equipped(last - 1, 1, last - 1), None)
        check(equipped(last, 1, 2, last), None)
    else:
        check(equipped(last, 1, last), None)
    if key == "ratlings":
        for n in (5, 9):
            pick = equipped(n, n)
            check(pick, None)
            check(replace(pick, wargear_selections=()), ())
    if key == "cthonian-beserks":
        for n in range(5, 10):
            check(equipped(n, n), (n,))


@pytest.mark.parametrize("angle", [0, 90])
@pytest.mark.parametrize("gap", [36.0, 36.00025, 36.00075])
def test_ranger_orientation_at_arquebus_limit(angle: int, gap: float) -> None:
    cfg = _config("skitarii-rangers")
    session = _start_fitted(cfg)
    choices = ContinuationChoices()
    slots: dict[str, int] = {}
    bearer = (
        "army-a:source-one:draft-model:"
        "ad9e51e0c2d56b1e07fa56a4a244875c52f5864b0f5fe6d025e03c9d3334ef6b:001"
    )
    profile = "draft-profile:890bec196154bdbdc0788f7658f1a7a7de4803f9d788dba65c82043bd4020184"
    target_y = 44 - (gap + (16 + (30 if angle == 90 else 17.75)) / 25.4)

    def pose(index: int, player: str, model: str) -> Pose:
        if ":warlord:" in model:
            return Pose.at(1.4, target_y) if player == "player-b" else Pose.at(42.6, 53.5)
        if model == bearer:
            return Pose.at(1.4, 44, facing_degrees=angle)
        if model == bearer.replace("army-a:", "army-b:"):
            return Pose.at(44 - 1.4, 60 - 44, facing_degrees=90)
        slot = slots.get(player, 0)
        slots[player] = slot + 1
        x, y = 3.25 + 1.15 * (slot // 3), 42.85 + 1.15 * (slot % 3)
        return Pose.at(x, y) if player == "player-a" else Pose.at(44 - x, 60 - y)

    for i in range(90):
        req = session.advance_until_decision_or_terminal().decision_request
        assert req is not None
        kind = req.decision_type
        opts = [o.option_id for o in req.options]
        if kind == "select_shooting_unit":
            if i > 14:
                break
            assert i == 14
            assert req.actor_id == "player-a"
            assert "army-a:source-one" in opts
            state = session.lifecycle.state
            assert state is not None
            snap = _battlefield_scenario(state).to_payload()
            models = present_geometry_models_for_rules_unit(
                state=state, unit_instance_id="army-a:source-one"
            )
            (fitted,) = [m for m in models if m.model_id == bearer]
            (ordinary,) = [m for m in models if m.model_id == bearer[:-1] + "2"]
            (target,) = present_geometry_models_for_rules_unit(
                state=state, unit_instance_id="army-b:warlord"
            )
            assert fitted.base == OvalBase(60 / 25.4, 35.5 / 25.4)
            assert ordinary.base == CircularBase(12.5 / 25.4)
            assert target.base == CircularBase(16 / 25.4)
            assert not any(m.measures_every_part for m in (fitted, ordinary, target))
            assert fitted.pose == Pose.at(1.4, 44, facing_degrees=angle)
            assert target.pose == Pose.at(1.4, target_y)
            before = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(deepcopy(before))
            assert session.to_persistence_payload() == before
            assert session.lifecycle.state is not None
            assert _battlefield_scenario(session.lifecycle.state).to_payload() == snap
        if opts != ["submit_parameterized_payload"]:
            if kind == "select_secondary_missions":
                choice = "fixed:assassination:bring_it_down"
            elif kind == "select_reserve_declaration":
                choice = "complete_reserve_declarations"
            elif kind == "select_prebattle_action":
                choice = "complete_prebattle_actions"
            elif kind in ("resolve_sequencing_order", "select_deployment_unit"):
                choice = opts[0]
            elif kind == "select_shooting_type":
                choice = "normal"
            elif kind == "select_shooting_unit":
                choice = "army-a:source-one"
            else:
                choice = choices.choose_option(request=req)
            status = session.submit_option(
                request_id=req.request_id, result_id=f"play:{i}", option_id=choice
            )
        else:
            payload: Any
            if kind == "submit_deployment_placement":
                payload = deployment_placement_payload_for_request(
                    session.lifecycle, request=req, pose_factory=pose
                )
            elif kind == "submit_shooting_declaration":
                (gun,) = [r for r in weapon_rows(req) if r["weapon_profile_id"] == profile]
                assert gun["model_instance_id"] == bearer
                payload = shooting_payload(req, [gun], ("army-b:warlord",))
            elif kind == "submit_stratagem_target_proposal":
                payload = choices.generate_payload(request=req)
            else:
                raise AssertionError(kind)
            status = session.submit_parameterized_payload(
                request_id=req.request_id, result_id=f"play:{i}", payload=payload
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID
    else:
        raise AssertionError("No shooting completion")
    after: dict[str, Any] = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(deepcopy(after)).to_persistence_payload() == after
    )
    replay = ReplayRunner(ReplayArtifact.from_payload(deepcopy(after["replay_artifact"]))).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == after["event_log_hash"]
    events = session.lifecycle.decision_controller.event_log.records
    attacks = event_rows(session, "attack_sequence_models_attacked")
    steps = event_rows(session, "attack_sequence_step")
    skips = event_rows(session, "shooting_without_attacks_completed")
    rolls = [row["values"] for row in event_rows(session, "dice_rolled")]
    if gap == 36:
        assert len(attacks) == 1
        assert attacks[0]["model_instance_ids"] == [bearer]
        assert not skips
        step = steps[0]["payload"]
        assert isinstance(step, dict)
        assert step["weapon_profile_id"] == profile
        assert rolls == ([[1]] if angle == 0 else [[3], [1]])
        assert sum(e.event_type == "attack_sequence_completed" for e in events) == 1
    else:
        assert len(skips) == 1
        assert skips[0]["unit_instance_id"] == "army-a:source-one"
        assert not attacks
        assert not steps
        assert not rolls
        assert not any(e.event_type == "shooting_declaration_requested" for e in events)


_CONSTRUCTS = _load(
    "stock-necron-constructs.json",
    "c48d35185a7afd7ee5f6dcabc9d28ac5657de980ae7cb01a04c3370f1db1892f",
)


@pytest.mark.parametrize(
    ("slug", "cost", "overlap", "clear"),
    [
        ("monolith", 420, (74, 74), (90, 90)),
        ("obelisk", 280, (72, 0), (85, 0)),
        ("tesseract-vault", 465, (72, 0), (100, 100)),
    ],
)
def test_stock_construct_placement(
    slug: str, cost: int, overlap: tuple[int, int], clear: tuple[int, int]
) -> None:
    case = _CONSTRUCTS["cases"][slug]
    catalog = ArmyCatalog.from_payload(_CONSTRUCTS["catalog"])
    request = ArmyMusterRequest.from_payload(case["request"])
    records = (
        ModelGeometryCatalogRecord.from_payload(_CONSTRUCTS["warden"]),
        *(construct_geometry(k) for k in _CONSTRUCTS["cases"]),
    )
    cfg = mirrored_support_config(request, catalog, records, "construct-" + slug)
    vehicle, warden = request.unit_points
    assert (warden.points, vehicle.points) == (50, cost)
    validate_current_mfm_points(catalog=catalog, request=request)
    for wrong in (
        replace(request, points_source_package_id=None),
        replace(request, unit_points=(replace(vehicle, points=cost + 1), warden)),
        replace(request, unit_points=(replace(vehicle, source_id=warden.source_id), warden)),
    ):
        with pytest.raises(ArmyPointsError):
            validate_current_mfm_points(catalog=catalog, request=wrong)
    pick = request.unit_selections[1]
    sheet = catalog.datasheet_by_id(pick.datasheet_id)
    factory = UnitFactory(catalog, records)
    unit = factory.instantiate_unit(army_id=request.army_id, selection=pick, datasheet=sheet)
    (model,) = unit.own_models
    assert Counter(model.wargear_ids) == case["gear"]
    assert model.geometry.geometry_source_id == construct_geometry(slug).stable_identity()
    # The printed exchange is legal equipment, but has no approved physical fit.
    if slug == "monolith":
        exchange = UnitMusterSelection.from_payload(_CONSTRUCTS["rays"])
        resolved = resolve_wargear_selections(
            catalog=catalog,
            datasheet=sheet,
            requested_selections=exchange.wargear_selections,
            model_profile_selections=exchange.model_profile_selections,
        )
        names = {w.wargear_id: w.name for w in catalog.wargear}
        (gear,) = profile_wargear_loadouts(
            datasheet=sheet,
            model_selections=exchange.model_profile_selections,
            wargear_selections=resolved,
            selected_mustering_options=(),
        ).values()
        replaced = Counter(names[gid] for gid in gear)
        assert replaced["death ray"] == 4
        assert replaced["gauss flux arc"] == 0
        with pytest.raises(UnitFactoryError, match="No approved hull"):
            factory.instantiate_unit(
                army_id=request.army_id,
                selection=exchange,
                datasheet=sheet,
            )
    changed = replace(sheet, source_ids=("other:card",))
    with pytest.raises(UnitFactoryError, match="source or count"):
        UnitFactory(
            replace(
                catalog, datasheets=tuple(changed if s == sheet else s for s in catalog.datasheets)
            ),
            records,
        ).instantiate_unit(army_id=request.army_id, selection=pick, datasheet=changed)
    session = _start_fitted(cfg)

    def place(index: int, player: str, model_id: str) -> Pose:
        x, y = 5.0, 53.0
        if ":warlord:" in model_id:
            x += offset[0] / 25.4
            y += offset[1] / 25.4
        return Pose.at(x, y) if player == "player-a" else Pose.at(44 - x, 60 - y)

    rejected = 0
    for step in range(1, 10):
        req = session.advance_until_decision_or_terminal().decision_request
        assert req is not None
        if req.decision_type == "submit_deployment_placement":
            context = DeploymentPlacementRequest.from_decision_request_payload(req.payload)
            if context.unit_instance_id.endswith(":warlord"):
                offset = overlap
                saved = session.to_persistence_payload()
                invalid = session.submit_parameterized_payload(
                    request_id=req.request_id,
                    result_id=f"invalid:{step}",
                    payload=deployment_placement_payload_for_request(
                        session.lifecycle, request=req, pose_factory=place
                    ),
                )
                assert invalid.status_kind is LifecycleStatusKind.INVALID
                assert [
                    v["violation_code"]
                    for v in json.loads(json.dumps(invalid.payload))["violations"]
                ] == ["model_overlap"]
                assert saved == session.to_persistence_payload()
                rejected += 1
            offset = clear
            status = session.submit_parameterized_payload(
                request_id=req.request_id,
                result_id=f"place:{step}",
                payload=deployment_placement_payload_for_request(
                    session.lifecycle, request=req, pose_factory=place
                ),
            )
        else:
            assert req.decision_type in ("select_secondary_missions", "select_deployment_unit")
            status = session.submit_option(
                request_id=req.request_id,
                result_id=f"pick:{step}",
                option_id="fixed:assassination:bring_it_down"
                if req.decision_type == "select_secondary_missions"
                else req.options[0].option_id,
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID
    assert rejected == 2
    final: dict[str, Any] = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(deepcopy(final))
    assert restored.to_persistence_payload() == final
    state = restored.lifecycle.state
    assert state is not None
    for army in state.army_definitions:
        (frame,) = present_geometry_models_for_rules_unit(
            state=state, unit_instance_id=army.army_id + ":source-one"
        )
        assert frame.measures_every_part
        assert frame.body_parts
    replay = ReplayRunner(ReplayArtifact.from_payload(deepcopy(final["replay_artifact"]))).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == final["event_log_hash"]
