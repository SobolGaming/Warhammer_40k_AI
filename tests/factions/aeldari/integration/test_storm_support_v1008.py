"""December private projection. No stock, fieldability or psychic rule claim."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


def _support_config() -> GameConfig:
    raw = (Path(__file__).parents[3] / "data/storm-support-v1008.json").read_bytes()
    pin = sha256(raw).hexdigest()
    assert pin == "4835ddc2e586397e229a33feeac1dc7888e8c0cc0a76b71ef5b2a360632405dd"
    data = json.loads(raw)
    base, models = prices.roster_catalog("anvanth-11th")
    catalog = replace(
        base,
        catalog_id="private-storm",
        source_package_id="private-storm-support:" + pin,
        datasheets=base.datasheets
        + tuple(DatasheetDefinition.from_payload(x) for x in data["sheets"]),
        wargear=base.wargear + tuple(Wargear.from_payload(x) for x in data["gear"]),
    )
    geometry = models + tuple(ModelGeometryCatalogRecord.from_payload(x) for x in data["geometry"])
    reqs = {k: ArmyMusterRequest.from_payload(v) for k, v in data["requests"].items()}
    mfm = prices.source_package().faction_by_id("aeldari")
    for key, req in reqs.items():
        row = mfm.unit_by_id(key)
        grant = row.leader_allowance if key == "farseer" else row.support_allowance
        assert grant is not None
        assert "storm-guardians" in grant.allowed_bodyguard_unit_ids
        assert req.unit_selections[2] == reqs["warlock"].unit_selections[2]
    psyker = reqs["farseer"]
    owner = reqs["warlock"]
    (seer_price,) = (row for row in psyker.unit_points if row.unit_selection_id == "subject")
    first = replace(
        owner,
        source_package_id=catalog.source_package_id,
        unit_selections=(
            *owner.unit_selections,
            replace(psyker.unit_selections[1], unit_selection_id="seer"),
        ),
        unit_points=(*owner.unit_points, replace(seer_price, unit_selection_id="seer")),
        attachment_declarations=(
            *owner.attachment_declarations,
            replace(psyker.attachment_declarations[0], source_unit_selection_id="seer"),
        ),
    )
    second = replace(
        reqs["warlock-conclave"],
        source_package_id=catalog.source_package_id,
        army_id="second",
        player_id="opponent",
    )
    for request, total in ((first, 270), (second, 225)):
        points = calculate_mfm_army_points(catalog=catalog, request=request)
        assert points.matches_roster_points(request)
        assert points.total_points == total
    layout = "reconnaissance-vs-reconnaissance-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        attacker_player_id="owner",
        defender_player_id="opponent",
        attacker_force_disposition_id="reconnaissance",
        defender_force_disposition_id="reconnaissance",
    )
    return GameConfig(
        game_id="storm-support",
        private_rng_seed="49" * 32,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
        army_catalog=catalog,
        army_muster_requests=(first, second),
        player_ids=("owner", "opponent"),
        turn_order=("owner", "opponent"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=geometry,
        mission_setup=mission,
    )


def _with_formation(
    catalog: ArmyCatalog,
    roster: ArmyMusterRequest,
    *,
    leader: str,
    support: str,
    squad: str,
    total: int,
    leads_support: bool,
) -> tuple[ArmyMusterRequest, set[str]]:
    """Use minimum printed compositions and both independent attachment grants."""
    prefix = "draft-sheet:40k-app:v1008:aeldari/units/"
    mfm = prices.source_package().faction_by_id("aeldari")
    leads = mfm.unit_by_id(leader).leader_allowance
    supports = mfm.unit_by_id(support).support_allowance
    assert leads is not None
    assert supports is not None
    assert set(leads.allowed_bodyguard_unit_ids) == ({support, squad} if leads_support else {squad})
    assert supports.allowed_bodyguard_unit_ids == (squad,)
    units: list[UnitMusterSelection] = []
    sources = set[str]()
    for key in (leader, support, squad):
        sheet = catalog.datasheet_by_id(prefix + key)
        units.append(
            UnitMusterSelection(
                key,
                sheet.datasheet_id,
                tuple(
                    ModelProfileSelection(p.model_profile_id, p.min_models)
                    for p in sheet.composition
                ),
            )
        )
        if key != squad:
            (eligibility,) = sheet.attachment_eligibilities
            target = eligibility.target_for_bodyguard_datasheet_id(prefix + squad)
            assert target is not None
            sources.update(target.source_ids)
            if key == leader and leads_support:
                direct = eligibility.target_for_bodyguard_datasheet_id(prefix + support)
                assert direct is not None
                assert len(direct.source_ids) == 2
                assert sources.isdisjoint(direct.source_ids)
    assert len(sources) == 4
    draft = replace(
        roster,
        unit_points=(),
        points_source_package_id=None,
        unit_selections=(*roster.unit_selections, *units),
        attachment_declarations=(
            *roster.attachment_declarations,
            AttachmentDeclaration(leader, squad),
            AttachmentDeclaration(support, squad),
        ),
    )
    priced = calculate_mfm_army_points(catalog=catalog, request=draft)
    assert priced.total_points == total
    return replace(
        draft,
        unit_points=priced.roster_unit_point_values(),
        points_source_package_id=roster.points_source_package_id,
    ), sources


def _skyrunners(
    catalog: ArmyCatalog, roster: ArmyMusterRequest
) -> tuple[ArmyMusterRequest, set[str], ArmyMusterRequest]:
    """Keep the legal formation and the overlapping declaration distinct."""
    shared, sky_sources = _with_formation(
        catalog,
        roster,
        leader="farseer-skyrunner",
        support="warlock-skyrunners",
        squad="windriders",
        total=410,
        leads_support=True,
    )
    chain = (
        *roster.attachment_declarations,
        AttachmentDeclaration("farseer-skyrunner", "warlock-skyrunners"),
        AttachmentDeclaration("warlock-skyrunners", "windriders"),
    )
    nested = replace(shared, attachment_declarations=chain)
    return shared, sky_sources, nested


def test_support_is_mandatory_and_distinct_from_optional_leader() -> None:
    config = _support_config()
    catalog = config.army_catalog
    assert catalog is not None
    assert not config.allow_legacy_non_strict_rosters
    by_player = {r.player_id: r for r in config.army_muster_requests}
    first, second = by_player["owner"], by_player["opponent"]

    def refuse(bad: ArmyMusterRequest, reason: str) -> None:
        before = bad.to_payload()
        report = validate_roster_legality(
            catalog=catalog, request=bad, model_geometries=config.model_geometries
        )
        assert [v.violation_code for v in report.violations] == ["attachment_declaration_invalid"]
        with pytest.raises(ArmyMusteringError, match=reason):
            muster_army(catalog=catalog, request=bad, model_geometries=config.model_geometries)
        assert bad.to_payload() == before

    for request in (first, second):
        declarations = {a.source_unit_selection_id: a for a in request.attachment_declarations}
        support = declarations.pop("subject")
        rest = tuple(declarations.values())
        if rest:
            optional = replace(request, attachment_declarations=(support,))
            solo = muster_army(
                catalog=catalog, request=optional, model_geometries=config.model_geometries
            )
            (joined,) = solo.attached_units
            assert joined.leader_unit_instance_ids == ()
            assert joined.support_unit_instance_ids == (request.army_id + ":subject",)
        refuse(replace(request, attachment_declarations=rest), "Support units must")
        refuse(
            replace(
                request,
                attachment_declarations=(
                    replace(support, bodyguard_unit_selection_id="lead"),
                    *rest,
                ),
            ),
            "not allowed",
        )
    (conclave_price,) = (row for row in second.unit_points if row.unit_selection_id == "subject")
    duplicate = replace(
        first,
        unit_selections=(
            *first.unit_selections,
            replace(second.unit_selections[1], unit_selection_id="conclave"),
        ),
        unit_points=(
            *first.unit_points,
            replace(conclave_price, unit_selection_id="conclave"),
        ),
        attachment_declarations=(
            *first.attachment_declarations,
            replace(second.attachment_declarations[0], source_unit_selection_id="conclave"),
        ),
    )
    refuse(duplicate, "one Support")
    knights, knight_sources = _with_formation(
        catalog,
        first,
        leader="clanblade",
        support="stonesinger",
        squad="dragon-knights",
        total=480,
        leads_support=False,
    )
    for source in ("clanblade", "stonesinger"):
        other = tuple(
            a for a in knights.attachment_declarations if a.source_unit_selection_id != source
        )
        if source == "stonesinger":
            refuse(replace(knights, attachment_declarations=other), "Support units must")
        refuse(
            replace(
                knights, attachment_declarations=(*other, AttachmentDeclaration(source, "lead"))
            ),
            "not allowed",
        )
    shared, sky_sources, nested = _skyrunners(catalog, second)
    refuse(nested, "multiple attached units")
    direct = AttachmentDeclaration("farseer-skyrunner", "warlock-skyrunners")
    refuse(
        replace(
            shared,
            unit_selections=tuple(
                u for u in shared.unit_selections if u.unit_selection_id != "windriders"
            ),
            unit_points=tuple(p for p in shared.unit_points if p.unit_selection_id != "windriders"),
            attachment_declarations=(*second.attachment_declarations, direct),
        ),
        "Support units must",
    )
    config = replace(config, army_muster_requests=(knights, shared))
    session = LocalGameSession()
    session.start(config)
    pending = session.advance_until_decision_or_terminal().decision_request
    assert pending is not None
    assert pending.decision_type == "select_secondary_missions"
    state = session.lifecycle.state
    assert state is not None
    for request in (first, second):
        army = state.army_definition_for_player(request.player_id)
        assert army is not None
        assert army.roster_legality_report.is_legal
        prefix = army.army_id + ":"
        formations = {f.bodyguard_unit_instance_id: f for f in army.attached_units}
        assert len(formations) == len(army.attached_units)
        pair = formations.pop(prefix + "recipient")
        if request == first:
            squad, leader, support_id = "dragon-knights", "clanblade", "stonesinger"
            formation_sources = knight_sources
        else:
            squad, leader, support_id = "windriders", "farseer-skyrunner", "warlock-skyrunners"
            formation_sources = sky_sources
        joined_squad = formations.pop(prefix + squad)
        assert joined_squad.leader_unit_instance_ids == (prefix + leader,)
        assert joined_squad.support_unit_instance_ids == (prefix + support_id,)
        assert set(joined_squad.attachment_source_ids) == formation_sources
        assert len(army.unit_by_id(prefix + squad).own_models) == 3
        assert (
            sum(
                len(army.unit_by_id(i).own_models) for i in joined_squad.component_unit_instance_ids
            )
            == 5
        )
        assert not formations
        assert pair.support_unit_instance_ids == (prefix + "subject",)
        assert pair.leader_unit_instance_ids == ((prefix + "seer",) if request == first else ())
        assert pair.bodyguard_unit_instance_id == prefix + "recipient"
        assert len(army.unit_by_id(prefix + "recipient").own_models) == 11
        assert len(army.unit_by_id(prefix + "subject").own_models) == (1 if request == first else 2)
        expected = set[str]()
        for selection in request.unit_selections:
            if selection.unit_selection_id in ("subject", "seer"):
                (eligibility,) = catalog.datasheet_by_id(
                    selection.datasheet_id
                ).attachment_eligibilities
                target = eligibility.target_for_bodyguard_datasheet_id(
                    request.unit_selections[2].datasheet_id
                )
                assert target is not None
                expected.update(target.source_ids)
        assert len(expected) == (4 if request == first else 2)
        assert set(pair.attachment_source_ids) == expected
    stale = session.lifecycle.to_payload()
    assert stale["config"] is not None
    stored = next(
        r for r in stale["config"]["army_muster_requests"] if r["player_id"] == second.player_id
    )
    stored["attachment_declarations"] = nested.to_payload()["attachment_declarations"]
    with pytest.raises(GameLifecycleError, match="army muster requests are invalid"):
        GameLifecycle.from_payload(stale)
    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    restored.submit_option(
        request_id=pending.request_id, result_id="fixed", option_id=pending.options[0].option_id
    )
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="mandatory-support")
    ).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == 1
