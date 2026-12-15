"""Strict December Priority Assets roster, native deployment and two complete rounds."""

from dataclasses import replace

import pytest
from tests.factions.world_eaters.cult_of_blood_battle_smoke import (
    assert_exact_replay,
    config_for_cult,
    play_cult,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import (
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
    rule,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)


@pytest.mark.parametrize("name", ["berzerkers", "vehicle-zerkers"])
def test_december_catalog_offers_cult_without_granting_it(name: str) -> None:
    opening = current_tournament_muster(name, army_id="control", player_id="player-a")
    catalog = opening.catalog
    (row,) = (d for d in catalog.detachments if d.detachment_id == cult.DETACHMENT)
    assert "faction-app:world-eaters:detachment:cult-of-blood" in row.source_ids
    assert set(row.rule_source_ids) == {cult.KEYWORDS, cult.IDOLS}
    assert set(row.enhancement_ids) == {cult.FORM, cult.BUTCHER, cult.CHOSEN, cult.SLAUGHTER}
    assert set(row.stratagem_ids) == {c.stratagem_id for c in cult.CARDS}
    assert {
        c.stratagem_id: c for c in catalog.stratagems if c.stratagem_id in row.stratagem_ids
    } == {c.stratagem_id: c for c in cult.CARDS}
    army = muster_army(
        catalog=catalog, request=opening.request, model_geometries=opening.model_geometries
    )
    assert army.roster_legality_report.is_legal
    assert (
        sum(u.points for u in army.unit_points)
        + sum(e.points for e in army.enhancement_point_values)
        == 1990
    )
    assert all(
        cult.KEYWORDS not in model.keyword_assignment.source_ids
        for unit in army.units
        for model in unit.own_models
    )


def test_cult_runtime_binds_the_six_reviewed_cards_once_per_player() -> None:
    (page,) = prices.cult_audit().observations
    assert (
        page.source_url
        == "https://www.40k.app/1008/factions/world-eaters/detachments/cult-of-blood"
    )
    assert page.source_id == "faction-app:world-eaters:detachment:cult-of-blood"
    assert page.operative_text.startswith("Cult of Blood\n2DP")
    assert page.operative_text.endswith("once per battle.\n\n2")
    expected = {
        "bloody-vengeance": 1,
        "drawn-to-the-slaughter": 2,
        "in-the-shadow-of-brass-idols": 1,
        "bloodthirsty-horde": 1,
        "fail-not-the-blood-god": 1,
        "brazen-idol": 2,
    }
    bundle = build_runtime_content_bundle(config_for_cult())
    for player in ("player-a", "player-b"):
        cards = tuple(
            r.definition
            for r in bundle.stratagem_indexes_by_player_id[player].all_records()
            if r.detachment_id == cult.DETACHMENT
        )
        assert len(cards) == len(expected)
        assert {card.stratagem_id: card.command_point_cost for card in cards} == expected
        for card in cards:
            assert card.source_id == card.handler_id == f"{cult.SOURCE}:{card.stratagem_id}"
            assert bundle.stratagem_handler_registry.has_handler(card.source_id)


def test_cult_muster_is_local_to_the_selected_detachment() -> None:
    config = config_for_cult()
    catalog = config.army_catalog
    assert catalog is not None
    request = config.army_muster_requests[0]
    assert request.points_source_package_id == "gw-11e-mfm-2026-12"
    assert request.roster_legality_required
    army = muster_army(catalog=catalog, request=request, model_geometries=config.model_geometries)
    assert army.roster_legality_report.is_legal
    assert sum(row.points for row in army.unit_points) == 485
    for unit in army.units:
        granted = unit.datasheet_id != "000002621"
        assert ("BATTLELINE" in unit.keywords) == granted
        assert "BATTLELINE" not in catalog.datasheet_by_id(unit.datasheet_id).effective_keywords
        for model in unit.own_models:
            assert ("BATTLELINE" in model.keywords) == granted
            assert (cult.KEYWORDS in model.keyword_assignment.source_ids) == granted
    bad = replace(request, force_disposition_id="purge-the-foe")
    assert not validate_roster_legality(catalog=catalog, request=bad).is_legal


@pytest.mark.parametrize("selection_id", ["jakhals", "goremongers"])
def test_cult_duplicate_limit_requires_catalog_grant(selection_id: str) -> None:
    config = config_for_cult()
    catalog = config.army_catalog
    assert catalog is not None
    request = config.army_muster_requests[0]
    unit = next(u for u in request.unit_selections if u.unit_selection_id == selection_id)
    price = next(p for p in request.unit_points if p.unit_selection_id == selection_id)
    without_grant = replace(
        catalog,
        detachments=tuple(
            replace(d, rule_source_ids=tuple(s for s in d.rule_source_ids if s != cult.KEYWORDS))
            if d.detachment_id == cult.DETACHMENT
            else d
            for d in catalog.detachments
        ),
    )
    copies = tuple(f"{selection_id}-{i}" for i in range(2, 8))
    for count in (6, 7):
        ids = copies[: count - 1]
        roster = replace(
            request,
            unit_selections=request.unit_selections
            + tuple(replace(unit, unit_selection_id=i) for i in ids),
            unit_points=request.unit_points
            + tuple(replace(price, unit_selection_id=i) for i in ids),
        )
        result = validate_roster_legality(
            catalog=catalog, request=roster, model_geometries=config.model_geometries
        )
        assert [v.violation_code for v in result.violations] == (
            [] if count == 6 else ["unit_limit_exceeded"]
        )
        control = validate_roster_legality(
            catalog=without_grant, request=roster, model_geometries=config.model_geometries
        )
        assert [v.violation_code for v in control.violations] == ["unit_limit_exceeded"]


@pytest.mark.parametrize("bodyguard", ["jakhals", "goremongers"])
def test_butcher_lord_bearer_and_mfm_attachment(bodyguard: str) -> None:
    from warhammer40k_core.engine.deployment_ability_queries import rules_unit_has_infiltrators
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.unit_abilities import unit_has_infiltrators

    config = config_for_cult(bodyguard=bodyguard)
    assert config.army_catalog is not None
    request = config.army_muster_requests[0]
    illegal = replace(
        request,
        enhancement_assignments=(),
        enhancement_point_values=(),
        detachment_selection=replace(request.detachment_selection, enhancement_ids=()),
    )
    report = validate_roster_legality(
        catalog=config.army_catalog, request=illegal, model_geometries=config.model_geometries
    )
    assert "attachment_declaration_invalid" in {v.violation_code for v in report.violations}
    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definitions[0]
    (formation,) = army.attached_units
    assert formation.attachment_source_ids == (
        request.enhancement_point_values[0].source_id + ":leader",
    )
    leader = next(u for u in army.units if u.datasheet_id == "000004103")
    assert unit_has_infiltrators(leader)
    view = rules_unit_view_by_id(state=state, unit_instance_id=leader.unit_instance_id)
    assert rules_unit_has_infiltrators(state=state, view=view) == (bodyguard == "goremongers")
    checkpoint = session.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )


