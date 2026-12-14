"""Matched-play profiles, unit/model scopes and RuleIR effects for the December EC cards."""

import hashlib
import json
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

import pytest

from tests.factions.emperors_children.december_muster import PLAYERS, muster_config, paired_config
from tests.shared.category_migration.ws14_generic_ir_lifecycle_shared_lifecycle import (
    _grant_cp,
    _replace_unit_poses,
)
from warhammer40k_core.core.ruleset_descriptor import (
    BattlePhaseKind,
    FightEligibilityKind,
    FightOrderingBandKind,
    FightPhaseStepKind,
    FightTypeKind,
)
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    RangeProfileKind,
    WeaponKeyword,
    WeaponProfile,
)
from warhammer40k_core.engine.advance_hooks import AdvanceMoveContext
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
from warhammer40k_core.engine.boundary_sequencing import resolve_boundary_candidates
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    EffectExpirationBoundary,
    EffectExpirationKind,
    PersistingEffect,
)
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementEffectContext,
    EnhancementUnitKeywordGrant,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.fight_order import FightPhaseState, FightsFirstRegistry
from warhammer40k_core.engine.fight_order_records import (
    CHARGE_FIGHTS_FIRST_EFFECT_KIND,
    FightActivationSelection,
)
from warhammer40k_core.engine.fight_unit_selected_grant_resolution import (
    record_fight_unit_selected_grant_effects,
)
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    FightUnitSelectedContext,
    FightUnitSelectedGrant,
    fight_unit_selected_grant_options,
)
from warhammer40k_core.engine.game_state import GameConfig, GameState, RangedAttackHistoryRecord
from warhammer40k_core.engine.generic_rule_attack_completion import (
    generic_attack_sequence_expiration_ids,
)
from warhammer40k_core.engine.objective_geometry_sources import mission_objective_geometries
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
)
from warhammer40k_core.engine.phase_movement_history import PhaseMovementRecord
from warhammer40k_core.engine.phases.movement_action_decisions import (
    _record_movement_action_grant_effects,
)
from warhammer40k_core.engine.phases.shooting_decisions import (
    _record_ranged_attack_history_for_declaration,
)
from warhammer40k_core.engine.placement import create_deterministic_battlefield_scenario
from warhammer40k_core.engine.ranged_rule_effects import (
    detection_range_bonus_inches_for_effects,
    ranged_attacks_keep_hidden_by_effects,
    ranged_attacks_keep_hidden_payload,
    unit_hidden_payload,
    unit_is_hidden_by_effects,
)
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionContext,
    ChargeRollModifierContext,
    HitRollModifierContext,
    WeaponProfileModifierContext,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.engine.stratagems import (
    apply_stratagem_decision,
    create_stratagem_use_decision_request,
    stratagem_decline_option,
    stratagem_use_options_from_index,
)
from warhammer40k_core.engine.stratagems_model import (
    StratagemDefinition,
    StratagemEligibilityContext,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import TurnEndRequestContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.faction_source_governance import FactionSourceError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    ec_additional_v1008 as additional,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    ec_detachments_v1008 as cards,
)


@dataclass(frozen=True)
class Table:
    config: GameConfig
    bundle: RuntimeContentBundle
    state: GameState
    melee: WeaponProfile
    ranged: WeaponProfile
    defender_target: str = "ec-a:terminators-2"

    def unit(self, uid: str) -> RulesUnitView:
        return rules_unit_view_by_id(state=self.state, unit_instance_id=uid)

    def attack(
        self, unit: RulesUnitView, index: int, profile: WeaponProfile
    ) -> WeaponProfileModifierContext:
        target = (
            self.defender_target
            if unit.owner_player_id == PLAYERS[1]
            else "attached-unit:ec-b:infractors-2"
        )
        return WeaponProfileModifierContext(
            state=self.state,
            source_phase=BattlePhase.SHOOTING
            if profile.range_profile.kind is RangeProfileKind.DISTANCE
            else BattlePhase.FIGHT,
            attacking_unit_instance_id=unit.unit_instance_id,
            attacker_model_instance_id=unit.alive_models()[index].model_instance_id,
            target_unit_instance_id=target,
            weapon_profile=profile,
        )

    def stratagem(self, key: str, phase: BattlePhase = BattlePhase.SHOOTING) -> StratagemDefinition:
        (definition,) = (
            record.definition
            for index in self.bundle.stratagem_indexes_by_player_id.values()
            for record in index.all_records()
            if record.definition.stratagem_id == key and record.definition.timing.phase is phase
        )
        return definition


def _table(enhancement: str) -> Table:
    return _from_config(muster_config(enhancement))


def _from_config(config: GameConfig) -> Table:
    catalog = config.army_catalog
    assert catalog is not None
    state = GameState.from_config(config)
    armies = tuple(
        muster_army(catalog=catalog, request=r, model_geometries=config.model_geometries)
        for r in config.army_muster_requests
    )
    for army in armies:
        state.record_army_definition(army)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = PLAYERS[1]
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    bundle = build_runtime_content_bundle_for_armies(config=config, armies=armies)
    profiles = [
        p
        for w in catalog.wargear
        for p in w.weapon_profiles
        if WeaponKeyword.SUSTAINED_HITS not in p.keywords
        and WeaponKeyword.IGNORES_COVER not in p.keywords
    ]
    return Table(
        config,
        bundle,
        state,
        next(p for p in profiles if p.range_profile.kind is RangeProfileKind.MELEE),
        next(
            p
            for p in profiles
            if p.range_profile.kind is RangeProfileKind.DISTANCE and p.armor_penetration.final == -1
        ),
    )


@pytest.fixture(scope="module")
def roster() -> Table:
    return _table("euphoric-crown")


@pytest.fixture
def table(roster: Table) -> Table:
    from copy import deepcopy

    state = deepcopy(roster.state)
    state.phase_movement_history = []
    state.persisting_effects = []
    state.ranged_attack_history_records = []
    return replace(roster, state=state)


def test_exact_card_provenance(table: Table) -> None:
    raw = (
        Path(cards.__file__)
        .with_name("december_2026")
        .joinpath("ec-detachments-ax.json")
        .read_bytes()
    )
    assert (
        hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
        == "fae1cecfbef3f6afafd559031b2bcf032bea2e4135551d8203a26d846fa735ef"
    )
    ax = json.loads(raw)["observations"]
    audit = cards.source_audit()
    assert cards.faction_package().evidence_required_source_ids == tuple(
        sorted(audit.selected_source_ids)
    )
    observations = json.loads(
        Path(cards.__file__).with_name("december_2026").joinpath("ec-detachments.json").read_bytes()
    )["observations"]
    assert {o["source_url"] for o in observations} == {o["source_url"] for o in ax}
    assert len(observations) == 2
    catalog = table.config.army_catalog
    assert catalog is not None
    enhancements = {
        "cacophonic-accompaniment": (
            "LORD KAKOPHONIST model only.\n\nThis model has Deep Strike.\n"
            "This unit\u2019s ranged attacks have [IGNORES COVER]."
        ),
        "frenzied-ferocity": (
            "EMPEROR\u2019S CHILDREN TERMINATOR SQUAD unit only. "
            "This unit\u2019s attacks have [SUSTAINED HITS 1]."
        ),
        "euphoric-crown": "LORD EXULTANT model only. This model\u2019s melee attacks have +1 S.",
        "howling-plate": "LORD EXULTANT model only. This unit\u2019s ranged attacks have +1 AP.",
    }
    for key, rule in cards.RULES.items():
        (d,) = (d for d in catalog.detachments if d.detachment_id == key)
        url = f"https://www.40k.app/1008/factions/emperors-children/detachments/{key}"
        (observed,) = (o["captured_text"] for o in observations if o["source_url"] == url)
        assert d.rule_source_ids == (f"{cards.PREFIX}:{key}:{rule}",)
        assert f"faction-app:emperors-children:detachment:{key}" in d.source_ids
        assert rule.replace("-", " ").upper() in observed
        if key == cards.HOST:
            assert (
                "When a friendly EMPEROR\u2019S CHILDREN BATTLELINE unit is selected to make an "
                "advance/fall\u2011back move, that unit\u2019s BATTLELINE models' attacks have "
                "[SUSTAINED HITS 1] until the end of the turn."
            ) in observed
        else:
            assert (
                "When a friendly EMPEROR\u2019S CHILDREN TERMINATOR unit is set up, that unit has "
                "+1 to charge rolls until the end of the turn."
            ) in observed
        assert d.detachment_point_cost == 1
        assert len(d.enhancement_ids) == 2
        for enhancement_id in d.enhancement_ids:
            (entry,) = (e for e in catalog.enhancements if e.enhancement_id == enhancement_id)
            assert bool(entry.subtypes) == entry.name.upper().endswith(" (UPGRADE)")
            assert (
                f"{entry.name.upper()}\n{entry.points} pts\n\n{enhancements[enhancement_id]}"
                in observed
            )
        assert len(d.stratagem_ids) == 3
    for card in cards.CARDS:
        url = f"https://www.40k.app/1008/factions/emperors-children/detachments/{card.detachment}"
        (text,) = (o["captured_text"] for o in observations if o["source_url"] == url)
        assert (
            f"TARGET\n\n{card.target}\n\nWHEN\n\n{card.when}\n\nEFFECT\n\n{card.effect}\n\n1"
            in text
        )
        (spoken,) = (o["captured_text"] for o in ax if o["source_url"] == url)
        assert f"EFFECT:\n{card.effect}\n1\nCP" in spoken
        phase = BattlePhase.FIGHT if card.key == "warp-plunge" else BattlePhase.SHOOTING
        definition = table.stratagem(card.key, phase)
        assert definition.source_id == card.source_id
        assert definition.command_point_cost == 1
        assert definition.target_spec.required_faction_keywords == ("EMPEROR'S CHILDREN",)
        assert definition.effect_descriptor == card.effect
    for key in ("psychedelic-soulflame", "possessive-mania", "delight-in-agony"):
        assert table.stratagem(key, BattlePhase.FIGHT).source_id == table.stratagem(key).source_id


