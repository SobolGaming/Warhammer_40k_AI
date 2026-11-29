"""Player-policy contract checks over detached, minimal projections."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import cast

import pytest

from tests.phase15c_fight_order_helpers import (
    advance_to_fight_order_request,
    fight_lifecycle,
    submit_minimal_melee_declaration,
)
from tests.support.screen_rod_allocation import (
    CAVALCADE_RULESET,
    SCREEN_ROD_MODEL_IDS,
    screen_rod_allocation_view,
)
from tests.support.section04_fixtures import (
    choose,
    declare_shooting,
    pending,
    shooting_request,
    weapon_rows,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.ai.casualty_coherency import (
    CASUALTY_COHERENCY_RISK_POLICY_ID,
    CasualtyCoherencyRiskPolicy,
)
from warhammer40k_core.ai.player_policy import (
    PlayerDecisionContext,
    PolicyRegistration,
    PolicyRouter,
)
from warhammer40k_core.ai.runner import BoundedPolicyRunner, RunLimits, RunnerError
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.count_profiles import AttackProfile, DamageProfile
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.engine.damage_allocation import (
    SELECT_DAMAGE_ALLOCATION_MODEL_DECISION_TYPE,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.turn_end_hooks import (
    SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09,
)


def test_betrayer_bridge_is_ranked_by_four_extra_removals() -> None:
    # Compact player-view reconstruction of #781's stock replay at record 157.
    # The round-two Player A start retains all eleven poses. The group stayed
    # stationary at record 133. Records 160-163 removed bodyguards 005-008.
    positions = (
        (6.4, 40.2),  # Champion, first issued choice.
        (1.55, 43.300000000000004),
        (4.65, 43.300000000000004),
        (6.2, 43.300000000000004),
        (7.48, 42.9),
        (1.55, 37.65),
        (3.1, 37.65),
        (4.65, 37.65),
        (6.2, 38.45),
        (6.4, 41.75),
        (3.1, 43.15),  # Kharn, a survivor and never an issued choice.
    )
    view = screen_rod_allocation_view(SCREEN_ROD_MODEL_IDS)
    request, board = view["pending_decision"], view["battlefield_view"]
    assert request is not None
    assert board is not None
    unit_id = "attached-unit:fixture-bodyguard"
    view["current_battle_phase"] = "charge"
    request["decision_type"] = SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE
    request["payload"] = {
        "rules_unit_instance_id": unit_id,
        "source_rule_id": world_eaters_faction_pack_2026_09.THE_BETRAYER_SOURCE_ID,
    }
    request["options"].clear()
    models = board["authoritative"]["models_by_id"]
    displays = view["model_display_by_id"]
    template_model = models[SCREEN_ROD_MODEL_IDS[0]]
    template_display = displays[SCREEN_ROD_MODEL_IDS[0]]
    models.clear()
    displays.clear()
    for index, (x, y) in enumerate(positions):
        model_id = f"berzerker-{index}"
        is_leader = index == 10
        component_id = "fixture-kharn" if is_leader else "fixture-bodyguard"
        model = deepcopy(template_model)
        model["unit_instance_id"] = component_id
        model["rules_unit_instance_id"] = unit_id
        model["pose"] = {
            "position": {"x_inches": x, "y_inches": y, "z_inches": 0.0},
            "facing_degrees": 0.0,
        }
        models[model_id] = model
        radius = 40 / 50.8 if is_leader else 32 / 50.8
        height = 52 if is_leader else 53 if index == 0 else 56
        display = deepcopy(template_display)
        display["geometry"] = {
            "footprint_kind": "circular",
            "geometry_source_id": "fixture-base",
            "geometry_source_kind": "catalog_geometry_record",
            "height_inches": height / 25.4,
            "height_source_id": "fixture-height",
            "height_source_kind": "catalog_geometry_record",
            "parts": [
                {
                    "part_id": "base",
                    "footprint_kind": "circular",
                    "radius_x_inches": radius,
                    "radius_y_inches": radius,
                    "offset_x_inches": 0.0,
                    "offset_y_inches": 0.0,
                }
            ],
        }
        displays[model_id] = display
        if not is_leader:
            request["options"].append(
                {
                    "option_id": f"destroy-model:{model_id}",
                    "label": model_id,
                    "payload": {"selected_model_instance_id": model_id},
                }
            )

    context = PlayerDecisionContext.from_view(view, choice_seed=0)
    policy = CasualtyCoherencyRiskPolicy(CAVALCADE_RULESET)
    assert policy.score_options(context) == {
        f"destroy-model:berzerker-{index}": 4 if index == 0 else 0 for index in range(10)
    }
    assert policy.choose(context) == context.select_option("destroy-model:berzerker-1")

    request["options"][:] = request["options"][:1]
    constrained = PlayerDecisionContext.from_view(view, choice_seed=0)
    assert policy.choose(constrained) == constrained.select_option("destroy-model:berzerker-0")


@pytest.mark.parametrize("phase", ["fight", "shooting"])
def test_casualty_risk_uses_fixed_poses_when_repair_is_unassessed(phase: str) -> None:
    view = screen_rod_allocation_view((SCREEN_ROD_MODEL_IDS[0], SCREEN_ROD_MODEL_IDS[2]))
    view["current_battle_phase"] = phase
    context = PlayerDecisionContext.from_view(view, choice_seed=0)
    policy = CasualtyCoherencyRiskPolicy(CAVALCADE_RULESET)
    assert policy.score_options(context) == {"select-model-0": 1, "select-model-2": 0}
    assert policy.choose(context) == context.select_option("select-model-2")

    request = view["pending_decision"]
    assert request is not None
    request["decision_type"] = SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE
    request["payload"] = {"target_unit_instance_id": "defending-formation"}
    mortal = PlayerDecisionContext.from_view(view, choice_seed=0)
    assert policy.score_options(mortal) == policy.score_options(context)


def test_casualty_risk_declines_to_assess_unsupported_source() -> None:
    view = screen_rod_allocation_view(SCREEN_ROD_MODEL_IDS[:2])
    request = view["pending_decision"]
    assert request is not None
    request["decision_type"] = SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE
    request["payload"] = {"source_rule_id": "unrelated-faction-rule"}
    context = PlayerDecisionContext.from_view(view, choice_seed=0)
    policy = CasualtyCoherencyRiskPolicy(CAVALCADE_RULESET)
    assert policy.score_options(context) == {"select-model-0": None, "select-model-1": None}
    assert policy.choose(context) == context.select_option("select-model-0")


def test_casualty_risk_ranks_two_split_options_and_handles_incomplete_geometry() -> None:
    view = screen_rod_allocation_view((SCREEN_ROD_MODEL_IDS[2], SCREEN_ROD_MODEL_IDS[1]))
    board = view["battlefield_view"]
    assert board is not None
    for model_id, x in zip(SCREEN_ROD_MODEL_IDS, (7.0, 10.0, 13.0, 15.0, 16.5, 18.0), strict=True):
        pose = board["authoritative"]["models_by_id"][model_id]["pose"]
        assert pose is not None
        pose["position"]["x_inches"] = x
        pose["position"]["y_inches"] = 20.0
    context = PlayerDecisionContext.from_view(view, choice_seed=0)
    policy = CasualtyCoherencyRiskPolicy(CAVALCADE_RULESET)
    assert policy.score_options(context) == {"select-model-2": 2, "select-model-1": 1}
    assert policy.choose(context) == context.select_option("select-model-1")

    del view["model_display_by_id"][SCREEN_ROD_MODEL_IDS[0]]
    incomplete = PlayerDecisionContext.from_view(view, choice_seed=0)
    assert policy.score_options(incomplete) == {"select-model-2": None, "select-model-1": None}


def _lethal_catalog(*, shooting: bool = False, blood_surge: bool = False) -> ArmyCatalog:
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    rule = world_eaters_faction_pack_2026_09.blood_surge_rule_ir()
    ability = DatasheetAbilityDescriptor(
        ability_id="fixture-blood-surge",
        name="Blood Surge",
        source_id=rule.source_id,
        source_kind=CatalogAbilitySourceKind.DATASHEET,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        effect_description=rule.normalized_text,
        rule_ir_payload=cast(CatalogJsonObject, rule.to_payload()),
    )
    return replace(
        catalog,
        datasheets=tuple(
            replace(sheet, abilities=(*sheet.abilities, ability))
            if blood_surge and sheet.datasheet_id == "core-intercessor-like-infantry"
            else sheet
            for sheet in catalog.datasheets
        ),
        wargear=tuple(
            replace(
                item,
                weapon_profiles=tuple(
                    replace(
                        profile,
                        attack_profile=AttackProfile.fixed(8),
                        skill=CharacteristicValue.from_raw(
                            Characteristic.BALLISTIC_SKILL
                            if shooting
                            else Characteristic.WEAPON_SKILL,
                            2,
                        ),
                        strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, 10),
                        armor_penetration=CharacteristicValue.from_raw(
                            Characteristic.ARMOR_PENETRATION, -4
                        ),
                        damage_profile=DamageProfile.fixed(2),
                    )
                    for profile in item.weapon_profiles
                ),
            )
            if item.wargear_id == ("core-bolt-rifle" if shooting else "core-leader-blade")
            else item
            for item in catalog.wargear
        ),
    )


def _run_one_casualty(session: LocalGameSession, *, assess_repair: bool = True) -> str:
    request = pending(session)
    assert request.decision_type == SELECT_DAMAGE_ALLOCATION_MODEL_DECISION_TYPE
    actor = request.actor_id
    assert actor is not None
    context = PlayerDecisionContext.from_view(session.view(viewer_player_id=actor), choice_seed=0)
    state = session.lifecycle.state
    assert state is not None
    policy = CasualtyCoherencyRiskPolicy(state.runtime_ruleset_descriptor(), assess_repair)
    runner = BoundedPolicyRunner(
        session=session,
        router=PolicyRouter(
            (
                PolicyRegistration(
                    context.route,
                    CASUALTY_COHERENCY_RISK_POLICY_ID,
                    '{"assess_repair": true}' if assess_repair else '{"assess_repair": false}',
                    policy,
                ),
            )
        ),
        limits=RunLimits(policy_seed=0, max_decisions=1, max_seconds=30),
    )
    with pytest.raises(RunnerError) as excinfo:
        runner.run()
    report = excinfo.value.report
    assert report.failure_reason == "decision_limit", str(excinfo.value)
    assert len(report.decisions) == 1
    assert report.decisions[0].accepted
    record = next(
        record
        for record in session.lifecycle.decision_controller.records
        if record.request.request_id == request.request_id
    )
    assert record.result.selected_option_id in {option.option_id for option in request.options}
    return record.result.selected_option_id


def _fight_casualty_session() -> tuple[LocalGameSession, str]:
    poses = tuple(Pose.at(x, 10) for x in (13.0, 10.0, 16.0, 17.7, 19.4))
    lifecycle, units = fight_lifecycle(
        alpha_unit_ids=("defender",),
        enemy_unit_ids=("attacker",),
        origins={"defender": poses[0], "attacker": Pose.at(7.8, 10)},
        poses_by_unit_key={"defender": poses, "attacker": (Pose.at(7.8, 10),)},
        enemy_unit_specs={"attacker": ("core-character-leader", "core-character-leader", 1)},
        game_id="bounded-casualty-consolidation",
        fights_first_unit_keys=("attacker",),
        catalog=_lethal_catalog(),
    )
    session = LocalGameSession(lifecycle)
    session.advance_until_decision_or_terminal()
    fight = advance_to_fight_order_request(lifecycle)
    assert fight.actor_id == "player-b"
    assert len(fight.options) == 1
    choose(session, fight, fight.options[0].option_id)
    melee = pending(session)
    submit_minimal_melee_declaration(lifecycle, request=melee, result_id="fixture-melee")
    session.advance_until_decision_or_terminal()
    return session, units["defender"].own_models[0].model_instance_id


def test_fight_casualty_choice_credits_only_native_pending_repair() -> None:
    available, bridge = _fight_casualty_session()
    unavailable, _ = _fight_casualty_session()
    untreated, _ = _fight_casualty_session()
    state = unavailable.lifecycle.state
    assert state is not None
    fight = state.fight_phase_state
    assert fight is not None
    assert fight.consolidate_state is not None
    request = pending(unavailable)
    payload = request.payload
    assert isinstance(payload, dict)
    allocation = payload["allocation_context"]
    assert isinstance(allocation, dict)
    assert isinstance(allocation["target_unit_instance_id"], str)
    actor_view = unavailable.view(viewer_player_id="player-a")
    state.replace_fight_phase_state(
        fight.with_consolidate_state(
            fight.consolidate_state.with_completed_unit(
                unit_instance_id=allocation["target_unit_instance_id"]
            )
        )
    )
    assert unavailable.view(viewer_player_id="player-a") == actor_view
    assert _run_one_casualty(available) == bridge
    assert (
        _run_one_casualty(unavailable)
        == _run_one_casualty(untreated, assess_repair=False)
        != bridge
    )


def _shooting_casualty_session(
    *, prior_casualties: bool, blood_surge: bool = True
) -> tuple[LocalGameSession, tuple[str, ...]]:
    initial = tuple(Pose.at(x, 10) for x in (16.0, 11.0, 13.5, 18.5, 21.0))
    attacker_poses = (
        *(Pose.at(16.3, y) for y in (6.4, 4.4, 2.4)),
        Pose.at(18.3, 2.4),
        Pose.at(18.3, 4.4),
    )
    lifecycle, units = fight_lifecycle(
        alpha_unit_ids=("shooters",),
        enemy_unit_ids=("defenders",),
        origins={"shooters": attacker_poses[0], "defenders": initial[0]},
        poses_by_unit_key={"shooters": attacker_poses, "defenders": initial},
        game_id="bounded-casualty-blood-surge",
        battle_phase=BattlePhase.SHOOTING,
        catalog=_lethal_catalog(shooting=True, blood_surge=blood_surge),
    )
    session = LocalGameSession(lifecycle)
    shooters, defenders = units["shooters"], units["defenders"]
    session.advance_until_decision_or_terminal()
    declaration = shooting_request(session, shooters.unit_instance_id)
    declare_shooting(
        session, declaration, weapon_rows(declaration)[:1], [defenders.unit_instance_id]
    )
    ids = tuple(model.model_instance_id for model in defenders.own_models)
    session.advance_until_decision_or_terminal()
    first = pending(session)
    assert first.decision_type == SELECT_DAMAGE_ALLOCATION_MODEL_DECISION_TYPE
    if prior_casualties:
        for index in (2, 3):
            choose(session, pending(session), ids[index])
            session.advance_until_decision_or_terminal()
    return session, ids


def test_blood_surge_casualty_ranking_credits_only_a_proven_die_face() -> None:
    available, ids = _shooting_casualty_session(prior_casualties=True)
    untreated, _ = _shooting_casualty_session(prior_casualties=True)
    ineligible, _ = _shooting_casualty_session(prior_casualties=True, blood_surge=False)
    assert _run_one_casualty(available) == ids[1]
    assert (
        _run_one_casualty(ineligible) == _run_one_casualty(untreated, assess_repair=False) != ids[1]
    )

    first, _ = _shooting_casualty_session(prior_casualties=False)
    ordinary, _ = _shooting_casualty_session(prior_casualties=False)
    assert _run_one_casualty(first) == _run_one_casualty(ordinary, assess_repair=False)
