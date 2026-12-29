"""Verify December source identity and active, conditional damage coverage."""

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from tests.factions.chaos_daemons.december_formation import (
    before_deployment,
    formation_model_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import (
    assert_selected_datasheet_binding,
    exact_restore,
)
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import assert_replay, enrapturess_config, resume
from tests.factions.chaos_daemons.horror_leaders import BLUE, horror_roster
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import move_payload
from warhammer40k_core.adapters.capability_manifest_runtime import (
    validate_selected_ability_runtime_evidence,
)
from warhammer40k_core.core.datasheet import CatalogAbilitySupport, DatasheetDefinition
from warhammer40k_core.engine.ability_coverage import (
    AbilityCoverageSupportStage,
    ability_coverage_row_for_descriptor,
    ability_coverage_rows_from_catalog,
)
from warhammer40k_core.engine.faction_content.feel_no_pain_sources import (
    feel_no_pain_sources_for_damage,
)
from warhammer40k_core.engine.faction_content.runtime_evidence import (
    RuntimeEvidenceProvider,
    active_runtime_evidence_inventory,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    discordant_disruption,
    model_sacrifice,
    shooting_disruption,
    sorcerous_syphon,
    swallow_energy,
    tormentbringer,
)
from warhammer40k_core.engine.fight_unit_selected_hooks import FightModelSacrifice
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("attached", [False, True])
def test_selected_damage_evidence_is_distinct_from_current_grant(attached: bool) -> None:
    config = epitome_daemonettes_config(attached=attached)
    life, units = _epitome_scene(config)
    catalog = config.army_catalog
    assert catalog is not None
    sheet = catalog.datasheet_by_id(swallow_energy.DATASHEET)
    (ability,) = (a for a in sheet.abilities if a.ability_id == swallow_energy.ABILITY)
    row = ability_coverage_row_for_descriptor(
        catalog_id=catalog.catalog_id,
        datasheet_id=sheet.datasheet_id,
        datasheet_name=sheet.name,
        ability=ability,
    )
    assert row.runtime_consumer_ids == (swallow_energy.ABILITY,)
    for current in (life, exact_restore(life)):
        bundle = runtime_content_bundle(current)
        active = bundle.activation
        other = replace(
            active,
            selected_datasheet_ids=tuple(
                v for v in active.selected_datasheet_ids if v != sheet.datasheet_id
            ),
        )
        foreign = replace(
            active,
            source_package_ids=tuple(
                v for v in active.source_package_ids if v != catalog.source_package_id
            ),
        )
        assert_selected_datasheet_binding(
            config,
            bundle,
            datasheet_id=sheet.datasheet_id,
            ability_id=ability.ability_id,
            source=swallow_energy.SOURCE,
            provider=RuntimeEvidenceProvider.DATASHEET_FEEL_NO_PAIN,
            invalid=(replace(bundle, activation=other), replace(bundle, activation=foreign)),
            catalog_support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
        )
        assert current.state is not None
        for name in ("epitome", "daemonettes", "belakor"):
            for mid in units[name].own_model_ids():
                grants = feel_no_pain_sources_for_damage(state=current.state, model_instance_id=mid)
                assert any(g.source_id == swallow_energy.SOURCE for g in grants) is (
                    attached and name != "belakor"
                )

    if attached:
        session = resume(formation_session(life))
        opening = begin(session)
        assert (opening.actor_id, opening.decision_type) == (
            "player-a",
            "select_faction_rule_shooting_phase_start_option",
        )
        bundle = runtime_content_bundle(session.lifecycle)
        hooks = bundle.shooting_phase_start_hook_registry
        fascination = shooting_disruption.FASCINATION.binding()
        sibling = shooting_disruption.MISCHIEF.binding()
        assert fascination in hooks.bindings
        changed = replace(fascination, result_handler=sibling.result_handler)
        wrong = replace(
            bundle,
            shooting_phase_start_hook_registry=replace(
                hooks, bindings=tuple(changed if b == fascination else b for b in hooks.bindings)
            ),
            hook_bindings_by_event={
                event: tuple(entry for entry in entries if entry.binding != fascination)
                for event, entries in bundle.hook_bindings_by_event.items()
            },
        )
        expected = active_runtime_evidence_inventory(bundle)
        invalid = active_runtime_evidence_inventory(wrong)
        assert expected.evidence_ids - invalid.evidence_ids == {fascination.hook_id}
        validate_selected_ability_runtime_evidence(
            ability_rows=(row,), expected_active_evidence=expected, active_evidence=invalid
        )
        assert (
            choose(session, "decline", result_id="decline-disruption").decision_type
            == "select_shooting_unit"
        )
        assert_replay(session)


@pytest.mark.parametrize(
    ("sheet_id", "slug"),
    [
        ("000002583", "exploding-horrors"),
        ("000001119", "sorcerous-barrages"),
        ("000001647", "horrible-fascination"),
        ("000001647", "swallow-energy"),
        ("000001118", "mischief-and-confusion"),
    ],
)
def test_december_hooks_require_the_complete_reviewed_descriptor(sheet_id: str, slug: str) -> None:
    catalog = epitome_daemonettes_config(attached=False).army_catalog
    assert catalog is not None
    sheet = catalog.datasheet_by_id(sheet_id)
    (ability,) = (a for a in sheet.abilities if a.ability_id == sheet_id + ":" + slug)
    for candidate in (
        ability,
        replace(ability, source_id=ability.source_id + ":drift"),
        replace(ability, effect_description=ability.effect_description + "!"),
    ):
        row = ability_coverage_row_for_descriptor(
            catalog_id=catalog.catalog_id,
            datasheet_id=sheet_id,
            datasheet_name=sheet.name,
            ability=candidate,
        )
        assert (row.support_stage is AbilityCoverageSupportStage.ENGINE_CONSUMED) is (
            candidate == ability
        )
        assert bool(row.runtime_consumer_ids) is (candidate == ability)
    with pytest.raises(GameLifecycleError, match="Descriptor consumer datasheet"):
        ability_coverage_row_for_descriptor(
            catalog_id=catalog.catalog_id,
            datasheet_id="000001120",
            datasheet_name="Lord of Change",
            ability=ability,
        )


def test_registered_split_and_barrage_hooks_keep_their_physical_rules_on_restore() -> None:
    config = horror_roster(sorcerous_syphon.DATASHEET, BLUE, attached=False)
    life, units = formation_model_scene(
        config=config,
        poses={
            "leader": (Pose.at(40.5, 45),),
            "guard": tuple(Pose.at(28 - 1.35 * i, y) for y in (54, 55.5) for i in range(5)),
            "belakor": (Pose.at(31, 54),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    session = resume(formation_session(life))
    for i, actor in enumerate(("player-a", "player-b")):
        move = begin(session)
        assert (move.actor_id, move.decision_type) == (actor, "submit_movement_proposal")
        status = session.submit_parameterized_payload(
            request_id=move.request_id, payload=move_payload(move), result_id=f"pile-{i}"
        )
        assert status.status_kind == LifecycleStatusKind.WAITING_FOR_DECISION
    opening = begin(session)
    assert opening.actor_id == "player-a"
    assert opening.decision_type == "select_fight_activation"
    request = choose(
        session, "fight:normal:" + units["guard"].unit_instance_id, result_id="activate-blue"
    )
    assert request.decision_type == "submit_melee_declaration"
    assert_replay(session)
    catalog = config.army_catalog
    assert catalog is not None
    rows = tuple(
        row
        for row in ability_coverage_rows_from_catalog(
            catalog=catalog, datasheet_ids=("000002583", "000001119")
        )
        if row.ability_id in (model_sacrifice.ABILITY, sorcerous_syphon.BARRAGES_ABILITY)
    )
    assert len(rows) == 2
    bundle = runtime_content_bundle(session.lifecycle)
    expected = active_runtime_evidence_inventory(runtime_content_bundle(life))
    assert expected == active_runtime_evidence_inventory(bundle)
    validate_selected_ability_runtime_evidence(
        ability_rows=rows,
        expected_active_evidence=expected,
        active_evidence=active_runtime_evidence_inventory(bundle),
    )
    grants = bundle.fight_unit_selected_grant_hook_registry
    (binding,) = (b for b in grants.bindings if b.hook_id == model_sacrifice.HOOK)
    rule = binding.handler
    assert isinstance(rule, FightModelSacrifice)
    assert rule.threshold == 4
    assert rule.materialization_id == "horror-materialization:brimstone-horror"
    turn = bundle.turn_end_hook_registry
    (area,) = (b for b in turn.all_bindings() if b.source_id == sorcerous_syphon.BARRAGES_SOURCE)
    bad_turn = replace(
        turn,
        bindings=tuple(
            replace(b, history_validator=None) if b == area else b for b in turn.all_bindings()
        ),
    )
    invalid = [
        replace(
            bundle,
            turn_end_hook_registry=bad_turn,
            hook_bindings_by_event={
                event: tuple(entry for entry in bindings if entry.binding != area)
                for event, bindings in bundle.hook_bindings_by_event.items()
            },
        )
    ]
    for altered in (
        replace(rule, threshold=5),
        replace(rule, materialization_id="horror-materialization:blue-horror"),
    ):
        bad_grants = replace(
            grants,
            bindings=tuple(
                replace(b, handler=altered) if b == binding else b for b in grants.bindings
            ),
        )
        invalid.append(
            replace(
                bundle,
                fight_unit_selected_grant_hook_registry=bad_grants,
                hook_bindings_by_event={
                    event: tuple(entry for entry in bindings if entry.binding != binding)
                    for event, bindings in bundle.hook_bindings_by_event.items()
                },
            )
        )
    for wrong in invalid:
        with pytest.raises(GameLifecycleError, match="inactive runtime consumer"):
            validate_selected_ability_runtime_evidence(
                ability_rows=rows,
                expected_active_evidence=expected,
                active_evidence=active_runtime_evidence_inventory(wrong),
            )


@pytest.mark.parametrize("mirror", [False, True])
def test_reviewed_damage_hooks_require_their_own_interruption_and_completion(mirror: bool) -> None:
    config = (
        epitome_daemonettes_config(attached=True)
        if mirror
        else horror_roster(sorcerous_syphon.DATASHEET, BLUE, attached=False)
    )
    catalog = config.army_catalog
    assert catalog is not None
    sheets = (swallow_energy.DATASHEET,) if mirror else (sorcerous_syphon.DATASHEET, BLUE)
    rows = ability_coverage_rows_from_catalog(catalog=catalog, datasheet_ids=sheets)
    life = before_deployment(config)
    bundle = runtime_content_bundle(exact_restore(life))
    expected = active_runtime_evidence_inventory(runtime_content_bundle(life))
    assert expected == active_runtime_evidence_inventory(bundle)
    registry = bundle.mortal_wound_feel_no_pain_hook_registry
    sources = (
        (shooting_disruption.FASCINATION.source,)
        if mirror
        else (model_sacrifice.SOURCE, sorcerous_syphon.BARRAGES_SOURCE)
    )
    for source in sources:
        (original,) = (b for b in registry.bindings if b.source_id == source)
        (record,) = (
            r for r in expected.records if r.source_id == source and r.owner_content_id in sheets
        )
        (row,) = (r for r in rows if record.evidence_id in r.runtime_consumer_ids)
        sibling = next(
            b
            for b in registry.bindings
            if b.source_id in (model_sacrifice.SOURCE, shooting_disruption.FASCINATION.source)
            and b.source_id != source
        )
        for altered in (
            None,
            replace(original, completion_handler=None),
            replace(original, handler=sibling.handler),
        ):
            changed = replace(
                bundle,
                mortal_wound_feel_no_pain_hook_registry=replace(
                    registry,
                    bindings=tuple(
                        candidate
                        for b in registry.bindings
                        if (candidate := altered if b == original else b) is not None
                    ),
                ),
                hook_bindings_by_event={
                    event: tuple(entry for entry in entries if entry.binding != original)
                    for event, entries in bundle.hook_bindings_by_event.items()
                },
            )
            actual = active_runtime_evidence_inventory(changed)
            with pytest.raises(GameLifecycleError, match="inactive runtime consumer"):
                validate_selected_ability_runtime_evidence(
                    ability_rows=(row,), expected_active_evidence=expected, active_evidence=actual
                )
            validate_selected_ability_runtime_evidence(
                ability_rows=tuple(other for other in rows if other != row),
                expected_active_evidence=expected,
                active_evidence=actual,
            )


def test_shooting_disruption_evidence_requires_its_own_hit_modifier() -> None:
    config = replace(epitome_daemonettes_config(attached=True), private_rng_seed="05" * 32)
    life, units = _epitome_scene(config)
    bundle = runtime_content_bundle(exact_restore(life))
    expected = active_runtime_evidence_inventory(runtime_content_bundle(life))
    assert expected == active_runtime_evidence_inventory(bundle)
    registry = bundle.runtime_modifier_registry
    bindings = registry.all_hit_roll_bindings()
    for rule, other in (
        (shooting_disruption.FASCINATION, shooting_disruption.MISCHIEF),
        (shooting_disruption.MISCHIEF, shooting_disruption.FASCINATION),
    ):
        original = rule.modifier()
        assert original in bindings
        assert other.modifier() in bindings
        for altered in (
            None,
            replace(original, handler=other.hit),
            replace(original, source_id=other.source),
        ):
            changed = replace(
                bundle,
                runtime_modifier_registry=replace(
                    registry,
                    hit_roll_modifier_bindings=tuple(
                        candidate
                        for b in bindings
                        if (candidate := altered if b == original else b) is not None
                    ),
                ),
            )
            actual = active_runtime_evidence_inventory(changed)
            assert not actual.records_for_evidence_id(rule.hook)
            assert actual.records_for_evidence_id(other.hook) == expected.records_for_evidence_id(
                other.hook
            )
            assert actual.records_for_evidence_id(
                swallow_energy.ABILITY
            ) == expected.records_for_evidence_id(swallow_energy.ABILITY)

    session = resume(formation_session(life))
    (choice,) = (o for o in begin(session).options if o.option_id != "decline")
    pending = choose(session, choice.option_id, result_id="disrupt")
    assert pending.decision_type == "select_shooting_unit"
    state = session.lifecycle.state
    assert state is not None
    (effect,) = (
        e
        for e in state.persisting_effects
        if e.source_rule_id == shooting_disruption.FASCINATION.source
    )
    assert effect.target_unit_instance_ids == (units["belakor"].unit_instance_id,)
    assert isinstance(effect.effect_payload, dict)
    assert effect.effect_payload["effect_kind"] == "attacking_unit_hit_penalty"
    session = resume(session)
    choose(session, "complete_shooting_phase", result_id="finish")
    finished = session.lifecycle
    assert finished.state is not None
    assert finished.state.current_battle_phase is BattlePhase.CHARGE
    assert effect not in finished.state.persisting_effects
    assert active_runtime_evidence_inventory(runtime_content_bundle(finished)) == expected
    stale = deepcopy(finished.to_payload())
    stale["state"]["persisting_effects"].append(effect.to_payload())
    with pytest.raises(GameLifecycleError, match="Shooting disruption effect inventory"):
        GameLifecycle.from_payload(stale)
    assert_replay(session)


def _epitome_scene(config: GameConfig) -> tuple[GameLifecycle, dict[str, UnitInstance]]:
    return formation_model_scene(
        config=config,
        poses={
            "epitome": (Pose.at(27.8, 55),),
            "daemonettes": tuple(Pose.at(30 + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )


def test_equipped_grants_cannot_exchange_friendly_and_enemy_handlers() -> None:
    config = enrapturess_config(attached=False, solo=True, seed="01")
    catalog = config.army_catalog
    assert catalog is not None
    life = before_deployment(config)
    restored = runtime_content_bundle(exact_restore(life))
    expected = active_runtime_evidence_inventory(runtime_content_bundle(life))
    assert expected == active_runtime_evidence_inventory(restored)
    modifiers = restored.runtime_modifier_registry
    bindings = modifiers.all_weapon_profile_bindings()
    assert not expected.records_for_evidence_id(tormentbringer.SOURCE)
    (sibling,) = tormentbringer.runtime_contribution().weapon_profile_modifier_bindings
    (original,) = (b for b in bindings if b.modifier_id == discordant_disruption.SOURCE)
    (record,) = expected.records_for_evidence_id(original.modifier_id)
    for wrong in (
        replace(original, handler=sibling.handler),
        replace(original, source_id=sibling.source_id),
    ):
        changed = replace(
            restored,
            runtime_modifier_registry=replace(
                modifiers,
                weapon_profile_modifier_bindings=tuple(
                    wrong if b == original else b for b in bindings
                ),
            ),
        )
        actual = active_runtime_evidence_inventory(changed)
        assert record not in actual.records
        assert expected.evidence_ids - actual.evidence_ids == {original.modifier_id}
    assert record.provider is RuntimeEvidenceProvider.WEAPON_PROFILE_MODIFIER
    assert record.source_id == original.source_id
    assert record.owner_content_id == discordant_disruption.DATASHEET


def test_equipped_grants_pin_the_full_source_on_both_physical_owners() -> None:
    catalog = enrapturess_config(attached=False, solo=True, seed="01").army_catalog
    assert catalog is not None
    stock = json.loads(
        Path("data/source_audits/tormentbringer_2026_12/solo-v1008.json").read_bytes()
    )
    for sheet, source in (
        (DatasheetDefinition.from_payload(stock["datasheet"]), tormentbringer.SOURCE),
        (catalog.datasheet_by_id(discordant_disruption.DATASHEET), discordant_disruption.SOURCE),
    ):
        (ability,) = (a for a in sheet.abilities if a.source_id == source)
        for candidate in (
            ability,
            replace(ability, source_id=source + ":drift"),
            replace(ability, effect_description=ability.effect_description + "!"),
        ):
            row = ability_coverage_row_for_descriptor(
                catalog_id=catalog.catalog_id,
                datasheet_id=sheet.datasheet_id,
                datasheet_name=sheet.name,
                ability=candidate,
            )
            assert row.runtime_consumer_ids == ((source,) if candidate == ability else ())