def test_changed_capture_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = (
        Path(cards.__file__).with_name("december_2026").joinpath("ec-detachments.json").read_bytes()
    )
    changed = raw.replace(b"SUSTAINED HITS 1", b"SUSTAINED HITS 2")

    def corrupted(package: str, relative_path: str) -> bytes:
        assert package.endswith("warhammer_40000_11th")
        assert relative_path == "december_2026/ec-detachments.json"
        return changed

    cards.source_audit.cache_clear()
    with monkeypatch.context() as override:
        override.setattr(cards, "package_artifact_bytes", corrupted)
        with pytest.raises(FactionSourceError, match="bytes drifted"):
            cards.source_audit()
    assert len(cards.source_audit().observations) == 2


@pytest.mark.parametrize("action", ["advance", "fall_back"])
def test_frantic_focus_selection_and_attached_model_exclusion(table: Table, action: str) -> None:
    state = table.state
    unit = table.unit("ec-b:infractors-2")
    registry = table.bundle.advance_move_hook_registry
    context = AdvanceMoveContext(
        state=state,
        player_id=PLAYERS[1],
        battle_round=1,
        unit_instance_id=unit.unit_instance_id,
        movement_phase_action=action,
        movement_request_id="move",
        movement_result_id="selected",
    )
    (grant,) = (g for g in registry.grants_for(context) if g.label == "Frantic Focus")
    assert grant.automatic
    assert not any(
        g.label == grant.label
        for g in registry.grants_for(replace(context, movement_phase_action="normal_move"))
    )
    assert not any(
        g.label == grant.label
        for g in registry.grants_for(
            replace(
                context,
                player_id=PLAYERS[0],
                unit_instance_id=table.unit("ec-a:infractors").unit_instance_id,
            )
        )
    )
    _record_movement_action_grant_effects(
        state=state,
        decisions=DecisionController(),
        player_id=PLAYERS[1],
        unit_instance_id=unit.unit_instance_id,
        source_request_id="move",
        source_result_id="selected",
        grant=grant,
    )
    modify = table.bundle.runtime_modifier_registry.modified_weapon_profile
    models = unit.alive_models()
    assert sum("BATTLELINE" not in m.keywords for m in models) == 1
    assert any("BATTLELINE" in m.keywords for m in models)
    for profile in (table.ranged, table.melee):
        for i, model in enumerate(models):
            result = modify(table.attack(unit, i, profile))
            battleline = "BATTLELINE" in model.keywords
            assert (WeaponKeyword.SUSTAINED_HITS in result.keywords) == battleline
            assert (AbilityDescriptor.sustained_hits(1) in result.abilities) == battleline
            if battleline:
                assert result.strength == profile.strength
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            expiration_kind=EffectExpirationKind.END_TURN, battle_round=1, player_id=PLAYERS[1]
        )
    )
    assert WeaponKeyword.SUSTAINED_HITS not in modify(table.attack(unit, 0, table.melee)).keywords


def test_eager_to_kill_turn_and_setup_scope(table: Table) -> None:
    state = table.state
    state.active_player_id = PLAYERS[0]
    unit = table.unit("ec-a:terminators-1")
    charge = table.bundle.runtime_modifier_registry.charge_roll_modifiers
    context = ChargeRollModifierContext(
        state=state, unit_instance_id=unit.unit_instance_id, current_roll_modifiers=()
    )
    assert not charge(context)
    state.phase_movement_history.append(
        PhaseMovementRecord(
            event_id="setup",
            battle_round=1,
            turn_player_id=PLAYERS[0],
            phase=BattlePhase.MOVEMENT,
            unit_instance_id=unit.unit_instance_id,
            model_instance_ids=tuple(sorted(m.model_instance_id for m in unit.alive_models())),
            is_surge=False,
            is_ingress=False,
            setup_kind=BattlefieldPlacementKind.DEEP_STRIKE,
        )
    )
    assert [m.operand for m in charge(context)] == [1]
    assert not charge(replace(context, unit_instance_id="ec-a:terminators-2"))
    state.active_player_id = PLAYERS[1]
    assert not charge(context)


def test_enhancement_scopes(table: Table) -> None:
    modify = table.bundle.runtime_modifier_registry.modified_weapon_profile
    army = table.state.army_definitions[0]
    (assignment,) = (
        a for a in army.enhancement_assignments if a.enhancement_id == "cacophonic-accompaniment"
    )
    leader = army.unit_by_id("ec-a:lord-kakophonist-1")
    (grant,) = table.bundle.enhancement_effect_registry.effects_for(
        EnhancementEffectContext(
            state=table.state, army=army, assignment=assignment, target_unit=leader
        )
    )
    assert isinstance(grant, EnhancementUnitKeywordGrant)
    assert grant.keyword == "DEEP STRIKE"
    assert not grant.for_current_rules_unit
    assert grant.target_unit_instance_id == leader.unit_instance_id
    unit = table.unit("ec-a:terminators-1")
    for i in (0, -1):
        assert WeaponKeyword.IGNORES_COVER in modify(table.attack(unit, i, table.ranged)).keywords
        assert (
            WeaponKeyword.IGNORES_COVER not in modify(table.attack(unit, i, table.melee)).keywords
        )
    squad = table.unit("ec-a:terminators-2")
    for p in (table.ranged, table.melee):
        assert WeaponKeyword.SUSTAINED_HITS in modify(table.attack(squad, -1, p)).keywords
    host = table.unit("ec-b:infractors-2")
    assert modify(table.attack(host, 0, table.melee)).strength == table.melee.strength
    assert modify(table.attack(host, -1, table.melee)).strength.final == 4
    assert modify(table.attack(host, -1, table.ranged)).strength == table.ranged.strength


def test_plate_includes_attached_bodyguard() -> None:
    table = _table("howling-plate")
    modify = table.bundle.runtime_modifier_registry.modified_weapon_profile
    host = table.unit("ec-b:infractors-2")
    for i in (0, -1):
        assert modify(table.attack(host, i, table.ranged)).armor_penetration.final == -2
        assert (
            modify(table.attack(host, i, table.melee)).armor_penetration
            == table.melee.armor_penetration
        )


