"""Horrifying Beauty through a real Charge-to-Fight session boundary."""

from dataclasses import replace
from typing import cast

import pytest
from tools.ability_support_sources import load_ability_support_sources
from tools.generate_ability_support_matrix import DEFAULT_SOURCE_JSON_DIR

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
def horrifying_beauty_definitions() -> Section02Definitions:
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
    source_artifacts = load_ability_support_sources(DEFAULT_SOURCE_JSON_DIR)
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
        source_artifacts=source_artifacts, datasheet_ids=(DAEMONETTES,)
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
