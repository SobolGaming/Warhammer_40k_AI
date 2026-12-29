"""Horrifying Beauty through a real Charge-to-Fight session boundary."""

from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
from tests.support.faction_batch01 import (
    Scene,
    anchor,
    events,
    locate,
    scene,
    selection,
)
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section11_fixtures import begin
from tests.support.selected_source_index_fixtures import catalog_and_ability_sources
from tests.support.wahapedia_source_fixtures import (
    bridge_package_id,
    catalog_package_id,
    catalog_version,
)
from warhammer40k_core.adapters.event_stream import EventStreamCursor
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
)
from warhammer40k_core.engine.battle_shock import BattleShockResult, BattleShockResultPayload
from warhammer40k_core.engine.battle_shock_resolution import BATTLE_SHOCK_MODIFIER_APPLICATION_EVENT
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    army_rule,
    shadow_objective_authority,
)
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlContext,
    ObjectiveControlTiming,
    resolve_objective_control,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_package
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_detachments_2026_27,
)
from warhammer40k_core.rules.wahapedia_bridge import (
    ModelHeightOverride,
    build_wahapedia_canonical_bridge_artifacts,
)
from warhammer40k_core.rules.wahapedia_bridge_defaults import DEFAULT_HEIGHT_OVERRIDES
from warhammer40k_core.rules.wahapedia_datasheet_ability_bridge import bridge_datasheet_abilities

DAEMONETTES = "000001142"
BLOODLETTERS = "000001114"


@pytest.fixture(scope="module")
def horrifying_beauty_definitions(selected_army_source_index: Path | None) -> Section02Definitions:
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th.july_faction_packs_2026_07 import (  # noqa: E501
        daemonettes_horrifying_beauty,
    )

    heights = tuple(
        ModelHeightOverride(
            datasheet_id=sheet_id,
            model_name=name,
            height=30.0,
            height_units=GeometrySourceUnits.MILLIMETERS,
            height_source_id=f"test:horrifying-beauty:{name.lower()}:height",
            height_document_reference="Test-only height for native Engagement Range",
            reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
            evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
        )
        for sheet_id, names in (
            (DAEMONETTES, ("Daemonettes", "Alluress")),
            (BLOODLETTERS, ("Bloodletters", "Bloodreaper")),
        )
        for name in names
    )
    source_artifacts, ability_sources = catalog_and_ability_sources(
        selected_army_source_index,
        catalog_ids=(DAEMONETTES, BLOODLETTERS),
        ability_ids=(DAEMONETTES,),
    )
    tables = build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=source_artifacts,
        bridge_package_id=bridge_package_id(),
        datasheet_ids=(DAEMONETTES, BLOODLETTERS),
        height_overrides=(*DEFAULT_HEIGHT_OVERRIDES, *heights),
    )
    package = build_canonical_catalog_package(
        package_id=catalog_package_id(), catalog_version=catalog_version(), source_artifacts=tables
    )
    catalog = package.army_catalog
    stock = catalog.datasheet_by_id(DAEMONETTES)
    source_rows = bridge_datasheet_abilities(
        source_artifacts=ability_sources, datasheet_ids=(DAEMONETTES,)
    )
    predecessor = next(row.descriptor for row in source_rows if row.source_row_id == "000001142:4")
    ability = daemonettes_horrifying_beauty.reviewed_ability(predecessor)
    sheet = replace(
        stock,
        abilities=tuple(
            ability if row.ability_id == ability.ability_id else row for row in stock.abilities
        ),
    )
    catalog = replace(
        catalog, datasheets=tuple(sheet if row is stock else row for row in catalog.datasheets)
    )
    source = next(
        row
        for row in faction_detachments_2026_27.detachment_rows()
        if row.detachment_id == "cavalcade-of-chaos"
    )
    detachment = DetachmentDefinition(
        canonical_detachment_id=source.detachment_id,
        detachment_id=source.detachment_id,
        name=source.name,
        faction_id=catalog.factions[0].faction_id,
        detachment_point_cost=source.detachment_point_cost,
        unit_datasheet_ids=(BLOODLETTERS, DAEMONETTES),
        force_disposition_ids=("purge-the-foe", "take-and-hold"),
        source_ids=source.source_ids,
    )
    return Section02Definitions(
        replace(package, army_catalog=replace(catalog, detachments=(detachment,))), 0.0
    )