def _place(table: Table, unit_id: str, x: float, y: float) -> None:
    state = table.state
    assert state.battlefield_state is not None
    n = len(state.battlefield_state.unit_placement_by_id(unit_id).model_placements)
    _replace_unit_poses(
        state,
        unit_instance_id=unit_id,
        poses=tuple(Pose.at(x + 1.8 * (i % 3), y + 1.8 * (i // 3)) for i in range(n)),
    )


def _board(table: Table) -> None:
    state = table.state
    mission = state.mission_setup
    assert mission is not None
    field = create_deterministic_battlefield_scenario(
        battlefield_id="ec-card-test", armies=tuple(state.army_definitions)
    ).battlefield_state
    state.battlefield_state = replace(
        field,
        battlefield_width_inches=mission.battlefield_width_inches,
        battlefield_depth_inches=mission.battlefield_depth_inches,
        terrain_features=mission.terrain_features,
    )


def _paid(
    table: Table,
    key: str,
    uid: str,
    enemy: str,
    *,
    allowed: bool = True,
    phase: BattlePhase = BattlePhase.SHOOTING,
) -> None:
    if key == "warp-plunge":
        phase = BattlePhase.FIGHT
    definition = table.stratagem(key, phase)
    unit = table.unit(uid)
    owner = unit.owner_player_id
    target = unit.unit_instance_id
    state = table.state
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    if not state.command_point_total(owner):
        _grant_cp(state, player_id=owner, amount=definition.command_point_cost)
    opponent = table.unit(enemy)
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=owner,
        trigger_kind=definition.timing.trigger_kind,
        timing_window_id=f"window:{key}",
        trigger_payload={
            "attack_sequence_id": "sequence",
            "attacking_unit_instance_id": opponent.unit_instance_id,
            "selected_target_unit_instance_ids": [target],
            (
                "selected_to_fight_unit_instance_id"
                if phase is BattlePhase.FIGHT
                else "selected_to_shoot_unit_instance_id"
            ): target,
        },
    )
    options = stratagem_use_options_from_index(
        state=state,
        index=table.bundle.stratagem_indexes_by_player_id[owner],
        context=context,
        stratagem_cost_modifier_registry=table.bundle.stratagem_cost_modifier_registry,
    )
    eligible = [
        o
        for o in options
        if o.label == definition.name
        and target in o.option_id
        and (key != "agonised-cacophony" or opponent.unit_instance_id in o.option_id)
    ]
    if not allowed:
        assert not eligible
        assert state.command_point_total(owner) == 1
        return
    assert len(eligible) == 1, [o.option_id for o in options]
    decisions = DecisionController()
    request = create_stratagem_use_decision_request(
        state=state, context=context, options=(*options, stratagem_decline_option())
    )
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        result_id=f"result:{key}", request=request, selected_option_id=eligible[0].option_id
    )
    decisions.submit_result(result)
    assert table.config.army_catalog is not None
    record = apply_stratagem_decision(
        state=state,
        result=result,
        decisions=decisions,
        ruleset_descriptor=table.config.ruleset_descriptor,
        army_catalog=table.config.army_catalog,
        runtime_content_bundle=table.bundle,
        stratagem_cost_modifier_registry=table.bundle.stratagem_cost_modifier_registry,
    )
    assert record.effects_resolved
    assert record.targeted_unit_instance_ids == (target,)
    assert state.command_point_total(owner) == 0


def test_warp_plunge_opponent_fight_only(table: Table) -> None:
    _board(table)
    squad = "ec-a:terminators-2"
    enemy = "ec-b:fulgrim"
    _place(table, squad, 20, 30)
    table.state.active_player_id = PLAYERS[0]
    _paid(table, "warp-plunge", squad, enemy, allowed=False)
    table.state.active_player_id = PLAYERS[1]
    _place(table, enemy, 17, 30)
    _paid(table, "warp-plunge", squad, enemy, allowed=False)
    _place(table, enemy, 7, 30)
    state = table.state
    decisions = DecisionController()
    descriptor = table.config.ruleset_descriptor
    assert descriptor is not None
    policy = descriptor.fight_policy
    state.fight_phase_state = FightPhaseState.start(
        battle_round=1,
        active_player_id=PLAYERS[1],
        policy=policy,
        engaged_at_fight_step_start_unit_ids=(),
        fights_first_registry=FightsFirstRegistry(),
    ).with_current_step(current_step=FightPhaseStepKind.END, policy=policy)
    assert table.config.army_catalog is not None
    context = TurnEndRequestContext(
        state=state,
        decisions=decisions,
        completed_phase=BattlePhase.FIGHT,
        trigger_kind=TimingTriggerKind.END_PHASE,
        ruleset_descriptor=descriptor,
        army_catalog=table.config.army_catalog,
    )
    status = resolve_boundary_candidates(
        state=state,
        decisions=decisions,
        trigger_kind=TimingTriggerKind.END_PHASE,
        discover=partial(table.bundle.turn_end_hook_registry.candidates_for, context),
    )
    assert isinstance(status, LifecycleStatus)
    request = status.decision_request
    assert request is not None
    (choice,) = (o for o in request.options if o.label == "WARP PLUNGE" and squad in o.option_id)
    result = DecisionResult.for_request(
        request=request, result_id="warp-plunge", selected_option_id=choice.option_id
    )
    with pytest.raises(DecisionError):
        decisions.submit_result(replace(result, selected_option_id="forbidden"))
    assert state.command_point_total(PLAYERS[0]) == 1
    assert state.reserve_state_for_unit(squad) is None
    decisions.submit_result(result)
    record = apply_stratagem_decision(
        state=state,
        result=result,
        decisions=decisions,
        ruleset_descriptor=descriptor,
        army_catalog=table.config.army_catalog,
        runtime_content_bundle=table.bundle,
        stratagem_cost_modifier_registry=table.bundle.stratagem_cost_modifier_registry,
    )
    assert record.effects_resolved
    assert record.targeted_unit_instance_ids == (squad,)
    assert state.command_point_total(PLAYERS[0]) == 0
    assert state.reserve_state_for_unit(squad) is not None


@pytest.mark.parametrize("phase", [BattlePhase.SHOOTING, BattlePhase.FIGHT])
@pytest.mark.parametrize("key", ["delight-in-agony", "psychedelic-soulflame"])
def test_delight_and_soulflame(table: Table, phase: BattlePhase, key: str) -> None:
    """Core 01.02.02 gives unit effects without a duration the rest of this phase."""
    # GW v1.7 https://40k-rules.warhammer-community.com/en/core-rules#01.02.02
    # The 13 December 2026 English page matched core_december_errata_2026.json
    # field core_rules_sha256. This default also applies to Agonised Cacophony.
    _board(table)
    state = table.state
    modifiers = table.bundle.runtime_modifier_registry
    host = table.unit("ec-b:infractors-2")
    squad = table.unit("ec-a:terminators-2")
    profile = table.ranged if phase is BattlePhase.SHOOTING else table.melee
    attacking = key == "psychedelic-soulflame"
    if attacking and phase is BattlePhase.SHOOTING:
        _paid(table, key, squad.unit_instance_id, host.unit_instance_id, allowed=False)
        state.active_player_id = PLAYERS[0]
    _paid(table, key, squad.unit_instance_id, host.unit_instance_id, phase=phase)
    active = state.active_player_id
    assert active is not None

    def check_attack(index: int, *, applies: bool) -> None:
        if attacking:
            # A later model in the same squad attacks another enemy. This does
            # not authorize an extra activation.
            attack = table.attack(squad, index, profile)
            if index:
                attack = replace(attack, target_unit_instance_id="ec-b:fulgrim")
            strength = modifiers.modified_weapon_profile(attack).strength.final
            assert strength == profile.strength.final + (2 if applies else 0)
        else:
            # The second attacking unit is distinct from the triggering unit.
            attacker = table.unit("ec-b:fulgrim") if index else host
            attack = table.attack(attacker, 0, profile)
            wound = WoundRollModifierContext(
                state=state,
                source_phase=phase,
                attacking_unit_instance_id=attack.attacking_unit_instance_id,
                attacker_model_instance_id=attack.attacker_model_instance_id,
                target_unit_instance_id=attack.target_unit_instance_id,
                weapon_profile=attack.weapon_profile,
                strength=7,
                toughness=6,
            )
            assert modifiers.wound_roll_modifier(wound) == (-1 if applies else 0)
            assert modifiers.wound_roll_modifier(replace(wound, strength=6)) == 0

    for index, sequence in enumerate(("sequence", "second")):
        check_attack(index, applies=True)
        ids = generic_attack_sequence_expiration_ids(
            effects=tuple(state.persisting_effects), sequence_id=sequence
        )
        assert not state.remove_persisting_effects_by_id(ids)
    expired = state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            expiration_kind=EffectExpirationKind.END_PHASE,
            battle_round=1,
            phase=phase,
            player_id=active,
        )
    )
    assert expired
    state.battle_phase_index = state.battle_phase_sequence.index(
        BattlePhase.CHARGE if phase is BattlePhase.SHOOTING else BattlePhase.COMMAND
    )
    assert not state.persisting_effects_for_unit(squad.unit_instance_id)
    check_attack(1, applies=False)


def test_visible_enemy_selection_and_detection_range(table: Table) -> None:
    state = table.state
    unit = table.unit("ec-b:infractors-2").unit_instance_id
    enemy = "ec-a:terminators-2"
    _board(table)
    _place(table, "ec-b:infractors-2", 9, 9)
    _place(table, "ec-b:lord-exultant-2", 9, 13)
    _place(table, enemy, 28, 9)
    _paid(table, "agonised-cacophony", unit, enemy, allowed=False)
    _place(table, enemy, 15, 9)
    _paid(table, "agonised-cacophony", unit, enemy)
    assert detection_range_bonus_inches_for_effects(state.persisting_effects_for_unit(enemy)) == 6
    assert detection_range_bonus_inches_for_effects(state.persisting_effects_for_unit(unit)) == 0
    # Completing a shooting sequence by the source does not consume the bonus.
    ids = generic_attack_sequence_expiration_ids(
        effects=tuple(state.persisting_effects), sequence_id="sequence"
    )
    assert not state.remove_persisting_effects_by_id(ids)
    assert (
        detection_range_bonus_inches_for_effects(
            state.persisting_effects_for_unit(enemy),
            source_unit_has_shot=True,
            shot_source_unit_ids=(unit,),
        )
        == 6
    )
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            expiration_kind=EffectExpirationKind.END_PHASE,
            battle_round=1,
            phase=BattlePhase.SHOOTING,
            player_id=PLAYERS[1],
        )
    )
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.CHARGE)
    assert detection_range_bonus_inches_for_effects(state.persisting_effects_for_unit(enemy)) == 0


