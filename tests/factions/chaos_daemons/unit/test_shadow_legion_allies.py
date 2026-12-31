"""Ordinary December Thralls, including mixed bodies, legal leaders and pricing."""

from dataclasses import replace
from math import isclose
from pathlib import Path

import pytest

from tests.factions.chaos_daemons.december_game import december_config, december_config_with_cavalry
from tests.support.section12_fixtures import events as _move_events
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.model_geometry_catalog import GeometryReviewStatus
from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import ArmyPointsError, calculate_mfm_army_points
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListError,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as mfm
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    shadow_legion_allies_v1008 as allies,
)

COSTS = {
    "dark-apostle": 70,
    "chaos-lord": 95,
    "chaos-lord-in-terminator-armour": 90,
    "chaos-lord-with-jump-pack": 75,
    "master-of-possession": 65,
    "sorcerer-in-terminator-armour": 85,
    "legionaries": 85,
    "chaos-terminator-squad": 185,
    "chosen": 130,
    "havocs": 125,
    "possessed": 120,
    "raptors": 105,
    "warp-talons": 115,
    "cultist-firebrand": 45,
    "dark-commune": 90,
    "traitor-enforcer": 70,
    "cultist-mob": 50,
    "accursed-cultists": 90,
    "fellgor-beastmen": 60,
    "traitor-guardsmen-squad": 65,
}
DAMNED = {
    "cultist-firebrand",
    "dark-commune",
    "traitor-enforcer",
    "cultist-mob",
    "accursed-cultists",
    "fellgor-beastmen",
    "traitor-guardsmen-squad",
}


def test_admitted_allies_retain_mixed_footprints() -> None:
    catalog, geometry = mfm.roster_catalog("monster-mash")
    sheets = {
        d.datasheet_id: d for d in catalog.datasheets if d.datasheet_id.startswith("csm-v1008:")
    }
    assert set(sheets) == {"csm-v1008:" + slug for slug in COSTS}
    profiles = {p.model_profile_id: p for sheet in sheets.values() for p in sheet.model_profiles}
    records = [r for r in geometry if r.model_profile_id in profiles]
    assert len(records) == len(profiles) == 39
    assert {r.model_profile_id for r in records} == set(profiles)
    for record in records:
        assert len(record.evidence) == 2
        assert {e.reviewer_status for e in record.evidence} == {
            GeometryReviewStatus.ACCEPTED,
            GeometryReviewStatus.PROVISIONAL_ESTIMATE,
        }
    for slug, diameters in [
        ("dark-apostle", [25, 25, 40]),
        ("dark-commune", [28.5, 28.5, 32, 32, 32]),
        ("traitor-enforcer", [32, 40]),
        ("accursed-cultists", [25, 40]),
    ]:
        assert (
            sorted(
                float(p.base_size.diameter_mm or 0)
                for p in sheets["csm-v1008:" + slug].model_profiles
            )
            == diameters
        )
    for slug in COSTS:
        sheet = sheets["csm-v1008:" + slug]
        assert ("DAMNED" in sheet.keywords.keywords) == (slug in DAMNED)
        assert sheet.keywords.faction_keywords == ("HERETIC ASTARTES",)
        assert sheet.source_ids == ("40k-app:v1008:chaos-space-marines:" + slug,)


def _selection(config: GameConfig, slug: str, *, full: bool = False) -> PlayerArmyListUnit:
    if slug == "sorcerer":
        assert not full
        return PlayerArmyListUnit(
            declared_points=65,
            selection=UnitMusterSelection(
                unit_selection_id=slug,
                datasheet_id="000000938",
                model_profile_selections=(ModelProfileSelection("000000938:sorcerer", 1),),
            ),
        )
    sheet = config.army_catalog.datasheet_by_id("csm-v1008:" + slug)
    priced = {
        "chaos-lord": 95,
        "chaos-terminator-squad": 390,
        "chosen": 260,
        "possessed": 260,
        "raptors": 210,
        "warp-talons": 290,
        "legionaries": 165,
        "cultist-mob": 90,
        "accursed-cultists": 185,
    }
    return PlayerArmyListUnit(
        declared_points=priced[slug] if full else COSTS[slug],
        selection=UnitMusterSelection(
            unit_selection_id=slug,
            datasheet_id=sheet.datasheet_id,
            model_profile_selections=tuple(
                ModelProfileSelection(c.model_profile_id, c.max_models if full else c.min_models)
                for c in sheet.composition
            ),
        ),
    )


def _request(
    config: GameConfig,
    slugs: tuple[str, ...],
    *,
    attachments: tuple[tuple[str, str], ...] = (),
    full: bool = False,
    misprice_last: bool = False,
) -> ArmyMusterRequest:
    cavalry = player_army_list_from_json_bytes(mfm.roster_bytes("cavalcade-shadow-bloodthirster"))
    (lord,) = tuple(u for u in cavalry.units if u.selection.unit_selection_id == "belakor")
    units = (lord, *(_selection(config, k, full=full) for k in slugs))
    if misprice_last:
        units = (*units[:-1], replace(units[-1], declared_points=units[-1].declared_points + 5))
    roster = replace(
        cavalry,
        army_list_id="legion-stock-references",
        provenance=replace(cavalry.provenance, source_format="test-variant-of-december-cavalcade"),
        units=units,
        declared_total_points=sum(unit.declared_points for unit in units),
        detachment_selection=replace(cavalry.detachment_selection, enhancement_ids=()),
        attachment_declarations=tuple(AttachmentDeclaration(i, j) for i, j in attachments),
        enhancement_assignments=(),
    )
    return army_muster_request_from_player_army_list(
        catalog=config.army_catalog, army_list=roster, army_id="cav", player_id="player-b"
    )


def _muster(config: GameConfig, request: ArmyMusterRequest) -> ArmyDefinition:
    return muster_army(
        catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
    )


GROUPS = (
    (
        ("dark-apostle", "legionaries", "chaos-lord", "chosen", "havocs"),
        (("dark-apostle", "legionaries"), ("chaos-lord", "chosen")),
    ),
    (
        (
            "chaos-lord-in-terminator-armour",
            "chaos-terminator-squad",
            "chaos-lord-with-jump-pack",
            "raptors",
            "warp-talons",
        ),
        (
            ("chaos-lord-in-terminator-armour", "chaos-terminator-squad"),
            ("chaos-lord-with-jump-pack", "raptors"),
        ),
    ),
    (
        ("sorcerer-in-terminator-armour", "master-of-possession", "possessed", "fellgor-beastmen"),
        (("master-of-possession", "possessed"),),
    ),
    (
        (
            "dark-commune",
            "cultist-mob",
            "cultist-firebrand",
            "accursed-cultists",
            "traitor-enforcer",
            "traitor-guardsmen-squad",
        ),
        (
            ("dark-commune", "cultist-mob"),
            ("cultist-firebrand", "accursed-cultists"),
            ("traitor-enforcer", "traitor-guardsmen-squad"),
        ),
    ),
)


def test_shadow_legion_retinues_stay_with_their_physical_formation() -> None:
    from tests.deployment_submission_helpers import deployment_proposal_for_request
    from tests.support.section02_consumers import payload_object
    from tests.support.section11_fixtures import begin, choose
    from warhammer40k_core.engine.deployment import (
        DeploymentPlacementRequest,
        DeploymentPlacementViolationCode,
        resolve_deployment_placement,
    )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.reserves import ReserveUnitPointValue
    from warhammer40k_core.geometry.pose import Pose

    config = december_config()
    pairs = (
        ("dark-apostle", "legionaries"),
        ("traitor-enforcer", "traitor-guardsmen-squad"),
        ("dark-commune", "cultist-mob"),
    )
    own = _request(config, tuple(slug for pair in pairs for slug in pair), attachments=pairs)
    quote = calculate_mfm_army_points(catalog=config.army_catalog, request=own)
    assert quote.matches_roster_points(own)
    assert quote.total_points == 820
    opponent = config.army_muster_requests[0]
    costs = tuple(
        ReserveUnitPointValue("cav:" + p.unit_selection_id, p.points, p.source_id)
        for p in own.unit_points
    )
    session = LocalGameSession()
    session.start(replace(config, army_muster_requests=(opponent, own), reserve_unit_points=costs))
    for i in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"fixed-{i}")
    choose(session, "complete_reserve_declarations", result_id="finish-a")
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player(own.player_id)
    assert army is not None
    army.roster_legality_report.assert_legal()
    prefix = "declare_strategic_reserves:"
    reserved = set[str]()
    for (leader, guard), price, count in zip(pairs[:2], (155, 135), (8, 20), strict=True):
        request = begin(session)
        assert request.actor_id == own.player_id
        group = "attached-unit:cav:" + guard
        for slug in (leader, guard):
            uid = "cav:" + slug
            assert prefix + uid not in {o.option_id for o in request.options}
            reserved.update(army.source_unit_by_id(uid).own_model_ids())
        offer = payload_object(request.option_by_id(prefix + group).payload)
        assert offer["unit_points"] == price
        choose(session, prefix + group, result_id="reserve-" + guard)
        route = state.reserve_state_for_unit(group)
        assert route is not None
        assert route.points_contribution == price
        assert len(reserved) == count
        assert set(state.unarrived_reserve_model_ids()) == reserved
    choose(session, "complete_reserve_declarations", result_id="finish-b")
    session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    deploy = begin(session)
    assert {o.option_id for o in deploy.options} == {
        "deploy:cav:belakor",
        "deploy:attached-unit:cav:cultist-mob",
    }
    request = choose(session, "deploy:attached-unit:cav:cultist-mob", result_id="deploy-commune")
    ctx = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
    state = session.lifecycle.state
    assert state is not None
    commune = army.source_unit_by_id("cav:dark-commune")
    mob = army.source_unit_by_id("cav:cultist-mob")
    assert len(commune.own_models) == 5
    assert len(mob.own_models) == 10
    models = set(commune.own_model_ids() + mob.own_model_ids())
    assert set(ctx.model_instance_ids) == models
    (witch,) = (m for m in commune.own_models if "PSYKER" in m.keywords)
    assert "CHARACTER" not in witch.keywords
    proposal = deployment_proposal_for_request(
        session.lifecycle,
        request=request,
        pose_factory=lambda i, a, m: Pose.at(2 + 1.6 * (i % 5), 1.5 + 1.6 * (i // 5)),
    )
    partial = replace(
        proposal,
        model_placements=tuple(
            p for p in proposal.model_placements if p.model_instance_id != witch.model_instance_id
        ),
    )
    result = resolve_deployment_placement(
        state=state, ruleset_descriptor=config.ruleset_descriptor, request=ctx, proposal=partial
    )
    assert {v.violation_code for v in result.violations} == {
        DeploymentPlacementViolationCode.MODEL_SET_DRIFT
    }, result.violations
    before = session.to_persistence_payload()
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="missing-witch",
        payload=validate_json_value(partial.to_payload()),
    )
    assert status.status_kind == LifecycleStatusKind.INVALID
    assert session.to_persistence_payload() == before
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="complete-commune",
        payload=validate_json_value(proposal.to_payload()),
    )
    assert status.status_kind not in {
        LifecycleStatusKind.INVALID,
        LifecycleStatusKind.UNSUPPORTED,
    }, status
    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    after = restored.lifecycle.state
    assert after is not None
    board = after.battlefield_state
    assert board is not None
    assert set(board.placed_model_ids()) == models
    assert set(after.unarrived_reserve_model_ids()) == reserved
    assert after.army_definition_for_player(own.player_id) == army
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="allied-retinues")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == 8
    assert isinstance(checkpoint, dict)
    assert replay.final_event_log_hash == checkpoint["event_log_hash"]


def test_shadow_legion_admits_named_and_damned_assemblies() -> None:
    config = december_config()
    assert {s for slugs, _ in GROUPS for s in slugs} == set(COSTS)
    assert config.model_geometries is not None
    geometries = {r.model_profile_id: r for r in config.model_geometries}
    for slugs, attachments in GROUPS:
        request = _request(config, slugs, attachments=attachments)
        army = _muster(config, request)
        assert army.roster_legality_report.is_legal
        assert ArmyDefinition.from_payload(army.to_payload()) == army
        total = calculate_mfm_army_points(catalog=config.army_catalog, request=request).total_points
        assert total == 390 + sum(COSTS[k] for k in slugs)
        for slug in slugs:
            (u,) = tuple(unit for unit in army.units if unit.unit_instance_id == "cav:" + slug)
            assert u.faction_keywords == ("HERETIC ASTARTES",)
            assert set(u.keywords) >= {"SHADOW LEGION", "UNDIVIDED", "DEEP STRIKE"}
            assert unit_has_deep_strike(u)
            assert ("DAMNED" in u.keywords) == (slug in DAMNED)
            for body in u.own_models:
                record = geometries[body.model_profile_id]
                assert body.geometry.height_inches == record.height.height_inches
                if slug == "cultist-firebrand":
                    assert body.base_size.diameter_mm == 32
                    assert isclose(body.geometry.height_inches, 55 / 25.4)
                if slug in ("dark-commune", "traitor-enforcer", "dark-apostle"):
                    role = body.model_profile_id.rsplit(":", 1)[1]
                    assert ("CHARACTER" in body.keyword_assignment.keywords) == (
                        role in ("cult-demagogue", "traitor-enforcer", "dark-apostle")
                    )
                    assert ("PSYKER" in body.keyword_assignment.keywords) == (role == "mindwitch")


def test_shadow_legion_registered_bodyguards_follow_matched_play_allowances() -> None:
    config = december_config()
    ledger = mfm.roster_prices("chaos-space-marines").faction_by_id("chaos-space-marines")
    # Exercise the intersection with purchased stock. The printed lists also
    # cover units that the allied catalog cannot yet muster.
    guards = (
        "accursed-cultists",
        "chosen",
        "cultist-mob",
        "legionaries",
        "possessed",
        "havocs",
        "raptors",
    )
    for leader in ("chaos-lord", "dark-apostle", "master-of-possession", "sorcerer"):
        allowance = ledger.unit_by_id(leader).leader_allowance
        assert allowance is not None
        allowed = set(mfm.matched_play_bodyguard_ids(allowance))
        selection = _selection(config, leader).selection
        sheet = config.army_catalog.datasheet_by_id(selection.datasheet_id)
        (grant,) = sheet.attachment_eligibilities
        assert all(allowance.source_id in target.source_ids for target in grant.targets)
        for guard in guards:
            request = _request(config, (leader, guard), attachments=((leader, guard),))
            if guard not in allowed:
                separate = replace(request, attachment_declarations=())
                assert _muster(config, separate).roster_legality_report.is_legal
                with pytest.raises(ArmyMusteringError, match="bodyguard datasheet is not allowed"):
                    _muster(config, request)
                continue
            army = _muster(config, request)
            assert army.roster_legality_report.is_legal
            (formation,) = army.attached_units
            assert formation.leader_unit_instance_ids == ("cav:" + leader,)
            assert formation.bodyguard_unit_instance_id == "cav:" + guard
            assert ArmyDefinition.from_payload(army.to_payload()) == army


def test_shadow_legion_stock_guardrails() -> None:
    config = december_config()
    catalog = config.army_catalog
    ally = "cultist-firebrand"
    request = _request(config, (ally, "cultist-mob"))
    wrong = replace(
        request,
        detachment_selection=replace(
            request.detachment_selection, detachment_ids=("daemonic-incursion",)
        ),
    )
    with pytest.raises(ArmyPointsError, match="Shadow Legion ally"):
        calculate_mfm_army_points(catalog=catalog, request=wrong)
    impostor = replace(
        catalog,
        datasheets=tuple(
            replace(
                s,
                keywords=replace(
                    s.keywords, keywords=tuple(k for k in s.keywords.keywords if k != "DAMNED")
                ),
            )
            if s.datasheet_id == "csm-v1008:" + ally
            else s
            for s in catalog.datasheets
        ),
    )
    with pytest.raises(ArmyPointsError, match="Shadow Legion ally"):
        calculate_mfm_army_points(catalog=impostor, request=request)
    raw = package_artifact_bytes(
        allies.__name__.rpartition(".")[0], "december_2026/shadow-legion-allies.json"
    )
    with pytest.raises(SourcePackageArtifactError, match="digest"):
        allies.load_assemblies(raw + b" ")
    bad = _request(config, (ally, "legionaries"), attachments=((ally, "legionaries"),))
    with pytest.raises(ArmyMusteringError, match="bodyguard datasheet is not allowed"):
        _muster(config, bad)
    with pytest.raises(PlayerArmyListError, match="declared unit points"):
        _request(config, (ally,), misprice_last=True)
    assert config.model_geometries is not None
    missing = catalog.datasheet_by_id("csm-v1008:" + ally).model_profiles[0].model_profile_id
    with pytest.raises(ArmyMusteringError, match="unit selection is invalid") as error:
        muster_army(
            catalog=catalog,
            request=request,
            model_geometries=tuple(
                r for r in config.model_geometries if r.model_profile_id != missing
            ),
        )
    assert "requires an explicit model geometry record" in str(error.value.__cause__)


def test_shadow_legion_strike_force_points_boundary() -> None:
    config = december_config()
    catalog = config.army_catalog
    # 390 + 260 + 260 with either a 90-point Mob or a 95-point Lord.
    common = ("chaos-terminator-squad", "chosen", "possessed")
    exact = _request(config, (*common, "cultist-mob"), full=True)
    assert calculate_mfm_army_points(catalog=catalog, request=exact).total_points == 1390
    assert _muster(config, exact).roster_legality_report.is_legal
    over = _request(config, (*common, "chaos-lord"), full=True)
    assert calculate_mfm_army_points(catalog=catalog, request=over).total_points == 1395
    report = validate_roster_legality(
        catalog=catalog, request=over, model_geometries=config.model_geometries
    )
    assert "shadow_legion_thralls_points_limit_exceeded" in {
        v.violation_code for v in report.violations
    }


