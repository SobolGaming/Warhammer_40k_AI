"""Neophyte formation, destruction and reserve entry under two source versions."""

from dataclasses import replace
from typing import Any, cast

import pytest

from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.section04_fixtures import choose
from tests.support.section12_fixtures import begin
from tests.support.selected_target_defence import (
    A,
    B,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.core.detachment import StratagemDefinition
from warhammer40k_core.engine import cult_ambush as ca
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    ModelPlacement,
    UnitPlacement,
)
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListProvenance,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import tacoma_open_2026
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.target_profile_v1008 import (
    stock_control,
)

DEMAGOGUE = "40k-app:v1008:7291fa506aedd55ddab084be0ae6d23dbed9119933de1046e8e0bb3ab92a6920"


def _army(
    det: str, disp: str, player: str, army_id: str, unit: str, *, december: bool = False
) -> ArmyMusterRequest:
    catalog, _, pkg = stock_control()
    if december:
        catalog = _host(catalog)
    owner = next(d.faction_id for d in catalog.detachments if d.detachment_id == det)
    stock: tuple[tuple[str, int], ...] = (
        (("neophyte-hybrids", 70), ("primus", 75)) if player == A else (("bladeguard-ancient", 70),)
    )
    if det == "emperors-chosen":
        stock = tuple(("shield-captain-in-allarus-terminator-armour", v) for v in (175, 195, 195))
    units: list[PlayerArmyListUnit] = []
    for i, (sheet, cost) in enumerate(stock):
        composition = catalog.datasheet_by_id(sheet).composition
        selection = UnitMusterSelection(
            (unit if i == 0 else "warlord" if i == len(stock) - 1 else "second"),
            sheet,
            tuple(
                ModelProfileSelection(
                    row.model_profile_id,
                    row.min_models,
                )
                for row in composition
            ),
        )
        units.append(PlayerArmyListUnit(selection, cost))
    leader = units[-1].selection
    al = PlayerArmyList(
        det,
        det,
        owner,
        DetachmentSelection(owner, (det,)),
        disp,
        BattleSize.STRIKE_FORCE if december else BattleSize.INCURSION,
        sum(cost for _, cost in stock),
        tuple(units),
        PlayerArmyListProvenance("stock-control", "40k.app", "1008", pkg.source_package_id),
        warlord_selection=WarlordSelection(
            leader.model_profile_selections[0].model_profile_id,
            1,
            leader.unit_selection_id,
            "core:muster-warlord-selection",
        ),
    )
    return army_muster_request_from_player_army_list(
        catalog=catalog, army_list=al, points_source_package=pkg, army_id=army_id, player_id=player
    )


_SOURCE = "0ed21ce8f0c447f2b234a058db5d3f33f4b9826be87dd9153dcfdc9e79c01b42"


def _marker() -> DatasheetAbilityDescriptor:
    return DatasheetAbilityDescriptor(
        ability_id="cult-ambush",
        name="Cult Ambush",
        source_id=ca.SOURCE_RULE_ID,
        support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
        source_kind=CatalogAbilitySourceKind.DATASHEET,
        effect_description="Faction ability marker " + _SOURCE,
    )


def _formation(overlay: bool, *, december: bool = False) -> GameConfig:
    from warhammer40k_core.engine.list_validation import AttachmentDeclaration

    catalog, geo, _ = stock_control()
    marker = _marker()
    if december:
        catalog = _host(catalog)
        marker = replace(marker, source_id=_DECEMBER)
    catalog = replace(
        catalog,
        datasheets=tuple(
            replace(sheet, abilities=(*sheet.abilities, marker))
            if sheet.datasheet_id == "neophyte-hybrids"
            else sheet
            for sheet in catalog.datasheets
        ),
    )
    own = _army(
        "host-of-ascension" if december else "xenocult-masses",
        "reconnaissance",
        A,
        "army-alpha",
        "target",
        december=december,
    )
    own = replace(own, attachment_declarations=(AttachmentDeclaration("warlord", "target"),))
    enemy = _army(
        "tactical-brethren", "priority-assets", B, "army-beta", "enemy", december=december
    )
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-reconnaissance-vs-priority-assets-layout-3",
        attacker_player_id=A,
        defender_player_id=B,
        attacker_force_disposition_id="reconnaissance",
        defender_force_disposition_id="priority-assets",
    )
    cfg = GameConfig(
        private_rng_seed=fixture_private_rng_seed("demagogue"),
        game_id="demagogue",
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
        army_catalog=catalog,
        army_muster_requests=(own, enemy),
        model_geometries=geo,
        player_ids=(A, B),
        turn_order=(A, B),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission,
    )
    if overlay:
        cfg = replace(
            cfg, ruleset_descriptor=tacoma_open_2026.apply_rules_overlay(cfg.ruleset_descriptor)
        )
    return cfg