def test_hidden_history(table: Table) -> None:
    state = table.state
    _board(table)
    unit = table.unit("ec-b:infractors-2").unit_instance_id
    enemy = "ec-a:terminators-2"
    _paid(table, "absolute-sensory-overload", unit, enemy)
    assert ranged_attacks_keep_hidden_by_effects(state.persisting_effects_for_unit(unit))
    decisions = DecisionController()
    (grant,) = (
        effect
        for effect in state.persisting_effects_for_unit(unit)
        if ranged_attacks_keep_hidden_by_effects((effect,))
    )
    hidden = replace(
        grant, effect_id="hidden", effect_payload=unit_hidden_payload(source_rule_kind="cover")
    )
    state.record_persisting_effect(hidden)

    def declare(request_id: str) -> RangedAttackHistoryRecord:
        return _record_ranged_attack_history_for_declaration(
            state=state,
            player_id=PLAYERS[1],
            unit_instance_id=unit,
            phase=BattlePhase.SHOOTING,
            request_id=request_id,
            result_id=f"{request_id}-result",
            decisions=decisions,
            ruleset_descriptor=table.config.ruleset_descriptor,
            event_type="unit_hidden_status_lost_after_shooting",
        )

    before = state.persisting_effects_for_unit(unit)
    with pytest.raises(GameLifecycleError, match="request_id"):
        declare("")
    assert state.persisting_effects_for_unit(unit) == before
    assert not state.ranged_attack_history_records
    assert not decisions.event_log.records

    record = declare("shot")
    assert unit_is_hidden_by_effects(state.persisting_effects_for_unit(unit))
    assert [e.event_type for e in decisions.event_log.records] == [
        "ranged_hidden_protection_consumed",
        "unit_hidden_status_preserved_after_shooting",
    ]
    assert not ranged_attacks_keep_hidden_by_effects(state.persisting_effects_for_unit(unit))
    assert record.preserves_hidden
    assert RangedAttackHistoryRecord.from_payload(record.to_payload()) == record
    with pytest.raises(GameLifecycleError, match="Hidden flag"):
        replace(record, **json.loads('{"preserves_hidden":1}'))
    assert state.unit_made_ranged_attacks_current_or_previous_turn(unit_instance_id=unit)
    assert not state.unit_made_ranged_attacks_current_or_previous_turn(
        unit_instance_id=unit, revealing_only=True
    )
    # A second declaration must reveal the unit even with an exempt one in history.
    later = declare("later")
    assert not unit_is_hidden_by_effects(state.persisting_effects_for_unit(unit))
    assert not later.preserves_hidden
    assert state.unit_made_ranged_attacks_current_or_previous_turn(
        unit_instance_id=unit, revealing_only=True
    )
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            expiration_kind=EffectExpirationKind.END_PHASE,
            battle_round=1,
            phase=BattlePhase.SHOOTING,
            player_id=PLAYERS[1],
        )
    )
    assert not ranged_attacks_keep_hidden_by_effects(state.persisting_effects_for_unit(unit))
    assert detection_range_bonus_inches_for_effects(state.persisting_effects_for_unit(enemy)) == 0

    # Enhancement protection survives multiple declarations without erasing earlier exposure.
    from warhammer40k_core.engine.effects import EffectExpiration

    permanent = replace(
        grant,
        effect_id="enhancement",
        expiration=EffectExpiration.end_of_battle(),
        effect_payload=ranged_attacks_keep_hidden_payload(
            enhancement_id="camouflaged-snipers", assignment_source_id="assignment"
        ),
    )
    state.record_persisting_effect(permanent)
    state.record_persisting_effect(
        replace(hidden, effect_id="renewed-hidden", expiration=permanent.expiration)
    )
    assert declare("protected-1").preserves_hidden
    assert declare("protected-2").preserves_hidden
    assert permanent in state.persisting_effects_for_unit(unit)
    assert unit_is_hidden_by_effects(state.persisting_effects_for_unit(unit))
    assert state.unit_made_ranged_attacks_current_or_previous_turn(
        unit_instance_id=unit, revealing_only=True
    )
    assert (
        sum(
            e.event_type == "ranged_hidden_protection_consumed" for e in decisions.event_log.records
        )
        == 1
    )


def test_possessive_mania_requires_objective_and_worsens_ap(table: Table) -> None:
    table.state.active_player_id = PLAYERS[0]
    unit = table.unit("ec-b:infractors-2").unit_instance_id
    enemy = table.unit("ec-a:terminators-2")
    _board(table)
    _place(table, "ec-b:infractors-2", 1, 1)
    _place(table, "ec-b:lord-exultant-2", 1, 5)
    _paid(table, "possessive-mania", unit, enemy.unit_instance_id, allowed=False)
    objective = mission_objective_geometries(table.state)[0]
    if objective.marker is not None:
        x, y = objective.marker.x_inches, objective.marker.y_inches
    else:
        x, y = objective.footprint_polygons[0][0]
    _place(table, "ec-b:infractors-2", x, y)
    _paid(table, "possessive-mania", unit, enemy.unit_instance_id)
    assert (
        table.bundle.runtime_modifier_registry.modified_weapon_profile(
            table.attack(enemy, 0, table.ranged)
        ).armor_penetration.final
        == 0
    )
    effects = tuple(table.state.persisting_effects)
    assert not generic_attack_sequence_expiration_ids(effects=effects, sequence_id="other")
    ids = generic_attack_sequence_expiration_ids(effects=effects, sequence_id="sequence")
    assert len(ids) == 1
    table.state.remove_persisting_effects_by_id(ids)
    assert (
        table.bundle.runtime_modifier_registry.modified_weapon_profile(
            table.attack(enemy, 0, table.ranged)
        ).armor_penetration.final
        == -1
    )


@pytest.fixture(scope="module")
def paired() -> Table:
    return replace(_from_config(paired_config()), defender_target="ec-a:tormentors")


def test_additional_source_identity(paired: Table) -> None:
    audit = additional.source_audit()
    assert additional.faction_package().evidence_required_source_ids == tuple(
        sorted(audit.selected_source_ids)
    )
    assert {o.source_id for o in audit.observations} == {
        "faction-app:legions-of-excess:detachment:carnival-of-excess",
        "faction-app:emperors-children:detachment:slaaneshs-chosen",
        "faction-app:emperors-children:detachment:rapid-evisceration",
        "faction-app:emperors-children:detachment:peerless-bladesmen",
    }
    assert all(o.capture_method == "main.innerText" for o in audit.observations)
    assert [army.detachment_selection.detachment_ids for army in paired.state.army_definitions] == [
        ("rapid-evisceration",),
        ("peerless-bladesmen",),
    ]
    catalog = paired.config.army_catalog
    assert catalog is not None
    assert {d.detachment_id for d in catalog.detachments}.isdisjoint(
        {"carnival-of-excess", "slaaneshs-chosen"}
    )
    for row in catalog.detachments:
        if row.detachment_id in additional.RULES:
            assert row.stratagem_ids == (
                (
                    "cruel-bladesman",
                    "cut-down-the-weak",
                    "death-ecstasy",
                    "deft-parry",
                    "incessant-violence",
                    "terrifying-spectacle",
                )
                if row.detachment_id == additional.PEERLESS
                else ("ceaseless-onslaught",)
            )
            assert row.enhancement_ids == (
                ("blinding-speed", "distortion", "faultless-opportunist", "rise-to-the-challenge")
                if row.detachment_id == additional.PEERLESS
                else ()
            )


@pytest.mark.parametrize("roll", ["hit", "wound"])
def test_rapid_disembark_scope(paired: Table, roll: str) -> None:
    from copy import deepcopy

    table = replace(paired, state=deepcopy(paired.state))
    state = table.state
    unit = table.unit("attached-unit:ec-a:infractors")
    model, other, *_ = unit.alive_models()
    window = f"attack_sequence.{roll}"
    context = AttackRerollPermissionContext(
        state=state,
        player_id=PLAYERS[0],
        attacking_unit_instance_id=unit.unit_instance_id,
        attacker_model_instance_id=model.model_instance_id,
        target_unit_instance_id="ec-b:tormentors",
        source_phase=BattlePhase.FIGHT,
        roll_type=window,
        timing_window=window,
        weapon_profile=table.melee,
    )
    registry = table.bundle.runtime_modifier_registry

    def rapid_grants(
        candidate: AttackRerollPermissionContext,
    ) -> tuple[SourceBackedRerollPermissionContext, ...]:
        return tuple(
            ctx
            for ctx in registry.attack_reroll_permission_contexts(candidate)
            if ctx.permission.source_id
            == "40k-app-v1008:emperors-children:rapid-evisceration:mechanised-murder"
        )

    assert not rapid_grants(context)
    state.phase_movement_history.append(
        PhaseMovementRecord(
            event_id="transport-exit",
            battle_round=1,
            turn_player_id=PLAYERS[1],
            phase=BattlePhase.MOVEMENT,
            unit_instance_id=unit.unit_instance_id,
            model_instance_ids=(model.model_instance_id,),
            is_surge=False,
            is_ingress=False,
            setup_kind=BattlefieldPlacementKind.DISEMBARK,
        )
    )
    (grant,) = rapid_grants(context)
    assert grant.source_payload == {f"conditional_{roll}_reroll": {"reroll_unmodified_values": [1]}}
    assert rapid_grants(
        replace(context, source_phase=BattlePhase.SHOOTING, weapon_profile=table.ranged)
    )
    assert not rapid_grants(replace(context, attacker_model_instance_id=other.model_instance_id))
    assert not rapid_grants(replace(context, player_id=PLAYERS[1]))
    assert not rapid_grants(
        replace(context, roll_type="attack_sequence.damage", timing_window="attack_sequence.damage")
    )
    state.active_player_id = PLAYERS[0]
    assert not rapid_grants(context)
    state.active_player_id = PLAYERS[1]
    state.battle_round = 2
    assert not rapid_grants(context)


def test_distortion_bearer_only(paired: Table) -> None:
    unit = paired.unit("attached-unit:ec-b:infractors")
    modify = paired.bundle.runtime_modifier_registry.modified_weapon_profile
    (leader,) = paired.state.army_definitions[1].unit_by_id("ec-b:lord-exultant").own_models
    for index, model in enumerate(unit.alive_models()):
        expected = int(model.model_instance_id == leader.model_instance_id)
        melee = modify(paired.attack(unit, index, paired.melee))
        assert (
            len(melee.attack_profile.modifiers)
            == len(paired.melee.attack_profile.modifiers) + expected
        )
        assert (
            len(melee.damage_profile.modifiers)
            == len(paired.melee.damage_profile.modifiers) + expected
        )
        ranged = modify(paired.attack(unit, index, paired.ranged))
        assert ranged.damage_profile == paired.ranged.damage_profile
        assert ranged.attack_profile == paired.ranged.attack_profile