@pytest.mark.parametrize(
    "slug", ["chaos-lord", "chaos-lord-in-terminator-armour", "chaos-lord-with-jump-pack"]
)
def test_tactical_leader_joins_exact_allied_component(slug: str) -> None:
    from warhammer40k_core.engine.faction_content.bundle import COMMAND_POLICY
    from warhammer40k_core.engine.phase import GameLifecycleError

    config = december_config()
    army = _muster(config, _request(config, (slug,)))
    carrier = army.unit_by_id("cav:" + slug)
    (grant,) = tuple(
        a
        for a in carrier.datasheet_abilities
        if a.ability_id == ("csm-v1008:" + slug + ":tactical-leader-once-per-battle-round-per-army")
    )
    assert grant.source_id == "40k-app:v1008:chaos-space-marines:" + slug
    import json

    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_sources_v1008 as sources,
    )

    raw = package_artifact_bytes(
        allies.__name__.rpartition(".")[0], "december_command_grants_2026.json"
    )
    link = json.loads(raw)["allied_tactical_leaders"]["csm-v1008:" + slug]
    (source,) = tuple(
        o
        for o in sources.source_audit(allies.AUDIT_ID).observations
        if o.source_id == link["source_id"]
    )
    assert source.source_id == "faction-app:chaos-space-marines:datasheet:" + slug
    assert source.source_observation_sha256 == link["source_observation_sha256"]
    assert grant.name + "\n\n" + grant.effect_description in source.operative_text
    assert grant.to_payload() == link["tactical_leader"]
    assert grant in COMMAND_POLICY.tactical_leader
    (binding,) = COMMAND_POLICY.cost_bindings((army,))
    assert binding.modifier_id == COMMAND_POLICY.tactical_source_rule_id + ":player-b"
    assert army.warlord_selection is not None
    assert army.warlord_selection.unit_selection_id == "belakor"
    assert all(
        not hook.hook_id.endswith(carrier.own_models[0].model_instance_id)
        for hook in COMMAND_POLICY.round_bindings((army,))
    )
    drifted = replace(
        carrier,
        datasheet_abilities=tuple(
            replace(a, effect_description="Wrong amount") if a == grant else a
            for a in carrier.datasheet_abilities
        ),
    )
    with pytest.raises(GameLifecycleError, match="Command ability descriptor drift"):
        COMMAND_POLICY.cost_bindings(
            (replace(army, units=tuple(drifted if u == carrier else u for u in army.units)),)
        )


def test_three_lords_share_one_army_discount() -> None:
    from warhammer40k_core.engine.faction_content.bundle import COMMAND_POLICY

    config = december_config()
    army = _muster(
        config,
        _request(
            config, ("chaos-lord", "chaos-lord-in-terminator-armour", "chaos-lord-with-jump-pack")
        ),
    )
    assert len(COMMAND_POLICY.cost_bindings((army,))) == 1
    negative = _muster(config, _request(config, ("cultist-firebrand",)))
    assert COMMAND_POLICY.cost_bindings((negative,)) == ()


@pytest.mark.parametrize(
    ("leader", "bodyguard"),
    [
        ("dark-apostle", "legionaries"),
        ("dark-commune", "cultist-mob"),
        ("master-of-possession", "possessed"),
        ("sorcerer", "chosen"),
    ],
)
@pytest.mark.parametrize("attached", [True, False])
def test_stock_ally_requires_its_actual_leader(leader: str, bodyguard: str, attached: bool) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.core.range_profiles import RangeProfileKind
    from warhammer40k_core.engine.attack_gathering_wound_rules import WoundGatheringContext
    from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.runtime_modifiers import (
        AdvanceRollModifierContext,
        ChargeRollModifierContext,
        HitRollModifierContext,
        SaveOptionModifierContext,
        WoundRollModifierContext,
    )
    from warhammer40k_core.engine.saves import SaveKind, save_options_for_model

    session, army = _stock_scene(leader, bodyguard, attached, BattlePhase.FIGHT)
    config = session.lifecycle.config
    state = session.lifecycle.state
    assert state is not None
    registry = runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    guard = rules_unit_view_by_id(state=state, unit_instance_id="cav:" + bodyguard)
    assert guard.is_attached_rules_unit is attached
    own = guard.unit_instance_id
    enemy = "army-alpha:guo"
    attacker = rules_unit_view_by_id(state=state, unit_instance_id=enemy).own_models[0]
    models = army.unit_by_id("cav:" + bodyguard).own_models
    victim = models[0]
    source = "40k-app:v1008:chaos-space-marines:" + leader
    if leader == "master-of-possession":
        for target, receives_bonus in [(own, attached), (enemy, False)]:
            advance = registry.advance_roll_modifiers(AdvanceRollModifierContext(state, target, ()))
            charge = registry.charge_roll_modifiers(ChargeRollModifierContext(state, target, ()))
            for group in (advance, charge):
                assert [m.operand for m in group if m.source_id == source] == (
                    [1] if receives_bonus else []
                )
        if attached:
            with pytest.raises(GameLifecycleError, match="already present"):
                registry.charge_roll_modifiers(
                    ChargeRollModifierContext(
                        state,
                        own,
                        registry.charge_roll_modifiers(ChargeRollModifierContext(state, own, ())),
                    )
                )
        return
    if leader == "dark-apostle":
        tested: set[tuple[str, bool]] = set()
        for model in (*models, *army.unit_by_id("cav:" + leader).own_models):
            for item in config.army_catalog.wargear:
                if item.wargear_id not in model.wargear_ids:
                    continue
                for weapon in item.weapon_profiles:
                    melee = weapon.range_profile.kind is RangeProfileKind.MELEE
                    phase = BattlePhase.FIGHT if melee else BattlePhase.SHOOTING
                    unit = "cav:" + (bodyguard if model in models else leader)
                    context = WoundRollModifierContext(
                        state, phase, unit, model.model_instance_id, enemy, weapon, 4, 12
                    )
                    mods = registry.wound_roll_modifiers(context)
                    expected = int(attached and melee)
                    assert [m.operand for m in mods if m.source_id == source] == (
                        [1] if expected else []
                    )
                    (binding,) = (
                        b for b in registry.all_wound_roll_bindings() if b.source_id == source
                    )
                    assert binding.gathering_handler is not None
                    assert (
                        binding.gathering_handler(
                            WoundGatheringContext(
                                state, phase, unit, model.model_instance_id, enemy, weapon
                            )
                        )
                        == expected
                    )
                    tested.add((unit, melee))
        assert {
            ("cav:" + leader, True),
            ("cav:" + bodyguard, True),
            ("cav:" + bodyguard, False),
        } <= tested
        return
    profiles = [
        p
        for item in config.army_catalog.wargear
        if item.wargear_id in attacker.wargear_ids
        for p in item.weapon_profiles
    ]
    assert {p.range_profile.kind for p in profiles} == {
        RangeProfileKind.MELEE,
        RangeProfileKind.DISTANCE,
    }
    for weapon in profiles:
        phase = (
            BattlePhase.FIGHT
            if weapon.range_profile.kind is RangeProfileKind.MELEE
            else BattlePhase.SHOOTING
        )
        if leader == "sorcerer":
            hits = registry.hit_roll_modifiers(
                HitRollModifierContext(state, enemy, attacker.model_instance_id, own, weapon, phase)
            )
            assert [m.operand for m in hits if m.source_id == source] == ([-1] if attached else [])
        else:
            assert leader == "dark-commune"
            raw = save_options_for_model(model=victim, armor_penetration=-2)
            assert all(v.save_kind != SaveKind.INVULNERABLE for v in raw)
            current = registry.modified_save_options(
                SaveOptionModifierContext(
                    state=state,
                    target_unit_instance_id=own,
                    save_options=raw,
                    source_phase=phase,
                    attacking_unit_instance_id=enemy,
                    attacker_model_instance_id=attacker.model_instance_id,
                    allocated_model_instance_id=victim.model_instance_id,
                    weapon_profile=weapon,
                )
            )
            assert [
                v.characteristic_target_number
                for v in current
                if v.save_kind == SaveKind.INVULNERABLE and source in v.source_rule_ids
            ] == ([5] if attached else [])
            assert tuple(v for v in current if v.save_kind == SaveKind.ARMOUR) == raw


def _stock_scene(
    leader: str,
    bodyguard: str,
    attached: bool,
    phase: BattlePhase,
    y0: float = 56.9,
    *,
    guo_x: float = 20.0,
    turn: str = "player-b",
    talon_target: bool = False,
    deep_strike_units: int = 0,
    check_session: bool = True,
    seed: str | None = None,
) -> tuple[LocalGameSession, ArmyDefinition]:
    from tests.factions.chaos_daemons.december_formation import formation_model_scene
    from tests.order130_helpers import session_from_casualty_checkpoint
    from warhammer40k_core.geometry.pose import Pose

    config = december_config()
    if seed is not None:
        config = replace(config, private_rng_seed=seed)
    roster = player_army_list_from_json_bytes(mfm.roster_bytes("monster-mash"))
    assert roster.warlord_selection is not None
    profile = "000001130:great-unclean-one"
    guo = PlayerArmyListUnit(
        declared_points=255,
        selection=UnitMusterSelection(
            unit_selection_id="guo",
            datasheet_id="000001130",
            model_profile_selections=(ModelProfileSelection(profile, 1),),
        ),
    )
    enemy: tuple[PlayerArmyListUnit, ...] = (guo,)
    if talon_target:
        assert bodyguard == "warp-talons"
        victim = PlayerArmyListUnit(
            declared_points=60,
            selection=UnitMusterSelection(
                unit_selection_id="caster",
                datasheet_id="000001462",
                model_profile_selections=(ModelProfileSelection("000001462:changecaster", 1),),
            ),
        )
        enemy = (*enemy, victim)
    opponent = replace(
        roster,
        army_list_id="allied-leader-opponent",
        provenance=replace(
            roster.provenance, source_format="test-variant-of-december-monster-mash"
        ),
        detachment_selection=replace(
            config.army_muster_requests[0].detachment_selection, enhancement_ids=()
        ),
        force_disposition_id=config.army_muster_requests[0].force_disposition_id,
        units=enemy,
        declared_total_points=sum(row.declared_points for row in enemy),
        warlord_selection=replace(
            roster.warlord_selection,
            unit_selection_id="guo",
            model_profile_id=profile,
            source_id="player-army-list:allied-leader-opponent:warlord",
        ),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    alpha = army_muster_request_from_player_army_list(
        catalog=config.army_catalog, army_list=opponent, army_id="army-alpha", player_id="player-a"
    )
    beta = _request(
        config,
        ((leader, bodyguard) if leader else (bodyguard,)),
        attachments=((leader, bodyguard),) if attached else (),
    )
    army = _muster(config, beta)
    assert army.roster_legality_report.is_legal
    config = replace(config, army_muster_requests=(alpha, beta))
    assert config.mission_setup is not None
    assert len(config.mission_setup.terrain_features) == 30
    poses: dict[str, tuple[Pose, ...]] = {
        "guo": (Pose.at(guo_x, 57),),
        "belakor": (Pose.at(32.085, 57),),
    }
    for name, y in ((leader, y0 + 1.75), (bodyguard, y0)):
        if not name:
            continue
        models = army.unit_by_id("cav:" + name).own_models
        poses[name] = tuple(
            Pose.at(
                5.5 + 1.4 * (i % 5) if y0 == 50.7 else 5.0 + 1.7 * (i % 5),
                y + 1.4 * (i // 5) if y0 == 50.7 else y - 1.7 * (i // 5),
            )
            for i in range(len(models))
        )
        if talon_target:
            from math import cos, sin, tau

            assert name == "warp-talons"
            assert len(models) == 5
            poses["caster"] = (Pose.at(9, 56.7),)
            poses[name] = tuple(
                Pose.at(9 + 1.85 * cos(tau * i / 5), 56.7 + 1.85 * sin(tau * i / 5))
                for i in range(5)
            )
        for pos, model in zip(poses[name], models, strict=True):
            from math import hypot

            assert model.base_size.diameter_mm is not None
            radius = model.base_size.diameter_mm / 50.8
            x, ypos = pos.position.x, pos.position.y
            assert radius < min(x, 44 - x, ypos, 60 - ypos)
            for feature in config.mission_setup.terrain_features:
                dx = abs(x - feature.footprint_center_x_inches) - feature.footprint_width_inches / 2
                dy = (
                    abs(ypos - feature.footprint_center_y_inches)
                    - feature.footprint_depth_inches / 2
                )
                assert hypot(max(dx, 0), max(dy, 0)) > radius
    life, _ = formation_model_scene(
        config=config,
        poses=poses,
        deep_strike_units=deep_strike_units,
        battle_phase=phase,
        turn_player_id=turn,
    )
    session = session_from_casualty_checkpoint(life)
    if check_session:
        session = _checked_resume(session)
    return session, army


@pytest.mark.parametrize(
    ("phase", "y0", "on_marker"),
    [
        (BattlePhase.COMMAND, 50.7, True),
        (BattlePhase.COMMAND, 56.9, False),
        (BattlePhase.SHOOTING, 50.7, True),
    ],
)
def test_cultist_mob_keeps_only_controlled_command_marker(
    phase: BattlePhase, y0: float, on_marker: bool
) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.sticky_objective_control import PhaseEndObjectiveControlContext

    session, _ = _stock_scene("", "cultist-mob", False, phase, y0)
    life = session.lifecycle
    state = life.state
    assert state is not None
    bundle = runtime_content_bundle(life)
    hooks = bundle.phase_end_objective_control_hook_registry
    source = "40k-app:v1008:chaos-space-marines:cultist-mob:for-the-dark-gods"
    assert sum(b.source_id == source for b in hooks.all_bindings()) == 1
    result = hooks.states_for(
        PhaseEndObjectiveControlContext(
            state, life.decision_controller.event_log, phase, bundle.runtime_modifier_registry
        )
    )
    sticky = [r for r in result if r.source_rule_id == source]
    assert len(sticky) == int(on_marker and phase == BattlePhase.COMMAND)
    for marker in sticky:
        assert marker.player_id == "player-b"
        assert marker.originating_unit_instance_id == "cav:cultist-mob"


@pytest.mark.parametrize(("x", "engaged"), [(15.7, True), (20.0, False)])
def test_raptor_engagement_selects_fight_start_test(x: float, engaged: bool) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.catalog_fight_start_battle_shock import descriptors
    from warhammer40k_core.engine.fight_phase_start_hooks import FightPhaseStartRequestContext
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit,
    )

    session, _ = _stock_scene("", "raptors", False, BattlePhase.FIGHT, guo_x=x, deep_strike_units=1)
    life = session.lifecycle
    state = life.state
    assert state is not None
    (target,) = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id="army-alpha:guo"
    )
    emitters = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id="cav:raptors"
    )
    distance = min(m.range_to(target) for m in emitters)
    assert distance > 0
    assert (distance <= 1) is engaged
    bundle = runtime_content_bundle(life)
    source = "40k-app:v1008:chaos-space-marines:raptors:terrifying-assault"
    (rule,) = (
        r
        for r in descriptors(bundle.ability_indexes_by_player_id["player-b"])
        if r.source_id == source
    )
    assert rule.spec.below_half_strength_delta == 0
    assert rule.spec.individual_bearer is False
    assert all(
        r.source_id != source for r in descriptors(bundle.ability_indexes_by_player_id["player-a"])
    )
    ctx = FightPhaseStartRequestContext(
        state,
        life.decision_controller,
        life.config.ruleset_descriptor,
        life.config.army_catalog,
        bundle.runtime_modifier_registry,
        battle_shock_hooks=bundle.battle_shock_hook_registry,
    )
    candidates = bundle.fight_phase_start_hook_registry.candidates_for(ctx)
    assert [
        r.participant.player_id for r in candidates if r.participant.source_rule_id == source
    ] == (["player-b"] if engaged else [])


def test_accursed_casualty_grant_only_after_opponent_shooting() -> None:
    """Typed casualty-context contract, independent of the preceding attack."""
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.shooting_end_surge_hooks import ShootingEndSurgeContext

    session, _ = _stock_scene("", "accursed-cultists", False, BattlePhase.SHOOTING, turn="player-a")
    life = session.lifecycle
    state = life.state
    assert state is not None
    bundle = runtime_content_bundle(life)
    target = "cav:accursed-cultists"
    source = "40k-app:v1008:chaos-space-marines:accursed-cultists:howling-horde"
    hooks = bundle.shooting_end_surge_hook_registry
    assert sum(h.source_id == source for h in hooks.all_bindings()) == 1
    for victim in (target, "cav:belakor", None):
        ctx = ShootingEndSurgeContext(
            state,
            "army-alpha:guo",
            "player-a",
            "player-b",
            "surge-contract",
            (target, "cav:belakor"),
            () if victim is None else (victim,),
        )
        grants = [g for g in hooks.grants_for(ctx) if g.source_id == source]
        assert len(grants) == int(victim == target)
        for grant in grants:
            assert grant.unit_instance_id == target
            assert grant.independent_unit_reaction
            assert grant.max_distance_bonus_inches == 0