def test_cult_ambush_neophyte_binding() -> None:
    from warhammer40k_core.engine.fitted_geometry import FitError, digest
    from warhammer40k_core.engine.unit_factory import UnitFactory, UnitInstance

    catalog, geo, _ = stock_control()
    own = _army("xenocult-masses", "reconnaissance", A, "army-alpha", "target")
    (selection,) = [s for s in own.unit_selections if s.datasheet_id == "neophyte-hybrids"]
    name = selection.datasheet_id
    old = catalog.datasheet_by_id(name)
    marker = _marker()

    def build(cat: ArmyCatalog, strip: bool = False) -> UnitInstance:
        factory = UnitFactory(cat, geo[1:] if strip else geo)
        return factory.instantiate_unit(
            army_id="army-alpha", selection=selection, datasheet=cat.datasheet_by_id(name)
        )

    def variant(record: DatasheetAbilityDescriptor) -> ArmyCatalog:
        return replace(
            catalog,
            datasheets=tuple(
                replace(s, abilities=(*s.abilities, record)) if s == old else s
                for s in catalog.datasheets
            ),
        )

    new = variant(marker)
    assert (
        digest(old.to_payload())
        == "25d3a28e97ffc97ce3df259ba73767c07a9e6250c951647aecf9bcb0a1894e20"
    )
    assert (
        digest(new.datasheet_by_id(name).to_payload())
        == "af27fdc4b024a06748599128395059b13a19392131e4ee931bb716f1e87e15c7"
    )
    historical = build(catalog)
    current = build(new)
    from warhammer40k_core.engine.cult_ambush_resurgence import resurgence_cost

    assert resurgence_cost(unit=current, starting_strength=10) == 3
    assert marker in current.datasheet_abilities
    assert marker not in historical.datasheet_abilities
    assert historical.own_models == current.own_models
    assert len(current.own_models) == 10
    with pytest.raises(FitError):
        build(variant(replace(marker, source_id=DEMAGOGUE)))
    with pytest.raises(FitError):
        build(variant(replace(marker, effect_description="unbound")))
    with pytest.raises(FitError, match="catalog or geometry"):
        build(replace(new, source_ids=(*new.source_ids, "foreign")))
    with pytest.raises(FitError, match="catalog or geometry"):
        build(new, True)


@pytest.mark.parametrize("overlay", [False, True])
def test_actual_attached_return(overlay: bool) -> None:
    _return(overlay, december=False)


def test_december_host_reentry() -> None:
    _return(False, december=True)