def _fight_setup(d: Section02Definitions, active: str, rng_seed_label: str) -> Scene:
    battle = scene(
        d,
        tuple(selection(d, DAEMONETTES, name) for name in ("first", "second")),
        tuple(selection(d, BLOODLETTERS, name) for name in ("at-half", "below-half", "far")),
        phase=BattlePhase.CHARGE,
        active=active,
        seed="horrifying-beauty",
        rng_seed_label=rng_seed_label,
        detachment_id_by_faction={"CD": "cavalcade-of-chaos"},
    )
    for unit_id, x, y, column_step in (
        ("own:first", 27.1, 18.3, -1.3),
        ("own:second", 30.9, 18.3, 1.3),
        ("foe:at-half", 28.35, 17.0, 1.3),
        ("foe:below-half", 28.35, 23.5, 1.3),
        ("foe:far", 48.0, 28.0, 1.3),
    ):
        locate(
            battle,
            unit_id,
            tuple(
                Pose.at(x + column_step * (index % 2), y + 1.3 * (index // 2))
                for index in range(10)
            ),
        )
    anchor(battle)
    for unit_id, remaining in (("foe:at-half", 5), ("foe:below-half", 4)):
        destroy_models_with_recorded_mortal_wounds(
            state=battle.state,
            decisions=battle.session.lifecycle.decision_controller,
            unit_instance_id=unit_id,
            model_instance_ids=battle.units[unit_id].own_model_ids()[remaining:],
            application_id=f"fixture:horrifying-beauty:{unit_id}",
            destroying_player_id="owner",
        )
    return battle


@pytest.mark.parametrize(
    ("active", "seed"),
    [("owner", "horrifying-beauty:boundary:18"), ("opponent", "horrifying-beauty:boundary:5")],
    ids=["owner-turn", "opponent-turn"],
)
def test_horrifying_beauty_resolves_once_per_engaged_enemy_before_fight_selection(
    horrifying_beauty_definitions: Section02Definitions,
    active: str,
    seed: str,
) -> None:
    battle = _fight_setup(horrifying_beauty_definitions, active, seed)
    targets = ("foe:at-half", "foe:below-half")
    for source in ("own:first", "own:second"):
        assert (
            current_physically_engaged_enemy_rules_unit_ids(
                state=battle.state, unit_instance_id=source
            )
            == targets
        )
    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    assert battle.state.current_battle_phase is BattlePhase.CHARGE
    assert events(session, "battle_shock_test_resolved") == []
    before = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(before)
    for current in (session, restored):
        begin(current)
        assert current.lifecycle.state is not None
        assert current.lifecycle.state.current_battle_phase is BattlePhase.FIGHT
        event_types = [
            event.event_type for event in current.lifecycle.decision_controller.event_log.records
        ]
        fight_start = event_types.index("fight_phase_started")
        assert event_types[:fight_start].count("battle_shock_test_resolved") == 2
        history = events(current, "battle_shock_test_resolved")
        results = [
            BattleShockResult.from_payload(
                cast(BattleShockResultPayload, row["battle_shock_result"])
            )
            for row in history
        ]
        assert tuple(result.request.unit_instance_id for result in results) == targets
        assert [row["active_player_id"] for row in history] == [active, active]
        strength = [result.request.below_half_strength_context for result in results]
        assert [row.current_model_count for row in strength] == [5, 4]
        assert [row.starting_model_count for row in strength] == [10, 10]
        assert [result.request.leadership_target for result in results] == [7, 7]
        assert [result.modified_roll.unmodified.value for result in results] == [7, 7]
        assert [result.total for result in results] == [7, 6]
        assert [result.passed for result in results] == [True, False]
        assert current.lifecycle.state.battle_shocked_unit_ids == ["foe:below-half"]
        assert (
            ReplayRunner.from_payload(current.replay_artifact(artifact_id="horrifying-beauty"))
            .run()
            .reproduced_exactly
        )
    for player_id in ("owner", "opponent"):
        assert session.events_since(EventStreamCursor(), viewer_player_id=player_id) == (
            restored.events_since(EventStreamCursor(), viewer_player_id=player_id)
        )
        assert session.view(viewer_player_id=player_id) == restored.view(viewer_player_id=player_id)
    after = session.to_persistence_payload()
    assert after == restored.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(after).to_persistence_payload() == after


def test_horrifying_beauty_uses_one_fight_start_shadow_snapshot(
    horrifying_beauty_definitions: Section02Definitions,
) -> None:
    definitions = horrifying_beauty_definitions
    catalog = definitions.package.army_catalog
    definitions = replace(
        definitions,
        package=replace(
            definitions.package,
            army_catalog=replace(
                catalog,
                factions=tuple(
                    replace(row, faction_id="chaos-daemons") for row in catalog.factions
                ),
                detachments=tuple(
                    replace(row, faction_id="chaos-daemons") for row in catalog.detachments
                ),
            ),
        ),
    )
    names = ("first", "second")
    battle = scene(
        definitions,
        tuple(selection(definitions, DAEMONETTES, name) for name in names),
        tuple(selection(definitions, BLOODLETTERS, name) for name in names),
        phase=BattlePhase.CHARGE,
        seed="review:objective:fixture-39",
        rng_seed_label="review:objective:17",
    )
    for unit_id, x, y, column_step in (
        ("own:first", 28.0, 19.4, -1.3),
        ("foe:first", 30.0, 19.4, 1.3),
        ("own:second", 27.0, 32.9, -1.3),
        ("foe:second", 29.0, 28.0, 1.3),
    ):
        locate(
            battle,
            unit_id,
            tuple(
                Pose.at(x + column_step * (index % 2), y + 1.3 * (index // 2))
                for index in range(10)
            ),
        )
    anchor(battle)
    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    audit = session.lifecycle.to_payload().get("runtime_content_audit")
    assert audit is not None
    hook_ids = audit["battle_shock_hook_ids"]
    assert isinstance(hook_ids, list)
    assert army_rule.JULY_HOOK_ID in hook_ids

    targets = ("foe:first", "foe:second")
    assert battle.state.battle_shocked_unit_ids == []
    for target in targets:
        assert not army_rule.unit_within_shadow_of_chaos(
            state=battle.state, player_id="owner", unit_instance_id=target
        )
    # A hypothetical change in control cannot rewrite the Charge opening.
    opening = army_rule.shadow_regions_for_player(state=battle.state, player_id="owner")
    assert army_rule.ShadowRegion.NO_MANS_LAND not in opening
    assert (
        army_rule.shadow_regions_for_player(
            state=battle.state, player_id="owner", battle_shocked_unit_ids=(targets[0],)
        )
        == opening
    )

    restored = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    for current in (session, restored):
        begin(current)
        state = current.lifecycle.state
        assert state is not None
        assert state.current_battle_phase is BattlePhase.FIGHT
        history = events(current, "battle_shock_test_resolved")
        results = [
            BattleShockResult.from_payload(
                cast(BattleShockResultPayload, row["battle_shock_result"])
            )
            for row in history
        ]
        assert tuple(result.request.unit_instance_id for result in results) == targets
        strength = [result.request.below_half_strength_context for result in results]
        assert [(row.current_model_count, row.starting_model_count) for row in strength] == [
            (10, 10),
            (10, 10),
        ]
        assert [result.request.leadership_target for result in results] == [7, 7]
        assert [result.modified_roll.unmodified.value for result in results] == [6, 7]
        assert [result.total for result in results] == [6, 7]
        assert [result.passed for result in results] == [False, True]
        assert state.battle_shocked_unit_ids == [targets[0]]
        # The actual first failure removes enough OC to give the Daemons half
        # the markers now, but both tests use the same Fight opening.
        live = resolve_objective_control(
            ObjectiveControlContext.from_game_state(
                state,
                timing=ObjectiveControlTiming.PHASE_END,
                phase=BattlePhase.FIGHT,
                ruleset_descriptor=state.runtime_ruleset_descriptor(),
            )
        )
        assert shadow_objective_authority.controls_at_least_half(
            objective_record=live,
            objective_ids=shadow_objective_authority.no_mans_land_objective_ids(state),
            player_id="owner",
        )
        assert army_rule.ShadowRegion.NO_MANS_LAND not in army_rule.shadow_regions_for_player(
            state=state, player_id="owner"
        )
        modifiers = events(current, BATTLE_SHOCK_MODIFIER_APPLICATION_EVENT)
        assert [row["phase_start_battle_shocked_unit_ids"] for row in modifiers] == [[], []]
        assert [row["battle_shock_modifier_applications"] for row in modifiers] == [[], []]
        assert not any(
            row["decision_type"] == "select_mortal_wound_model"
            for row in events(current, "decision_requested")
        )
        assert events(current, "chaos_daemons_daemonic_terror_mortal_wounds_applied") == []
        assert events(current, "fight_phase_started")
        assert (
            ReplayRunner.from_payload(
                current.replay_artifact(artifact_id="horrifying-beauty-shadow")
            )
            .run()
            .reproduced_exactly
        )

    after = session.to_persistence_payload()
    assert restored.to_persistence_payload() == after
    assert LocalGameSession.from_persistence_payload(after).to_persistence_payload() == after