def _peerless_fight(paired: Table) -> tuple[Table, FightPhaseState, FightActivationSelection]:
    from copy import deepcopy

    table = replace(paired, state=deepcopy(paired.state))
    state = table.state
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    unit = table.unit("ec-b:tormentors")
    uid = unit.unit_instance_id
    activation = FightActivationSelection(
        player_id=PLAYERS[1],
        battle_round=1,
        unit_instance_id=uid,
        ordering_band=FightOrderingBandKind.FIGHTS_FIRST,
        fight_type=FightTypeKind.NORMAL,
        eligibility_reasons=(FightEligibilityKind.CHARGED_THIS_TURN,),
        request_id="select-fighter",
        result_id="charged-unit",
    )
    descriptor = table.config.ruleset_descriptor
    assert descriptor is not None
    phase = FightPhaseState.start(
        battle_round=1,
        active_player_id=PLAYERS[1],
        policy=descriptor.fight_policy,
        engaged_at_fight_step_start_unit_ids=(),
        fights_first_registry=FightsFirstRegistry(),
    )
    return table, phase, activation


def _mark_charged(state: GameState, uid: str) -> None:
    state.record_persisting_effect(
        PersistingEffect(
            effect_id="charge",
            source_rule_id="charge",
            owner_player_id=PLAYERS[1],
            target_unit_instance_ids=(uid,),
            started_battle_round=1,
            expiration=EffectExpiration.end_phase(
                battle_round=1, phase=BattlePhaseKind.FIGHT, player_id=PLAYERS[1]
            ),
            effect_payload={"effect_kind": CHARGE_FIGHTS_FIRST_EFFECT_KIND},
        )
    )


@pytest.mark.parametrize("keyword", [WeaponKeyword.LETHAL_HITS, WeaponKeyword.SUSTAINED_HITS])
def test_peerless_requires_charge_and_scopes_choice_to_activation(
    paired: Table, keyword: WeaponKeyword
) -> None:
    table, phase, activation = _peerless_fight(paired)
    state = table.state
    uid = activation.unit_instance_id
    unit = table.unit(uid)
    state.fight_phase_state = phase.with_active_activation(activation)
    ctx = FightUnitSelectedContext(
        state=state,
        player_id=PLAYERS[1],
        battle_round=1,
        unit_instance_id=uid,
        fight_type=activation.fight_type.value,
        ordering_band=activation.ordering_band.value,
        request_id=activation.request_id,
        result_id=activation.result_id,
    )
    registry = table.bundle.fight_unit_selected_grant_hook_registry
    assert not registry.grants_for(ctx)
    _mark_charged(state, uid)
    grants = registry.grants_for(ctx)
    options = fight_unit_selected_grant_options(
        unit_instance_id=uid,
        activation_request_id=ctx.request_id,
        activation_result_id=ctx.result_id,
        grants=grants,
    )
    assert {option.label for option in options} == {"Lethal Hits", "Sustained Hits 1"}
    (grant,) = (g for g in grants if g.hook_id.endswith(f":{keyword.value}"))
    (option,) = (o for o in options if o.option_id == grant.hook_id)
    assert not grant.decline_allowed
    assert FightUnitSelectedGrant.from_payload(grant.to_payload()) == grant
    record_fight_unit_selected_grant_effects(
        state=state,
        decisions=DecisionController(),
        activation=activation,
        grant=grant,
        result=DecisionResult(
            result_id="selected",
            request_id="select-keyword",
            decision_type="select_fight_unit_grant",
            actor_id=PLAYERS[1],
            selected_option_id=option.option_id,
            payload=option.payload,
        ),
    )
    modify = table.bundle.runtime_modifier_registry.modified_weapon_profile
    melee = table.attack(unit, 0, table.melee)
    assert keyword in modify(melee).keywords
    assert modify(table.attack(unit, 0, table.ranged)) == table.ranged
    state.fight_phase_state = phase.with_active_activation(
        replace(activation, result_id="another-selection")
    )
    assert modify(melee) == table.melee


def test_deft_parry_paid_target_and_expiry(paired: Table) -> None:
    from copy import deepcopy

    table = replace(paired, state=deepcopy(paired.state))
    state = table.state
    _board(table)
    target = "ec-b:tormentors"
    enemy = "ec-a:tormentors"
    phase = BattlePhase.FIGHT
    card = additional.DEFT_PARRY
    _paid(table, card.key, target, enemy, phase=phase)
    modifier = table.bundle.runtime_modifier_registry.hit_roll_modifier
    contexts = tuple(
        HitRollModifierContext(
            state=state,
            attacking_unit_instance_id=attacker,
            attacker_model_instance_id=table.unit(attacker).alive_models()[0].model_instance_id,
            target_unit_instance_id=target,
            weapon_profile=table.melee,
            source_phase=phase,
        )
        for attacker in (enemy, "ec-a:fulgrim")
    )
    for context in contexts:
        assert modifier(context) == -1
        assert modifier(replace(context, target_unit_instance_id="ec-b:fulgrim")) == 0
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            expiration_kind=EffectExpirationKind.END_PHASE,
            phase=phase,
            battle_round=1,
            player_id=PLAYERS[1],
        )
    )
    assert all(modifier(candidate) == 0 for candidate in contexts)


@pytest.mark.parametrize("card", [*additional.PEERLESS_CARDS, *additional.RAPID_CARDS])
def test_additional_cost_and_operative_text(paired: Table, card: cards.Card) -> None:
    phase = {
        "ceaseless-onslaught": BattlePhase.CHARGE,
        "cut-down-the-weak": BattlePhase.MOVEMENT,
        "terrifying-spectacle": BattlePhase.COMMAND,
    }.get(card.key, BattlePhase.FIGHT)
    assert paired.stratagem(card.key, phase).command_point_cost == card.command_point_cost
    category = (
        "STRATEGIC PLOY"
        if card.key
        in ("cut-down-the-weak", "death-ecstasy", "terrifying-spectacle", "ceaseless-onslaught")
        else "BATTLE TACTIC"
    )
    page = next(
        o
        for o in additional.source_audit().observations
        if o.source_id.endswith(f":{card.detachment}")
    )
    assert (
        f"{card.name}\n{phase.value.upper()} PHASE - {category}\nTARGET\n\n"
        f"{card.target}\n\nWHEN\n\n"
        f"{card.when}\n\nEFFECT\n\n{card.effect}\n\n{card.command_point_cost}"
    ) in page.operative_text


def test_cruel_bladesman_requires_charge_before_selection(paired: Table) -> None:
    table, phase, activation = _peerless_fight(paired)
    _board(table)
    state = table.state
    uid = activation.unit_instance_id
    unit = table.unit(uid)
    key = additional.CRUEL_BLADESMAN.key
    enemy = "ec-a:tormentors"
    state.fight_phase_state = phase
    _paid(table, key, uid, enemy, allowed=False, phase=BattlePhase.FIGHT)
    _mark_charged(state, uid)
    state.fight_phase_state = phase.with_activation(activation)
    assert uid in state.fight_phase_state.fight_order_state.selected_to_fight_unit_ids
    _paid(table, key, uid, enemy, allowed=False, phase=BattlePhase.FIGHT)
    state.fight_phase_state = phase
    _paid(table, key, uid, enemy, phase=BattlePhase.FIGHT)
    modify = table.bundle.runtime_modifier_registry.modified_weapon_profile
    melee = table.attack(unit, 0, table.melee)
    assert modify(melee).armor_penetration.final == table.melee.armor_penetration.final - 1
    assert modify(table.attack(unit, 0, table.ranged)) == table.ranged
    assert modify(table.attack(table.unit("ec-b:fulgrim"), 0, table.melee)) == table.melee
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            expiration_kind=EffectExpirationKind.END_PHASE,
            phase=BattlePhase.FIGHT,
            battle_round=1,
            player_id=PLAYERS[1],
        )
    )
    assert modify(melee) == table.melee


@pytest.mark.parametrize("choice", ["decline", "activate"])
def test_blinding_speed_once_per_bearer_and_phase(choice: str) -> None:
    from warhammer40k_core.engine.decision_request import DecisionRequest
    from warhammer40k_core.engine.fight_phase_start_hooks import (
        FightPhaseStartRequestContext,
        FightPhaseStartResultContext,
    )
    from warhammer40k_core.engine.fights_first import fights_first_model_inventory

    table = _from_config(paired_config(peerless_enhancement="blinding-speed"))
    _board(table)
    state = table.state
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    rule = additional.blinding_speed_rule_ir()
    assert any(
        rule.normalized_text in o.operative_text
        for o in additional.source_audit().observations
        if o.source_id.endswith(":peerless-bladesmen")
    )
    registry = table.bundle.fight_phase_start_hook_registry
    decisions = DecisionController()
    context = FightPhaseStartRequestContext(
        state=state,
        decisions=decisions,
        ruleset_descriptor=table.config.ruleset_descriptor,
        army_catalog=table.config.army_catalog,
        runtime_modifier_registry=table.bundle.runtime_modifier_registry,
    )

    def choices() -> int:
        return sum(
            1
            for c in registry.candidates_for(context)
            if c.participant.source_rule_id == rule.source_id
        )

    assert choices() == 1
    (grant,) = (
        c
        for c in registry.candidates_for(context)
        if c.participant.source_rule_id == rule.source_id
    )
    request = grant.activate()
    assert isinstance(request, DecisionRequest)
    assert request.actor_id == PLAYERS[1]
    assert isinstance(request.payload, dict)
    assert request.payload["target_unit_instance_id"] == "attached-unit:ec-b:infractors"
    assert request.payload["hook_id"] == rule.source_id
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        request=request, result_id=f"speed-{choice}", selected_option_id=choice
    )
    decisions.submit_result(result)
    assert registry.apply_result(
        FightPhaseStartResultContext(
            state=state, decisions=decisions, request=request, result=result
        )
    )
    assert choices() == 0
    view = table.unit("attached-unit:ec-b:infractors")

    def covered() -> set[str]:
        return {
            m
            for effect, ids in fights_first_model_inventory(state=state, view=view)[1]
            if effect.source_rule_id == rule.source_id
            for m in ids
        }

    assert covered() == (
        {m.model_instance_id for m in view.alive_models()} if choice == "activate" else set()
    )
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            expiration_kind=EffectExpirationKind.END_PHASE,
            phase=BattlePhase.FIGHT,
            battle_round=1,
            player_id=PLAYERS[1],
        )
    )
    assert not covered()
    state.battle_round = 2
    assert choices() == int(choice == "decline")