def _return(overlay: bool, *, december: bool) -> None:
    from tests.core_clause_evidence_helpers import assert_persistence_viewers_replay
    from tests.order130_helpers import session_from_casualty_checkpoint
    from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
    from warhammer40k_core.engine.cult_ambush_resurgence import cult_ambush_return_candidate

    cfg = _formation(overlay, december=december)
    pos = {
        "target": tuple(Pose.at(10.0 - 1.10 * (i % 5), 2.4 + 1.1 * (i // 5)) for i in range(10)),
        "warlord": (Pose.at(10.0, 1.12),),
        "enemy": (Pose.at(10 + 32.5 / 25.4 + 0.25, 2.4),),
    }
    life, units = fight_lifecycle(
        game_id=cfg.game_id,
        alpha_unit_ids=("target", "warlord"),
        enemy_unit_ids=("enemy",),
        origins={k: v[0] for k, v in pos.items()},
        poses_by_unit_key=pos,
        config=cfg,
        battle_phase=BattlePhase.CHARGE,
        turn_player_id=A,
        record_deployment=True,
        prepare_formations=True,
    )
    state = life.state
    assert state is not None
    if december:
        assert state.rules_overlay_ids == ()
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    unit = units["target"]

    assert (
        cult_ambush_return_candidate(state, destroyed_unit_instance_id="army-alpha:warlord") is None
    )
    destroy_models_with_recorded_mortal_wounds(
        state=state,
        decisions=life.decision_controller,
        unit_instance_id="attached-unit:army-alpha:target",
        model_instance_ids=(*unit.own_model_ids(), *units["warlord"].own_model_ids()),
        application_id="prior-losses",
        destroying_player_id=B,
    )
    from warhammer40k_core.engine.model_destruction_primary_events import (
        record_primary_destruction_occurrences,
    )
    from warhammer40k_core.engine.unit_destroyed_hooks import (
        unit_destruction_completion_events_for_phase,
    )

    completions = unit_destruction_completion_events_for_phase(
        state=state,
        event_log=life.decision_controller.event_log,
        completed_phase=BattlePhase.CHARGE,
    )
    assert len(completions) == 1
    assert completions[0][1]["target_unit_instance_id"] == "attached-unit:army-alpha:target"

    record_primary_destruction_occurrences(
        state=state,
        decisions=life.decision_controller,
        model_destroyed_events=(),
        physical_component_completion_events=(),
        completion_events=completions,
    )
    game = session_from_casualty_checkpoint(GameLifecycle.from_payload(life.to_payload()))

    if not overlay and not december:
        assert (
            cult_ambush_return_candidate(
                state, destroyed_unit_instance_id="attached-unit:army-alpha:target"
            )
            is None
        )
        movement = begin(game)
        assert movement.decision_type == "select_movement_unit"
        assert movement.actor_id == B
        choose(game, movement, "army-beta:enemy")
        choose(game, begin(game), "remain_stationary")
        assert not any(
            ev.event_type.endswith("cult_ambush_resurgence_requested")
            for ev in game.lifecycle.decision_controller.event_log.records
        )
        assert_persistence_viewers_replay(game)
        return
    q = begin(game)
    _pay(game, q, december)
    paid = game.to_persistence_payload()
    game = LocalGameSession.from_persistence_payload(paid)
    assert game.to_persistence_payload() == paid
    uid = _place_marker(game, 29.0)
    for kind, value in (
        ("select_faction_rule_command_phase_start_option", f"space_marines:oath_of_moment:{uid}"),
        ("select_movement_unit", "army-beta:enemy"),
        ("select_movement_action", "remain_stationary"),
    ):
        q = begin(game)
        assert q.decision_type == kind
        assert q.actor_id == B
        choose(game, q, value)
    q = begin(game)
    assert q.decision_type == "select_faction_rule_turn_end_option"
    assert q.actor_id == A
    snap = game.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(snap)
    assert restored.to_persistence_payload() == snap
    from copy import deepcopy

    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import tacoma_open_2026

    snapshot = cast(dict[str, Any], snap)
    rows = snapshot["lifecycle"]["state"]["army_definitions"][0]["unit_points"]
    old, new, leader = rows
    assert old["points"] == 70
    assert leader["points"] == 75
    assert new == dict(old, unit_selection_id=uid.removeprefix("army-alpha:"))
    for case in ("exclusion", "character", "cost", "roster", "recipient"):
        bad = deepcopy(snapshot["lifecycle"])
        (spent,) = [
            r["payload"]
            for r in bad["decisions"]["event_log"]
            if r["event_type"] == "genestealer_cults_cult_ambush_resurgence_spent"
        ]
        assert spent["destroyed_unit_instance_id"] == "attached-unit:army-alpha:target"
        assert spent["resurgence_cost"] == (2 if december else 3)
        assert spent["replacement_unit_instance_id"] == uid
        assert sorted(spent["reserve_state"]["source_rule_ids"]) == sorted(
            [
                ca.SOURCE_RULE_ID,
                _DECEMBER
                if december
                else tacoma_open_2026.CULT_AMBUSH_ATTACHED_CHARACTER_EXCLUSION_SOURCE_ID,
            ]
        )
        if case == "exclusion":
            spent["reserve_state"]["source_rule_ids"] = [ca.SOURCE_RULE_ID]
        if case == "character":
            spent["destroyed_unit_instance_id"] = "army-alpha:warlord"
        if case == "cost":
            spent["resurgence_cost"] = 3 if december else 2
        if case == "roster":
            bad["state"]["army_definitions"][0]["unit_points"][1]["points"] = 75
        if case == "recipient":
            spent["replacement_unit_instance_id"] = "army-alpha:warlord"
        with pytest.raises(GameLifecycleError):
            GameLifecycle.from_payload(bad)
    declined = LocalGameSession.from_persistence_payload(snap)
    choose(
        declined,
        q,
        next(
            i.option_id
            for i in q.options
            if isinstance(i.payload, dict) and i.payload["selection"] == "decline"
        ),
    )
    assert_persistence_viewers_replay(declined)
    _place_replacement(restored, q, uid, 29.0)
    after = restored.lifecycle.state
    assert after is not None
    # Eleven recorded casualty allocations predate the seven live decisions.
    assert restored.decision_record_count() == 18
    if not december:
        assert_persistence_viewers_replay(restored)
        return
    assert after.rules_overlay_ids == ()
    _reentry(restored, uid)


def _reentry(restored: LocalGameSession, uid: str) -> None:
    from copy import deepcopy

    from tests.core_clause_evidence_helpers import assert_persistence_viewers_replay
    from warhammer40k_core.engine.phase import GameLifecycleError

    first = restored.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(first)
    assert restored.to_persistence_payload() == first

    for i in range(12):
        q = begin(restored)
        ids = [r.option_id for r in q.options]

        if q.decision_type == "submit_stratagem_target_proposal":
            from warhammer40k_core.engine.stratagems import stratagem_decline_payload

            status = restored.submit_parameterized_payload(
                request_id=q.request_id,
                result_id="skip" + str(i),
                payload=stratagem_decline_payload(),
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID
            continue
        cardid = [s for s in ids if "000009068006" in s]
        if cardid:
            assert len(cardid) == 1
            assert cardid[0].endswith(uid)
            assert q.actor_id == A

            choose(restored, q, cardid[0])
            break
        if q.decision_type == "select_shooting_unit":
            option = "complete_shooting_phase"
        elif q.decision_type == "select_charging_unit":
            option = "complete_charge_phase"
        elif q.decision_type == "use_stratagem":
            option = "decline_stratagem_window"
        else:
            raise AssertionError((q.decision_type, ids))
        choose(restored, q, option)
    else:
        raise AssertionError("No legal re-entry offer")
    cur = restored.lifecycle.state
    assert cur is not None
    reserve = cur.reserve_state_for_unit(uid)

    assert reserve is not None
    assert reserve.reserve_origin.value == "during_battle_stratagem"

    assert restored.decision_record_count() == 21

    uses = [u for u in cur.stratagem_use_records if u.stratagem_id == "000009068006"]
    (use,) = uses
    assert use.effects_resolved
    assert use.command_point_cost == 1
    assert use.targeted_unit_instance_ids == (uid,)
    assert use.player_id == A
    assert use.active_player_id == B
    assert use.phase.value == "fight"
    assert reserve.source_rule_ids == (use.source_id,)
    events = restored.lifecycle.decision_controller.event_log.records
    (payment,) = [
        cast(dict[str, Any], e.payload) for e in events if e.event_type.endswith("resurgence_spent")
    ]
    assert payment["resurgence_cost"] == 2
    assert sorted(payment["reserve_state"]["source_rule_ids"]) == sorted(
        [
            ca.SOURCE_RULE_ID,
            "40k-app:v1008:7862648620bab0524f7bc2a689e7ec20ad61ca1395d30f628501f623769e2263",
        ]
    )
    checkpoint = restored.lifecycle.to_payload()
    assert GameLifecycle.from_payload(checkpoint).to_payload() == checkpoint
    for case in ("payment", "late", "exclusion"):
        bad = cast(dict[str, Any], deepcopy(checkpoint))
        (changed,) = [
            e["payload"]
            for e in bad["decisions"]["event_log"]
            if e["event_type"].endswith("resurgence_spent")
        ]
        if case == "payment":
            changed["resurgence_cost"] = 3
        if case == "exclusion":
            changed["reserve_state"]["source_rule_ids"] = [ca.SOURCE_RULE_ID]
        if case == "late":
            (slot,) = [r for r in bad["state"]["reserve_states"] if r["unit_instance_id"] == uid]
            slot["source_rule_ids"] = [ca.SOURCE_RULE_ID]
        with pytest.raises(GameLifecycleError):
            GameLifecycle.from_payload(cast(GameLifecyclePayload, bad))

    assert_persistence_viewers_replay(restored)


_DECEMBER = "40k-app:v1008:7862648620bab0524f7bc2a689e7ec20ad61ca1395d30f628501f623769e2263"


def _host(catalog: ArmyCatalog) -> ArmyCatalog:
    d = next(d for d in catalog.detachments if d.detachment_id == "xenocult-masses")
    strat = StratagemDefinition(
        "000009068006",
        "RETURN TO THE SHADOWS",
        "gw-11e-phase17e-exact-faction-subrules-2026-27:stratagem:genestealer-cults:host-of-ascension:000009068006",
        1,
        timing_tags=("fight",),
    )
    host = replace(
        d,
        detachment_id="host-of-ascension",
        canonical_detachment_id="host-of-ascension",
        name="Host of Ascension",
        detachment_point_cost=3,
        force_disposition_ids=("reconnaissance", "take-and-hold"),
        rule_source_ids=(),
        source_ids=(
            "40k-app:v1008:genestealer-cults/detachments/host-of-ascension",
            "gw-11e-mfm-2026-12:faction:genestealer-cults:detachment:host-of-ascension",
        ),
        stratagem_ids=(strat.stratagem_id,),
    )
    return replace(
        catalog, detachments=(*catalog.detachments, host), stratagems=(*catalog.stratagems, strat)
    )


def test_full_host() -> None:
    from tests.core_clause_evidence_helpers import assert_persistence_viewers_replay
    from tests.deployment_submission_helpers import deployment_placement_payload_for_request
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    cfg = _formation(False, december=True)
    s = LocalGameSession()
    s.start(cfg)
    for index in range(40):
        q = begin(s)
        ids = [o.option_id for o in q.options]

        if q.decision_type == "submit_deployment_placement":

            def pose(i: int, player: str, model: str) -> Pose:
                if player == B:
                    return Pose.at(39, 54)
                return Pose.at(1.0 + 1.30 * (i % 3), 1.0 + 1.30 * (i // 3))

            payload = deployment_placement_payload_for_request(
                s.lifecycle, request=q, pose_factory=pose
            )
            result = s.submit_parameterized_payload(
                request_id=q.request_id, result_id=f"deploy-{index}", payload=payload
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID, result.payload
            continue
        if q.decision_type == "submit_stratagem_target_proposal":
            result = s.submit_parameterized_payload(
                request_id=q.request_id,
                result_id=f"decline-{index}",
                payload=stratagem_decline_payload(),
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID
            continue
        offers = [opt for opt in ids if "000009068006" in opt]
        if offers:
            assert len(offers) == 1
            assert q.actor_id == A
            assert offers[0].endswith("army-alpha:target")
            snap = s.to_persistence_payload()
            s = LocalGameSession.from_persistence_payload(snap)
            assert s.to_persistence_payload() == snap
            choose(s, q, offers[0])
            state = s.lifecycle.state
            assert state is not None
            (u,) = [u for u in state.stratagem_use_records if u.stratagem_id == "000009068006"]
            assert u.player_id == A
            assert u.active_player_id == B
            assert u.phase.value == "fight"
            assert u.command_point_cost == 1
            assert u.effects_resolved
            assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
            reserve = state.reserve_state_for_unit(u.targeted_unit_instance_ids[0])
            assert reserve is not None
            assert reserve.source_rule_ids == (u.source_id,)
            assert_persistence_viewers_replay(s)

            return
        opt = next(
            (
                v
                for v in (
                    "fixed:assassination:bring_it_down",
                    "complete_reserve_declarations",
                    "complete_shooting_phase",
                    "complete_charge_phase",
                    "decline_stratagem_window",
                    "remain_stationary",
                    "decline",
                )
                if v in ids
            ),
            ids[0],
        )
        choose(s, q, opt)
    raise AssertionError("No legal offer")


@pytest.mark.parametrize("engaged", [False, True])
def test_shadows_target_and_turn(engaged: bool) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.stratagems_eligibility import _handler_unavailable_reason
    from warhammer40k_core.engine.stratagems_generic_metadata import (
        stratagem_turn_unavailable_reason,
    )
    from warhammer40k_core.engine.stratagems_model import (
        StratagemEligibilityContext,
        StratagemTargetBinding,
    )
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    cfg = _formation(False, december=True)
    pos = {
        "target": tuple(Pose.at(10.0 - 1.10 * (i % 5), 2.4 + 1.1 * (i // 5)) for i in range(10)),
        "warlord": (Pose.at(10.0, 1.12),),
        "enemy": (
            Pose.at(
                10
                + 32.5 / 25.4
                + cfg.ruleset_descriptor.engagement_policy.horizontal_inches
                + (-0.01 if engaged else 0.01),
                2.4,
            ),
        ),
    }
    life, _ = fight_lifecycle(
        game_id=cfg.game_id,
        alpha_unit_ids=("target", "warlord"),
        enemy_unit_ids=("enemy",),
        origins={k: v[0] for k, v in pos.items()},
        poses_by_unit_key=pos,
        config=cfg,
        battle_phase=BattlePhase.FIGHT,
        turn_player_id=B,
        record_deployment=True,
        prepare_formations=True,
    )
    state = life.state
    assert state is not None
    index = runtime_content_bundle(life).stratagem_indexes_by_player_id[A]
    (record,) = (
        r
        for r in index.records_for(TimingTriggerKind.END_PHASE)
        if r.definition.stratagem_id == "000009068006"
    )
    assert record.definition.target_spec.required_keywords == ("INFANTRY",)
    assert record.definition.target_spec.required_faction_keywords == ("GENESTEALER CULTS",)
    definition = record.definition
    context = StratagemEligibilityContext(
        cfg.game_id, A, 1, BattlePhase.FIGHT, B, TimingTriggerKind.END_PHASE
    )
    assert stratagem_turn_unavailable_reason(definition=definition, context=context) is None
    assert (
        stratagem_turn_unavailable_reason(
            definition=definition, context=replace(context, active_player_id=A)
        )
        == "stratagem_requires_opponent_turn"
    )
    binding = StratagemTargetBinding(
        definition.target_spec.target_kind, A, "attached-unit:army-alpha:target"
    )
    before = life.to_payload()
    reason = _handler_unavailable_reason(
        state=state,
        definition=definition,
        context=context,
        target_binding=binding,
        effect_selection=None,
        ruleset_descriptor=cfg.ruleset_descriptor,
    )
    assert reason == ("target_within_engagement_range" if engaged else None)
    assert life.to_payload() == before


def _pay(game: LocalGameSession, q: DecisionRequest, december: bool) -> None:
    assert q.decision_type == ca.SELECT_CULT_AMBUSH_RESURGENCE_DECISION_TYPE
    assert isinstance(q.payload, dict)
    assert q.payload["starting_strength"] == 10
    assert q.payload["resurgence_cost"] == (2 if december else 3)
    assert q.payload["destroyed_unit_instance_id"] == "attached-unit:army-alpha:target"
    assert q.payload["current_resurgence_points"] == (10 if december else 6)
    (spend,) = [
        i.option_id
        for i in q.options
        if isinstance(i.payload, dict) and i.payload["selection"] == "spend"
    ]
    choose(game, q, spend)


def _place_marker(game: LocalGameSession, marker_x: float) -> str:
    q = begin(game)
    assert q.decision_type == ca.SUBMIT_CULT_AMBUSH_MARKER_PLACEMENT_DECISION_TYPE
    assert isinstance(q.payload, dict)
    result = game.submit_parameterized_payload(
        request_id=q.request_id,
        result_id="cult:1",
        payload={
            "submission_kind": ca.CULT_AMBUSH_MARKER_PLACEMENT_KIND,
            "request_id": q.request_id,
            "marker_id": q.payload["marker_id"],
            "player_id": A,
            "x_inches": marker_x,
            "y_inches": 2.4,
        },
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID
    return "army-alpha:target:cult-ambush-001"


def _place_replacement(
    restored: LocalGameSession, q: DecisionRequest, uid: str, marker_x: float
) -> None:
    (ingress,) = [
        i for i in q.options if isinstance(i.payload, dict) and i.payload["selection"] == "ingress"
    ]
    choose(restored, q, ingress.option_id)
    r = begin(restored)
    assert ca.is_cult_ambush_placement_request(r)
    proposal = MovementProposalRequest.from_decision_request_payload(r.payload)
    assert proposal.unit_instance_id == uid
    current = restored.lifecycle.state
    assert current is not None
    replacement = current.army_definitions[0].source_unit_by_id(uid)
    assert replacement.datasheet_id == "neophyte-hybrids"
    assert len(replacement.own_models) == 10
    positions = tuple((1.09 * (i % 5 - 2), 1.09 * (i // 5)) for i in range(10))
    models = tuple(
        ModelPlacement(
            army_id="army-alpha",
            player_id=A,
            unit_instance_id=uid,
            model_instance_id=m.model_instance_id,
            pose=Pose.at(marker_x + dx, 2.4 + dy),
        )
        for m, (dx, dy) in zip(replacement.own_models, positions, strict=True)
    )
    placement = UnitPlacement(
        army_id="army-alpha", player_id=A, unit_instance_id=uid, model_placements=models
    )
    attempt = PlacementProposalPayload(
        proposal_request_id=proposal.request_id,
        proposal_kind=proposal.proposal_kind,
        unit_instance_id=uid,
        placement_kind=BattlefieldPlacementKind.CULT_AMBUSH,
        attempted_placement=placement,
    )
    result = restored.submit_parameterized_payload(
        request_id=r.request_id,
        result_id="arrive",
        payload=validate_json_value(attempt.to_payload()),
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result.payload
    after = restored.lifecycle.state
    assert after is not None
    assert after.battlefield_state is not None
    assert after.battlefield_state.unit_placement_by_id(uid) == placement


def test_live_shock_precedes_paid_arrival() -> None:
    from tests.deployment_submission_helpers import deployment_placement_payload_for_request
    from warhammer40k_core.adapters.event_stream import EventStreamCursor
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    cfg = _formation(False, december=True)
    s = LocalGameSession()
    enemy = _army("emperors-chosen", "priority-assets", B, "army-beta", "enemy", december=True)
    s.start(replace(cfg, army_muster_requests=(cfg.army_muster_requests[0], enemy)))
    from tests.support.section04_fixtures import shooting_payload, weapon_rows
    from tests.support.sorcerer_native import translate_native

    uid = None
    placed = False
    for index in range(200):
        q = begin(s)
        ids = [o.option_id for o in q.options]
        state = s.lifecycle.state
        assert state is not None

        if q.decision_type == "submit_deployment_placement":

            def pose(i: int, player: str, model: str) -> Pose:
                if player == B:
                    return Pose.at(
                        30.85
                        + 1.68
                        * next(
                            k
                            for k, v in enumerate(("enemy", "second", "warlord"))
                            if ":" + v + ":" in model
                        ),
                        1.03,
                    )
                return Pose.at(7.28 - 1.23 * (i % 6), 1.10 + 1.40 * (i // 6))

            payload = deployment_placement_payload_for_request(
                s.lifecycle, request=q, pose_factory=pose
            )
            result = s.submit_parameterized_payload(
                request_id=q.request_id, result_id=f"deploy-{index}", payload=payload
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID, result.payload
            continue
        if q.decision_type == "submit_stratagem_target_proposal":
            result = s.submit_parameterized_payload(
                request_id=q.request_id,
                result_id=f"decline-{index}",
                payload=stratagem_decline_payload(),
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID
            continue

        if q.decision_type == "select_movement_unit" and state.battle_round == 1:
            translate_native(s, sorted(ids)[0], 6.0 if q.actor_id == A else -5.0)
            continue
        if q.decision_type == "submit_shooting_declaration":
            rows = weapon_rows(q)
            target = "attached-unit:army-alpha:target"
            result = s.submit_parameterized_payload(
                request_id=q.request_id,
                result_id=f"shots-{index}",
                payload=shooting_payload(q, rows, [target] * len(rows)),
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID
            continue
        if q.decision_type == "select_shooting_unit" and q.actor_id == B and uid is None:
            opt = next(
                (v for v in ids if v != "complete_shooting_phase"), "complete_shooting_phase"
            )
        elif q.decision_type == ca.SELECT_CULT_AMBUSH_RESURGENCE_DECISION_TYPE:
            assert uid is None
            events = [e.event_type for e in s.lifecycle.decision_controller.event_log.records]
            assert events.count("shooting_declaration_accepted") == 4
            assert events.count("model_destroyed") == 11
            assert events.index("battle_shock_test_resolved") < events.index(
                "primary_unit_destruction_recorded"
            )
            _pay(s, q, True)
            uid = _place_marker(s, 6.0)
            continue
        elif q.decision_type == "select_faction_rule_turn_end_option" and uid is not None:
            _place_replacement(s, q, uid, 6.0)
            placed = True
            continue
        elif placed and uid is not None and any("000009068006" in opt for opt in ids):
            (offer,) = [opt for opt in ids if "000009068006" in opt and opt.endswith(uid)]
            choose(s, q, offer)
            cur = s.lifecycle.state
            assert cur is not None
            reserve = cur.reserve_state_for_unit(uid)
            assert reserve is not None
            assert reserve.reserve_origin.value == "during_battle_stratagem"
            _check_history(s, uid)
            assert s.decision_record_count() == 150
            # Full session restore replays each recorded submission from initial deployment.
            persisted = s.to_persistence_payload()
            restored = LocalGameSession.from_persistence_payload(persisted)
            assert restored.to_persistence_payload() == persisted
            for viewer in (A, B):
                assert restored.view(viewer_player_id=viewer) == s.view(viewer_player_id=viewer)
                assert restored.events_since(
                    EventStreamCursor(), viewer_player_id=viewer
                ) == s.events_since(EventStreamCursor(), viewer_player_id=viewer)
            return
        elif q.decision_type == "select_damage_allocation_model":
            opt = ids[-1]
        else:
            opt = next(
                (
                    v
                    for v in (
                        "fixed:assassination:bring_it_down",
                        "complete_reserve_declarations",
                        "complete_shooting_phase",
                        "normal",
                        "complete_charge_phase",
                        "decline_stratagem_window",
                        "remain_stationary",
                        "decline",
                    )
                    if v in ids
                ),
                ids[0],
            )
        if uid is not None and "reserve" in q.decision_type:
            opt = next(o for o in ids if uid not in o)
        choose(s, q, opt)
    raise AssertionError("No paid return after live destruction")


def _check_history(s: LocalGameSession, uid: str) -> None:
    from copy import deepcopy

    from warhammer40k_core.engine.objective_control_record_authority import (
        objective_control_boundary_event_index_or_none,
    )
    from warhammer40k_core.engine.objective_control_replacement_history import (
        boundary_roster,
        replacement_orders,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError

    state = s.lifecycle.state
    assert state is not None
    events = tuple(s.lifecycle.decision_controller.event_log.records)
    records = tuple(s.lifecycle.decision_controller.records)
    orders = replacement_orders(state, events, records)
    assert set(orders) == {uid}
    paid = orders[uid]
    counts = [0, 0]
    for record in state.objective_control_records:
        at = objective_control_boundary_event_index_or_none(event_records=events, record=record)
        assert at is not None
        roster = boundary_roster(state=state, record=record, orders=orders, boundary_index=at)
        present = {u.unit_instance_id for a in roster.army_definitions for u in a.units}
        assert (uid in present) == (at > paid)
        counts[int(at > paid)] += 1
        with pytest.raises(GameLifecycleError, match="cutoff drifted"):
            boundary_roster(
                state=state,
                record=record,
                orders=orders,
                boundary_index=paid + 1 if at < paid else paid - 1,
            )
    assert min(counts) > 0
    before = s.lifecycle.to_payload()
    for case in ("double", "prior", "victim", "origin", "cost"):
        bad = cast(dict[str, Any], deepcopy(before))
        log = bad["decisions"]["event_log"]
        (spent,) = [e for e in log if e["event_type"].endswith("resurgence_spent")]
        if case == "double":
            log.append(dict(spent, event_id=f"event-{len(log) + 1:06d}"))
        if case == "cost":
            spent["payload"]["resurgence_cost"] = 3
        if case == "victim":
            spent["payload"]["destroyed_unit_instance_id"] = "army-alpha:warlord"
        if case == "prior":
            ar = bad["state"]["objective_control_record_authorities"]
            ar[0]["boundary_checkpoint"], ar[-1]["boundary_checkpoint"] = (
                ar[-1]["boundary_checkpoint"],
                ar[0]["boundary_checkpoint"],
            )
        if case == "origin":
            (slot,) = [r for r in bad["state"]["reserve_states"] if r["unit_instance_id"] == uid]
            slot["source_rule_ids"] = [ca.SOURCE_RULE_ID]
        with pytest.raises(GameLifecycleError):
            GameLifecycle.from_payload(cast(GameLifecyclePayload, bad))
    assert before == s.lifecycle.to_payload()