@pytest.mark.parametrize("attached", [True, False])
def test_cursed_flames_binds_only_the_actual_firebrand(attached: bool) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.catalog_post_shoot_selected_target_support import (
        effect_is_immediate_selected_target_battle_shock,
        post_shoot_selected_target_pair_is_supported,
    )
    from warhammer40k_core.engine.catalog_selected_target_effects_support import (
        catalog_selected_target_clauses_from_record,
        clause_is_post_shoot_hit_target_selection,
        selection_subject,
    )
    from warhammer40k_core.rules.rule_ir import parameter_payload

    session, _ = _stock_scene(
        "cultist-firebrand",
        "cultist-mob",
        attached,
        BattlePhase.SHOOTING,
        check_session=False,
    )
    bundle = runtime_content_bundle(session.lifecycle)
    source = "40k-app:v1008:chaos-space-marines:cultist-firebrand:cursed-flames"
    idx = bundle.ability_indexes_by_player_id
    assert all(r.definition.source_id != source for r in idx["player-a"].all_records())
    from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
    from warhammer40k_core.engine.catalog_selected_target_effects_support import (
        runtime_clause_id_from_record,
        selection_source_model_ids_for_record,
        unit_scoped_generic_records_for_timing,
    )
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("player-b")
    assert army is not None
    bearer = army.unit_by_id("cav:cultist-firebrand")
    ids = active_ability_model_ids_for_unit(state=state, unit=bearer)
    assert ids == (bearer.own_models[0].model_instance_id,)
    records = [r for r in idx["player-b"].all_records() if r.definition.source_id == source]
    assert len(records) == 2
    assert {runtime_clause_id_from_record(r) for r in records} == {
        source + ":clause:001",
        source + ":clause:002",
    }
    trigger = TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT
    guard = army.unit_by_id("cav:cultist-mob")
    assert all(
        r.definition.source_id != source
        for r in unit_scoped_generic_records_for_timing(
            ability_index=idx["player-b"],
            unit=guard,
            current_model_instance_ids=active_ability_model_ids_for_unit(state=state, unit=guard),
            trigger_kind=trigger,
        )
    )
    (record,) = (
        r
        for r in unit_scoped_generic_records_for_timing(
            ability_index=idx["player-b"],
            unit=bearer,
            current_model_instance_ids=ids,
            trigger_kind=trigger,
        )
        if r.definition.source_id == source
        and runtime_clause_id_from_record(r) == source + ":clause:001"
    )
    assert not record.disabled
    select, shock = catalog_selected_target_clauses_from_record(record)
    assert clause_is_post_shoot_hit_target_selection(select)
    assert selection_subject(select) == "this_model"
    assert select.target is not None
    assert parameter_payload(select.target.parameters) == {
        "allegiance": "enemy",
        "required_keyword": "INFANTRY",
        "target_relationship": "hit_by_those_attacks",
    }
    assert post_shoot_selected_target_pair_is_supported(
        selection_clause=select, effect_clause=shock
    )
    assert effect_is_immediate_selected_target_battle_shock(shock.effects[0])
    assert selection_source_model_ids_for_record(record, bearer, select, (shock,), ids) == ids


@pytest.mark.parametrize("attached", [False, True])
def test_chosen_grants_require_the_current_moving_rules_unit(attached: bool) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.advance_eligibility_hooks import AdvanceEligibilityContext
    from warhammer40k_core.engine.fall_back_hooks import FallBackEligibilityContext
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    session, _ = _stock_scene(
        "sorcerer",
        "chosen",
        attached,
        BattlePhase.MOVEMENT,
        check_session=False,
    )
    state = session.lifecycle.state
    assert state is not None
    bundle = runtime_content_bundle(session.lifecycle)
    chosen = rules_unit_view_by_id(state=state, unit_instance_id="cav:chosen")
    assert chosen.is_attached_rules_unit is attached
    source = "40k-app:v1008:chaos-space-marines:chosen"
    ability = "csm-v1008:chosen:chosen-marauders"
    current = state.battle_round
    assert current is not None
    probes = [
        ("player-b", chosen.unit_instance_id, current, True),
        ("player-b", chosen.unit_instance_id, current + 1, False),
        ("player-b", "cav:belakor", current, False),
        ("player-a", "army-alpha:guo", current, False),
    ]
    if not attached:
        probes.append(("player-b", "cav:sorcerer", current, False))
    for actor, unit, round_number, eligible in probes:
        advances = bundle.advance_eligibility_hook_registry.grants_for(
            AdvanceEligibilityContext(
                state, actor, round_number, unit, "advance:request", "advance:result"
            )
        )
        retreats = bundle.fall_back_hook_registry.grants_for(
            FallBackEligibilityContext(
                state, actor, round_number, unit, "retreat:request", "retreat:result"
            )
        )
        for action, grants in (("advance", advances), ("fall-back", retreats)):
            matches = [grant for grant in grants if grant.source_id == source]
            assert len(matches) == int(eligible)
            if eligible:
                (grant,) = matches
                assert grant.hook_id == ability + ":" + action
                assert grant.can_shoot
                assert grant.can_declare_charge
                assert grant.replay_payload == {
                    "source_ability_id": ability,
                    "source_unit_instance_id": "cav:chosen",
                }


@pytest.mark.parametrize(("activate", "engaged"), [(True, True), (False, True), (True, False)])
def test_chaos_lord_fight_choice(activate: bool, engaged: bool) -> None:
    """The stock Lord has two melee profiles. The Chosen keep their own profiles."""
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.effects import EffectExpiration
    from warhammer40k_core.engine.phase import LifecycleStatusKind
    from warhammer40k_core.engine.replay import ReplayRunner
    from warhammer40k_core.engine.rule_execution import rule_ir_from_execution_payload
    from warhammer40k_core.engine.rule_frequency import (
        optional_ability_frequency_unavailable_reason,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext

    source = "40k-app:v1008:chaos-space-marines:chaos-lord:chance-for-glory"
    session, army = _stock_scene(
        "chaos-lord", "chosen", True, BattlePhase.FIGHT, guo_x=15.7 if engaged else 20.0
    )
    request = session.advance_until_decision_or_terminal().decision_request
    assert request is not None
    assert request.actor_id == "player-b"
    assert request.decision_type == "select_faction_rule_fight_phase_start_option"
    info = request.payload
    assert isinstance(info, dict)
    (lord,) = army.unit_by_id("cav:chaos-lord").own_models
    assert info["source_unit_instance_id"] == "cav:chaos-lord"
    assert info["source_model_instance_id"] == lord.model_instance_id
    assert info["source_rule_id"] == source
    uid = info["source_rules_unit_instance_id"]
    assert isinstance(uid, str)
    assert uid == "attached-unit:cav:chosen"
    assert len(request.options) == 2
    (choice,) = tuple(
        o
        for o in request.options
        if isinstance(o.payload, dict) and o.payload["activate"] is activate
    )
    pending = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(pending)
    assert session.to_persistence_payload() == pending
    status = session.submit_option(
        request_id=request.request_id, result_id="glory:choice", option_id=choice.option_id
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    session.advance_until_decision_or_terminal()
    endpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(endpoint)
    assert restored.to_persistence_payload() == endpoint
    life = restored.lifecycle
    state = life.state
    assert state is not None
    assert state.current_battle_phase == (BattlePhase.FIGHT if engaged else BattlePhase.COMMAND)
    assert state.battle_round == (1 if engaged else 2)
    view = rules_unit_view_by_id(state=state, unit_instance_id=uid)
    assert view.is_attached_rules_unit
    bundle = runtime_content_bundle(life)
    events = life.decision_controller.event_log
    used = [
        e
        for e in events.records
        if e.event_type == "rule_frequency_limit_consumed"
        and isinstance(e.payload, dict)
        and e.payload["usage_key"] == info["usage_key"]
    ]
    assert len(used) == int(activate)
    (record,) = tuple(
        r
        for r in bundle.ability_indexes_by_player_id["player-b"].all_records()
        if r.record_id == info["catalog_record_id"]
    )
    ir = rule_ir_from_execution_payload(record.definition.replay_payload)
    (clause,) = ir.clauses
    assert optional_ability_frequency_unavailable_reason(
        rule_ir=ir,
        clause=clause,
        event_log=events,
        player_id="player-b",
        source_unit_instance_id=uid,
        source_model_instance_id=lord.model_instance_id,
    ) == ("frequency_limit_exhausted:battle" if activate else None)
    boosted = activate and engaged
    effects = [e for e in state.persisting_effects if e.source_rule_id == source]
    assert len(effects) == (4 if boosted else 0)
    for e in effects:
        assert e.target_unit_instance_ids == (uid,)
        assert e.expiration == EffectExpiration.end_phase(
            battle_round=1, phase=BattlePhase.FIGHT, player_id="player-b"
        )
    expected = {"Power fist": (9, 6, -3, 3), "Accursed weapon": (6, 7, -3, 2)}
    seen: set[str] = set()
    controls: set[str] = set()
    for model in view.alive_models():
        for gear in life.config.army_catalog.wargear:
            if gear.wargear_id not in model.wargear_ids:
                continue
            for w in gear.weapon_profiles:
                current = bundle.runtime_modifier_registry.modified_weapon_profile(
                    WeaponProfileModifierContext(
                        state, BattlePhase.FIGHT, uid, model.model_instance_id, "army-alpha:guo", w
                    )
                )
                if model.model_instance_id != lord.model_instance_id:
                    assert current == w
                    controls.add(w.range_profile.kind.value)
                    continue
                seen.add(w.name)
                if not boosted:
                    assert current == w
                    continue
                attacks = w.attack_profile.fixed_attacks
                damage = w.damage_profile.fixed_damage
                assert attacks is not None
                assert damage is not None
                assert (
                    current.strength.final,
                    current.attack_profile.resolve_value(attacks),
                    current.armor_penetration.final,
                    current.damage_profile.resolve_value(damage),
                ) == expected[w.name]
    assert seen == set(expected)
    assert controls == {"melee", "distance"}
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="glory")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == 1


@pytest.mark.parametrize("attached", [True, False])
def test_veterans_physical_attack_ownership(attached: bool) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.core.range_profiles import RangeProfileKind
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionContext

    session, army = _stock_scene("dark-apostle", "legionaries", attached, BattlePhase.FIGHT)
    state = session.lifecycle.state
    assert state is not None
    registry = runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    source = "csm-v1008:legionaries:veterans-of-the-long-war"
    guard = "cav:legionaries"
    leader = "cav:dark-apostle"
    enemy = "army-alpha:guo"
    current = rules_unit_view_by_id(state=state, unit_instance_id=guard)
    enemy_model = rules_unit_view_by_id(state=state, unit_instance_id=enemy).own_models[0]
    seen: set[tuple[str, bool]] = set()
    for unit_id in (guard, leader):
        uid = rules_unit_view_by_id(state=state, unit_instance_id=unit_id).unit_instance_id
        assert (uid == current.unit_instance_id) == (attached or unit_id == guard)
        for model in army.unit_by_id(unit_id).own_models:
            for item in session.lifecycle.config.army_catalog.wargear:
                if item.wargear_id not in model.wargear_ids:
                    continue
                for profile in item.weapon_profiles:
                    melee = profile.range_profile.kind is RangeProfileKind.MELEE
                    seen.add((unit_id, melee))
                    ctx = AttackRerollPermissionContext(
                        state,
                        "player-b",
                        uid,
                        model.model_instance_id,
                        enemy,
                        BattlePhase.FIGHT,
                        "attack_sequence.wound",
                        "attack_sequence.wound",
                        profile,
                    )
                    grants = [
                        r
                        for r in registry.attack_reroll_permission_contexts(ctx)
                        if r.permission.source_id == source
                    ]
                    assert len(grants) == int(melee and (attached or unit_id == guard))
                    if not grants:
                        continue
                    assert grants[0].source_payload["source_unit_instance_id"] == guard
                    assert grants[0].source_payload["conditional_wound_reroll"] == {
                        "reroll_unmodified_values": [1],
                        "full_reroll_if_target_within_objective_range": True,
                    }
                    for other in (
                        replace(ctx, player_id="player-a"),
                        replace(ctx, source_phase=BattlePhase.SHOOTING),
                        replace(ctx, target_unit_instance_id="cav:belakor"),
                        replace(ctx, attacker_model_instance_id=enemy_model.model_instance_id),
                        replace(ctx, attacker_model_instance_id=None),
                        replace(
                            ctx,
                            roll_type="attack_sequence.hit",
                            timing_window="attack_sequence.hit",
                        ),
                    ):
                        assert not any(
                            r.permission.source_id == source
                            for r in registry.attack_reroll_permission_contexts(other)
                        )
    assert {(leader, True), (guard, True), (guard, False)} <= seen


@pytest.mark.parametrize(("x", "in_range"), [(20.9, True), (21.1, False)])
def test_fearsome_distance_and_owner(x: float, in_range: bool) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.battle_shock import (
        BattleShockTestReason,
        BattleShockTestRequest,
        battle_shock_leadership_target_for_rules_unit,
    )
    from warhammer40k_core.engine.battle_shock_hooks import BattleShockModifierContext
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.unit_state import BelowHalfStrengthContext

    session, _ = _stock_scene(
        "chaos-lord-with-jump-pack",
        "raptors",
        True,
        BattlePhase.FIGHT,
        guo_x=x,
        deep_strike_units=2,
        check_session=False,
    )
    state = session.lifecycle.state
    assert state is not None
    source = rules_unit_view_by_id(state=state, unit_instance_id="cav:raptors")
    assert source.is_attached_rules_unit
    enemy = "army-alpha:guo"
    (target,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=enemy)
    distance = min(
        m.range_to(target)
        for m in placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=source.unit_instance_id
        )
    )
    assert 5.7 < distance < 6.3
    assert (distance <= 6) == in_range
    bundle = runtime_content_bundle(session.lifecycle)
    registry = bundle.battle_shock_hook_registry
    for uid, owner in ((enemy, "player-a"), (source.unit_instance_id, "player-b")):
        subject = rules_unit_view_by_id(state=state, unit_instance_id=uid)
        ids = tuple(m.model_instance_id for m in subject.alive_models())
        request = BattleShockTestRequest.for_unit(
            request_id="fearsome:distance",
            game_id=state.game_id,
            battle_round=state.battle_round,
            player_id=owner,
            unit_instance_id=uid,
            reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
            leadership_target=battle_shock_leadership_target_for_rules_unit(
                subject,
                current_model_ids=ids,
                ability_index=bundle.ability_indexes_by_player_id[owner],
                state=state,
                runtime_modifier_registry=bundle.runtime_modifier_registry,
            ),
            below_half_strength_context=BelowHalfStrengthContext.from_rules_unit(
                rules_unit=subject,
                starting_strength=state.starting_strength_record_for_unit(uid),
                current_model_ids=ids,
            ),
        )
        context = BattleShockModifierContext(state, request, "player-b", BattlePhase.FIGHT, ())
        results = [
            m.operand
            for m in registry.modifiers_for(context)
            if m.source_id == "csm-v1008:raptors:fearsome"
        ]
        assert results == ([-1] if uid == enemy and in_range else [])


def test_stabilisation_talons_matches_only_the_equipped_ranged_profile() -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.catalog_modifier_ignore import (
        ModifierIgnoreKind,
        modifier_ignore_permissions_for_subject,
    )
    from warhammer40k_core.engine.modifier_permission_context import ModifierPermissionAttackContext

    session, army = _stock_scene("", "havocs", False, BattlePhase.SHOOTING)
    state = session.lifecycle.state
    assert state is not None
    unit = army.unit_by_id("cav:havocs")
    index = runtime_content_bundle(session.lifecycle).ability_indexes_by_player_id
    source = "40k-app:v1008:chaos-space-marines:havocs:stabilisation-talons"
    assert not any(r.definition.source_id == source for r in index["player-a"].all_records())
    records = [r for r in index["player-b"].all_records() if r.definition.source_id == source]
    prefix = "csm-v1008:havocs:"
    ranged = {
        prefix + s
        for s in ("plasma-gun:standard", "plasma-gun:supercharge", "havoc-heavy-bolter:standard")
    }
    assert {r.weapon_profile_id for r in records} == ranged
    assert len(records) == 3
    kinds = (ModifierIgnoreKind.BALLISTIC_SKILL_CHARACTERISTIC, ModifierIgnoreKind.HIT_ROLL)
    count = 0
    seen: set[str] = set()
    for gear in session.lifecycle.config.army_catalog.wargear:
        if not gear.wargear_id.startswith(prefix):
            continue
        for profile in gear.weapon_profiles:
            seen.add(profile.profile_id)
            for model in unit.own_models:
                ctx = ModifierPermissionAttackContext(
                    attacking_unit_instance_id=unit.unit_instance_id,
                    attacker_model_instance_id=model.model_instance_id,
                    target_unit_instance_id="army-alpha:guo",
                    subject_role="attacker",
                    source_phase=BattlePhase.SHOOTING,
                    weapon_profile=profile,
                    attack_strength=None,
                    target_toughness=None,
                )
                for kind in (
                    *kinds,
                    ModifierIgnoreKind.WOUND_ROLL,
                    ModifierIgnoreKind.WEAPON_SKILL_CHARACTERISTIC,
                ):
                    permissions = modifier_ignore_permissions_for_subject(
                        state=state,
                        ability_index=index["player-b"],
                        unit_instance_id=unit.unit_instance_id,
                        kind=kind,
                        model_instance_id=model.model_instance_id,
                        weapon_profile_id=profile.profile_id,
                        attack_context=ctx,
                    )
                    expected = (
                        kind in kinds
                        and profile.profile_id in ranged
                        and gear.wargear_id in model.wargear_ids
                    )
                    assert len(permissions) == int(expected)
                    if expected:
                        (grant,) = permissions
                        assert grant.source_id == source
                        assert set(grant.modifier_kinds) == set(kinds)
                        assert isinstance(grant.source_context, dict)
                        assert (
                            grant.source_context["source_model_instance_id"]
                            == model.model_instance_id
                        )
                        assert (
                            grant.source_context["source_weapon_profile_id"] == profile.profile_id
                        )
                        assert grant.source_context["source_wargear_id"] == gear.wargear_id
                        count += 1
    assert seen == ranged | {
        prefix + "astartes-chainsword:standard",
        prefix + "close-combat-weapon:standard",
    }
    assert count == 12


