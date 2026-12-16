"""December Bloodied Terror from the admitted catalog in a staged Charge-to-Fight window."""

from copy import deepcopy
from dataclasses import replace
from typing import cast

import pytest
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.december_berzerkers import december_berzerkers_definitions
from tests.support.faction_batch01 import Scene, anchor, events, locate, request, scene, selection
from tests.support.section04_fixtures import weapon_rows
from tests.support.section12_fixtures import melee_payload, submit_move

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine import catalog_fight_start_battle_shock as shock
from warhammer40k_core.engine.battle_shock import (
    BattleShockTestRequest,
    BattleShockTestRequestPayload,
)
from warhammer40k_core.engine.battle_shock_historical_authority import (
    historical_battle_shock_authority_context,
)
from warhammer40k_core.engine.catalog_fight_start_battle_shock import TARGETS_EVENT, descriptors
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.direct_mortal_wound_application import (
    apply_direct_mortal_wounds_to_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_views_from_armies
from warhammer40k_core.engine.sequencing import SEQUENCING_DECISION_TYPE
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.fight_start_battle_shock_parser import (
    compile_fight_start_bearer_engagement,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)

PAGE = "faction-app:world-eaters:datasheet:daemon-prince-of-khorne-with-wings"
WINGS = december.WORLD_EATERS_WINGED_PRINCE_ID


def test_bloodied_terror_exact_bearer_clause() -> None:
    page = next(p for p in prices.source_audit().observations if p.source_id == PAGE)
    assert page.app_version == "1008"
    assert page.capture_sha256 == "9b2c8c8730a73badd0079dc31c055399072fa28ab9b9577b2233aea4a021a843"
    wing = december_berzerkers_definitions().package.army_catalog.datasheet_by_id(WINGS)
    ability = next(a for a in wing.abilities if a.ability_id == WINGS + ":bloodied-terror")
    assert (
        ability == december.bindings_from_source_package(prices.faction_package()).bloodied_terror
    )
    assert ability.source_id == PAGE
    assert ability.effect_description in page.operative_text
    for before, after in (
        ("this model", "this unit"),
        ("Fight", "Charge"),
        ("subtracting 1", "subtracting 2"),
    ):
        assert (
            compile_fight_start_bearer_engagement(
                source_id=PAGE, normalized_text=ability.effect_description.replace(before, after)
            )
            is None
        )


def _scene(*, both: bool) -> Scene:
    d = december_berzerkers_definitions()
    s = scene(
        d,
        (selection(d, WINGS, "wing"), selection(d, WINGS, "other")),
        (selection(d, "000002624", "foot"),),
        phase=BattlePhase.CHARGE,
        seed="december-terror",
        detachment_id_by_faction={"world-eaters": "berzerker-warband"},
    )
    g = s.session
    # Both official 60 mm bases. The height estimates play no role on level ground.
    limit = s.state.runtime_ruleset_descriptor().engagement_policy.horizontal_inches
    assert limit == 2.0
    centers = limit + 60 / 25.4
    locate(s, "own:wing", (Pose.at(7 - centers, 15),))
    locate(s, "own:other", (Pose.at(7 + centers + (-0.1 if both else 0.001), 15),))
    locate(s, "foe:foot", (Pose.at(7, 15),))
    anchor(s)
    for uid, expected in (("own:wing", True), ("own:other", both)):
        assert current_physically_engaged_enemy_rules_unit_ids(
            state=s.state, unit_instance_id=uid
        ) == (("foe:foot",) if expected else ())
    assert s.units["foe:foot"].own_models[0].current_wounds == 10
    apply_direct_mortal_wounds_to_unit(
        state=s.state,
        decisions=g.lifecycle.decision_controller,
        application_id="terror:injured",
        source_rule_id="fixture:earlier-damage",
        source_context={"source_kind": "fixture_preexisting_casualties"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=s.state,
            destroying_player_id="owner",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.CHARGE,
            source_step="fixture_preexisting_casualties",
        ),
        target_unit_instance_id="foe:foot",
        mortal_wounds=5 if both else 6,
    )

    return s


def _check_invalid_sources(s: Scene) -> None:
    bundle = s.session.lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    (rule,) = descriptors(bundle.ability_indexes_by_player_id["owner"])
    assert rule.spec.individual_bearer
    units = rules_unit_views_from_armies(armies=tuple(s.state.army_definitions))
    unit = next(u for u in units if u.unit_instance_id == "own:wing")
    (component,) = unit.components
    (model,) = component.unit.own_models
    instances = shock._instances  # pyright: ignore[reportPrivateUsage]
    assert instances(rule, "foe", (unit,)) == ()
    for invalid in (
        replace(component.unit, own_models=(replace(model, wounds_remaining=0),)),
        replace(component.unit, datasheet_abilities=()),
    ):
        assert (
            instances(
                rule, "owner", (replace(unit, components=(replace(component, unit=invalid),)),)
            )
            == ()
        )
    with pytest.raises(GameLifecycleError, match="Duplicate Fight-start"):
        instances(rule, "owner", (unit, unit))


def _check_history(s: Scene, other_id: str) -> None:
    g = s.session
    # An internally consistent substitute must still have been a living,
    # physically engaged bearer at the original event, independent of its ID.
    records = g.lifecycle.decision_controller
    bundle = g.lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    result = events(g, "battle_shock_test_resolved")[0]["battle_shock_result"]
    assert isinstance(result, dict)
    test = BattleShockTestRequest.from_payload(
        cast(BattleShockTestRequestPayload, result["request"])
    )
    history = historical_battle_shock_authority_context(
        state=s.state,
        event_records=records.event_log.records,
        decision_records=records.records,
        boundary_event_index=next(
            i for i, e in enumerate(records.event_log.records) if e.event_type == TARGETS_EVENT
        ),
        request=test,
        active_player_id="owner",
        phase=BattlePhase.FIGHT,
        phase_start_battle_shocked_unit_ids=(),
        historical_effect_sources=bundle,
    )
    (original,) = events(g, TARGETS_EVENT)
    for bearer, error in (
        (other_id, "physical eligibility"),
        (s.units["foe:foot"].own_models[0].model_instance_id, "historical authority"),
    ):
        forged = original.copy()
        forged["source_model_instance_id"] = bearer
        forged["batch_id"] = (
            str(original["batch_id"]).removesuffix(str(original["source_model_instance_id"]))
            + bearer
        )
        with pytest.raises(GameLifecycleError, match=error):
            shock.validate_loaded_rule(forged, test, history, bundle.ability_indexes_by_player_id)

    for key, value, message in (
        ("source_model_instance_id", other_id, "bearer"),
        ("targets", ["foe:foot", "foe:foot"], "target order"),
    ):
        bad = deepcopy(g.lifecycle.to_payload())
        assert bad["decisions"] is not None
        batch = next(
            e["payload"] for e in bad["decisions"]["event_log"] if e["event_type"] == TARGETS_EVENT
        )
        assert isinstance(batch, dict)
        batch[key] = validate_json_value(value)
        with pytest.raises(GameLifecycleError, match=message):
            GameLifecycle.from_payload(bad)


@pytest.mark.parametrize(
    "both", [False, True], ids=["below-half-one-engaged", "exact-half-two-engaged"]
)
def test_each_living_engaged_bearer_tests_once(both: bool) -> None:
    s = _scene(both=both)
    g = s.session
    initial = g.lifecycle.to_payload()
    assert not events(g, TARGETS_EVENT)
    pending = request(g.advance_until_decision_or_terminal())
    if not both:
        _check_invalid_sources(s)
        assert pending.decision_type == "select_charging_unit"
        assert not events(g, TARGETS_EVENT)
        pending = request(
            g.submit_option(
                request_id=pending.request_id, option_id="complete_charge_phase", result_id="done"
            )
        )
    else:
        assert pending.decision_type == SEQUENCING_DECISION_TYPE
        assert len(pending.options) == 2
        assert not events(g, TARGETS_EVENT)
        g = LocalGameSession.from_persistence_payload(g.to_persistence_payload())
        assert g.lifecycle.pending_decision_request() == pending
        pending = request(
            g.submit_option(
                request_id=pending.request_id,
                option_id=pending.options[1].option_id,
                result_id="second-first",
            )
        )
    assert pending.decision_type == "submit_movement_proposal"
    wing, other = (
        s.units["own:" + slug].own_models[0].model_instance_id for slug in ("wing", "other")
    )
    expected = {wing, other} if both else {wing}
    batches = events(g, TARGETS_EVENT)
    results = events(g, "battle_shock_test_resolved")
    assert len(batches) == len(results) == len(expected)
    assert {str(b["source_model_instance_id"]) for b in batches} == expected
    for batch, row in zip(batches, results, strict=True):
        assert batch["source_rule_id"] == PAGE
        assert batch["source_player_id"] == "owner"
        assert batch["targets"] == ["foe:foot"]
        assert row["target_unit_instance_id"] == "foe:foot"
        assert batch["source_model_instance_id"] == row["source_model_instance_id"]
        assert batch["batch_id"] == row["batch_id"]
        assert str(batch["batch_id"]).endswith(":bearer:" + str(row["source_model_instance_id"]))
        result = row["battle_shock_result"]
        assert isinstance(result, dict)
        roll = result["modified_roll"]
        assert isinstance(roll, dict)
        if both:
            assert roll["modifiers"] == []
        else:
            modifiers = roll["modifiers"]
            assert isinstance(modifiers, list)
            (penalty,) = modifiers
            assert isinstance(penalty, dict)
            assert penalty["operand"] == -1
            assert penalty["source_id"] == PAGE
    if not both:
        _check_history(s, other)
    assert (
        LocalGameSession.from_persistence_payload(
            g.to_persistence_payload()
        ).lifecycle.pending_decision_request()
        == pending
    )
    artifact = ReplayArtifact.capture(
        artifact_id="terror", initial_lifecycle_payload=initial, final_lifecycle=g.lifecycle
    )
    assert ReplayRunner.from_payload(artifact.to_payload()).run().reproduced_exactly


def _sweep(pending: DecisionRequest) -> JsonValue:
    payload = melee_payload(pending)
    assert isinstance(payload, dict)
    declared = payload["declarations"]
    assert isinstance(declared, list)
    (declaration,) = declared
    assert isinstance(declaration, dict)
    (sweep,) = (
        row
        for row in weapon_rows(pending)
        if str(row["weapon_profile_id"]).endswith(":sweep")
        and row["engaged_target_unit_instance_ids"]
    )
    assert sweep["model_instance_id"] == declaration["attacker_model_instance_id"]
    for key in ("wargear_id", "weapon_profile_id", "weapon_instance_id"):
        declaration[key] = sweep[key]
    return payload


def test_living_bearer_repeats_only_in_opponents_fight_window() -> None:
    d = december_berzerkers_definitions()
    s = scene(
        d,
        (selection(d, WINGS, "wing"),),
        (selection(d, december.WORLD_EATERS_FOOT_PRINCE_ID, "foot"),),
        phase=BattlePhase.CHARGE,
        seed="terror-both-turns",
        detachment_id_by_faction={"world-eaters": "berzerker-warband"},
    )
    locate(s, "own:wing", (Pose.at(12, 15),))
    locate(s, "foe:foot", (Pose.at(16, 15),))
    anchor(s)
    game = s.session
    initial = game.lifecycle.to_payload()
    choices = ContinuationChoices()
    for i in range(80):
        pending = game.lifecycle.pending_decision_request() or request(
            game.advance_until_decision_or_terminal()
        )
        assert s.state.battle_round == 1
        if len(events(game, TARGETS_EVENT)) == 2:
            break
        result_id = f"next-{i}"
        kind = pending.decision_type
        if kind == "submit_movement_proposal":
            status = submit_move(game)
        elif pending.is_parameterized_submission_request():
            payload = (
                _sweep(pending)
                if kind == "submit_melee_declaration"
                else choices.generate_payload(request=pending)
            )
            status = game.submit_parameterized_payload(
                request_id=pending.request_id, result_id=result_id, payload=payload
            )
        else:
            if kind == "select_fight_activation":
                (only,) = pending.options
                option = only.option_id
            else:
                option = choices.choose_option(request=pending)
            status = game.submit_option(
                request_id=pending.request_id, result_id=result_id, option_id=option
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    else:
        raise AssertionError("Missing second Fight-start window.")
    assert pending.decision_type == "submit_movement_proposal"
    assert s.state.current_battle_phase is BattlePhase.FIGHT
    assert s.state.active_player_id == "opponent"
    assert len(events(game, "attack_sequence_completion_state_recorded")) == 2
    assert current_physically_engaged_enemy_rules_unit_ids(
        state=s.state, unit_instance_id="own:wing"
    ) == ("foe:foot",)
    batches = events(game, TARGETS_EVENT)
    resolutions = [row for row in events(game, "battle_shock_test_resolved") if "batch_id" in row]
    assert len({str(b["batch_id"]) for b in batches}) == 2
    history = game.lifecycle.decision_controller.event_log.records
    for active, batch, row in zip(("owner", "opponent"), batches, resolutions, strict=True):
        assert (
            batch["timing_window_id"]
            == f"timing-window:terror-both-turns:round-01:turn:{active}:phase:fight:start"
        )
        assert batch["source_player_id"] == "owner"
        assert (
            batch["source_model_instance_id"] == s.units["own:wing"].own_models[0].model_instance_id
        )
        assert batch["targets"] == ["foe:foot"]
        assert row["active_player_id"] == active
        assert row["batch_id"] == batch["batch_id"]
        resolved = row["battle_shock_result"]
        assert isinstance(resolved, dict)
        test = BattleShockTestRequest.from_payload(
            cast(BattleShockTestRequestPayload, resolved["request"])
        )
        base = {
            key: row[key]
            for key in (
                "game_id",
                "battle_round",
                "active_player_id",
                "phase",
                "source_kind",
                "batch_id",
                "target_unit_instance_id",
                "source_model_instance_id",
            )
        }
        index = next(
            i for i, e in enumerate(history) if e.event_type == TARGETS_EVENT and e.payload == batch
        )
        assert shock.validate_occurrence(history[: index + 1], test, base) == batch
        with pytest.raises(GameLifecycleError, match="target order or count"):
            shock.validate_occurrence(history, test, base)
        with pytest.raises(GameLifecycleError, match="duplicated its target batch"):
            shock.validate_occurrence((*history, history[index]), test, base)
    checkpoint = game.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.lifecycle.pending_decision_request() == pending
    artifact = ReplayArtifact.capture(
        artifact_id="terror-both-turns",
        initial_lifecycle_payload=initial,
        final_lifecycle=game.lifecycle,
    )
    assert ReplayRunner.from_payload(artifact.to_payload()).run().reproduced_exactly