def test_death_ecstasy_paid_grant_tracks_each_unfought_model(paired: Table) -> None:
    from copy import deepcopy

    from warhammer40k_core.engine.destruction_reaction_kind import DestructionReactionKind
    from warhammer40k_core.engine.model_attack_history import MODELS_ATTACKED_EVENT_TYPE
    from warhammer40k_core.engine.retained_attack_grants import persisted_retained_attack_sources
    from warhammer40k_core.engine.retained_attack_permissions import (
        retained_attack_options,
        retained_attack_prior_action_condition_is_met,
    )

    table = replace(paired, state=deepcopy(paired.state))
    state = table.state
    _board(table)
    uid = "attached-unit:ec-b:infractors"
    enemy = "ec-a:tormentors"
    models = table.unit(uid).alive_models()
    first, last = models[0].model_instance_id, models[-1].model_instance_id
    _grant_cp(state, player_id=PLAYERS[1], amount=1)
    _paid(table, "death-ecstasy", uid, enemy, allowed=False, phase=BattlePhase.FIGHT)
    _grant_cp(state, player_id=PLAYERS[1], amount=1)
    _paid(table, "death-ecstasy", uid, enemy, phase=BattlePhase.FIGHT)
    from warhammer40k_core.engine.damage_allocation import DestructionReactionSource

    def grants(mid: str) -> tuple[DestructionReactionSource, ...]:
        return persisted_retained_attack_sources(state=state, model_instance_id=mid)

    assert not grants(table.unit("ec-b:tormentors").alive_models()[0].model_instance_id)
    events = DecisionController().event_log
    events.append(
        MODELS_ATTACKED_EVENT_TYPE,
        {
            "game_id": state.game_id,
            "battle_round": 1,
            "phase": "fight",
            "active_player_id": PLAYERS[1],
            "sequence_id": "melee",
            "attack_phase": "fight",
            "attacking_unit_instance_id": uid,
            "model_instance_ids": [first],
        },
    )
    for mid in (first, last):
        (source,) = grants(mid)
        assert source.reaction_kind is DestructionReactionKind.FIGHT_ON_DEATH
        assert source.source_rule_id == additional.DEATH_ECSTASY.source_id
        assert isinstance(source.payload, dict)
        assert "trigger_roll_threshold" not in source.payload
        assert source.payload["requires_not_shot_or_fought_this_phase"] is True
        assert len(retained_attack_options((source,))) == 2
        assert retained_attack_prior_action_condition_is_met(
            source=source,
            event_records=events.records,
            model_instance_id=mid,
            battle_round=1,
            active_player_id=PLAYERS[1],
            phase="fight",
        ) == (mid == last)
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            expiration_kind=EffectExpirationKind.END_PHASE,
            phase=BattlePhase.FIGHT,
            battle_round=1,
            player_id=PLAYERS[1],
        )
    )
    assert not grants(last)


def test_faultless_opportunist_attached_bearer_modes_and_phase_uses() -> None:
    from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModificationResult
    from warhammer40k_core.engine.stratagem_phase_use_exceptions import (
        phase_use_exception_restriction_violation,
    )
    from warhammer40k_core.engine.stratagems import (
        StratagemTargetBinding,
        StratagemTargetKind,
        StratagemUseRecord,
    )
    from warhammer40k_core.engine.stratagems_selection import _selected_command_point_cost_result

    table = _from_config(paired_config(peerless_enhancement="faultless-opportunist"))
    state = table.state
    _board(table)
    state.active_player_id = PLAYERS[0]
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.CHARGE)
    index = table.bundle.stratagem_indexes_by_player_id[PLAYERS[1]]
    (definition,) = (
        r.definition
        for r in index.all_records()
        if r.definition.stratagem_id == "heroic-intervention"
    )
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=PLAYERS[1],
        trigger_kind=TimingTriggerKind.END_PHASE,
        timing_window_id="end-charge",
    )

    def target(uid: str) -> StratagemTargetBinding:
        return StratagemTargetBinding(
            target_kind=StratagemTargetKind.FRIENDLY_UNIT,
            target_player_id=PLAYERS[1],
            target_unit_instance_id=uid,
        )

    bearer = target("attached-unit:ec-b:infractors")
    other = target("ec-b:tormentors")

    def cost(
        binding: StratagemTargetBinding, mode: str = "leap_to_defend"
    ) -> StratagemCostModificationResult:
        return _selected_command_point_cost_result(
            state=state,
            definition=definition,
            context=context,
            target_binding=binding,
            effect_selection={"mode": mode},
            stratagem_cost_modifier_registry=table.bundle.stratagem_cost_modifier_registry,
        )

    assert cost(bearer).command_point_cost == 0
    assert cost(bearer, "into_the_fray").command_point_cost == 1
    assert cost(other).command_point_cost == 1
    assert cost(other, "into_the_fray").command_point_cost == 2
    assert cost(target("ec-a:tormentors")).command_point_cost == 1
    assert cost(bearer).source_ids == (f"{cards.PREFIX}:peerless-bladesmen:faultless-opportunist",)

    def use(binding: StratagemTargetBinding) -> StratagemUseRecord:
        charged = cost(binding)
        uid = binding.target_unit_instance_id
        assert uid is not None
        return StratagemUseRecord(
            use_id=f"use:{uid}",
            player_id=PLAYERS[1],
            stratagem_id=definition.stratagem_id,
            source_id=definition.source_id,
            battle_round=1,
            phase=BattlePhase.CHARGE,
            active_player_id=PLAYERS[0],
            timing_window_id="end-charge",
            request_id=f"request:{uid}",
            result_id=f"result:{uid}",
            selected_option_id="apply",
            target_binding=binding,
            targeted_unit_instance_ids=(uid,),
            affected_unit_instance_ids=(uid,),
            handler_id=definition.handler_id,
            command_point_cost=charged.command_point_cost,
            command_point_transaction_id="paid" if charged.command_point_cost else None,
            command_point_modifier_ids=charged.modifier_ids,
            command_point_modifier_source_ids=charged.source_ids,
        )

    def violation(binding: StratagemTargetBinding | None, *prior: StratagemUseRecord) -> str | None:
        return phase_use_exception_restriction_violation(
            state=state,
            player_id=PLAYERS[1],
            definition=definition,
            context=context,
            target_binding=binding,
            previous_uses=prior,
        )

    normal, free = use(other), use(bearer)
    assert violation(None, normal) is None
    assert violation(bearer, normal) is None
    assert violation(other, free) is None
    assert violation(bearer, free) is not None
    assert violation(other, normal, free) == "same_stratagem_per_phase"
    assert violation(other, replace(normal, battle_round=2)) is None


def test_cut_down_the_weak_requires_trigger_without_restricting_extra_targets(
    paired: Table,
) -> None:
    from copy import deepcopy

    from warhammer40k_core.engine.charge_phase_state import ChargeInterruption
    from warhammer40k_core.engine.charge_required_targets import charge_target_constraints_satisfied
    from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
    from warhammer40k_core.engine.movement_charge_stratagem import fall_back_charge_trigger_payload
    from warhammer40k_core.engine.stratagems import stratagem_use_options_from_index

    table = replace(paired, state=deepcopy(paired.state))
    _board(table)
    state = table.state
    state.active_player_id = PLAYERS[0]
    uid, trigger, extra_enemy = "ec-b:tormentors", "ec-a:tormentors", "ec-a:fulgrim"
    _place(table, trigger, 24, 15)
    _place(table, uid, 24, 28)
    _grant_cp(state, player_id=PLAYERS[1], amount=2)
    decisions = DecisionController()
    # Unit-level ledger boundary. The integration scenes exercise full movement paths.
    move = DecisionRequest(
        request_id="fall-back",
        decision_type="select_movement_action",
        actor_id=PLAYERS[0],
        payload={"unit_instance_id": trigger},
        options=(DecisionOption("fall_back:ordered_retreat", "Ordered Retreat", {}),),
    )
    decisions.request_decision(move)
    decisions.submit_result(
        DecisionResult.for_request(
            request=move, result_id="retreated", selected_option_id="fall_back:ordered_retreat"
        )
    )
    decisions.event_log.append(
        "movement_activation_completed",
        {
            "movement_phase_action": "fall_back",
            "request_id": move.request_id,
            "result_id": "retreated",
            "battle_round": 1,
            "active_player_id": PLAYERS[0],
            "phase": "movement",
            "unit_instance_id": trigger,
        },
    )
    event_id = decisions.event_log.records[-1].event_id
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=PLAYERS[1],
        trigger_kind=TimingTriggerKind.AFTER_ENEMY_UNIT_ENDS_FALL_BACK,
        timing_window_id=f"enemy-fell-back:{event_id}",
        trigger_payload=fall_back_charge_trigger_payload(
            battle_round=1,
            turn_player_id=PLAYERS[0],
            source_event_id=event_id,
            events=decisions.event_log.records,
            records=decisions.records,
        ),
    )

    def offers() -> tuple[DecisionOption, ...]:
        return tuple(
            o
            for o in stratagem_use_options_from_index(
                state=state,
                index=table.bundle.stratagem_indexes_by_player_id[PLAYERS[1]],
                context=context,
                stratagem_cost_modifier_registry=table.bundle.stratagem_cost_modifier_registry,
            )
            if o.label == "CUT DOWN THE WEAK" and uid in o.option_id
        )

    assert not offers()
    _place(table, uid, 24, 22)
    (offer,) = offers()
    request = create_stratagem_use_decision_request(
        state=state, context=context, options=(offer, stratagem_decline_option())
    )
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        request=request, result_id="cut-down", selected_option_id=offer.option_id
    )
    decisions.submit_result(result)
    assert table.config.army_catalog is not None
    use = apply_stratagem_decision(
        state=state,
        result=result,
        decisions=decisions,
        ruleset_descriptor=table.config.ruleset_descriptor,
        army_catalog=table.config.army_catalog,
        runtime_content_bundle=table.bundle,
        stratagem_cost_modifier_registry=table.bundle.stratagem_cost_modifier_registry,
    )
    assert use.effects_resolved
    assert state.command_point_total(PLAYERS[1]) == 0
    assert state.charge_phase_state is not None
    source = state.charge_phase_state.interruption
    assert source is not None
    assert not source.grants_charge_bonus
    assert source.allowed_target_ids is None
    assert source.required_target_id == trigger
    assert ChargeInterruption.from_payload(source.to_payload()) == source
    assert state.active_player_id == PLAYERS[0]
    assert state.effective_active_player_id() == PLAYERS[1]

    def valid(*ids: str) -> bool:
        return charge_target_constraints_satisfied(
            state=state, unit_instance_id=uid, candidate_target_unit_instance_ids=ids
        )

    assert valid(trigger)
    assert valid(extra_enemy, trigger)
    assert not valid(extra_enemy)
    assert not valid()