def _offer(session: LocalGameSession) -> DecisionRequest:
    request = session.advance_until_decision_or_terminal().decision_request
    assert request is not None
    return request


def _take(session: LocalGameSession, request: DecisionRequest, option_id: str) -> None:
    status = session.submit_option(
        request_id=request.request_id,
        option_id=option_id,
        result_id=f"allied-{session.decision_record_count()}",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message


def _motion_offer(session: LocalGameSession) -> DecisionRequest:
    for _ in range(3):
        request = _offer(session)
        if request.decision_type != "select_core_ability_instance":
            return request
        assert request.actor_id == "player-b"
        assert {opt.label for opt in request.options} == {"core-deep-strike", "Deep Strike"}
        _take(session, request, min(opt.option_id for opt in request.options))
    raise AssertionError("Duplicate Deep Strike choice for the same opportunity")


def _checked_resume(session: LocalGameSession) -> LocalGameSession:
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    return restored


def _movement_replay(session: LocalGameSession, initial: int) -> None:
    restored = _checked_resume(session)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="allied-moves")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == restored.decision_record_count() - initial > 0


@pytest.mark.parametrize("charge", [False, True])
@pytest.mark.parametrize("attached", [True, False])
def test_warptime_one_whole_roll_per_leading_unit(charge: bool, attached: bool) -> None:
    leader = "sorcerer-in-terminator-armour"
    bodyguard = "chaos-terminator-squad"
    session, _ = _stock_scene(
        leader,
        bodyguard,
        attached,
        BattlePhase.CHARGE if charge else BattlePhase.MOVEMENT,
        deep_strike_units=2,
        check_session=False,
    )
    initial = session.decision_record_count()
    unit = (
        "attached-unit:cav:" + bodyguard if attached else "cav:" + (bodyguard if charge else leader)
    )
    pick = _motion_offer(session)
    assert pick.decision_type == ("select_charging_unit" if charge else "select_movement_unit")
    assert pick.actor_id == "player-b"
    _take(session, pick, unit)
    if not charge:
        advance = _motion_offer(session)
        assert advance.decision_type == "select_movement_action"
        _take(session, advance, "advance")
    request = _motion_offer(session)
    if attached:
        assert request.decision_type == "select_dice_reroll"
        session = _checked_resume(session)
        assert _offer(session) == request
        payload = request.payload
        assert isinstance(payload, dict)
        permission = payload["permission"]
        assert isinstance(permission, dict)
        indices = [0, 1] if charge else [0]
        kind = "charge_roll" if charge else "advance_roll"
        assert request.actor_id == permission["owning_player_id"] == "player-b"
        assert permission["component_selection_policy"] == "whole_roll"
        assert permission["eligible_roll_type"] == payload["roll_type"] == kind
        assert permission["timing_window"] == "after_" + kind
        source = f"40k-app:v1008:chaos-space-marines:{leader}:warptime"
        clause = "002" if charge else "001"
        assert (
            permission["source_id"]
            == f"{source}:cav:{leader}:{source}:clause:{clause}:conditional-rule:reroll"
        )
        assert payload["allowed_selections"] == [indices]
        option = "reroll:0,1" if charge else "reroll:0"
        assert [opt.option_id for opt in request.options] == ["decline", option]
        _take(session, request, option)
        request = _motion_offer(session)
    if charge:
        assert request.decision_type == "select_charge_targets"
        (target,) = tuple(
            o
            for o in request.options
            if isinstance(o.payload, dict) and o.payload.get("target_ids") == ["army-alpha:guo"]
        )
        _take(session, request, target.option_id)
        request = _motion_offer(session)
    assert request.decision_type == "submit_movement_proposal"
    (result,) = _move_events(session, "charge_roll_resolved" if charge else "advance_roll_resolved")
    assert result["unit_instance_id"] == unit
    rolls = _move_events(session, "dice_rolled")
    rerolls = _move_events(session, "dice_reroll_resolved")
    assert len(rolls) == 1 + int(attached)
    assert len(rerolls) == int(attached)
    if attached:
        assert rerolls[0]["original_result"] == rolls[0]
        replacements = rerolls[0]["rerolls"]
        assert isinstance(replacements, list)
        assert len(replacements) == 1
        row = replacements[0]
        assert isinstance(row, dict)
        assert row["selected_indices"] == ([0, 1] if charge else [0])
        assert row["replacement_result"] == rolls[1]
        assert rerolls[0]["current_values"] == rolls[1]["values"]
    _movement_replay(session, initial)


def _hunter_move(
    session: LocalGameSession,
    request: DecisionRequest,
    *,
    attached: bool,
    consolidate: bool,
) -> None:
    from tests.support.section12_fixtures import submit_move
    from warhammer40k_core.core.ruleset_descriptor import ConsolidationModeKind
    from warhammer40k_core.geometry.pathing import PathWitness
    from warhammer40k_core.geometry.pose import Pose

    assert request.actor_id == "player-b"
    assert request.decision_type == "submit_movement_proposal"
    payload = request.payload
    assert isinstance(payload, dict)
    proposal = payload["proposal_request"]
    assert isinstance(proposal, dict)
    kind = "consolidate" if consolidate else "pile_in"
    assert proposal["proposal_kind"] == kind
    assert proposal["unit_instance_id"] == (
        "attached-unit:cav:raptors" if attached else "cav:raptors"
    )
    ctx = proposal["context"]
    assert isinstance(ctx, dict)
    assert ctx["fight_movement_step"] == kind
    assert ctx["maximum_distance_inches"] == (6.0 if attached else 3.0)
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    leader = "cav:chaos-lord-with-jump-pack"
    paths: list[tuple[str, tuple[Pose, ...]]] = []
    for army in state.battlefield_state.placed_armies:
        for unit in army.unit_placements:
            if unit.unit_instance_id != "cav:raptors" and not (
                attached and unit.unit_instance_id == leader
            ):
                continue
            for model in unit.model_placements:
                pose = model.pose
                arc: tuple[Pose, ...] = (pose, pose)
                if unit.unit_instance_id == leader or (not attached and not paths):
                    v = pose.position
                    # After the two casualties the Lord must move closer to restore coherency.
                    dx = 1.7 if attached and consolidate else 0.1
                    arc = (pose, Pose.at(v.x - 1.7, v.y, v.z), Pose.at(v.x + dx, v.y, v.z))
                paths.append((model.model_instance_id, arc))
    assert len(paths) >= 2
    before = state.to_payload()
    prior = session.decision_record_count()
    result = submit_move(
        session,
        targets=("army-alpha:guo",),
        witness=PathWitness.for_paths(tuple(paths)),
        mode=ConsolidationModeKind.ONGOING if consolidate else None,
    )
    if attached:
        assert result.status_kind is not LifecycleStatusKind.INVALID, result.message
        logged = _move_events(session, "fight_movement_completed")[-1]
        assert logged["unit_instance_id"] == proposal["unit_instance_id"]
        assert logged["proposal_kind"] == kind
        resolved = logged["resolution"]
        assert isinstance(resolved, dict)
        assert resolved["maximum_distance_inches"] == 6
        return

    assert result.status_kind is LifecycleStatusKind.INVALID
    invalid = result.payload
    assert isinstance(invalid, dict)
    assert invalid["violation_code"] == "movement_distance_exceeded"
    assert session.decision_record_count() == prior + 1
    retry = _offer(session)
    assert retry.request_id == invalid["next_request_id"] != request.request_id
    assert state.to_payload() == {
        **before,
        "decision_request_count": before["decision_request_count"] + 1,
    }
    assert submit_move(session, identity="stay").status_kind is not LifecycleStatusKind.INVALID


@pytest.mark.parametrize("attached", [True, False])
def test_cruel_hunter_leadership_checked_at_both_fight_moves(attached: bool) -> None:
    from tests.support.section12_fixtures import declare, submit_move
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    session, _ = _stock_scene(
        "chaos-lord-with-jump-pack",
        "raptors",
        attached,
        BattlePhase.FIGHT,
        guo_x=16.5,
        deep_strike_units=2,
        check_session=False,
    )
    initial = session.decision_record_count()
    unit = "attached-unit:cav:raptors" if attached else "cav:raptors"
    _hunter_move(session, _motion_offer(session), attached=attached, consolidate=False)
    enemy = _motion_offer(session)
    assert enemy.actor_id == "player-a"
    assert enemy.decision_type == "submit_movement_proposal"
    assert submit_move(session).status_kind is not LifecycleStatusKind.INVALID
    for _ in range(44):
        request = _motion_offer(session)
        kind = request.decision_type
        if kind == "submit_movement_proposal":
            session = _checked_resume(session)
            assert _offer(session) == request
            _hunter_move(session, request, attached=attached, consolidate=True)
            break
        if kind == "select_fight_activation":
            actor = unit if request.actor_id == "player-b" else "army-alpha:guo"
            _take(session, request, f"fight:normal:{actor}")
        elif kind == "select_fight_unit_grant":
            _take(session, request, "decline_fight_unit_grant")
        elif kind == "submit_stratagem_target_proposal":
            assert isinstance(request.payload, dict)
            assert request.payload["declinable"] is True
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"allied-{session.decision_record_count()}",
                payload=stratagem_decline_payload(),
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID
        elif kind == "submit_melee_declaration":
            assert declare(session, attack=True).status_kind is not LifecycleStatusKind.INVALID
        elif kind == "use_stratagem":
            _take(session, request, "decline_stratagem_window")
        elif kind == "select_lethal_hit_wound":
            _take(session, request, "auto-wound")
        elif kind == "select_damage_allocation_model":
            assert request.actor_id == "player-b"
            assert request.options[0].option_id.startswith("cav:raptors:")
            _take(session, request, request.options[0].option_id)
        else:
            raise AssertionError(kind)
    else:
        raise AssertionError("Consolidation was not reached")
    if attached:
        assert len(_move_events(session, "model_destroyed")) == 2
    _movement_replay(session, initial)


