"""December Blue Horrors Leadership aura in live and restored formations."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene
from tests.factions.chaos_daemons.december_game import assert_aura_consumer, exact_restore
from tests.factions.chaos_daemons.enrapturess import enrapturess_config
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battle_shock import (
    BattleShockTestReason,
    battle_shock_leadership_target_for_rules_unit,
)
from warhammer40k_core.engine.battle_shock_historical_authority import (
    historical_battle_shock_authority_context,
)
from warhammer40k_core.engine.battle_shock_test_service import (
    BattleShockTestRuntime,
    materialize_battle_shock_test_request,
)
from warhammer40k_core.engine.faction_content.runtime_evidence import RuntimeEvidenceProvider
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.unit_factory import UnitFactory
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose

if TYPE_CHECKING:
    from warhammer40k_core.adapters.local_session import LocalGameSession
    from warhammer40k_core.engine.decision_request import DecisionRequest

SOURCE = "40k-app:v1008:chaos-daemons:blue-horrors:000002583:sullen-malevolence"
PROFILE = "000002583:blue-horrors"


def _config() -> GameConfig:
    base = enrapturess_config(attached=False, solo=True, seed="01")
    ours, theirs = base.army_muster_requests
    assert ours.warlord_selection is not None
    caster = "000001462:changecaster"
    request = replace(
        ours,
        points_source_package_id=None,
        unit_points=(),
        unit_selections=(
            UnitMusterSelection(
                unit_selection_id="caster",
                datasheet_id="000001462",
                model_profile_selections=(ModelProfileSelection(caster, 1),),
            ),
            *(
                UnitMusterSelection(
                    unit_selection_id=key,
                    datasheet_id="000002583",
                    model_profile_selections=(ModelProfileSelection(PROFILE, 10),),
                )
                for key in ("blue", "other")
            ),
        ),
        warlord_selection=replace(
            ours.warlord_selection, unit_selection_id="caster", model_profile_id=caster
        ),
        attachment_declarations=(AttachmentDeclaration("caster", "blue"),),
    )
    points = calculate_mfm_army_points(catalog=base.army_catalog, request=request)
    request = replace(
        request,
        points_source_package_id=ours.points_source_package_id,
        unit_points=points.roster_unit_point_values(),
    )
    return replace(base, army_muster_requests=(request, theirs))


@pytest.mark.parametrize(
    ("enemy_x", "other_x", "penalty"),
    [(38, 12, 0), (36, 12, 1), (36, 41, 1)],
    ids=["outside", "only-attached-leader-in-range", "overlap"],
)
def test_sullen_malevolence_leadership_at_the_battle_shock_boundary(
    enemy_x: int, other_x: int, penalty: int
) -> None:
    def ranks(x: int) -> tuple[Pose, ...]:
        return tuple(Pose.at(x + i * 1.2, y) for y in (54, 55.2) for i in range(5))

    config = _config()
    life, units = formation_model_scene(
        config=config,
        poses={
            "caster": (Pose.at(28, 55),),
            "blue": ranks(21),
            "other": ranks(other_x),
            "belakor": (Pose.at(enemy_x, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    assert_aura_consumer(
        config,
        runtime_content_bundle(life),
        datasheet_id="000002583",
        source=SOURCE,
        category="datasheet.aura.leadership_modifier",
        provider=RuntimeEvidenceProvider.UNIT_CHARACTERISTIC_MODIFIER,
    )
    for current in (life, exact_restore(life)):
        for name, delta in (("belakor", penalty), ("other", 0)):
            _check_sullen_request(
                current, units[name].unit_instance_id, BattlePhase.SHOOTING, delta
            )


def _check_sullen_request(
    current: GameLifecycle, target_id: str, phase: BattlePhase, delta: int
) -> None:
    state = current.state
    assert state is not None
    bundle = runtime_content_bundle(current)
    registry = bundle.runtime_modifier_registry
    (binding,) = (b for b in registry.all_unit_characteristic_bindings() if b.source_id == SOURCE)
    assert binding.historical_leadership_handler is not None
    decisions = current.decision_controller
    view = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    base = battle_shock_leadership_target_for_rules_unit(
        view,
        current_model_ids=tuple(model.model_instance_id for model in view.alive_models()),
        ability_index=bundle.ability_indexes_by_player_id[view.owner_player_id],
        state=None,
    )
    request = materialize_battle_shock_test_request(
        runtime=BattleShockTestRuntime.from_runtime_content_bundle(bundle),
        state=state,
        decisions=decisions,
        request_id=f"sullen-{target_id}-{phase.value}",
        target_unit_instance_id=view.unit_instance_id,
        reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
        active_player_id="player-b",
        phase=phase,
        phase_start_battle_shocked_unit_ids=(),
    )
    assert request.leadership_target == base + delta
    history = historical_battle_shock_authority_context(
        state=state,
        event_records=decisions.event_log.records,
        decision_records=decisions.records,
        boundary_event_index=len(decisions.event_log.records) - 1,
        request=request,
        active_player_id="player-b",
        phase=phase,
        phase_start_battle_shocked_unit_ids=(),
        historical_effect_sources=bundle,
    )
    expected = (ModifierTerm(ModifierOperation.ADD, 1),) if delta else ()
    assert binding.historical_leadership_handler(history, base) == expected


def test_materialized_brimstone_sharing_the_blue_profile_cannot_sustain_the_aura() -> None:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        sullen_malevolence,
    )

    config = _config()
    assert config.model_geometries is not None
    factory = UnitFactory(config.army_catalog, config.model_geometries)
    brimstone = factory.instantiate_materialized_model(
        datasheet_id="000002583",
        model_profile_id=PROFILE,
        model_instance_id="army-alpha:blue:materialized:roll:01",
        model_name="Brimstone Horror",
        wargear_ids=("000002583:coruscating-yellow-flames", "000002583:yellow-claws"),
        source_id="gw-11e-chaos-daemons-datasheet-ir-2026-27:datasheet:000002583:4",
        materialization_descriptor_id="horror-materialization:brimstone-horror",
    )
    assert brimstone.is_alive
    assert not sullen_malevolence.is_living_blue(brimstone)


def test_december_blue_casualty_materializes_a_brimstone_after_shooting() -> None:
    """Follow the stock Split rule to its first mandatory successful placement."""
    from tests.factions.chaos_daemons.december_formation import formation_session
    from tests.factions.chaos_daemons.december_game import events
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section10_fixtures import submit
    from tests.support.section11_fixtures import begin, choose
    from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind, UnitPlacement
    from warhammer40k_core.engine.battlefield_transition_history import (
        validated_materialization_mirror_index,
    )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        sullen_malevolence,
    )
    from warhammer40k_core.engine.movement_proposals import PlacementProposalPayload, ProposalKind
    from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
    from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
        physical_model_authority_before_event,
    )
    from warhammer40k_core.engine.replay import ReplayRunner

    life, units = formation_model_scene(
        config=_config(),
        poses={
            "caster": (Pose.at(18, 55),),
            "blue": tuple(Pose.at(11 + i * 1.2, y) for y in (54, 55.2) for i in range(5)),
            "other": tuple(Pose.at(30 + i * 1.2, y) for y in (55, 56.2) for i in range(5)),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    assert life.state is not None
    field = life.state.battlefield_state
    assert field is not None
    target = units["other"]
    assert all(sullen_malevolence.is_living_blue(m) for m in target.own_models)
    session = formation_session(life)
    assert begin(session).decision_type == "select_shooting_unit"
    choose(session, units["belakor"].unit_instance_id, result_id="attacker")
    choose(session, "decline_shooting_unit_grant", result_id="decline")
    declaration = choose(session, "normal", result_id="normal")
    row = next(
        weapon
        for weapon in weapon_rows(declaration)
        if weapon["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
    )
    status = submit(session, [row], [target.unit_instance_id], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    for index in range(12):
        request = begin(session)
        assert request.actor_id == "player-a"
        if request.decision_type == "submit_catalog_model_materialization_placement":
            break
        assert request.decision_type in {
            "select_damage_allocation_model",
            "select_mortal_wound_model",
        }
        option = next(o.option_id for o in request.options if o.option_id in target.own_model_ids())
        choose(session, option, result_id=f"allocate-{index}")
    else:
        pytest.fail("No successful Split before allocation finished")

    context = payload_object(request.payload)
    assert context["source_unit_instance_id"] == target.unit_instance_id
    assert context["materialization_descriptor_id"] == "horror-materialization:brimstone-horror"
    (roll,) = (
        event
        for event in events(life, "catalog_model_materialization_roll_resolved")
        if event.event_id == context["roll_event_id"]
    )
    outcome = payload_object(roll.payload)
    assert outcome["clause_id"] == "000002583-split-blue-into-brimstone"
    assert outcome["success_threshold"] == 4
    assert outcome["successful"] is True
    assert payload_object(outcome["roll"])["current_total"] in (4, 5, 6)
    (completed,) = (
        event
        for event in events(life, "attack_sequence_completed")
        if event.event_id == outcome["attack_sequence_completed_event_id"]
    )
    records = life.decision_controller.event_log.records
    assert records.index(completed) < records.index(roll)
    casualty = outcome["destroyed_model_instance_id"]
    assert isinstance(casualty, str)
    assert casualty in target.own_model_ids()
    assert life.state.battlefield_state is not None
    assert casualty in life.state.battlefield_state.removed_model_ids
    exact_restore(life)

    ids = context["model_instance_ids"]
    assert isinstance(ids, list)
    (new_id,) = ids
    assert isinstance(new_id, str)
    slot = field.model_placement_by_id(casualty)
    placement = UnitPlacement(
        army_id=slot.army_id,
        player_id=slot.player_id,
        unit_instance_id=slot.unit_instance_id,
        model_placements=(replace(slot, model_instance_id=new_id),),
    )
    proposal = PlacementProposalPayload(
        proposal_request_id=request.request_id,
        proposal_kind=ProposalKind.MODEL_MATERIALIZATION,
        unit_instance_id=target.unit_instance_id,
        placement_kind=BattlefieldPlacementKind.SPLIT_UNIT,
        attempted_placement=placement,
    )
    result = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="place-brimstone",
        payload=validate_json_value(proposal.to_payload()),
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    history = life.decision_controller.event_log.records
    (created,) = events(life, "catalog_models_materialized")
    index = history.index(created)
    mirror = history[index + 1]
    assert validated_materialization_mirror_index(history, index) == index + 1
    with pytest.raises(GameLifecycleError, match="placement mirror is missing"):
        validated_materialization_mirror_index(history[: index + 1], index)
    assert type(payload_object(created.payload)["battle_round"]) is int
    assert payload_object(created.payload)["battle_round"] == 1
    assert type(payload_object(mirror.payload)["battle_round"]) is int
    # True and 1.0 compare equal to round 1 but are not valid round numbers.
    for invalid_round in (True, 1.0):
        for position in (index, index + 1):
            forged = list(history)
            record = forged[position]
            forged[position] = replace(
                record,
                payload=validate_json_value(
                    {**payload_object(record.payload), "battle_round": invalid_round}
                ),
            )
            with pytest.raises(GameLifecycleError, match="placement mirror drift"):
                validated_materialization_mirror_index(tuple(forged), index)
    for key, value in (
        ("battle_round", 2),
        ("source_event_id", roll.event_id),
        ("source_unit_instance_id", units["blue"].unit_instance_id),
        ("model_instance_ids", [casualty]),
        ("transition_batch", None),
    ):
        altered = replace(
            mirror, payload=validate_json_value({**payload_object(mirror.payload), key: value})
        )
        with pytest.raises(GameLifecycleError, match="placement mirror drift"):
            validated_materialization_mirror_index((*history[: index + 1], altered), index)
    for boundary in (index + 1, index + 2):
        authority = physical_model_authority_before_event(
            state=life.state,
            event_records=history,
            decision_records=life.decision_controller.records,
            event_index=boundary,
        )
        (row_at_boundary,) = (item for item in authority if item.model_instance_id == new_id)
        assert row_at_boundary.presence == "battlefield"
        assert row_at_boundary.pose == slot.pose
        assert row_at_boundary.wounds_remaining == 1
    for current in (life, exact_restore(life)):
        assert current.state is not None
        view = rules_unit_view_by_id(state=current.state, unit_instance_id=target.unit_instance_id)
        (added,) = (m for m in view.alive_models() if m.model_instance_id == new_id)
        assert "horror-materialization:brimstone-horror" in added.source_ids
        assert set(added.wargear_ids) == {
            "000002583:yellow-claws",
            "000002583:coruscating-yellow-flames",
        }
        assert not sullen_malevolence.is_living_blue(added)
        assert current.state.battlefield_state is not None
        assert current.state.battlefield_state.model_placement_by_id(new_id).pose == slot.pose
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="december-blue"))
        .run()
        .reproduced_exactly
    )

    # After restoring the Split, take the first shot with the mixed unit next turn.
    from tests.support.section02_consumers import payload_text
    from tests.support.section10_fixtures import accepted_pools
    from warhammer40k_core.adapters.local_session import LocalGameSession
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    saved = session.to_persistence_payload()
    recovered = LocalGameSession.from_persistence_payload(saved)
    assert recovered.to_persistence_payload() == saved
    for i in range(14):
        pending = begin(recovered)
        if pending.decision_type == "select_shooting_unit":
            assert pending.actor_id == "player-a"
            break
        rid = f"next-stage-{i}"
        if pending.decision_type == "submit_stratagem_target_proposal":
            declined = recovered.submit_parameterized_payload(
                request_id=pending.request_id, result_id=rid, payload=stratagem_decline_payload()
            )
            assert declined.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        else:
            first = pending.options[0].option_id
            choice = {
                "select_charging_unit": "complete_charge_phase",
                "resolve_sequencing_order": first,
                "select_faction_rule_battle_round_option": first,
                "select_movement_unit": first,
                "select_movement_action": "remain_stationary",
                "use_stratagem": "decline_stratagem_window",
            }[pending.decision_type]
            choose(recovered, choice, result_id=rid)
    else:
        pytest.fail("No Shooting offer after Split")

    mode = choose(recovered, target.unit_instance_id, result_id="mixed-unit")
    assert mode.decision_type == "select_shooting_type"
    mixed = choose(recovered, "normal", result_id="mixed-normal")
    assert mixed.decision_type == "submit_shooting_declaration"
    rows = weapon_rows(mixed)
    (yellow,) = [item for item in rows if item["model_instance_id"] == new_id]
    blues = [item for item in rows if item["model_instance_id"] != new_id]
    assert len(blues) == 6
    survivors = {payload_text(item["model_instance_id"]) for item in blues}
    assert len(survivors) == 6
    assert survivors <= set(target.own_model_ids()) - {casualty}
    assert yellow["weapon_profile_id"] == "000002583:coruscating-yellow-flames:1"
    assert all(item["weapon_profile_id"] == "000002583:coruscating-blue-flames:1" for item in blues)
    blue = blues[0]
    assert yellow["weapon_instance_id"] != blue["weapon_instance_id"]
    enemy = units["belakor"].unit_instance_id
    volley = submit(recovered, [yellow, blue], [enemy, enemy], "normal", result_id="return-volley")
    assert volley.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, volley.message
    group = begin(recovered)
    assert (group.actor_id, group.decision_type, len(group.options)) == (
        "player-a",
        "select_attack_weapon_group",
        2,
    )
    pools = accepted_pools(recovered)
    assert len(pools) == 2
    for issued, skill, strength in ((yellow, 5, 2), (blue, 4, 3)):
        (pool,) = [p for p in pools if p["weapon_instance_id"] == issued["weapon_instance_id"]]
        assert pool["attacker_model_instance_id"] == issued["model_instance_id"]
        assert pool["weapon_profile_id"] == issued["weapon_profile_id"]
        assert pool["target_unit_instance_id"] == enemy
        assert pool["attacks"] == 2
        profile = payload_object(pool["weapon_profile"])
        assert profile["keywords"] == ["Pistol", "Psychic"]
        assert payload_object(profile["range_profile"])["distance_inches"] == 18
        assert payload_object(profile["skill"])["final"] == skill
        assert payload_object(profile["strength"])["final"] == strength
        assert payload_object(profile["armor_penetration"])["final"] == -1
        assert payload_object(profile["damage_profile"])["fixed_damage"] == 1
    for j in range(16):
        pending = begin(recovered)

        if pending.decision_type in ("select_shooting_unit", "select_charging_unit"):
            break
        if pending.decision_type in {
            "select_attack_weapon_group",
            "select_attack_allocation_order",
            "select_damage_allocation_model",
            "select_post_roll_attack_pool",
        }:
            choice = pending.options[0].option_id
        else:
            choice = next(
                o.option_id
                for o in pending.options
                if o.option_id
                in {
                    "decline_stratagem_window",
                    "keep",
                    "keep_all_modifiers",
                    "keep-all-modifiers",
                    "keep-all-rerolls",
                    "decline",
                }
            )
        choose(recovered, choice, result_id=f"roll-{j}")
    else:
        pytest.fail("Return volley did not complete")
    steps = [
        payload_object(e.payload)
        for e in events(recovered.lifecycle, "attack_sequence_step")[
            len(events(life, "attack_sequence_step")) :
        ]
    ]
    hits = [payload_object(step["payload"]) for step in steps if step["step"] == "hit"]

    assert len(hits) == 4
    for issued in (yellow, blue):
        rolls = [hit for hit in hits if hit["weapon_profile_id"] == issued["weapon_profile_id"]]
        assert len(rolls) == 2
        assert all(hit["unmodified_roll"] in (1, 2, 3, 4, 5, 6) for hit in rolls)
    exact_restore(recovered.lifecycle)
    assert (
        ReplayRunner.from_payload(recovered.replay_artifact(artifact_id="mixed-flames"))
        .run()
        .reproduced_exactly
    )


def test_last_blue_removal_ends_sullen() -> None:
    """Two volleys after six recorded casualties. Probe the request, without forcing a roll."""
    from tests.factions.chaos_daemons.december_game import events
    from tests.factions.chaos_daemons.enrapturess import assert_replay, psychic_melee_config
    from tests.order130_helpers import session_from_casualty_checkpoint
    from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section10_fixtures import submit
    from tests.support.section11_fixtures import begin, choose
    from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind, UnitPlacement
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        sullen_malevolence,
    )
    from warhammer40k_core.engine.movement_proposals import PlacementProposalPayload, ProposalKind
    from warhammer40k_core.engine.phase import LifecycleStatusKind
    from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
    from warhammer40k_core.engine.shooting_selection_range import target_in_range_model_ids

    config = _config()
    ours, _ = config.army_muster_requests
    ours = replace(
        ours,
        attachment_declarations=(),
        unit_selections=tuple(s for s in ours.unit_selections if s.unit_selection_id != "blue"),
        unit_points=(),
        points_source_package_id=None,
    )
    assert config.army_catalog is not None
    points = calculate_mfm_army_points(catalog=config.army_catalog, request=ours)
    ours = replace(
        ours,
        points_source_package_id=config.army_muster_requests[0].points_source_package_id,
        unit_points=points.roster_unit_point_values(),
    )
    _, theirs = psychic_melee_config(friendly=False).army_muster_requests

    life, units = formation_model_scene(
        config=replace(config, army_muster_requests=(ours, theirs)),
        poses={
            "caster": (Pose.at(18, 55),),
            "other": tuple(Pose.at(30 + i * 1.2, y) for y in (55, 56.2) for i in range(5)),
            "belakor": (Pose.at(40.5, 55),),
            "harp": (Pose.at(39, 58.5),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    assert life.state is not None
    field = life.state.battlefield_state
    assert field is not None
    target = units["other"]
    uid = target.unit_instance_id

    destroy_models_with_recorded_mortal_wounds(
        state=life.state,
        decisions=life.decision_controller,
        unit_instance_id=uid,
        model_instance_ids=tuple(
            mid for i, mid in enumerate(target.own_model_ids()) if i not in (3, 4, 8, 9)
        ),
        application_id="prior-attrition",
        destroying_player_id="player-b",
    )
    life = exact_restore(life)
    session = session_from_casualty_checkpoint(life)
    enemy = units["belakor"].unit_instance_id
    for shooter, profile in (
        ("harp", "000001589:heartstring-lyre:1"),
        ("belakor", "000001148:betraying-shades:witchfire"),
    ):
        request = begin(session)
        assert request.decision_type == "select_shooting_unit"
        request = choose(session, units[shooter].unit_instance_id, result_id=shooter)
        if request.decision_type == "select_shooting_unit_grant":
            choose(session, "decline_shooting_unit_grant", result_id="decline-" + shooter)
        declaration = choose(session, "normal", result_id="normal-" + shooter)
        (row,) = (w for w in weapon_rows(declaration) if w["weapon_profile_id"] == profile)
        status = submit(session, [row], [uid], "normal", result_id="shoot-" + shooter)
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        for i in range(8):
            q = begin(session)

            if q.decision_type in {"select_damage_allocation_model", "select_mortal_wound_model"}:
                assert q.actor_id == "player-a"
                opt = next(o.option_id for o in q.options if o.option_id in target.own_model_ids())
                choose(session, opt, result_id=f"{shooter}-wound-{i}")
            elif q.decision_type == "submit_catalog_model_materialization_placement":
                assert q.actor_id == "player-a"
                data = payload_object(q.payload)
                assert data["source_unit_instance_id"] == uid
                assert (
                    data["materialization_descriptor_id"]
                    == "horror-materialization:brimstone-horror"
                )
                (roll,) = (
                    payload_object(e.payload)
                    for e in events(life, "catalog_model_materialization_roll_resolved")
                    if e.event_id == data["roll_event_id"]
                )
                casualty = roll["destroyed_model_instance_id"]
                assert isinstance(casualty, str)
                slot = field.model_placement_by_id(casualty)
                ids = data["model_instance_ids"]
                assert isinstance(ids, list)
                (mid,) = ids
                assert isinstance(mid, str)
                proposal = PlacementProposalPayload(
                    proposal_request_id=q.request_id,
                    proposal_kind=ProposalKind.MODEL_MATERIALIZATION,
                    unit_instance_id=uid,
                    placement_kind=BattlefieldPlacementKind.SPLIT_UNIT,
                    attempted_placement=UnitPlacement(
                        army_id=slot.army_id,
                        player_id=slot.player_id,
                        unit_instance_id=uid,
                        model_placements=(replace(slot, model_instance_id=mid),),
                    ),
                )
                result = session.submit_parameterized_payload(
                    request_id=q.request_id,
                    result_id=f"{shooter}-split-{i}",
                    payload=validate_json_value(proposal.to_payload()),
                )
                assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
            else:
                break
        else:
            raise AssertionError("Volley did not reach the next unit or phase")
        assert life.state is not None
        live = rules_unit_view_by_id(state=life.state, unit_instance_id=uid).alive_models()
        first = shooter == "harp"
        assert q.decision_type == ("select_shooting_unit" if first else "select_charging_unit")
        assert q.actor_id == "player-b"
        assert len(live) == (4 if first else 2)
        assert sum(map(sullen_malevolence.is_living_blue, live)) == (3 if first else 0)
        brimstones = {
            m.model_instance_id
            for m in live
            if "horror-materialization:brimstone-horror" in m.source_ids
        }
        assert len(brimstones) == (1 if first else 2)
        nearby = target_in_range_model_ids(
            attacker_models=present_geometry_models_for_rules_unit(
                state=life.state, unit_instance_id=enemy
            ),
            target_models=present_geometry_models_for_rules_unit(
                state=life.state, unit_instance_id=uid
            ),
            range_inches=6,
        )
        assert brimstones.issubset(nearby)
        assert life.state.active_player_id == "player-b"
        assert not life.state.battle_shocked_unit_ids
        assert not events(life, "battle_shock_test_resolved")
        for current in (life, exact_restore(life)):
            _check_sullen_request(
                current, enemy, BattlePhase.SHOOTING if first else BattlePhase.CHARGE, int(first)
            )
    assert_replay(session)

    # B still owns the Charge phase. Its Enrapturess approaches the two actual survivors.
    from tests.support.section11_fixtures import propose, select, targets, witness
    from tests.support.section11_fixtures import roll as charge_roll
    from tests.support.section12_fixtures import melee_payload, submit_move
    from warhammer40k_core.engine.movement_proposals import MovementProposalRequest
    from warhammer40k_core.engine.physical_engagement import (
        current_physically_engaged_enemy_rules_unit_ids as engaged,
    )

    assert life.state is not None
    state = life.state
    assert state.battlefield_state is not None
    assert not engaged(state=state, unit_instance_id=uid)
    harp = units["harp"]
    charge = select(session, harp)
    assert charge_roll(session).value == 9
    assert charge.decision_type == "select_charge_targets"
    assert targets(session, (uid,)).decision_type == "submit_movement_proposal"
    result = propose(
        session, harp.unit_instance_id, (uid,), witness(state, harp.unit_instance_id, -3.0, -1.63)
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    assert engaged(state=state, unit_instance_id=uid) == (harp.unit_instance_id,)
    q = begin(session)
    if q.decision_type == "select_charging_unit":
        q = choose(session, "complete_charge_phase", result_id="no-more")
    for num in range(6):
        if q.decision_type == "select_core_ability_instance":
            q = choose(session, min(o.option_id for o in q.options), result_id=f"core-{num}")
        elif q.decision_type == "select_charging_unit":
            q = choose(session, "complete_charge_phase", result_id="no-more-core")
        else:
            break
    assert q.decision_type == "submit_movement_proposal", q.decision_type
    assert (
        MovementProposalRequest.from_decision_request_payload(q.payload).unit_instance_id
        == harp.unit_instance_id
    )
    assert submit_move(session).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    q = begin(session)
    for num in range(6):
        if q.decision_type == "select_core_ability_instance":
            q = choose(session, min(o.option_id for o in q.options), result_id=f"after-core-{num}")
        else:
            break
    assert q.decision_type == "submit_movement_proposal"
    assert MovementProposalRequest.from_decision_request_payload(q.payload).unit_instance_id == uid
    from warhammer40k_core.geometry.pathing import PathWitness

    assert life.state is not None
    state = life.state
    assert state.battlefield_state is not None
    route: list[tuple[str, tuple[Pose, ...]]] = []
    for mid in sorted(brimstones):
        start = state.battlefield_state.model_placement_by_id(mid).pose
        end = Pose.at(34.0, 55.7) if start.position.x == 33.6 else Pose.at(36.46, 55.08)
        route.append((mid, (start, end)))
    moved = submit_move(
        session, targets=(harp.unit_instance_id,), witness=PathWitness.for_paths(tuple(route))
    )
    assert moved.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    assert set(engaged(state=state, unit_instance_id=uid)) == {enemy, harp.unit_instance_id}
    for idx in range(18):
        q = begin(session)
        if q.decision_type == "select_fight_activation" and q.actor_id == "player-b":
            opt = next(
                o.option_id for o in q.options if o.option_id.endswith(harp.unit_instance_id)
            )
            choose(session, opt, result_id="harp-fights")
        elif q.decision_type == "select_core_ability_instance":
            choose(session, min(o.option_id for o in q.options), result_id=f"fight-core-{idx}")
        elif q.decision_type == "submit_movement_proposal":
            movement = MovementProposalRequest.from_decision_request_payload(q.payload)
            assert movement.unit_instance_id == enemy
            assert submit_move(session).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        elif q.decision_type == "submit_melee_declaration":
            status = session.submit_parameterized_payload(
                request_id=q.request_id, payload=melee_payload(q), result_id="claws"
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        elif q.decision_type in ("select_damage_allocation_model", "select_mortal_wound_model"):
            choose(session, min(o.option_id for o in q.options), result_id=f"after-shooting-{idx}")
        else:
            break
    assert q.decision_type == "select_fight_activation"
    assert q.actor_id == "player-a"
    request = choose(session, "fight:normal:" + uid, result_id="brimstones-fight")
    for i in range(3):
        if request.decision_type != "select_core_ability_instance":
            break
        assert payload_object(request.payload)["ability_family"] == "fights_first"
        request = choose(
            session, min(o.option_id for o in request.options), result_id=f"selected-core-{i}"
        )
    assert request.decision_type == "submit_fight_model_sacrifice"
    offer = payload_object(request.payload)
    assert offer["activation_request_id"] == q.request_id
    assert offer["activation_result_id"] == "brimstones-fight"
    assert offer["eligible_target_unit_instance_ids"] == sorted((enemy, harp.unit_instance_id))
    assert life.state is not None
    (survivor,) = rules_unit_view_by_id(state=life.state, unit_instance_id=uid).alive_models()
    assert survivor.model_instance_id in brimstones
    assert offer["eligible_model_instance_ids"] == [survivor.model_instance_id]
    _assert_yellow_claws_after_decline(
        session.fork(), request, survivor.model_instance_id, uid, harp.unit_instance_id
    )
    assert begin(session) == request
    before = (
        rules_unit_view_by_id(state=life.state, unit_instance_id=enemy)
        .alive_models()[0]
        .wounds_remaining
    )
    assert before is not None
    payload = validate_json_value(
        {
            "proposal_kind": "fight_model_sacrifice",
            "proposal_request_id": request.request_id,
            "target_unit_instance_id": enemy,
            "model_instance_ids": [survivor.model_instance_id],
        }
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id, result_id="sacrifice", payload=payload
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    (die,) = events(life, "fight_model_sacrifice_rolled")
    roll_data = payload_object(die.payload)
    assert roll_data["d6"] == 6
    assert roll_data["source_model_instance_id"] == survivor.model_instance_id
    assert roll_data["target_unit_instance_id"] == enemy
    (done,) = events(life, "fight_model_sacrifice_completed")
    (damage,) = events(life, "fight_model_sacrifice_damage")
    assert payload_object(done.payload)["request_id"] == request.request_id
    logs = life.decision_controller.event_log.records
    assert logs.index(die) < logs.index(damage) < logs.index(done)
    assert life.state is not None
    assert not rules_unit_view_by_id(state=life.state, unit_instance_id=uid).alive_models()
    assert (
        rules_unit_view_by_id(state=life.state, unit_instance_id=enemy)
        .alive_models()[0]
        .wounds_remaining
        == before - 1
    )
    # The last Brimstone cannot make melee attacks. A recurrent Fights First
    # source choice could previously interrupt before the first sacrifice die.
    after = logs[logs.index(done) + 1 :]
    assert [e.event_type for e in after[:3]] == [
        "melee_declaration_not_available",
        "fight_selection_completed",
        "fight_activation_completed",
    ]
    assert payload_object(after[0].payload)["available_weapon_count"] == 0
    assert payload_object(after[1].payload)["has_fought"] is False
    assert payload_object(after[2].payload)["result_id"] == "brimstones-fight"
    assert not any(e.event_type == "unit_has_fought" for e in after)
    following = begin(session)
    assert following.decision_type == "select_core_ability_instance"
    assert payload_object(following.payload)["ability_family"] == "fights_first"
    (issued,) = (e for e in after if e.event_type == "decision_requested")
    assert payload_object(issued.payload)["request_id"] == following.request_id
    assert_replay(session)


def _assert_yellow_claws_after_decline(
    branch: LocalGameSession,
    offer: DecisionRequest,
    bearer: str,
    attacker: str,
    harp: str,
) -> None:
    from tests.factions.chaos_daemons.december_game import events
    from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section11_fixtures import begin, choose
    from tests.support.section12_fixtures import melee_payload
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.phase import LifecycleStatusKind

    assert begin(branch) == offer
    assert offer.actor_id == "player-a"
    life = branch.lifecycle
    prefix = len(life.decision_controller.event_log.records)
    decline = branch.submit_parameterized_payload(
        request_id=offer.request_id,
        result_id="keep-brimstone",
        payload={
            "proposal_kind": "fight_model_sacrifice",
            "proposal_request_id": offer.request_id,
            "target_unit_instance_id": None,
            "model_instance_ids": [],
        },
    )
    assert decline.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    for index in range(4):
        request = begin(branch)
        if request.decision_type != "select_core_ability_instance":
            break
        assert payload_object(request.payload)["ability_family"] == "fights_first"
        choose(branch, min(o.option_id for o in request.options), result_id=f"keep-core-{index}")
    else:
        pytest.fail("No melee declaration after the issued core choices")
    assert request.decision_type == "submit_melee_declaration"
    assert request.actor_id == "player-a"
    (weapon,) = weapon_rows(request)
    gear = "000002583:yellow-claws"
    assert weapon["model_instance_id"] == bearer
    assert weapon["wargear_id"] == gear
    assert weapon["weapon_profile_id"] == gear + ":1"
    assert weapon["fixed_attacks"] == 2
    assert (
        weapon["engaged_target_unit_instance_ids"]
        == payload_object(offer.payload)["eligible_target_unit_instance_ids"]
    )
    printed = payload_object(weapon["weapon_profile"])
    assert printed["source_ids"] == ["40k-app:v1008:chaos-daemons:blue-horrors"]
    assert printed["keywords"] == []
    assert payload_object(printed["skill"])["base"] == 5
    assert payload_object(printed["strength"])["base"] == 2
    assert payload_object(printed["armor_penetration"])["base"] == 0
    assert payload_object(printed["damage_profile"])["fixed_damage"] == 1
    proposal = payload_object(melee_payload(request, attack=False))
    assert proposal["unit_instance_id"] == attacker
    assert (
        proposal["source_decision_request_id"]
        == payload_object(offer.payload)["activation_request_id"]
    )
    assert proposal["source_decision_result_id"] == "brimstones-fight"
    proposal["declarations"] = validate_json_value(
        [
            {
                "attacker_model_instance_id": bearer,
                "wargear_id": gear,
                "weapon_profile_id": gear + ":1",
                "weapon_instance_id": weapon["weapon_instance_id"],
                "selected_weapon_ability_ids": [],
                "target_allocations": [{"target_unit_instance_id": harp}],
            }
        ]
    )
    branch = resume(branch)
    life = branch.lifecycle
    status = branch.submit_parameterized_payload(
        request_id=request.request_id, result_id="yellow-claws", payload=proposal
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    for index in range(6):
        history = life.decision_controller.event_log.records[prefix:]
        if any(event.event_type == "fight_activation_completed" for event in history):
            break
        next_request = begin(branch)
        assert next_request.decision_type in {"select_core_ability_instance", "use_stratagem"}
        if next_request.decision_type == "select_core_ability_instance":
            assert payload_object(next_request.payload)["ability_family"] == "fights_first"
            choice = min(o.option_id for o in next_request.options)
        else:
            choice = "decline_stratagem_window"
        choose(branch, choice, result_id=f"finish-claws-{index}")

    history = life.decision_controller.event_log.records[prefix:]
    assert not any(
        event.event_type
        in {
            "fight_model_sacrifice_rolled",
            "fight_model_sacrifice_destroyed",
            "fight_model_sacrifice_damage",
            "melee_declaration_not_available",
        }
        for event in history
    )
    relevant = [
        event
        for event in history
        if event.event_type
        in {
            "fight_model_sacrifice_completed",
            "melee_declaration_accepted",
            "attack_sequence_completed",
            "fight_selection_completed",
            "unit_has_fought",
            "fight_activation_completed",
        }
    ]
    assert [event.event_type for event in relevant] == [
        "fight_model_sacrifice_completed",
        "melee_declaration_accepted",
        "attack_sequence_completed",
        "fight_selection_completed",
        "unit_has_fought",
        "fight_activation_completed",
    ]
    kept, accepted, completed, selected, fought, ended = (
        payload_object(event.payload) for event in relevant
    )
    assert kept["request_id"] == offer.request_id
    assert kept["result_id"] == "keep-brimstone"
    assert kept["target_unit_instance_id"] is None
    assert kept["model_instance_ids"] == []
    assert accepted["request_id"] == request.request_id
    assert accepted["result_id"] == "yellow-claws"
    assert payload_object(accepted["proposal"])["declarations"] == proposal["declarations"]
    sequence = accepted["attack_sequence_id"]
    assert completed["sequence_id"] == selected["attack_sequence_id"] == sequence
    assert selected["has_fought"] is True
    assert fought["attack_sequence_id"] == sequence
    assert ended["result_id"] == "brimstones-fight"
    hits = [
        payload_object(step["payload"])
        for event in events(life, "attack_sequence_step")
        if (step := payload_object(event.payload))["sequence_id"] == sequence
        and step["step"] == "hit"
    ]
    assert len(hits) == 2
    for hit in hits:
        assert hit["weapon_profile_id"] == gear + ":1"
        assert hit["target_number"] == 5
        assert hit["skipped"] is False
        assert hit["roll_state"] is not None
    assert life.state is not None
    remaining = rules_unit_view_by_id(state=life.state, unit_instance_id=attacker).alive_models()
    assert [m.model_instance_id for m in remaining] == [bearer]
    assert_replay(branch)