def test_no_charge_bonus_preserves_history_and_independent_grants(paired: Table) -> None:
    from copy import deepcopy

    from warhammer40k_core.engine.catalog_attack_context_rule_runtime import (
        rules_unit_charged_this_turn,
    )

    table = replace(paired, state=deepcopy(paired.state))
    state = table.state
    uid = "ec-b:tormentors"
    _mark_charged(state, uid)
    charge = state.persisting_effects[-1]
    state.persisting_effects[-1] = replace(
        charge,
        effect_payload={
            "effect_kind": CHARGE_FIGHTS_FIRST_EFFECT_KIND,
            "charge_bonus_suppressed": True,
        },
    )
    registry = FightsFirstRegistry.from_state(state)
    assert not registry.has_unit(uid)
    assert uid in registry.charged_unit_ids()
    assert rules_unit_charged_this_turn(state=state, unit_instance_id=uid)
    state.record_persisting_effect(
        replace(
            charge,
            effect_id="independent",
            source_rule_id="independent",
            effect_payload={"effect_kind": "fights_first"},
        )
    )
    assert FightsFirstRegistry.from_state(state).has_unit(uid)


def test_incessant_violence_window_and_engagement_budget(paired: Table) -> None:
    from warhammer40k_core.engine.charge_move_start_stratagems import validate_move_start_options
    from warhammer40k_core.engine.fight_rules_unit_movement import (
        rules_unit_fight_movement_maximum_distance_inches,
    )
    from warhammer40k_core.engine.movement_proposals import ProposalKind
    from warhammer40k_core.engine.phases.fight import (
        FightPhaseHandler,
        advance_fight_phase_body,
        consolidation_start_context,
    )

    table, phase, activation = _peerless_fight(paired)
    state = table.state
    uid = activation.unit_instance_id
    _board(table)
    _place(table, uid, 24, 15)
    enemy = "ec-a:tormentors"
    _place(table, enemy, 24, 18.6)
    descriptor = table.config.ruleset_descriptor
    assert descriptor is not None
    policy = descriptor.fight_policy
    handler = FightPhaseHandler(
        ruleset_descriptor=descriptor,
        army_catalog=table.config.army_catalog,
        stratagem_index=table.bundle.stratagem_indexes_by_player_id[PLAYERS[1]],
        stratagem_cost_modifier_registry=table.bundle.stratagem_cost_modifier_registry,
    )
    state.fight_phase_state = phase.with_activation(activation)
    assert consolidation_start_context(state) is None
    state.fight_phase_state = state.fight_phase_state.with_current_step(
        current_step=FightPhaseStepKind.CONSOLIDATE, policy=policy
    )
    _grant_cp(state, player_id=PLAYERS[1], amount=1)
    decisions = DecisionController()
    status = advance_fight_phase_body(
        handler=handler, state=state, decisions=decisions, reaction_queue=None, policy=policy
    )
    assert status is not None
    request = status.decision_request
    assert request is not None
    (offer,) = (o for o in request.options if o.label == "INCESSANT VIOLENCE")
    assert uid in offer.option_id
    validate_move_start_options(
        state=state,
        decisions=decisions,
        request=request,
        handler=handler,
        context=consolidation_start_context(state),
        label="Consolidation",
    )
    result = DecisionResult.for_request(
        request=request, result_id="extend-consolidation", selected_option_id=offer.option_id
    )
    decisions.submit_result(result)
    assert table.config.army_catalog is not None
    use = apply_stratagem_decision(
        state=state,
        result=result,
        decisions=decisions,
        ruleset_descriptor=descriptor,
        army_catalog=table.config.army_catalog,
        runtime_content_bundle=table.bundle,
        stratagem_cost_modifier_registry=handler.stratagem_cost_modifier_registry,
    )
    assert use.effects_resolved
    assert state.command_point_total(PLAYERS[1]) == 0

    def limit(kind: ProposalKind = ProposalKind.CONSOLIDATE) -> float:
        return rules_unit_fight_movement_maximum_distance_inches(
            state=state, unit_instance_id=uid, proposal_kind=kind
        )

    assert limit() == 6
    assert limit(ProposalKind.PILE_IN) == 3
    # When no enemy is close enough only an objective move could be legal.
    _place(table, enemy, 24, 31)
    assert limit() == 3
    _place(table, enemy, 24, 18.6)
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            expiration_kind=EffectExpirationKind.END_PHASE,
            phase=BattlePhase.FIGHT,
            battle_round=1,
            player_id=PLAYERS[1],
        )
    )
    assert limit() == 3