@pytest.mark.parametrize("idol", [cult.RAGE, cult.WRATH, cult.BLOOD])
def test_cult_command_and_exact_replay(idol: str) -> None:
    session = play_cult(stop_after_first_choice=True, opening=idol)
    assert_exact_replay(session)
    _assert_idol_boundaries(session, config_for_cult(), idol)


def test_cult_two_rounds_and_exact_replay() -> None:
    play_cult(stop_after_first_choice=False)


def _assert_idol_boundaries(session: LocalGameSession, config: GameConfig, mode: str) -> None:
    from warhammer40k_core.core.attributes import Characteristic
    from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
    from warhammer40k_core.engine.battlefield_state import ModelPlacement
    from warhammer40k_core.engine.effects import EffectExpirationBoundary
    from warhammer40k_core.engine.phase import BattlePhase
    from warhammer40k_core.engine.runtime_modifiers import (
        AdvanceRollModifierContext,
        ChargeRollModifierContext,
        HitRollModifierContext,
        MovementBudgetModifierContext,
        SaveOptionModifierContext,
        WoundRollModifierContext,
    )
    from warhammer40k_core.engine.saves import SaveKind, SaveOption

    state = session.lifecycle.state
    assert state is not None
    assert config.army_catalog is not None
    friendly, enemy = state.army_definitions
    assert rule.available_idols(state, friendly.player_id, 1) == ()
    assert rule.available_idols(state, friendly.player_id, 2) == tuple(
        item for item in cult.OPTIONS if item[0] != mode
    )
    assert rule.available_idols(state, enemy.player_id, 2) == cult.OPTIONS
    emitter = next(u for u in friendly.units if u.datasheet_id == "000002621")
    cultists = next(u for u in friendly.units if u.datasheet_id == "000004076")
    unit_id = cultists.unit_instance_id
    model = cultists.own_models[0]
    enemy_id = next(u.unit_instance_id for u in enemy.units if u.datasheet_id == "000004076")
    assert not rule.active(state, enemy_id, mode)
    profile = next(
        p
        for w in config.army_catalog.wargear
        if w.wargear_id in model.wargear_ids
        for p in w.weapon_profiles
    )
    bindings = rule.runtime_contribution()
    hit = HitRollModifierContext(
        state, unit_id, model.model_instance_id, enemy_id, profile, BattlePhase.FIGHT
    )
    wound = WoundRollModifierContext(
        state, BattlePhase.FIGHT, unit_id, model.model_instance_id, enemy_id, profile, 4, 4
    )
    assert bindings.hit_roll_modifier_bindings[0].handler(hit) == int(mode == cult.RAGE)
    assert bindings.wound_roll_modifier_bindings[0].handler(wound) == int(mode == cult.RAGE)
    move = MovementBudgetModifierContext(
        state, unit_id, model.model_instance_id, model.characteristic(Characteristic.MOVEMENT)
    )
    expected = (1,) if mode == cult.WRATH else ()
    assert (
        tuple(m.operand for m in bindings.movement_budget_modifier_bindings[0].handler(move))
        == expected
    )
    advance = bindings.advance_roll_modifier_bindings[0].handler(
        AdvanceRollModifierContext(state, unit_id, ())
    )
    assert tuple(m.operand for m in advance) == expected
    charge = bindings.charge_roll_modifier_bindings[0].handler(
        ChargeRollModifierContext(state, unit_id, ())
    )
    assert tuple(m.operand for m in charge) == expected
    save = bindings.save_option_modifier_bindings[0].handler
    armour = SaveOption(SaveKind.ARMOUR, 6, 6, 0)
    options = save(SaveOptionModifierContext(state, unit_id, (armour,)))
    assert tuple(o.target_number for o in options if o.save_kind is SaveKind.INVULNERABLE) == (
        (4,) if mode == cult.BLOOD else ()
    )
    better = SaveOption(SaveKind.INVULNERABLE, 3, 3, 0)
    retained_armour, retained_save = save(
        SaveOptionModifierContext(state, unit_id, (armour, better))
    )
    assert retained_armour == armour
    assert retained_save.save_kind is SaveKind.INVULNERABLE
    assert retained_save.target_number == better.target_number
    assert retained_save.characteristic_target_number == better.characteristic_target_number
    assert (retained_save.characteristic_trace is not None) == (mode == cult.BLOOD)
    battlefield = state.battlefield_state
    assert battlefield is not None
    placement = battlefield.unit_placement_by_id(unit_id)
    diameter = emitter.own_models[0].base_size.diameter_mm
    assert diameter is not None
    for delta in (-0.001, 0.001):
        moved: list[ModelPlacement] = []
        for i, position in enumerate(placement.model_placements):
            other = next(
                m for m in cultists.own_models if m.model_instance_id == position.model_instance_id
            )
            size = other.base_size.diameter_mm
            assert size is not None
            x = 10.9 + (diameter + size) / 50.8 + 6 + delta + i * 1.7
            moved.append(replace(position, pose=Pose.at(x, 56.5)))
        state.replace_battlefield_state(
            battlefield.with_unit_placement(replace(placement, model_placements=tuple(moved)))
        )
        assert rule.active(state, unit_id, mode) is (delta < 0)
    state.replace_battlefield_state(battlefield)
    (effect,) = (e for e in state.persisting_effects if e.source_rule_id == rule.HOOK)
    for actor in (enemy.player_id, friendly.player_id):
        expired = state.expire_persisting_effects_at_boundary(
            EffectExpirationBoundary.phase_start(
                battle_round=2, phase=BattlePhaseKind.COMMAND, player_id=actor
            )
        )
        assert (effect in expired) == (actor == friendly.player_id)
        assert rule.active(state, unit_id, mode) == (actor == enemy.player_id)
