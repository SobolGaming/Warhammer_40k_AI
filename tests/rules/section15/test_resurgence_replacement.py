"""Live Cult Ambush replacements from a strict casualty checkpoint."""

from dataclasses import replace

import pytest

from tests.support.section04_fixtures import choose
from tests.support.section12_fixtures import begin
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.engine import cult_ambush as ca
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind, UnitPlacement
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import BattlePhase


def test_resurgence_round_trip() -> None:
    from tests.core_clause_evidence_helpers import assert_persistence_viewers_replay
    from tests.order130_helpers import session_from_casualty_checkpoint
    from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
    from tests.phase15c_fight_order_helpers import fight_lifecycle
    from tests.support.reactive_stock import config, poses
    from tests.support.section12_fixtures import melee_payload, submit_move
    from tests.support.selected_target_defence import A, B
    from warhammer40k_core.engine.phase import LifecycleStatusKind
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    slug = "purestrain-broodswarm"
    cfg = config(slug, "cult-ambush-charge-boundary")
    catalog = cfg.army_catalog
    assert catalog is not None
    # December v1008 Purestrain card, faction marker at node 76.
    marker = DatasheetAbilityDescriptor(
        ability_id="cult-ambush",
        name="Cult Ambush",
        source_id=ca.SOURCE_RULE_ID,
        support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
        source_kind=CatalogAbilitySourceKind.DATASHEET,
        effect_description=(
            "Faction ability marker "
            "95a2f0162754ca0f2279c4cfffbff8cece4bac127081c2d6100da786a95339c8"
        ),
    )
    sheet = catalog.datasheet_by_id("purestrain-genestealers")
    assert [a.ability_id for a in sheet.abilities] == ["purestrain-genestealers:unresolved"]
    bound = replace(sheet, abilities=(*sheet.abilities, marker))
    cfg = replace(
        cfg,
        army_catalog=replace(
            catalog,
            datasheets=tuple(
                bound if row.datasheet_id == sheet.datasheet_id else row
                for row in catalog.datasheets
            ),
        ),
    )
    pos = poses(slug, 0.25)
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
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    unit = units["target"]
    destroy_models_with_recorded_mortal_wounds(
        state=state,
        decisions=life.decision_controller,
        unit_instance_id=unit.unit_instance_id,
        model_instance_ids=unit.own_model_ids()[1:],
        application_id="prior-losses",
        destroying_player_id=B,
    )
    game = session_from_casualty_checkpoint(life)
    for idx in range(50):
        q = begin(game)
        k = q.decision_type
        ids = [v.option_id for v in q.options]
        tag = f"cult:{idx}"
        payload: JsonValue = None
        option = ""
        assert isinstance(q.payload, dict)
        if k == "select_faction_rule_turn_end_option":
            assert q.payload["source_rule_id"] == ca.SOURCE_RULE_ID
            break
        if k == "submit_movement_proposal":
            status = submit_move(game, identity=tag)
            assert status.status_kind is not LifecycleStatusKind.INVALID
            continue
        if k == "submit_melee_declaration":
            payload = melee_payload(q)
        elif k == "submit_stratagem_target_proposal":
            payload = stratagem_decline_payload()
        elif k == ca.SUBMIT_CULT_AMBUSH_MARKER_PLACEMENT_DECISION_TYPE:
            payload = {
                "submission_kind": ca.CULT_AMBUSH_MARKER_PLACEMENT_KIND,
                "request_id": q.request_id,
                "marker_id": q.payload["marker_id"],
                "player_id": A,
                "x_inches": 29.0,
                "y_inches": 2.4,
            }
        elif k == ca.SELECT_CULT_AMBUSH_RESURGENCE_DECISION_TYPE:
            (option,) = [
                o.option_id
                for o in q.options
                if isinstance(o.payload, dict) and o.payload["selection"] == "spend"
            ]
        elif k == "select_faction_rule_command_phase_start_option":
            option = next(i for i in ids if i.endswith(":warlord"))
        elif k == "select_charging_unit":
            option = "complete_charge_phase"
        elif k == "select_movement_action":
            option = "remain_stationary"
        elif (
            k == "select_movement_unit"
            or k == "select_damage_allocation_model"
            or k == "select_fight_activation"
            or k == "resolve_sequencing_order"
        ):
            option = ids[0]
        elif k == "select_shooting_unit":
            raise AssertionError("No eligible marker ingress")
        else:
            option = next(i for i in ids if "decline" in i or i == "keep")

        if payload is None:
            status = game.submit_option(request_id=q.request_id, result_id=tag, option_id=option)
        else:
            status = game.submit_parameterized_payload(
                request_id=q.request_id, result_id=tag, payload=payload
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
        if k == ca.SELECT_CULT_AMBUSH_RESURGENCE_DECISION_TYPE:
            assert (
                LocalGameSession.from_persistence_payload(
                    game.to_persistence_payload()
                ).to_persistence_payload()
                == game.to_persistence_payload()
            )
    else:
        raise AssertionError("no ingress")
    snap = game.to_persistence_payload()

    from copy import deepcopy

    from warhammer40k_core.engine.battlefield_state import ModelPlacement
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.geometry.pose import Pose

    uid = "army-alpha:target:cult-ambush-001"
    from typing import Any, cast

    snapshot = cast(dict[str, Any], snap)
    assert len(snapshot["lifecycle"]["state"]["objective_control_records"]) >= 5
    a = snapshot["lifecycle"]["state"]["army_definitions"][0]
    old, new, _ = a["unit_points"]
    assert new == dict(old, unit_selection_id=uid.removeprefix("army-alpha:"))
    assert new["points"] == 80
    oc = game.lifecycle.state
    assert oc is not None
    prior, *others = oc.objective_control_record_authorities
    assert prior.boundary_checkpoint.phase == "charge"
    assert all(
        row.component_unit_instance_id != uid for row in prior.boundary_checkpoint.model_states
    )
    assert all(
        sum(row.component_unit_instance_id == uid for row in auth.boundary_checkpoint.model_states)
        == 5
        for auth in others
    )
    from warhammer40k_core.engine.objective_control_record_authority import (
        objective_control_boundary_event_index_or_none,
    )
    from warhammer40k_core.engine.objective_control_replacement_history import (
        boundary_roster,
        replacement_orders,
    )

    controller = game.lifecycle.decision_controller
    records = tuple(controller.event_log.records)
    orders = replacement_orders(oc, records, tuple(controller.records))
    before, after_boundary = (
        objective_control_boundary_event_index_or_none(event_records=records, record=record)
        for record in oc.objective_control_records[:2]
    )
    assert before is not None
    assert after_boundary is not None
    assert before < orders[uid] < after_boundary
    for index, cut in ((0, after_boundary), (1, before)):
        with pytest.raises(GameLifecycleError, match="cutoff drifted"):
            boundary_roster(
                state=oc,
                record=oc.objective_control_records[index],
                orders=orders,
                boundary_index=cut,
            )
    for case in (
        "cost",
        "debit",
        "owner",
        "original",
        "repeat",
        "price",
        "source",
        "reserve",
        "created",
    ):
        bad = deepcopy(snapshot["lifecycle"])
        log = bad["decisions"]["event_log"]
        (e,) = [e for e in log if e["event_type"].endswith("cult_ambush_resurgence_spent")]
        info = e["payload"]
        if case == "cost":
            # Alter the event, accepted option, and transaction coherently.
            def lower(value: JsonValue) -> None:
                if isinstance(value, list):
                    for item in value:
                        lower(item)
                if isinstance(value, dict):
                    if value.get("resurgence_cost") == 2:
                        value["resurgence_cost"] = 1
                    if (
                        value.get("resource_kind") == "resurgence_points"
                        and value.get("transaction_kind") == "spend"
                    ):
                        for field in ("amount", "requested_amount", "applied_amount"):
                            if field in value:
                                value[field] = 1
                    for item in value.values():
                        lower(item)

            lower(bad)
            bad["state"]["faction_resource_ledgers"][0]["resources"]["resurgence_points"] += 1
        if case == "debit":
            info["faction_resource_result"]["applied_amount"] = 1
        if case == "owner":
            info["player_id"] = B
        if case == "original":
            info["destroyed_unit_instance_id"] = "army-alpha:warlord"
        if case == "repeat":
            log.append(dict(e, event_id=f"event-{len(log) + 1:06d}"))
        if case == "price":
            bad["state"]["army_definitions"][0]["unit_points"][1]["points"] = 79
        if case == "source":
            bad["state"]["army_definitions"][0]["unit_points"][1]["source_id"] = "wrong-source"
        if case == "reserve":
            info["reserve_state"]["unit_instance_id"] = "army-alpha:target"
        if case == "created":
            info["replacement_unit_instance_id"] = "army-alpha:target"
        with pytest.raises(GameLifecycleError) as err:
            GameLifecycle.from_payload(bad)
        if case == "cost":
            assert "cost drifted" in str(err.value)
    restored = LocalGameSession.from_persistence_payload(snap)
    assert restored.to_persistence_payload() == snap
    q = begin(restored)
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
    positions = ((0, 0), (1.4, 0), (-1.4, 0), (0, 1.4), (0, -1.4))
    models = tuple(
        ModelPlacement(
            army_id="army-alpha",
            player_id=A,
            unit_instance_id=uid,
            model_instance_id=m.model_instance_id,
            pose=Pose.at(29.0 + dx, 2.4 + dy),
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
    assert result.status_kind is not LifecycleStatusKind.INVALID
    after = restored.lifecycle.state
    assert after is not None
    assert after.battlefield_state is not None
    assert after.battlefield_state.unit_placement_by_id(uid) == placement
    assert restored.decision_record_count() == 26
    assert_persistence_viewers_replay(restored)