@pytest.mark.parametrize("below_half", [False, True])
def test_terrifying_spectacle_previous_turn_range_and_serial_tests(
    paired: Table, below_half: bool
) -> None:
    from copy import deepcopy

    from warhammer40k_core.engine.battle_shock_test_service import BattleShockTestRuntime
    from warhammer40k_core.engine.command_battle_shock_candidates import (
        CommandBattleShockEligibilityReason,
        command_battle_shock_candidate_inventory,
    )
    from warhammer40k_core.engine.command_engagement_stratagems import (
        advance_command_engagement_stratagems,
    )
    from warhammer40k_core.engine.command_shock_radius import previous_turn_sources, radius_targets
    from warhammer40k_core.engine.destruction_provenance import (
        DestructionAttackKind,
        DestructionProvenance,
        DestructionSourceKind,
        ModelDestructionAttribution,
    )
    from warhammer40k_core.engine.primary_destruction_evidence import (
        RulesUnitObjectiveProximityWitness,
    )
    from warhammer40k_core.engine.scoring import PrimaryUnitDestructionState

    paired = replace(paired, state=deepcopy(paired.state))
    _board(paired)
    state = paired.state
    owner, active = PLAYERS[1], PLAYERS[0]
    state.battle_round = 2
    state.active_player_id = active
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.COMMAND)
    source = "ec-b:tormentors"
    enemy = "ec-a:tormentors"
    far = "ec-a:fulgrim"
    _place(paired, source, 32, 28)
    _place(paired, enemy, 32, 34)
    _place(paired, far, 10, 10)
    assert paired.unit(far).unit_instance_id not in radius_targets(state, source, 6)
    _place(paired, far, 26, 28)
    (character,) = paired.unit(far).alive_models()
    health = character.initial_wounds // 2 - int(below_half)
    state.replace_army_definitions(
        [
            replace(
                army,
                units=tuple(
                    replace(row, own_models=(replace(character, wounds_remaining=health),))
                    if row.unit_instance_id == far
                    else row
                    for row in army.units
                ),
            )
            for army in state.army_definitions
        ]
    )
    targets = radius_targets(state, source, 6)
    assert paired.unit(enemy).unit_instance_id in targets
    assert paired.unit(far).unit_instance_id in targets
    uid = paired.unit(source).unit_instance_id
    model = paired.unit(source).alive_models()[0].model_instance_id
    _grant_cp(state, player_id=owner, amount=1)
    decisions = DecisionController()
    bundle = paired.bundle

    def advance() -> LifecycleStatus | None:
        return advance_command_engagement_stratagems(
            state=state,
            decisions=decisions,
            index=bundle.stratagem_indexes_by_player_id[owner],
            cost_modifiers=bundle.stratagem_cost_modifier_registry,
            battle_shock_runtime=BattleShockTestRuntime(
                ability_indexes_by_player_id=bundle.ability_indexes_by_player_id,
                runtime_modifier_registry=bundle.runtime_modifier_registry,
                battle_shock_hook_registry=bundle.battle_shock_hook_registry,
            ),
        )

    assert advance() is None
    destruction = PrimaryUnitDestructionState(
        destruction_id="destroyed",
        game_id=state.game_id,
        destroying_player_id=owner,
        destruction_attribution=ModelDestructionAttribution(
            owner,
            uid,
            model,
            uid,
            model,
            DestructionProvenance(
                DestructionSourceKind.ATTACK, DestructionAttackKind.MELEE, paired.melee, "attack"
            ),
        ),
        source_model_destroyed_event_id="model-removed",
        source_rules_unit_objective_proximity_witness=RulesUnitObjectiveProximityWitness(
            uid, paired.unit(source).component_unit_instance_ids, ()
        ),
        source_battlefield_departure_ids=("departed",),
        unattributed_cause=None,
        source_mutation_id=None,
        destroyed_player_id=active,
        active_player_id=owner,
        battle_round=1,
        phase="fight",
        destroyed_unit_instance_id="previous-enemy",
        started_turn_terrain_feature_ids=(),
        started_turn_objective_marker_ids=(),
        source_id="attack",
    )
    state.primary_unit_destruction_states.append(destruction)
    assert advance() is None
    from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest

    move = DecisionRequest(
        request_id="charge",
        decision_type="submit_movement_proposal",
        actor_id=owner,
        payload={"unit_instance_id": uid},
        options=(DecisionOption("complete", "Complete", {}),),
    )
    decisions.request_decision(move)
    decisions.submit_result(
        DecisionResult.for_request(request=move, result_id="charged", selected_option_id="complete")
    )
    decisions.event_log.append(
        "charge_move_completed",
        {
            "game_id": state.game_id,
            "phase": "charge",
            "request_id": "charge",
            "result_id": "charged",
            "battle_round": 1,
            "active_player_id": owner,
            "unit_instance_id": uid,
        },
    )
    state.primary_unit_destruction_states[0] = replace(destruction, phase="shooting")
    assert advance() is None
    state.primary_unit_destruction_states[0] = destruction
    assert previous_turn_sources(state, owner, decisions.event_log.records, decisions.records) == (
        uid,
    )
    status = advance()
    assert status is not None
    assert status.decision_request is not None
    request = status.decision_request
    from warhammer40k_core.engine.command_shock_radius import (
        is_radius_window,
        validate_radius_window,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError

    assert is_radius_window(request)
    validate_radius_window(state, request, decisions.event_log.records, decisions.records, 6)
    state.primary_unit_destruction_states.clear()
    with pytest.raises(GameLifecycleError, match="trigger snapshot drift"):
        validate_radius_window(state, request, decisions.event_log.records, decisions.records, 6)
    state.primary_unit_destruction_states.append(destruction)
    (option,) = [o for o in request.options if o.label == "TERRIFYING SPECTACLE"]
    result = DecisionResult.for_request(
        request=request, result_id="spectacle", selected_option_id=option.option_id
    )
    decisions.submit_result(result)
    assert paired.config.army_catalog is not None
    use = apply_stratagem_decision(
        state=state,
        result=result,
        decisions=decisions,
        ruleset_descriptor=paired.config.ruleset_descriptor,
        army_catalog=paired.config.army_catalog,
        runtime_content_bundle=bundle,
        stratagem_cost_modifier_registry=bundle.stratagem_cost_modifier_registry,
    )
    assert use.effects_resolved
    assert state.command_point_total(owner) == 0
    assert set(use.affected_unit_instance_ids) == {uid, *targets}
    assert advance() is None
    assert advance() is None
    completed = [
        ev for ev in decisions.event_log.records if ev.event_type == "battle_shock_test_resolved"
    ]
    assert len(completed) == len(targets)
    for ev in completed:
        assert isinstance(ev.payload, dict)
        shock_result = ev.payload["battle_shock_result"]
        assert isinstance(shock_result, dict)
        test_request = shock_result["request"]
        roll = shock_result["modified_roll"]
        assert isinstance(test_request, dict)
        assert isinstance(roll, dict)
        modifiers = roll["modifiers"]
        assert isinstance(modifiers, list)
        expected = below_half and test_request["unit_instance_id"] == far
        assert [
            m["operand"]
            for m in modifiers
            if isinstance(m, dict) and m.get("source_id") == use.source_id
        ] == ([-1] if expected else [])
    inventory = command_battle_shock_candidate_inventory(state, active, ())
    replaced = {
        c.unit_instance_id
        for c in inventory
        if CommandBattleShockEligibilityReason.TEST_REPLACED in c.eligibility_reasons
        and c.test_reason is None
    }
    assert replaced == set(targets)


@pytest.mark.parametrize("use", [False, True])
def test_rise_bearer_only_after_ordinary_activation(use: bool) -> None:
    from warhammer40k_core.engine.additional_model_fight import (
        AdditionalModelFight,
        engaged_enemies,
        validate_additional_fights,
    )
    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
    from warhammer40k_core.engine.fight_on_death import model_has_fight_action_authority
    from warhammer40k_core.engine.fight_phase_end_hooks import (
        FightPhaseEndRequestContext,
        apply_fight_phase_end_result,
    )
    from warhammer40k_core.engine.fight_rules_unit_melee import (
        rules_unit_available_melee_weapons_payloads,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError

    table, phase, prior = _peerless_fight(
        _from_config(paired_config(peerless_enhancement=additional.RISE))
    )
    _board(table)
    state = table.state
    army = state.army_definitions[1]
    (bearer,) = army.unit_by_id("ec-b:lord-exultant").own_models
    unit = table.unit("attached-unit:ec-b:infractors")
    uid = unit.unit_instance_id
    prior = replace(prior, unit_instance_id=uid)
    policy = table.config.ruleset_descriptor.fight_policy
    phase = phase.with_activation(prior).with_current_step(
        current_step=FightPhaseStepKind.END, policy=policy
    )
    state.replace_fight_phase_state(phase)
    _place(table, "ec-b:lord-exultant", 20, 20)
    _place(table, "ec-b:infractors", 15, 18)
    enemy = "ec-a:tormentors"
    _place(table, enemy, 27, 22)
    decisions = DecisionController()
    context = FightPhaseEndRequestContext(state, decisions)
    provider = AdditionalModelFight(
        additional.RISE_SOURCE_ID, additional.PEERLESS, additional.RISE, "Rise to the Challenge", 3
    )
    assert not provider.templates(context)

    def enemies(n: int) -> None:
        positions = [(20, 21.8), (21.8, 20), (20, 18.2)]
        size = len(table.unit(enemy).alive_models())
        _replace_unit_poses(
            state,
            unit_instance_id=enemy,
            poses=tuple(Pose.at(*p) for p in positions[:n])
            + tuple(Pose.at(24 + 1.8 * (i % 3), 21 + 1.8 * (i // 3)) for i in range(size - n)),
        )
        assert len(engaged_enemies(state, PLAYERS[1], bearer)) == n

    enemies(2)
    assert not provider.templates(context)
    enemies(3)
    (request,) = provider.templates(context)
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        request=request, result_id="challenge", selected_option_id="fight" if use else "decline"
    )
    decisions.submit_result(result)
    apply_fight_phase_end_result(
        registry=table.bundle.fight_phase_end_hook_registry,
        state=state,
        decisions=decisions,
        result=result,
    )
    assert not provider.templates(context)
    current = state.fight_phase_state
    assert current is not None
    assert current.fight_order_state == phase.fight_order_state
    assert current.fight_order_state.selected_to_fight_unit_ids == (uid,)
    if not use:
        assert current.active_activation is None
        return
    active = current.active_activation
    assert active is not None
    assert active.additional_model_instance_id == bearer.model_instance_id
    assert FightPhaseState.from_payload(current.to_payload()) == current
    validate_additional_fights(
        state,
        decisions.event_log.records,
        decisions.records,
        registry=table.bundle.fight_phase_end_hook_registry,
    )
    with pytest.raises(GameLifecycleError, match="standard activation"):
        phase.with_activation(active)
    assert [
        m.model_instance_id
        for m in unit.alive_models()
        if model_has_fight_action_authority(state=state, model_instance_id=m.model_instance_id)
    ] == [bearer.model_instance_id]
    assert table.config.army_catalog is not None
    rows = rules_unit_available_melee_weapons_payloads(
        scenario=battlefield_scenario_for_state(state=state),
        ruleset_descriptor=table.config.ruleset_descriptor,
        rules_unit=unit,
        army_catalog=table.config.army_catalog,
        state=state,
        runtime_modifier_registry=table.bundle.runtime_modifier_registry,
        source_decision_result_id=active.result_id,
    )
    assert rows
    for row in rows:
        assert isinstance(row, dict)
        assert row["model_instance_id"] == bearer.model_instance_id
    ctx = FightUnitSelectedContext(
        state=state,
        player_id=PLAYERS[1],
        battle_round=1,
        unit_instance_id=uid,
        fight_type=active.fight_type.value,
        ordering_band=active.ordering_band.value,
        request_id=active.request_id,
        result_id=active.result_id,
    )
    grants = table.bundle.fight_unit_selected_grant_hook_registry.grants_for(ctx)
    assert {g.label for g in grants} == {"Lethal Hits", "Sustained Hits 1"}
    assert all(g.decline_allowed for g in grants)
    state.replace_fight_phase_state(
        current.with_active_activation(replace(active, additional_model_instance_id="bodyguard"))
    )
    with pytest.raises(GameLifecycleError, match="activation drift"):
        validate_additional_fights(
            state,
            decisions.event_log.records,
            decisions.records,
            registry=table.bundle.fight_phase_end_hook_registry,
        )
    state.replace_fight_phase_state(current.with_active_activation(None))
    decisions.event_log.append("fight_activation_completed", active.to_payload())
    validate_additional_fights(
        state,
        decisions.event_log.records,
        decisions.records,
        registry=table.bundle.fight_phase_end_hook_registry,
    )
    assert not provider.templates(context)