def _plaguebearer_opponent(config: GameConfig) -> ArmyMusterRequest:
    profile = "000001462:changecaster"
    caster = PlayerArmyListUnit(
        declared_points=60,
        selection=UnitMusterSelection(
            unit_selection_id="caster",
            datasheet_id="000001462",
            model_profile_selections=(ModelProfileSelection(profile, 1),),
        ),
    )
    cavalry = player_army_list_from_json_bytes(mfm.roster_bytes("cavalcade-shadow-bloodthirster"))
    (plague,) = (u for u in cavalry.units if u.selection.unit_selection_id == "plaguebearers")
    roster = player_army_list_from_json_bytes(mfm.roster_bytes("monster-mash"))
    assert roster.warlord_selection is not None
    alpha = config.army_muster_requests[0]
    opponent = replace(
        roster,
        army_list_id="flames-unit-infantry",
        provenance=replace(
            roster.provenance, source_format="test-variant-of-december-monster-mash"
        ),
        detachment_selection=replace(alpha.detachment_selection, enhancement_ids=()),
        force_disposition_id=alpha.force_disposition_id,
        units=(caster, plague),
        declared_total_points=60 + plague.declared_points,
        warlord_selection=replace(
            roster.warlord_selection,
            unit_selection_id="caster",
            model_profile_id=profile,
            source_id="player-army-list:flames-unit-infantry:warlord",
        ),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    return army_muster_request_from_player_army_list(
        catalog=config.army_catalog, army_list=opponent, army_id="army-alpha", player_id="player-a"
    )


def _firebrand_infantry_scene() -> LocalGameSession:
    from tests.factions.chaos_daemons.december_formation import (
        formation_model_scene,
        formation_session,
    )
    from warhammer40k_core.geometry.pose import Pose

    config = december_config()
    alpha = _plaguebearer_opponent(config)
    beta = _request(config, ("cultist-firebrand",))
    assert config.mission_setup is not None
    assert len(config.mission_setup.terrain_features) == 30
    life, _ = formation_model_scene(
        config=replace(config, army_muster_requests=(alpha, beta)),
        poses={
            "plaguebearers": tuple(
                Pose.at(5.0 + 1.7 * (i % 5), 57 - 1.7 * (i // 5)) for i in range(10)
            ),
            "caster": (Pose.at(5.0, 58.75),),
            "belakor": (Pose.at(32.085, 57),),
            "cultist-firebrand": (Pose.at(15.7, 57),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    return formation_session(life)


def test_cursed_flames_restores_the_gathered_bearer_count() -> None:
    from tests.support.section04_fixtures import shooting_payload, weapon_rows
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import GameLifecycleError

    session = _firebrand_infantry_scene()
    source = "40k-app:v1008:chaos-space-marines:cultist-firebrand:cursed-flames"
    shooter = "cav:cultist-firebrand"
    target = "army-alpha:plaguebearers"
    for i, (kind, choice) in enumerate(
        (
            ("select_shooting_unit", shooter),
            ("select_shooting_unit_grant", "decline_shooting_unit_grant"),
            ("select_shooting_type", "normal"),
        )
    ):
        request = _offer(session)
        assert request.decision_type == kind
        assert request.actor_id == "player-b"
        status = session.submit_option(
            request_id=request.request_id, result_id=f"flames:{i}", option_id=choice
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID

    request = _offer(session)
    assert request.decision_type == "submit_shooting_declaration"
    rows = weapon_rows(request)
    assert len(rows) == 1
    assert rows[0]["wargear_id"] == "csm-v1008:cultist-firebrand:balefire-pike"
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="flames:3",
        payload=shooting_payload(request, rows, [target]),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    for i in range(4, 7):
        request = _offer(session)
        assert request.actor_id == "player-a"
        assert request.decision_type == "select_damage_allocation_model"
        assert all(opt.option_id.startswith(target + ":") for opt in request.options)
        status = session.submit_option(
            request_id=request.request_id,
            result_id=f"flames:{i}",
            option_id=request.options[0].option_id,
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID

    request = _offer(session)
    assert request.decision_type == "select_catalog_post_shoot_hit_target_effect"
    assert request.actor_id == "player-b"
    assert len(request.options) == 1
    assert isinstance(request.payload, dict)
    assert request.payload["source_rule_id"] == source
    assert request.payload["source_model_instance_id"] == rows[0]["model_instance_id"]
    assert request.payload["available_target_unit_instance_ids"] == [target]
    session = _checked_resume(session)
    before = session.lifecycle.decision_controller.event_log.records
    (count,) = (
        event.payload for event in before if event.event_type == "ranged_attack_counts_gathered"
    )
    assert isinstance(count, dict)
    assert count["counts"] == [{"pool_index": 0, "roll_id": "roll-000001", "attacks": 7}]
    assert [
        e.payload["attack_index"]
        for e in before
        if e.event_type == "attack_sequence_step"
        and isinstance(e.payload, dict)
        and e.payload["step"] == "hit"
    ] == list(range(7))
    status = session.submit_option(
        request_id=request.request_id, result_id="flames:7", option_id=request.options[0].option_id
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    after = session.lifecycle.decision_controller.event_log.records
    assert after[: len(before)] == before
    suffix = after[len(before) :]
    (shock,) = (e.payload for e in suffix if e.event_type == "battle_shock_test_resolved")
    assert isinstance(shock, dict)
    assert shock["target_unit_instance_id"] == target
    assert shock["source_rule_id"] == source
    (roll,) = (e.payload for e in suffix if e.event_type == "dice_rolled")
    assert isinstance(roll, dict)
    assert roll["values"] == [3, 1]
    restored = _checked_resume(session)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="cursed-flames")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == 10

    # Swap full event bodies while preserving both event positions and the final total.
    altered = restored.lifecycle.to_payload()
    events = altered["decisions"]["event_log"]
    index = next(
        i for i, e in enumerate(events) if e["event_type"] == "random_characteristic_rolled"
    )
    physical, derived = events[index - 1], events[index]
    assert physical["event_type"] == "dice_rolled"
    physical["event_type"], derived["event_type"] = derived["event_type"], physical["event_type"]
    physical["payload"], derived["payload"] = derived["payload"], physical["payload"]
    with pytest.raises(GameLifecycleError, match="Selected-target gathered count drifted"):
        GameLifecycle.from_payload(altered)


@pytest.mark.parametrize(
    ("leader", "bodyguard", "permission"),
    [("sorcerer", "chosen", True), ("dark-apostle", "legionaries", False)],
)
def test_attached_ordered_retreat_permissions(
    leader: str, bodyguard: str, permission: bool
) -> None:
    from tests.sequential_translation_helpers import leading_first_translation_paths
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import (
        MovementProposalPayload,
        MovementProposalRequest,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.geometry.pathing import ModelPath, PathWitness
    from warhammer40k_core.geometry.pose import Pose

    session, _ = _stock_scene(
        leader,
        bodyguard,
        True,
        BattlePhase.MOVEMENT,
        guo_x=15.7,
        check_session=False,
    )
    initial = session.decision_record_count()
    uid = "attached-unit:cav:" + bodyguard
    for kind, choice in (
        ("select_movement_unit", uid),
        ("select_movement_action", "fall_back:ordered_retreat"),
    ):
        request = _offer(session)
        assert request.actor_id == "player-b"
        assert request.decision_type == kind
        _take(session, request, choice)

    session = _checked_resume(session)
    request = _offer(session)
    assert request.decision_type == "submit_movement_proposal"
    assert request.actor_id == "player-b"
    proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert proposal.unit_instance_id == uid
    assert proposal.movement_phase_action == "fall_back"
    assert proposal.context is not None
    assert proposal.context.get("fall_back_mode") == "ordered_retreat"
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=uid)
    assert unit.owner_player_id == "player-b"
    assert len(unit.components) == 2
    assert {c.unit.unit_instance_id: c.role for c in unit.components} == {
        "cav:" + bodyguard: "bodyguard",
        "cav:" + leader: "leader",
    }
    paths: list[ModelPath] = []
    for component in unit.component_unit_instance_ids:
        physical = state.battlefield_state.unit_placement_by_id(component)
        for model in physical.model_placements:
            start = model.pose
            pos = start.position
            path = tuple(
                Pose.at(pos.x + dx, pos.y, pos.z, facing_degrees=start.facing.degrees)
                for dx in (-0.95, -1.9)
            )
            paths.append((model.model_instance_id, (start, *path)))
    payload = MovementProposalPayload(
        proposal_request_id=proposal.request_id,
        proposal_kind=proposal.proposal_kind,
        unit_instance_id=uid,
        movement_phase_action="fall_back",
        movement_mode="fall_back",
        fall_back_mode="ordered_retreat",
        witness=PathWitness.for_paths(leading_first_translation_paths(tuple(paths), dx=-1.9)),
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="allied-retreat",
        payload=validate_json_value(payload.to_payload()),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    after = session.lifecycle.state
    assert after is not None
    (retreat,) = after.fell_back_unit_states
    assert retreat.unit_instance_id == uid
    assert retreat.can_shoot is permission
    assert retreat.can_declare_charge is permission
    for option in ("cav:belakor", "remain_stationary"):
        _take(session, _offer(session), option)
    shooting = _offer(session)
    assert shooting.decision_type == "select_shooting_unit"
    assert any(o.option_id == uid for o in shooting.options) is permission
    _take(session, shooting, "complete_shooting_phase")
    charging = _offer(session)
    assert charging.decision_type == "select_charging_unit"
    assert any(o.option_id == uid for o in charging.options) is permission
    _movement_replay(session, initial)


@pytest.mark.parametrize(
    ("leader", "bodyguard", "attached", "fight", "accept"),
    [
        ("", "dark-commune", False, False, True),
        ("dark-commune", "cultist-mob", True, False, False),
        ("master-of-possession", "possessed", True, True, True),
        ("", "possessed", False, True, False),
        ("dark-commune", "cultist-mob", False, False, False),
    ],
)
def test_chaos_icon_pact(
    leader: str, bodyguard: str, attached: bool, fight: bool, accept: bool
) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from tests.support.section12_fixtures import submit_move
    from warhammer40k_core.engine.shooting_unit_selected_hooks import ShootingUnitSelectedContext

    session, army = _stock_scene(
        leader,
        bodyguard,
        attached,
        BattlePhase.FIGHT if fight else BattlePhase.SHOOTING,
        guo_x=15.7 if fight else 20.0,
        check_session=False,
    )
    initial = session.decision_record_count()
    unit = ("attached-unit:" if attached else "") + "cav:" + bodyguard
    source = "possessed" if fight else "dark-commune"
    gear = "csm-v1008:" + source + ":chaos-icon"
    component = army.unit_by_id("cav:" + source)
    (bearer,) = (m for m in component.own_models if gear in m.wargear_ids)
    equipped = attached or bodyguard == source
    if fight:
        for actor in ("player-b", "player-a"):
            request = _offer(session)
            assert request.actor_id == actor
            assert request.decision_type == "submit_movement_proposal"
            assert (
                submit_move(session, identity="stay").status_kind is not LifecycleStatusKind.INVALID
            )

    selection = _offer(session)
    assert selection.actor_id == "player-b"
    assert selection.decision_type == (
        "select_fight_activation" if fight else "select_shooting_unit"
    )
    _take(session, selection, ("fight:normal:" if fight else "") + unit)
    grant = _offer(session)
    ability = "select_fight_unit_grant" if fight else "select_shooting_unit_grant"
    assert grant.decision_type == ability
    _take(session, grant, next(o.option_id for o in grant.options if o.label == "Make a Dark Pact"))
    if equipped:
        request = _offer(session)
        assert request.actor_id == "player-b"
        assert request.decision_type == "select_dice_reroll"
        assert [o.option_id for o in request.options] == ["decline", "reroll:0,1"]
        assert isinstance(request.payload, dict)
        assert request.payload["source"] == {
            "source_id": "40k-app:v1008:chaos-space-marines:" + source,
            "source_ability_id": gear + ":ability",
            "source_unit_instance_id": component.unit_instance_id,
            "source_model_instance_id": bearer.model_instance_id,
            "source_wargear_id": gear,
            "rules_unit_instance_id": unit,
        }
        session = _checked_resume(session)
        assert _offer(session) == request
        _take(session, request, "reroll:0,1" if accept else "decline")

    for _ in range(3):
        request = _offer(session)
        if request.decision_type != "select_mortal_wound_model":
            break
        assert request.actor_id == "player-b"
        _take(session, request, request.options[0].option_id)
    effect = _offer(session)
    assert effect.decision_type == ability
    assert effect.actor_id == "player-b"
    (event,) = _move_events(session, "chaos_space_marines_dark_pact_resolved")
    roll = event["leadership_roll"]
    modified = event["leadership_modified_roll"]
    assert isinstance(roll, dict)
    assert isinstance(modified, dict)
    original = roll["original_result"]
    rerolls = roll["rerolls"]
    assert isinstance(original, dict)
    assert isinstance(rerolls, list)
    assert len(rerolls) == len(_move_events(session, "dice_reroll_resolved")) == int(accept)
    assert len(_move_events(session, "dice_reroll_declined")) == int(equipped and not accept)
    if accept:
        assert isinstance(rerolls[0], dict)
        assert rerolls[0]["selected_indices"] == [0, 1]
    else:
        assert roll["current_values"] == original["values"]
    total = roll["current_total"]
    assert isinstance(total, int)
    assert modified["final_value"] == total
    target = event["leadership_target"]
    assert isinstance(target, int)
    assert event["passed"] == (total >= target)
    assert len(_move_events(session, "d3_roll_resolved")) == int(total < target)
    assert (event["mortal_wound_application"] is None) == (total >= target)
    if bodyguard == "dark-commune":
        # This Pact kills the Iconarch. Its original reroll must still restore.
        assert bearer.model_instance_id in [
            e["model_instance_id"] for e in _move_events(session, "model_destroyed")
        ]
        state = session.lifecycle.state
        assert state is not None
        assert state.shooting_phase_state is not None
        active = state.shooting_phase_state.active_selection
        assert active is not None
        assert active.unit_instance_id == unit
        context = ShootingUnitSelectedContext(
            state, active.player_id, active.battle_round, unit, active.request_id, active.result_id
        )
        registry = runtime_content_bundle(
            session.lifecycle
        ).shooting_unit_selected_grant_hook_registry
        providers = {
            (g.leadership_permissions, g.preparation)
            for g in registry.grants_for(context)
            if g.preparation is not None and g.leadership_permissions is not None
        }
        ((permissions, preparation),) = providers
        assert not permissions(state, "player-b", unit, preparation)
    _take(
        session,
        effect,
        next(o.option_id for o in effect.options if o.label == "Dark Pacts: Lethal Hits"),
    )
    _movement_replay(session, initial)


@pytest.mark.parametrize("activate", [True, False])
def test_possessed_unholy_bloodshed(activate: bool) -> None:
    """The commitment spends one use, its weapon benefit expires before next Command."""
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section12_fixtures import declare, submit_move
    from warhammer40k_core.engine.effects import EffectExpirationKind

    session, _ = _stock_scene(
        "master-of-possession",
        "possessed",
        True,
        BattlePhase.FIGHT,
        guo_x=15.7,
        check_session=False,
    )
    initial = session.decision_record_count()
    unit = "attached-unit:cav:possessed"
    ability = "csm-v1008:possessed:unholy-bloodshed"
    for _ in range(2):
        assert _offer(session).decision_type == "submit_movement_proposal"
        assert submit_move(session, identity="stay").status_kind is not LifecycleStatusKind.INVALID
    _take(session, _offer(session), "fight:normal:" + unit)
    commitment = _offer(session)
    assert commitment.actor_id == "player-b"
    assert commitment.decision_type == "select_fight_unit_grant"
    bonus = "Make a Dark Pact with Unholy Bloodshed"
    assert {o.label for o in commitment.options} == {"Decline Dark Pact", "Make a Dark Pact", bonus}
    choice = bonus if activate else "Make a Dark Pact"
    _take(session, commitment, next(o.option_id for o in commitment.options if o.label == choice))
    pending = _offer(session)
    assert pending.decision_type == "select_dice_reroll"
    session = _checked_resume(session)
    assert _offer(session) == pending
    _take(session, pending, "decline")
    selection = _offer(session)
    assert selection.decision_type == "select_fight_unit_grant"
    _take(
        session,
        selection,
        next(o.option_id for o in selection.options if o.label == "Dark Pacts: Sustained Hits 1"),
    )
    declaration = _offer(session)
    assert declaration.decision_type == "submit_melee_declaration"
    (weapon,) = (w for w in weapon_rows(declaration) if w["engaged_target_unit_instance_ids"])
    assert weapon["rules_unit_instance_id"] == unit
    assert weapon["component_unit_instance_id"] == "cav:possessed"
    context = weapon["weapon_ability_selection_context"]
    assert isinstance(context, dict)
    targets = context["target_profiles"]
    assert isinstance(targets, list)
    (target,) = targets
    assert isinstance(target, dict)
    assert target["target_unit_instance_id"] == "army-alpha:guo"
    profile = target["weapon_profile"]
    assert isinstance(profile, dict)
    keywords = profile["keywords"]
    assert isinstance(keywords, list)
    assert "Sustained Hits" in keywords
    assert ("Devastating Wounds" in keywords) is activate
    sources = profile["ability_sources"]
    assert isinstance(sources, list)
    assert sum(isinstance(row, dict) and row["source_id"] == ability for row in sources) == int(
        activate
    )
    status = declare(session)
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    next_fighter = _offer(session)
    assert next_fighter.actor_id == "player-a"
    assert next_fighter.decision_type == "select_fight_activation"
    assert len(_move_events(session, "fight_activation_completed")) == 1
    state = session.lifecycle.state
    assert state is not None
    markers = [e for e in state.persisting_effects if e.source_rule_id == ability]
    deferred = _move_events(session, "devastating_wounds_deferred")
    applied = _move_events(session, "devastating_wounds_mortal_wounds_applied")
    if activate:
        (packet,) = deferred
        (outcome,) = applied
        assert packet["mortal_wounds"] == outcome["mortal_wounds"] == 2
        assert outcome["attack_context_ids"] == [packet["attack_context_id"]]
        assert outcome["attacking_unit_instance_id"] == unit
        assert outcome["target_unit_instance_id"] == "army-alpha:guo"
        assert {e.expiration.expiration_kind for e in markers} == {
            EffectExpirationKind.END_PHASE,
            EffectExpirationKind.END_OF_BATTLE,
        }
        # The target now attacks the Possessed. Its attack snapshots read both effects.
        _take(session, next_fighter, "fight:normal:army-alpha:guo")
        assert _offer(session).decision_type == "submit_melee_declaration"
        status = declare(session)
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
        allocation = _offer(session)
        assert allocation.decision_type == "select_damage_allocation_model"
        _take(session, allocation, allocation.options[0].option_id)
        for _ in range(2):
            assert _offer(session).decision_type == "submit_movement_proposal"
            assert submit_move(session).status_kind is not LifecycleStatusKind.INVALID
        _offer(session)
        state = session.lifecycle.state
        assert state is not None
        assert state.current_battle_phase == BattlePhase.COMMAND
        assert state.battle_round == 2
        (spent,) = (e for e in state.persisting_effects if e.source_rule_id == ability)
        assert spent.expiration.expiration_kind == EffectExpirationKind.END_OF_BATTLE
        assert spent.target_unit_instance_ids == ("cav:possessed",)
    else:
        assert not markers
        assert not deferred
        assert not applied
    _movement_replay(session, initial)


@pytest.mark.parametrize(("x", "penalty"), [(18.9, -1), (19.2, 0)])
def test_fearsome_enemy_pact(x: float, penalty: int) -> None:
    """A Raptor aura modifies an enemy Pact roll after the Icon, never its target."""
    from tests.factions.chaos_daemons.december_formation import formation_model_scene
    from tests.order130_helpers import session_from_casualty_checkpoint
    from warhammer40k_core.engine.mission_setup import MissionSetup
    from warhammer40k_core.engine.missions import current_tournament_mission_pack
    from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
    from warhammer40k_core.geometry.pose import Pose

    config, roster = december_config_with_cavalry()
    assert roster.warlord_selection is not None
    (lord,) = (u for u in roster.units if u.selection.unit_selection_id == "belakor")
    lord = replace(lord, selection=replace(lord.selection, unit_selection_id="alpha-lord"))
    opponent = replace(
        roster,
        army_list_id="commune-opponent",
        provenance=replace(roster.provenance, source_format="test-variant-of-december-cavalcade"),
        detachment_selection=replace(roster.detachment_selection, enhancement_ids=()),
        units=(lord, _selection(config, "dark-commune")),
        declared_total_points=lord.declared_points + COSTS["dark-commune"],
        warlord_selection=replace(
            roster.warlord_selection,
            unit_selection_id="alpha-lord",
            source_id="player-army-list:commune-opponent:warlord",
        ),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    alpha = army_muster_request_from_player_army_list(
        catalog=config.army_catalog, army_list=opponent, army_id="alpha", player_id="player-a"
    )
    beta = _request(config, ("chaos-lord-with-jump-pack", "raptors"))
    layout = "purge-the-foe-vs-purge-the-foe-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{layout}",
        terrain_layout_id=layout,
        attacker_player_id="player-a",
        attacker_force_disposition_id=alpha.force_disposition_id,
        defender_player_id="player-b",
        defender_force_disposition_id=beta.force_disposition_id,
    )
    life, _ = formation_model_scene(
        config=replace(config, army_muster_requests=(alpha, beta), mission_setup=mission),
        poses={
            "alpha-lord": (Pose.at(40, 57),),
            "chaos-lord-with-jump-pack": (Pose.at(x + 3.4, 58.75),),
            "raptors": tuple(Pose.at(x + 1.7 * i, 57) for i in range(5)),
            "belakor": (Pose.at(32, 57),),
            "dark-commune": tuple(Pose.at(5 + 1.7 * i, 57) for i in range(5)),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
        deep_strike_units=2,
    )
    session = session_from_casualty_checkpoint(life)
    initial = session.decision_record_count()
    state = session.lifecycle.state
    assert state is not None
    uid = "alpha:dark-commune"
    gap = min(
        a.range_to(b)
        for a in present_geometry_models_for_rules_unit(state=state, unit_instance_id="cav:raptors")
        for b in present_geometry_models_for_rules_unit(state=state, unit_instance_id=uid)
    )
    assert (gap <= 6) == (penalty == -1)
    selection = _motion_offer(session)
    assert selection.actor_id == "player-a"
    assert selection.decision_type == "select_shooting_unit"
    _take(session, selection, uid)
    grant = _motion_offer(session)
    _take(session, grant, next(o.option_id for o in grant.options if o.label == "Make a Dark Pact"))
    icon = _motion_offer(session)
    assert icon.actor_id == "player-a"
    assert icon.decision_type == "select_dice_reroll"
    session = _checked_resume(session)
    _take(session, icon, "reroll:0,1")
    for _ in range(3):
        request = _motion_offer(session)
        if request.decision_type != "select_mortal_wound_model":
            break
        _take(session, request, request.options[0].option_id)
    (event,) = _move_events(session, "chaos_space_marines_dark_pact_resolved")
    roll = event["leadership_roll"]
    modified = event["leadership_modified_roll"]
    assert isinstance(roll, dict)
    assert isinstance(modified, dict)
    total = roll["current_total"]
    target = event["leadership_target"]
    assert isinstance(total, int)
    assert isinstance(target, int)
    assert target == 6
    assert len(_move_events(session, "dice_reroll_resolved")) == 1
    assert modified["final_value"] == total + penalty, modified
    mods = modified["modifiers"]
    assert isinstance(mods, list)
    if penalty:
        (aura,) = mods
        assert isinstance(aura, dict)
        assert aura["source_id"] == "csm-v1008:raptors:fearsome"
        assert aura["operand"] == -1
    else:
        assert mods == []
    assert event["passed"] is (total + penalty >= target)
    assert len(_move_events(session, "d3_roll_resolved")) == int(total + penalty < target)
    effect = _motion_offer(session)
    assert effect.decision_type == "select_shooting_unit_grant"
    _take(
        session,
        effect,
        next(o.option_id for o in effect.options if o.label == "Dark Pacts: Lethal Hits"),
    )
    _movement_replay(session, initial)


def _disciple_scene(seed: str, *, turn: str, engaged: bool) -> LocalGameSession:
    from tests.factions.chaos_daemons.december_formation import (
        formation_model_scene,
        formation_session,
    )
    from warhammer40k_core.geometry.pose import Pose

    config = replace(december_config(), private_rng_seed=seed)
    alpha = _plaguebearer_opponent(config)
    beta = _request(config, ("dark-apostle",))
    x = 13.75 if engaged else 18.0
    life, _ = formation_model_scene(
        config=replace(config, army_muster_requests=(alpha, beta)),
        poses={
            "plaguebearers": tuple(
                Pose.at(5 + 1.7 * (i % 5), 57 - 1.7 * (i // 5)) for i in range(10)
            ),
            "caster": (Pose.at(5, 58.75),),
            "belakor": (Pose.at(32.085, 57),),
            "dark-apostle": tuple(Pose.at(x + 1.7 * i, 57) for i in range(3)),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id=turn,
    )
    return formation_session(life)


def _living_disciples(session: LocalGameSession) -> set[str]:
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("player-b")
    assert army is not None
    return {
        model.model_instance_id
        for model in army.unit_by_id("cav:dark-apostle").alive_own_models()
        if ":dark-disciple-" in model.model_profile_id
    }


@pytest.mark.parametrize("case", ["attached", "allocate", "single", "decline", "outside"])
def test_malign_sacrifice(case: str) -> None:
    if case == "attached":
        session, _ = _stock_scene(
            "dark-apostle", "legionaries", True, BattlePhase.FIGHT, guo_x=15.7
        )
    else:
        seed = "c3" if case == "single" else "b2"
        session = _disciple_scene(seed * 32, turn="player-a", engaged=case != "outside")
    initial = session.decision_record_count()
    living = _living_disciples(session)
    assert len(living) == 2
    request = _offer(session)
    kind = "select_faction_rule_fight_phase_start_option"
    resolved = "shadow_legion_malign_sacrifice_resolved"
    if case == "outside":
        assert request.decision_type != kind
        assert not _move_events(session, resolved)
        assert _living_disciples(session) == living
        return
    assert request.decision_type == kind
    assert request.actor_id == "player-b"
    assert isinstance(request.payload, dict)
    root = "attached-unit:cav:legionaries" if case == "attached" else "cav:dark-apostle"
    assert request.payload["source_rules_unit_instance_id"] == root
    target = "army-alpha:guo" if case == "attached" else "army-alpha:plaguebearers"
    assert request.options[0].option_id == "decline"
    assert [o.option_id for o in request.options[1:]] == [
        f"sacrifice:{model}:{target}" for model in sorted(living)
    ]
    session = _checked_resume(session)
    if case == "decline":
        _take(session, request, "decline")
        assert _offer(session).decision_type != "select_mortal_wound_model"
        assert _living_disciples(session) == living
        assert len(_move_events(session, "shadow_legion_malign_sacrifice_declined")) == 1
        assert not _move_events(session, resolved)
    else:
        model = sorted(living)[1 if case == "attached" else 0]
        _take(session, request, f"sacrifice:{model}:{target}")
        if case in {"allocate", "single"}:
            assignment = _offer(session)
            assert assignment.decision_type == "select_mortal_wound_model"
            assert assignment.actor_id == "player-a"
            session = _checked_resume(session)
            assert _living_disciples(session) == living
            assert not _move_events(session, resolved)
            _take(session, assignment, assignment.options[0].option_id)
        assert _offer(session).decision_type == "submit_movement_proposal"
        assert _living_disciples(session) == living - {model}
        (event,) = _move_events(session, resolved)
        assert event["target_unit_instance_id"] == target
        assert event["model_instance_id"] == model
        expected = {"attached": (1, 0), "allocate": (6, 1), "single": (2, 1)}
        assert (event["d6"], event["mortal_wounds"]) == expected[case]
        assert len(_move_events(session, "d3_roll_resolved")) == (1 if case == "allocate" else 0)
        if case in {"allocate", "single"}:
            damage = event["mortal_wound_application"]
            assert isinstance(damage, dict)
            applications = damage["applications"]
            assert isinstance(applications, list)
            (applied,) = applications
            assert isinstance(applied, dict)
            assert applied["wounds_lost"] == 1
            assert applied["model_instance_id"] == target + ":000001132:plaguebearers:001"
    _movement_replay(session, initial)


def _demagogue_scene(*, outside: bool) -> LocalGameSession:
    from tests.factions.chaos_daemons.december_formation import formation_model_scene
    from tests.order130_helpers import session_from_casualty_checkpoint
    from warhammer40k_core.engine.mission_setup import MissionSetup
    from warhammer40k_core.engine.missions import current_tournament_mission_pack
    from warhammer40k_core.geometry.pose import Pose

    config, roster = december_config_with_cavalry()
    assert roster.warlord_selection is not None
    (lord,) = (u for u in roster.units if u.selection.unit_selection_id == "belakor")
    lord = replace(lord, selection=replace(lord.selection, unit_selection_id="alpha-lord"))
    opponent = replace(
        roster,
        army_list_id="flame-opponent",
        provenance=replace(roster.provenance, source_format="test-variant-of-december-cavalcade"),
        detachment_selection=replace(roster.detachment_selection, enhancement_ids=()),
        units=(lord, _selection(config, "cultist-firebrand")),
        declared_total_points=lord.declared_points + COSTS["cultist-firebrand"],
        warlord_selection=replace(
            roster.warlord_selection,
            unit_selection_id="alpha-lord",
            source_id="player-army-list:flame-opponent:warlord",
        ),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    alpha = army_muster_request_from_player_army_list(
        catalog=config.army_catalog, army_list=opponent, army_id="alpha", player_id="player-a"
    )
    beta = _request(config, ("dark-apostle", "cultist-mob"))
    layout = "purge-the-foe-vs-purge-the-foe-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{layout}",
        terrain_layout_id=layout,
        attacker_player_id="player-a",
        attacker_force_disposition_id=alpha.force_disposition_id,
        defender_player_id="player-b",
        defender_force_disposition_id=beta.force_disposition_id,
    )

    # Reverse the formation outside 12 inches so a Disciple still has range.
    positions = (26.2, 24.5, 22.8) if outside else tuple(19.7 + 1.7 * i for i in range(3))
    life, _ = formation_model_scene(
        config=replace(config, army_muster_requests=(alpha, beta), mission_setup=mission),
        poses={
            "alpha-lord": (Pose.at(40, 57),),
            "cultist-mob": tuple(
                Pose.at(5 + 1.7 * (i % 5), 57 - 1.7 * (i // 5)) for i in range(10)
            ),
            "cultist-firebrand": (Pose.at(15.7, 57),),
            "belakor": (Pose.at(33, 57),),
            "dark-apostle": tuple(Pose.at(x, 57) for x in positions),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    return session_from_casualty_checkpoint(life)


def _shock_mob(session: LocalGameSession) -> None:
    from tests.support.section04_fixtures import shooting_payload, weapon_rows

    target = "cav:cultist-mob"
    for key in ("alpha:cultist-firebrand", "decline_shooting_unit_grant", "normal"):
        _take(session, _offer(session), key)
    request = _offer(session)
    assert request.decision_type == "submit_shooting_declaration"
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="flames:3",
        payload=shooting_payload(request, weapon_rows(request), [target]),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    # Geometry changes the recorded setup and may change how many wounds get through.
    # Resolve this attack's real choices in order. A failed shock is required below.
    request = _offer(session)
    for _ in range(7):
        if request.decision_type != "select_damage_allocation_model":
            break
        assert request.actor_id == "player-b"
        _take(session, request, request.options[0].option_id)
        request = _offer(session)
    assert request.decision_type == "select_catalog_post_shoot_hit_target_effect"
    assert request.actor_id == "player-a"
    _take(session, request, request.options[0].option_id)
    request = _offer(session)
    for _ in range(3):
        if request.decision_type != "select_mortal_wound_model":
            break
        assert request.actor_id == "player-b"
        _take(session, request, request.options[0].option_id)
        request = _offer(session)
    assert request.decision_type == "select_shooting_unit"
    (shock,) = _move_events(session, "battle_shock_test_resolved")
    assert (
        shock["source_rule_id"]
        == "40k-app:v1008:chaos-space-marines:cultist-firebrand:cursed-flames"
    )
    assert shock["target_unit_instance_id"] == target
    state = session.lifecycle.state
    assert state is not None
    assert state.battle_shocked_unit_ids == [target]
    _take(session, request, "complete_shooting_phase")


@pytest.mark.parametrize("case", ["outside", "charge", "defer", "command"])
def test_demagogue_after_cursed_flames(case: str) -> None:
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit,
    )

    session = _demagogue_scene(outside=case == "outside")
    initial = session.decision_record_count()
    target = "cav:cultist-mob"
    _shock_mob(session)
    request = _offer(session)
    state = session.lifecycle.state
    assert state is not None
    assert state.current_battle_phase is BattlePhase.CHARGE
    assert state.active_player_id == "player-a"
    assert state.battle_shocked_unit_ids == [target]
    source = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id="cav:dark-apostle"
    )
    members = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=target)
    distances = {m.model_id: min(m.range_to(t) for t in members) for m in source}
    bearer = "cav:dark-apostle:csm-v1008:dark-apostle:dark-apostle:001"
    assert (distances[bearer] <= 12) == (case != "outside")
    assert min(distances.values()) <= 12
    if case == "outside":
        assert request.decision_type == "select_charging_unit"
        assert not _move_events(session, "battle_shock_cleared_by_rule")
        return
    assert request.decision_type == "select_battle_shock_rule_option"
    assert request.actor_id == "player-b"
    assert isinstance(request.payload, dict)
    assert request.payload["source_model_instance_id"] == bearer
    assert [opt.option_id for opt in request.options] == ["decline", "demagogue:" + target]
    session = _checked_resume(session)
    if case in {"defer", "command"}:
        _take(session, request, "decline")
        charging = _offer(session)
        assert charging.decision_type == "select_charging_unit"
        assert not _move_events(session, "battle_shock_cleared_by_rule")
        _take(session, charging, "complete_charge_phase")
        request = _offer(session)
        assert request.decision_type == "select_faction_rule_fight_phase_start_option"
        assert request.actor_id == "player-b"
        state = session.lifecycle.state
        assert state is not None
        assert state.current_battle_phase is BattlePhase.FIGHT
        assert state.battle_shocked_unit_ids == [target]
        session = _checked_resume(session)
    if case == "command":
        _take(session, request, "decline")
        request = _offer(session)
        assert request.decision_type == "select_faction_rule_command_phase_start_option"
        assert request.actor_id == "player-b"
        state = session.lifecycle.state
        assert state is not None
        assert state.current_battle_phase is BattlePhase.COMMAND
        assert state.active_player_id == "player-b"
        assert state.battle_shocked_unit_ids == [target]
        session = _checked_resume(session)
    _take(session, request, "demagogue:" + target)
    state = session.lifecycle.state
    assert state is not None
    assert not state.battle_shocked_unit_ids
    assert not state.battle_shocked_unit_states
    (clear,) = _move_events(session, "battle_shock_cleared_by_rule")
    assert clear["source_rule_id"] == "40k-app:v1008:chaos-space-marines:dark-apostle:demagogue"
    assert clear["request_id"] == request.request_id
    assert clear["cleared_unit_instance_id"] == target
    assert clear["player_id"] == "player-b"
    _movement_replay(session, initial)


_HEX_SOURCE = "40k-app:v1008:chaos-space-marines:sorcerer-in-terminator-armour:death-hex"


def _hex_shot(session: LocalGameSession) -> None:
    from tests.support.section04_fixtures import shooting_payload, weapon_rows

    for key in ("cav:sorcerer-in-terminator-armour", "decline_shooting_unit_grant", "normal"):
        _take(session, _motion_offer(session), key)
    request = _motion_offer(session)
    assert request.decision_type == "submit_shooting_declaration"
    gear = "csm-v1008:sorcerer-in-terminator-armour:"
    rows = [
        w
        for w in weapon_rows(request)
        if w["weapon_profile_id"]
        in (gear + "combi-bolter:standard", gear + "infernal-gaze:witchfire")
    ]
    assert len(rows) == 2
    target = "army-alpha:guo"
    targets = [target if row["wargear_id"] == gear + "combi-bolter" else None for row in rows]
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="hex-shot",
        payload=shooting_payload(request, rows, targets),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    assert _motion_offer(session).decision_type == "select_shooting_unit"
    assert session.lifecycle.state is not None
    shooting = session.lifecycle.state.shooting_phase_state
    assert shooting is not None
    (pool,) = shooting.attack_pools
    assert pool.target_unit_instance_id == target
    weapon = pool.weapon_profile
    assert weapon.name == "Combi-bolter"
    assert (weapon.armor_penetration.base, weapon.armor_penetration.final) == (-1, -2)
    assert weapon.source_ids.count(_HEX_SOURCE) == 1
    assert _move_events(session, "attack_sequence_completion_state_recorded")


def _hex_expiration(session: LocalGameSession) -> None:
    # Isolate the boundary contract from the played and replayed Shooting history.
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.effects import EffectExpirationBoundary
    from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext

    life = session.lifecycle
    state = life.state
    assert state is not None
    registry = runtime_content_bundle(life).runtime_modifier_registry
    (effect,) = (e for e in state.persisting_effects if e.source_rule_id == _HEX_SOURCE)
    assert effect.owner_player_id == "player-b"
    assert effect.target_unit_instance_ids == ("army-alpha:guo",)
    army = state.army_definition_for_player("player-b")
    assert army is not None
    uid = "cav:chaos-terminator-squad"
    model = army.unit_by_id(uid).own_models[0]
    weapon = next(
        w
        for gear in life.config.army_catalog.wargear
        if gear.wargear_id in model.wargear_ids
        for w in gear.weapon_profiles
        if w.range_profile.kind.value == "melee"
    )

    def ap(target: str) -> int:
        return registry.modified_weapon_profile(
            WeaponProfileModifierContext(
                state, BattlePhase.FIGHT, uid, model.model_instance_id, target, weapon
            )
        ).armor_penetration.final

    base = weapon.armor_penetration.final
    assert ap("army-alpha:guo") == base - 1
    assert ap("cav:belakor") == base
    for phase, player, expired in (
        (BattlePhase.MOVEMENT, "player-a", False),
        (BattlePhase.COMMAND, "player-b", False),
        (BattlePhase.MOVEMENT, "player-b", True),
    ):
        removed = state.expire_persisting_effects_at_boundary(
            EffectExpirationBoundary.phase_start(battle_round=2, phase=phase, player_id=player)
        )
        assert (effect in removed) == expired
        assert ap("army-alpha:guo") == base - int(not expired)


@pytest.mark.parametrize("case", ["cast", "backlash", "decline", "outside"])
def test_death_hex_one_visible_enemy_per_shooting_start(case: str) -> None:
    session, _ = _stock_scene(
        "sorcerer-in-terminator-armour",
        "chaos-terminator-squad",
        case in ("backlash", "outside"),
        BattlePhase.SHOOTING,
        guo_x=21.5 if case == "outside" else 15.7,
        deep_strike_units=2,
        check_session=False,
        seed=("a1" if case == "backlash" else "c3") * 32,
    )
    initial = session.decision_record_count()
    request = _motion_offer(session)
    resolved = "shadow_legion_death_hex_resolved"
    if case != "outside":
        assert request.actor_id == "player-b"
        assert request.decision_type == "select_faction_rule_shooting_phase_start_option"
        decline, cast = request.options
        assert decline.option_id == "decline"
        assert isinstance(cast.payload, dict)
        source = cast.payload["source_model_instance_id"]
        assert isinstance(source, str)
        assert source.startswith("cav:sorcerer-in-terminator-armour:")
        assert cast.option_id == f"hex:{source}:army-alpha:guo"
        session = _checked_resume(session)
        _take(session, request, decline.option_id if case == "decline" else cast.option_id)
        request = _motion_offer(session)
    if case == "backlash":
        assert request.decision_type == "select_mortal_wound_model"
        assert request.actor_id == "player-b"
        assert not _move_events(session, resolved)
        chosen = request.options[0].option_id
        assert chosen.startswith("cav:chaos-terminator-squad:")
        session = _checked_resume(session)
        _take(session, request, chosen)
        request = _motion_offer(session)
        (event,) = _move_events(session, resolved)
        assert (event["d6"], event["mortal_wounds"]) == (1, 2)
        application = event["mortal_wound_application"]
        assert isinstance(application, dict)
        assert application["target_unit_instance_id"] == "attached-unit:cav:chaos-terminator-squad"
        wounds = application["applications"]
        assert isinstance(wounds, list)
        assert len(wounds) == 2
        for wound, remaining in zip(wounds, (2, 1), strict=True):
            assert isinstance(wound, dict)
            assert wound["model_instance_id"] == chosen
            assert wound["final_wounds_remaining"] == remaining
    assert request.decision_type == "select_shooting_unit"
    if case == "cast":
        (event,) = _move_events(session, resolved)
        assert event["source_rule_id"] == _HEX_SOURCE
        assert event["target_unit_instance_id"] == "army-alpha:guo"
        assert event["d6"] == 2
        _hex_shot(session)
    else:
        assert session.lifecycle.state is not None
        assert not any(
            e.source_rule_id == _HEX_SOURCE for e in session.lifecycle.state.persisting_effects
        )
        if case != "backlash":
            assert not _move_events(session, resolved)
    _movement_replay(session, initial)
    if case == "cast":
        _hex_expiration(session)


_RITUAL = "40k-app:v1008:chaos-space-marines:dark-commune:dark-ritual"


def _ritual_window(session: LocalGameSession) -> DecisionRequest:
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    for _ in range(10):
        request = _offer(session)
        if request.decision_type == "submit_stratagem_target_proposal":
            assert isinstance(request.payload, dict)
            assert request.payload.get("declinable") is True
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"no-stratagem-{session.decision_record_count()}",
                payload=stratagem_decline_payload(),
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
        elif request.decision_type == "use_stratagem":
            _take(session, request, "decline_stratagem_window")
        else:
            return request
    raise AssertionError("Ritual scenario did not finish the stratagem window")


def _ritual_modifiers(session: LocalGameSession, active: bool) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.runtime_modifiers import (
        HitRollModifierContext,
        WoundRollModifierContext,
    )

    life = session.lifecycle
    state = life.state
    assert state is not None
    registry = runtime_content_bundle(life).runtime_modifier_registry
    army = state.army_definition_for_player("player-b")
    assert army is not None
    for component in ("dark-commune", "cultist-mob", "belakor"):
        unit = "cav:belakor" if component == "belakor" else "attached-unit:cav:cultist-mob"
        model = army.unit_by_id("cav:" + component).own_models[0]
        checked: set[BattlePhase] = set()
        for item in life.config.army_catalog.wargear:
            if item.wargear_id not in model.wargear_ids:
                continue
            for w in item.weapon_profiles:
                phase = (
                    BattlePhase.FIGHT
                    if w.range_profile.kind.value == "melee"
                    else BattlePhase.SHOOTING
                )
                checked.add(phase)
                target = "army-alpha:guo"
                hits = registry.hit_roll_modifiers(
                    HitRollModifierContext(state, unit, model.model_instance_id, target, w, phase)
                )
                wounds = registry.wound_roll_modifiers(
                    WoundRollModifierContext(
                        state, phase, unit, model.model_instance_id, target, w, 4, 12
                    )
                )
                for group in (hits, wounds):
                    assert [m.operand for m in group if m.source_id == _RITUAL] == (
                        [1] if active and component != "belakor" else []
                    )
        assert checked
        if component == "cultist-mob":
            assert checked == {BattlePhase.SHOOTING, BattlePhase.FIGHT}


@pytest.mark.parametrize("accept", [True, False])
def test_dark_ritual_attached_command_then_advance(accept: bool) -> None:
    from tests.support.section12_fixtures import paths
    from warhammer40k_core.engine.effects import EffectExpiration
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import (
        MovementProposalPayload,
        MovementProposalRequest,
    )

    session, _ = _stock_scene(
        "dark-commune", "cultist-mob", True, BattlePhase.COMMAND, check_session=False
    )
    initial = session.decision_record_count()
    uid = "attached-unit:cav:cultist-mob"
    choice = _ritual_window(session)
    assert choice.decision_type == "select_catalog_any_phase_once_per_battle_ability"
    assert choice.actor_id == "player-b"
    assert isinstance(choice.payload, dict)
    assert choice.payload["source_unit_instance_id"] == "cav:dark-commune"
    assert (
        choice.payload["source_model_instance_id"]
        == "cav:dark-commune:csm-v1008:dark-commune:cult-demagogue:001"
    )
    session = _checked_resume(session)
    assert _offer(session) == choice
    decline, use = choice.options
    _take(session, choice, use.option_id if accept else decline.option_id)
    request = _ritual_window(session)
    assert request.decision_type == "select_movement_unit", request.decision_type
    state = session.lifecycle.state
    assert state is not None
    effects = [e for e in state.persisting_effects if e.source_rule_id == _RITUAL]
    assert len(effects) == (3 if accept else 0)
    for effect in effects:
        assert effect.target_unit_instance_ids == (uid,)
        assert effect.expiration == EffectExpiration.end_turn(battle_round=1, player_id="player-b")
    assert len(_move_events(session, "catalog_any_phase_once_per_battle_ability_activated")) == int(
        accept
    )
    _ritual_modifiers(session, accept)
    _take(session, request, uid)
    _take(session, _offer(session), "advance")
    request = _offer(session)
    assert request.decision_type == "submit_movement_proposal"
    proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
    payload = MovementProposalPayload(
        proposal_request_id=proposal.request_id,
        proposal_kind=proposal.proposal_kind,
        unit_instance_id=uid,
        movement_phase_action="advance",
        movement_mode="advance",
        witness=paths(state, ("cav:dark-commune", "cav:cultist-mob"), -0.35),
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="ritual:advance",
        payload=validate_json_value(payload.to_payload()),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    after = session.lifecycle.state
    assert after is not None
    (move,) = after.advanced_unit_states
    assert move.unit_instance_id == uid
    assert move.can_declare_charge is accept
    assert not move.can_shoot
    for key in ("cav:belakor", "remain_stationary"):
        _take(session, _ritual_window(session), key)
    shooting = _ritual_window(session)
    assert shooting.decision_type == "select_shooting_unit", shooting.decision_type
    assert uid not in {o.option_id for o in shooting.options}
    _take(session, shooting, "complete_shooting_phase")
    charging = _ritual_window(session)
    assert charging.decision_type == "select_charging_unit", charging.decision_type
    assert (uid in {o.option_id for o in charging.options}) is accept
    _movement_replay(session, initial)


_ENFORCER = "cav:traitor-enforcer"
_MUTATED_SOURCE = "csm-v1008:traitor-enforcer:mutated-bodyguard"


def _bodyguard_wounds(session: LocalGameSession) -> tuple[int, int]:
    from warhammer40k_core.engine.faction_content.feel_no_pain_sources import (
        feel_no_pain_sources_for_damage,
    )
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        mortal_wound_feel_no_pain_sources,
    )

    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("player-b")
    assert army is not None
    enforcer, ogryn = army.unit_by_id(_ENFORCER).own_models
    assert enforcer.model_profile_id == "csm-v1008:traitor-enforcer:traitor-enforcer"
    assert ogryn.model_profile_id == "csm-v1008:traitor-enforcer:traitor-ogryn"
    for model in (enforcer, ogryn, army.unit_by_id("cav:belakor").own_models[0]):
        if not model.is_alive:
            continue
        expected = [4] if model is enforcer and ogryn.is_alive else []
        for sources in (
            feel_no_pain_sources_for_damage(state=state, model_instance_id=model.model_instance_id),
            mortal_wound_feel_no_pain_sources(
                state=state, model_instance_id=model.model_instance_id
            ),
        ):
            assert [x.threshold for x in sources if x.source_id == _MUTATED_SOURCE] == expected
    return enforcer.current_wounds, ogryn.current_wounds


def _bodyguard_order(session: LocalGameSession, enforcer_first: bool) -> None:
    order = _offer(session)
    assert order.decision_type == "select_allocation_order"
    assert order.actor_id == "player-b"
    wanted = "traitor-enforcer" if enforcer_first else "traitor-ogryn"
    for option in order.options:
        assert isinstance(option.payload, dict)
        groups = option.payload["ordered_group_ids"]
        assert isinstance(groups, list)
        assert isinstance(groups[0], str)
        if groups[0].endswith(":" + wanted + ":001"):
            _take(session, order, option.option_id)
            return
    raise AssertionError("Missing legal allocation order for " + wanted)


@pytest.mark.parametrize("lose_ogryn", [False, True])
def test_mutated_bodyguard_normal_damage_and_ogryn_loss(lose_ogryn: bool) -> None:
    from tests.support.section04_fixtures import shooting_payload, weapon_rows

    session, _ = _stock_scene(
        "",
        "traitor-enforcer",
        False,
        BattlePhase.SHOOTING,
        guo_x=12.8 if lose_ogryn else 17.0,
        turn="player-a",
        check_session=False,
        seed="a1" * 32,
    )
    initial = session.decision_record_count()
    assert _bodyguard_wounds(session) == (3, 4)
    _take(session, _offer(session), "army-alpha:guo")
    _take(session, _offer(session), "normal")
    declaration = _offer(session)
    rows = weapon_rows(declaration)
    targets = [
        _ENFORCER
        if lose_ogryn or row["weapon_profile_id"] == "000001130:putrid-vomit:standard"
        else None
        for row in rows
    ]
    status = session.submit_parameterized_payload(
        request_id=declaration.request_id,
        result_id="bodyguard-vomit",
        payload=shooting_payload(declaration, rows, targets),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    if lose_ogryn:
        order = _offer(session)
        assert order.decision_type == "select_attack_weapon_group"
        for option in order.options:
            assert isinstance(option.payload, dict)
            group = option.payload["gathered_group"]
            assert isinstance(group, dict)
            contributions = group["contributions"]
            assert isinstance(contributions, list)
            (copy,) = contributions
            assert isinstance(copy, dict)
            if copy["weapon_profile_id"] == "000001130:plague-flail:standard":
                _take(session, order, option.option_id)
                break
        else:
            raise AssertionError("Missing Plague flail group")
    assert _offer(session).decision_type == "select_allocation_order"
    for enforcer_first in (False,) if lose_ogryn else (True, False):
        branch = _checked_resume(session)
        _bodyguard_order(branch, enforcer_first)
        assert _offer(branch).decision_type == "select_charging_unit"
        from warhammer40k_core.engine.event_log import JsonValue

        rolled: list[JsonValue] = []
        for die in _move_events(branch, "dice_rolled"):
            spec = die["spec"]
            assert isinstance(spec, dict)
            if spec["roll_type"] == "attack_sequence.feel_no_pain":
                rolled.append(die["values"])
        assert rolled == ([[6], [1]] if enforcer_first else [])
        expected = (3, 0) if lose_ogryn else (2, 4) if enforcer_first else (3, 2)
        assert _bodyguard_wounds(branch) == expected
        _movement_replay(branch, initial)


def test_mutated_bodyguard_pact_wound_goes_to_noncharacter_first() -> None:
    session, _ = _stock_scene(
        "",
        "traitor-enforcer",
        False,
        BattlePhase.SHOOTING,
        guo_x=17.0,
        check_session=False,
        seed="a1" * 32,
    )
    initial = session.decision_record_count()
    assert _bodyguard_wounds(session) == (3, 4)
    _take(session, _offer(session), _ENFORCER)
    pact = _offer(session)
    _take(session, pact, next(o.option_id for o in pact.options if o.label == "Make a Dark Pact"))
    assert _offer(session).decision_type == "select_shooting_unit_grant"
    (event,) = _move_events(session, "chaos_space_marines_dark_pact_resolved")
    damage = event["mortal_wound_application"]
    assert isinstance(damage, dict)
    assert damage["mortal_wounds"] == 1
    assert _bodyguard_wounds(session) == (3, 3)
    _movement_replay(session, initial)


def test_warp_strike_after_attributed_unit_death(tmp_path: Path) -> None:
    import msgspec

    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section12_fixtures import melee_payload, submit_move
    from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
    from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
    from warhammer40k_core.engine.phase import LifecycleStatusKind
    from warhammer40k_core.engine.reserves import ReserveKind, ReserveStatus
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit,
    )
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    victim = "army-alpha:caster"
    actor = "cav:warp-talons"
    session, _ = _stock_scene(
        "",
        "warp-talons",
        False,
        BattlePhase.FIGHT,
        turn="player-a",
        talon_target=True,
        deep_strike_units=1,
    )
    initial = session.decision_record_count()
    state = session.lifecycle.state
    assert state is not None
    (target,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=victim)
    talons = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=actor)
    assert len(talons) == 5
    assert all(0 < m.range_to(target) < 1 for m in talons)
    declared = False
    for index in range(48):
        request = _motion_offer(session)
        options = [o.option_id for o in request.options]
        tag = f"talon:{index}"
        if (
            isinstance(request.payload, dict)
            and request.payload.get("ability_id") == "csm-v1008:warp-talons:warp-strike"
        ):
            assert declared
            assert request.actor_id == "player-b"
            assert request.payload["target_unit_instance_id"] == actor
            assert request.payload["destroyed_enemy_unit_instance_ids"] == [victim]
            assert len(options) == 2
            break
        if request.decision_type == "submit_movement_proposal":
            result = submit_move(session)
        elif request.decision_type == "submit_stratagem_target_proposal":
            assert isinstance(request.payload, dict)
            assert request.payload["declinable"] is True
            result = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=tag, payload=stratagem_decline_payload()
            )
        elif request.decision_type == "submit_melee_declaration" and request.actor_id == "player-a":
            result = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=tag, payload=melee_payload(request)
            )
        elif request.decision_type == "submit_melee_declaration":
            assert request.actor_id == "player-b"
            assert not declared
            data = melee_payload(request, attack=False)
            assert isinstance(data, dict)
            declarations: list[JsonValue] = []
            for row in weapon_rows(request):
                targets = row["engaged_target_unit_instance_ids"]
                assert isinstance(targets, list)
                assert victim in targets
                assert row["wargear_id"] == "csm-v1008:warp-talons:warp-claws"
                declarations.append(
                    {
                        "attacker_model_instance_id": row["model_instance_id"],
                        "wargear_id": row["wargear_id"],
                        "weapon_profile_id": row["weapon_profile_id"],
                        "weapon_instance_id": row["weapon_instance_id"],
                        "selected_weapon_ability_ids": [],
                        "target_allocations": [{"target_unit_instance_id": victim}],
                    }
                )
            assert (
                len(declarations)
                == len(
                    placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=actor)
                )
                > 0
            )
            data["declarations"] = validate_json_value(declarations)
            result = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=tag, payload=data
            )
            declared = True
        else:
            if request.decision_type == "select_fight_activation":
                selected_unit = actor if request.actor_id == "player-b" else victim
                option = f"fight:normal:{selected_unit}"
                assert option in options
            elif request.decision_type in (
                "select_post_roll_attack_pool",
                "select_allocation_order",
                "select_damage_allocation_model",
            ):
                option = options[0]
            else:
                decline = next(
                    (
                        i
                        for i in options
                        if i in {"decline", "decline_stratagem_window", "keep"} or "decline" in i
                    ),
                    None,
                )
                assert decline is not None, (request.decision_type, options)
                option = decline
            result = session.submit_option(
                request_id=request.request_id, result_id=tag, option_id=option
            )
        assert result.status_kind is not LifecycleStatusKind.INVALID, result.message
    else:
        raise AssertionError("No natural eligible Warp Strike within bound")
    (kill,) = (
        d
        for d in _move_events(session, "model_destroyed")
        if d["target_unit_instance_id"] == victim
    )
    attributed = ModelDestructionAttribution.from_model_destroyed_payload(kill)
    assert attributed.source_rules_unit_instance_id == actor
    assert attributed.destroying_player_id == "player-b"
    pending = tmp_path / "fight-end.json"
    pending.write_bytes(msgspec.json.encode(session.to_persistence_payload()))
    for accept in (False, True):
        branch = LocalGameSession.from_persistence_payload(
            msgspec.json.decode(pending.read_bytes())
        )
        assert branch.to_persistence_payload() == session.to_persistence_payload()
        assert _offer(branch) == request
        (selected,) = (
            o.option_id
            for o in request.options
            if isinstance(o.payload, dict) and o.payload["use_ability"] is accept
        )
        outcome = branch.submit_option(
            request_id=request.request_id, result_id="talon-end", option_id=selected
        )
        assert outcome.status_kind is not LifecycleStatusKind.INVALID
        result_file = tmp_path / ("entry.json" if accept else "decline.json")
        result_file.write_bytes(msgspec.json.encode(branch.to_persistence_payload()))
        loaded = LocalGameSession.from_persistence_payload(
            msgspec.json.decode(result_file.read_bytes())
        )
        assert loaded.to_persistence_payload() == branch.to_persistence_payload()
        replay = ReplayRunner.from_payload(loaded.replay_artifact(artifact_id="warp-strike")).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == loaded.decision_record_count() - initial > 0
        final = branch.lifecycle.state
        assert final is not None
        assert final.battlefield_state is not None
        assert final.battlefield_state.is_unit_placed(actor) is not accept
        entry = final.reserve_state_for_unit(actor)
        if accept:
            assert entry is not None
            assert entry.status is ReserveStatus.IN_RESERVES
            assert entry.reserve_kind is ReserveKind.STRATEGIC_RESERVES
            assert entry.entered_reserves_phase == BattlePhase.FIGHT.value
            assert entry.source_rule_ids == ("40k-app:v1008:chaos-space-marines:warp-talons",)
        else:
            assert entry is None


def _gift_target_wounds(session: LocalGameSession) -> int:
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("player-a")
    assert army is not None
    (guo,) = army.unit_by_id("army-alpha:guo").own_models
    return guo.current_wounds


def _submit_gift_fight_target(
    session: LocalGameSession, offered: DecisionRequest
) -> LocalGameSession:
    from warhammer40k_core.adapters.access_control import (
        DEV_ADMIN_TOKEN,
        DEV_PLAYER_B_TOKEN,
        bearer_authorization,
    )
    from warhammer40k_core.adapters.external_contract import (
        CREATE_SESSION_SCHEMA_VERSION,
        FINITE_SUBMISSION_SCHEMA_VERSION,
    )
    from warhammer40k_core.adapters.server import AdapterGameServer, ServerResponse
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.phase import LifecycleStatus

    class PendingFight(LocalGameSession):
        def start(self, config: GameConfig) -> LifecycleStatus:
            assert self.lifecycle.config.to_payload() == config.to_payload()
            status = self.advance_until_decision_or_terminal()
            assert status.decision_request == offered
            return status

    checkpoint = session.to_persistence_payload()
    live = PendingFight.from_persistence_payload(checkpoint)
    assert live.to_persistence_payload() == checkpoint
    config = live.lifecycle.config
    server = AdapterGameServer(session_factory=lambda: live)
    created = server.handle(
        method="POST",
        path="/games",
        authorization=bearer_authorization(DEV_ADMIN_TOKEN),
        body=validate_json_value(
            {"schema_version": CREATE_SESSION_SCHEMA_VERSION, "config": config.to_payload()}
        ),
    )
    assert created.status_code == 201, created.payload
    player = bearer_authorization(DEV_PLAYER_B_TOKEN)
    base = f"/games/{config.game_id}"
    view = server.handle(method="GET", path=f"{base}/view", authorization=player)
    assert view.status_code == 200, view.payload
    assert isinstance(view.payload, dict)
    projection = view.payload["projection"]
    assert isinstance(projection, dict)
    pending = projection["pending_decision"]
    assert isinstance(pending, dict)
    assert pending["decision_type"] == "select_fight_completion_option"
    assert pending["actor_id"] == "player-b"
    interaction = pending["interaction"]
    assert isinstance(interaction, dict)
    assert interaction["interaction_kind"] == "finite_option_list"
    options = pending["options"]
    assert isinstance(options, list)
    assert len(options) == 1
    option = options[0]
    assert isinstance(option, dict)
    target = option["option_id"]
    assert isinstance(target, str)
    assert target != "decline"
    path = f"{base}/decisions/{pending['request_id']}/option"

    def submit(selection: str) -> ServerResponse:
        return server.handle(
            method="POST",
            path=path,
            authorization=player,
            body={
                "schema_version": FINITE_SUBMISSION_SCHEMA_VERSION,
                "actor_id": "player-b",
                "option_id": selection,
                "result_id": f"gift-{live.decision_record_count()}",
            },
        )

    rejected = submit("decline")
    assert rejected.status_code == 422
    assert isinstance(rejected.payload, dict)
    error = rejected.payload["error"]
    assert isinstance(error, dict)
    assert error["code"] == "wrong_selected_option"
    assert live.to_persistence_payload() == checkpoint
    state = live.lifecycle.state
    assert state is not None
    cp = tuple(state.command_point_total(p) for p in config.player_ids)
    accepted = submit(target)
    assert accepted.status_code == 200, accepted.payload
    assert live.lifecycle.state is not None
    assert tuple(live.lifecycle.state.command_point_total(p) for p in config.player_ids) == cp
    return live


@pytest.mark.parametrize("weapon", ["bolt-pistol", "infernal-gaze", "force-weapon"])
def test_gift_of_chaos_requires_a_psychic_hit(weapon: str) -> None:
    from tests.support.section04_fixtures import shooting_payload, weapon_rows
    from tests.support.section12_fixtures import melee_payload, submit_move

    target = "army-alpha:guo"
    actor = "cav:sorcerer"
    fight = weapon == "force-weapon"
    profile, seed = {
        "bolt-pistol": ("000000938:bolt-pistol:standard", "27"),
        "infernal-gaze": ("000000938:infernal-gaze:witchfire", "06"),
        "force-weapon": ("000000938:force-weapon:standard", "03"),
    }[weapon]
    phase = BattlePhase.FIGHT if fight else BattlePhase.SHOOTING
    # All offered profiles enter the RNG journal, including focused Witchfire.
    # Keep successful hits for both ranged controls and a passing Gift test.
    session, _ = _stock_scene(
        "",
        "sorcerer",
        False,
        phase,
        guo_x=8.65 if fight else 15,
        seed=seed * 32,
    )
    initial = session.decision_record_count()

    # Decision identifiers are part of the engine RNG journal. Keep the
    # original fixture's selection and declaration identifiers together.
    def choose(request: DecisionRequest, option: str) -> None:
        status = session.submit_option(
            request_id=request.request_id,
            option_id=option,
            result_id=f"gift-{session.decision_record_count()}",
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.message

    if fight:
        for player in ("player-b", "player-a"):
            movement = _offer(session)
            assert movement.decision_type == "submit_movement_proposal"
            assert movement.actor_id == player
            assert submit_move(session).status_kind is not LifecycleStatusKind.INVALID
        choose(_offer(session), f"fight:normal:{actor}")
        choose(_offer(session), "decline_fight_unit_grant")
        request = _offer(session)
        assert request.decision_type == "submit_melee_declaration"
        payload = melee_payload(request)
    else:
        for option in (actor, "decline_shooting_unit_grant", "normal"):
            choose(_offer(session), option)
        request = _offer(session)
        assert request.decision_type == "submit_shooting_declaration"
        (row,) = (
            w
            for w in weapon_rows(request)
            if w["wargear_id"] == "000000938:" + weapon and w["weapon_profile_id"] == profile
        )
        payload = shooting_payload(request, [row], [target])
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id=f"gift-{session.decision_record_count()}",
        payload=payload,
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    event = "shadow_legion_gift_of_chaos_tested"
    offered = _offer(session)
    hit_events = [
        e["payload"] for e in _move_events(session, "attack_sequence_step") if e["step"] == "hit"
    ]
    assert any(isinstance(hit, dict) and hit["successful"] is True for hit in hit_events)
    for hit in hit_events:
        assert isinstance(hit, dict)
        assert hit["weapon_profile_id"] == profile
        assert hit["is_psychic_attack"] is (weapon != "bolt-pistol")
    assert not _move_events(session, event)
    if weapon == "bolt-pistol":
        assert offered.decision_type == "select_shooting_unit"
        assert not _move_events(session, "mortal_wound_model_allocated")
        _movement_replay(session, initial)
        return
    assert offered.decision_type == f"select_{phase.value}_completion_option"
    assert offered.actor_id == "player-b"
    assert [o.option_id for o in offered.options] == [target]
    assert isinstance(offered.payload, dict)
    assert offered.payload["source_model_instance_id"] == actor + ":000000938:sorcerer:001"
    before = _gift_target_wounds(session)
    if fight:
        session = _submit_gift_fight_target(session, offered)
    else:
        session = _checked_resume(session)
        assert _offer(session) == offered
        choose(offered, target)
    following = _offer(session)
    assert following.decision_type == (
        "select_fight_activation" if fight else "select_shooting_unit"
    )
    (tested,) = _move_events(session, event)
    assert tested["target_unit_instance_id"] == target
    assert tested["source_rule_id"] == "40k-app:v1008:chaos-space-marines:sorcerer"
    assert tested["leadership_target"] == 6
    roll = tested["roll"]
    assert isinstance(roll, dict)
    assert roll["final_value"] == (3 if fight else 8)
    assert tested["passed"] is (not fight)
    amount = 2 if fight else 0
    assert tested["mortal_wounds"] == amount
    assert len(_move_events(session, "mortal_wound_model_allocated")) == amount
    assert _gift_target_wounds(session) == before - amount
    _movement_replay(session, initial)


@pytest.mark.parametrize(
    ("weapon", "activate", "pact", "ignore"),
    [
        ("rite-of-possession:witchfire", True, False, False),
        ("staff-of-possession:standard", True, False, False),
        ("bolt-pistol:standard", True, True, False),
        ("rite-of-possession:witchfire", False, False, False),
        ("rite-of-possession:witchfire", True, False, True),
    ],
)
def test_sacrificial_dagger_pays_once_for_the_bearers_psychic_attacks(
    weapon: str,
    activate: bool,
    pact: bool,
    ignore: bool,
) -> None:
    from tests.support.section04_fixtures import shooting_payload, weapon_rows
    from tests.support.section12_fixtures import melee_payload, submit_move

    actor = "cav:master-of-possession"
    dagger = "csm-v1008:master-of-possession:sacrificial-dagger"
    fight = weapon.startswith("staff")
    phase = BattlePhase.FIGHT if fight else BattlePhase.SHOOTING
    session, _ = _stock_scene(
        "", "master-of-possession", False, phase, guo_x=8.65 if fight else 15, check_session=False
    )
    initial = session.decision_record_count()
    if fight:
        for player in ("player-b", "player-a"):
            assert _offer(session).actor_id == player
            assert (
                submit_move(session, identity="stay").status_kind is not LifecycleStatusKind.INVALID
            )
    _take(session, _offer(session), ("fight:normal:" if fight else "") + actor)
    grant = _offer(session)
    decline = f"decline_{phase.value}_unit_grant"
    _take(
        session,
        grant,
        next(o.option_id for o in grant.options if o.label == "Make a Dark Pact")
        if pact
        else decline,
    )
    request = _offer(session)
    assert request.actor_id == "player-b"
    assert request.decision_type == f"select_{phase.value}_unit_grant"
    options = [o.option_id for o in request.options]
    if pact:
        assert decline not in options
        assert len(options) == 4
        assert all(":with:" in o for o in options if dagger in o)
    else:
        assert set(options) == {decline, dagger}
    session = _checked_resume(session)
    assert _offer(session) == request
    paid = len(_move_events(session, "mortal_wound_model_allocated"))
    _take(session, request, next(o for o in options if dagger in o) if activate else decline)
    assert len(_move_events(session, "mortal_wound_model_allocated")) == paid + int(activate)
    if fight:
        request = _offer(session)
        assert request.decision_type == "submit_melee_declaration"
        payload = melee_payload(request)
    else:
        _take(session, _offer(session), "normal")
        request = _offer(session)
        assert request.decision_type == "submit_shooting_declaration"
        (row,) = (
            w
            for w in weapon_rows(request)
            if w["weapon_profile_id"] == "csm-v1008:master-of-possession:" + weapon
        )
        payload = shooting_payload(request, [row], ["army-alpha:guo"])
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id=f"allied-{session.decision_record_count()}",
        payload=payload,
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    psychic_bonus = activate and not weapon.startswith("bolt")
    attacks = 4 if fight else 2
    choices = 0
    while (window := _offer(session)).decision_type == "select_psychic_attack_modifier_ignores":
        assert window.actor_id == "player-b"
        assert choices < attacks
        if choices == 0:
            session = _checked_resume(session)
            assert _offer(session) == window
        _take(session, window, "ignore-beneficial-modifiers" if ignore else "keep-all-modifiers")
        choices += 1
    assert choices == (attacks if psychic_bonus else 0), window.decision_type
    steps = _move_events(session, "attack_sequence_step")
    # Core 24.29 applies the Psychic choice to skill and Hit only.
    # The distinct Wound bonus survives even when the Hit bonus is ignored.
    for kind in ("hit", "wound"):
        expected = int(psychic_bonus and (kind == "wound" or not ignore))
        rolls = [e["payload"] for e in steps if e["step"] == kind]
        if kind == "hit" or expected:
            assert rolls
        for roll in rolls:
            assert isinstance(roll, dict)
            assert roll["modifier"] == expected
    _movement_replay(session, initial)


def test_sacrificial_dagger_attached_payment_precedes_shooting_type() -> None:
    session, army = _stock_scene(
        "master-of-possession",
        "possessed",
        True,
        BattlePhase.SHOOTING,
        guo_x=20,
        check_session=False,
    )
    initial = session.decision_record_count()
    unit = "attached-unit:cav:possessed"
    _take(session, _offer(session), unit)
    _take(session, _offer(session), "decline_shooting_unit_grant")
    _take(session, _offer(session), "csm-v1008:master-of-possession:sacrificial-dagger")
    request = _offer(session)
    assert request.decision_type == "select_mortal_wound_model"
    assert request.actor_id == "player-b"
    bodyguards = army.unit_by_id("cav:possessed").own_models
    assert {o.option_id for o in request.options} == {m.model_instance_id for m in bodyguards}
    assert not _move_events(session, "mortal_wound_model_allocated")
    session = _checked_resume(session)
    assert _offer(session) == request
    chosen = bodyguards[-1].model_instance_id
    _take(session, request, chosen)
    assert _offer(session).decision_type == "select_shooting_type"
    assert len(_move_events(session, "mortal_wound_model_allocated")) == 1
    state = session.lifecycle.state
    assert state is not None
    after = state.army_definition_for_player("player-b")
    assert after is not None
    for name in ("cav:master-of-possession", "cav:possessed"):
        before = army.unit_by_id(name).own_models
        current = after.unit_by_id(name).own_models
        for model, original in zip(current, before, strict=True):
            assert model.current_wounds == original.current_wounds - int(
                model.model_instance_id == chosen
            )
    _movement_replay(session, initial)


@pytest.fixture(scope="module")
def enforcer_overwatch_scene() -> LocalGameSession:
    session, _ = _stock_scene(
        "traitor-enforcer",
        "traitor-guardsmen-squad",
        True,
        BattlePhase.COMMAND,
        guo_x=20,
        turn="player-a",
        check_session=False,
    )
    order = _offer(session)
    assert order.decision_type == "resolve_sequencing_order"
    (commander,) = (
        o.option_id
        for o in order.options
        if o.option_id.startswith(
            "next:faction-app:chaos-daemons:datasheet:belakor:strategic-commander:"
        )
    )
    _take(session, order, commander)
    form = _offer(session)
    _take(
        session,
        form,
        next(o.option_id for o in form.options if o.label == "Wreathed in Shadows (Aura, Psychic)"),
    )
    _take(session, _offer(session), "army-alpha:guo")
    _take(session, _offer(session), "remain_stationary")
    rot = _offer(session)
    assert rot.decision_type == "select_catalog_movement_end_target_effect"
    _take(
        session,
        rot,
        next(
            o.option_id
            for o in rot.options
            if o.option_id.endswith(":decline") or o.option_id.startswith("decline")
        ),
    )
    request = _offer(session)
    assert request.decision_type == "submit_stratagem_target_proposal"
    return session


def _overwatch(
    session: LocalGameSession, target: str, result_id: str, *, reject: bool = False
) -> None:
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.stratagems import StratagemTargetBinding, StratagemTargetKind

    request = _offer(session)
    assert request.actor_id == "player-b"
    assert request.decision_type == "submit_stratagem_target_proposal"
    assert isinstance(request.payload, dict)
    offer = request.payload["proposal_request"]
    assert isinstance(offer, dict)
    source = offer["catalog_record"]
    assert isinstance(source, dict)
    definition = source["definition"]
    assert isinstance(definition, dict)
    assert definition["handler_id"] == "core:fire-overwatch"
    proposal = {
        k: offer[k] for k in ("proposal_kind", "context", "catalog_record", "effect_selection")
    }
    proposal["target_binding"] = validate_json_value(
        StratagemTargetBinding(
            target_kind=StratagemTargetKind.FRIENDLY_UNIT,
            target_player_id="player-b",
            target_unit_instance_id=target,
        ).to_payload()
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id=result_id,
        payload=validate_json_value({"proposal": proposal}),
    )
    if reject:
        assert status.status_kind is LifecycleStatusKind.INVALID
        assert _offer(session) == request
    else:
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message


def _fire_snap(session: LocalGameSession, profile: str, result_id: str) -> None:
    from tests.support.section04_fixtures import shooting_payload, weapon_rows

    request = _offer(session)
    assert request.decision_type == "submit_shooting_declaration"
    (weapon,) = (row for row in weapon_rows(request) if row["weapon_profile_id"] == profile)
    payload = shooting_payload(request, [weapon], ["army-alpha:guo"])
    assert isinstance(payload, dict)
    rows = payload["declarations"]
    assert isinstance(rows, list)
    (shot,) = rows
    assert isinstance(shot, dict)
    shot["shooting_type"] = "snap"
    status = session.submit_parameterized_payload(
        request_id=request.request_id, result_id=result_id, payload=payload
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message


@pytest.mark.parametrize("mode", ["paid", "free", "repeat"])
def test_brutal_example_overwatch(enforcer_overwatch_scene: LocalGameSession, mode: str) -> None:
    from tests.factions.chaos_daemons.december_formation import FORMATION_DECISIONS
    from tests.support.section04_fixtures import weapon_rows

    unit = "attached-unit:cav:traitor-guardsmen-squad"
    session = _checked_resume(enforcer_overwatch_scene)
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("player-b") == 2
    army = state.army_definition_for_player("player-b")
    assert army is not None
    guards = army.unit_by_id("cav:traitor-guardsmen-squad").own_models
    candidates = {"destroy:" + m.model_instance_id for m in guards}
    assert len(candidates) == 10
    if mode == "repeat":
        _overwatch(session, "cav:belakor", "first:overwatch")
        _take(session, _offer(session), "decline_shooting_unit_grant")
        _fire_snap(session, "000001148:betraying-shades:witchfire", "first:attack")
        _overwatch(session, "cav:belakor", "reject-repeat", reject=True)
        assert state.command_point_total("player-b") == 1
    _overwatch(session, unit, "second:overwatch" if mode == "repeat" else "enforcer:overwatch")
    choice = _offer(session)
    assert choice.decision_type == "select_stratagem_cost_modifier_option"
    assert choice.actor_id == "player-b"
    assert {o.option_id for o in choice.options} == candidates | (
        set() if mode == "repeat" else {"decline_discount"}
    )
    session = _checked_resume(session)
    assert _offer(session) == choice
    victim = guards[2 if mode == "repeat" else 0].model_instance_id
    _take(session, choice, "decline_discount" if mode == "paid" else "destroy:" + victim)
    pact = _offer(session)
    assert pact.actor_id == "player-b"
    assert pact.decision_type == "select_shooting_unit_grant"
    auth = session.lifecycle.state
    assert auth is not None
    uses = auth.stratagem_use_records_for_player("player-b")
    assert [u.command_point_cost for u in uses] == {"free": [0], "paid": [1], "repeat": [1, 0]}[
        mode
    ]
    assert auth.command_point_total("player-b") == 2 - sum(u.command_point_cost for u in uses)
    source = "csm-v1008:traitor-enforcer:brutal-example"
    assert (source in uses[-1].command_point_modifier_ids) == (mode != "paid")
    destroyed = _move_events(session, "model_destroyed")
    assert [e["model_instance_id"] for e in destroyed] == ([] if mode == "paid" else [victim])
    assert len(_move_events(session, "shadow_legion_brutal_example_resolved")) == len(destroyed)
    session = _checked_resume(session)
    assert _offer(session) == pact
    if mode == "free":
        _take(
            session, pact, next(o.option_id for o in pact.options if o.label == "Make a Dark Pact")
        )
        for _ in range(3):
            wound = _offer(session)
            if wound.decision_type != "select_mortal_wound_model":
                break
            _take(session, wound, wound.options[0].option_id)
        grant = _offer(session)
        assert grant.decision_type == "select_shooting_unit_grant"
        session = _checked_resume(session)
        _take(
            session,
            grant,
            next(o.option_id for o in grant.options if o.label == "Dark Pacts: Lethal Hits"),
        )
    else:
        _take(session, pact, "decline_shooting_unit_grant")
    declaration = _offer(session)
    assert declaration.decision_type == "submit_shooting_declaration"
    assert declaration.actor_id == "player-b"
    assert (victim in [r["model_instance_id"] for r in weapon_rows(declaration)]) == (
        mode == "paid"
    )
    active = session.lifecycle.state
    assert active is not None
    assert active.out_of_phase_shooting_state is not None
    assert active.out_of_phase_shooting_state.selected_unit_instance_id == unit
    if mode == "repeat":
        _fire_snap(session, "csm-v1008:traitor-enforcer:bolt-pistol:standard", "second:attack")
        _offer(session)
        assert active.current_battle_phase is BattlePhase.SHOOTING
        assert len(active.stratagem_use_records_for_player("player-b")) == 2
    _movement_replay(session, FORMATION_DECISIONS)
