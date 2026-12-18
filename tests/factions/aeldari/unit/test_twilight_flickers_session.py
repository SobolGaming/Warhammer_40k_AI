"""Twilight Flickers stratagems through the live session, including CP spend.

The geometry-backed catalog in this checkout has no Troupe or Starweaver
datasheet. Targets are real mustered Aeldari models carrying the keywords the
December card prints for each stratagem.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from tests.factions.aeldari.anvanth_v995 import component_detachment_definitions
from tests.support.faction_batch01 import Scene, anchor, events, locate, request, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section03_fixtures import grid
from tests.support.section12_fixtures import submit_move
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.list_validation import DetachmentSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    aeldari_acrobatic_detachments as acrobatic,
)

RANGERS = "000000592"
INFRACTORS = "000004080"
OWNER = "own:body"
ENEMY = "foe:enemy"


@pytest.mark.parametrize("accept", [True, False])
def test_presaged_rehearsal_spends_one_cp_and_decline_does_not(accept: bool) -> None:
    battle = _battle(BattlePhase.FIGHT, troupe=True)
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="twilight:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    anchor(battle)
    pending = _advance_to_stratagem(battle.session)
    (option,) = (row for row in pending.options if ":presaged-rehearsal:" in row.option_id)
    assert option.option_id.endswith(f":target:{OWNER}")
    saved = json.loads(json.dumps(battle.session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    status = restored.submit_option(
        request_id=pending.request_id,
        option_id=option.option_id if accept else "decline_stratagem_window",
        result_id=f"presaged:{accept}",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    state = restored.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == int(not accept)
    assert len(events(restored, "stratagem_used")) == int(accept)
    assert len(state.persisting_effects_for_unit(OWNER)) == int(accept)
    if accept:
        assert "Lance" in json.dumps(state.persisting_effects_for_unit(OWNER)[0].to_payload())
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="presaged")).run()
    assert replay.reproduced_exactly, replay.to_payload()


def test_presaged_rehearsal_is_not_offered_to_a_non_troupe() -> None:
    battle = _battle(BattlePhase.FIGHT, troupe=False)
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="twilight:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    anchor(battle)
    pending = request(battle.session.advance_until_decision_or_terminal())
    assert not any(":presaged-rehearsal:" in row.option_id for row in pending.options)
    assert battle.state.command_point_total("owner") == 1


def test_second_acrobatic_detachment_fails_legal_mustering() -> None:
    definitions = _definitions()
    catalog = definitions.package.army_catalog
    legal = _muster(definitions, ("twilight-flickers",))
    assert legal.detachment_selection.detachment_ids == ("twilight-flickers",)
    with pytest.raises(ArmyMusteringError, match="construction"):
        muster_army(
            catalog=catalog,
            request=replace(
                _request(definitions, ("twilight-flickers", "fateful-performance")),
            ),
            model_geometries=definitions.package.model_geometries,
        )


def _definitions() -> Section02Definitions:
    base = component_detachment_definitions("path-of-the-outcast")
    catalog = base.package.army_catalog
    path = next(row for row in catalog.detachments if row.detachment_id == "path-of-the-outcast")
    added = tuple(
        replace(
            path,
            detachment_id=detachment_id,
            canonical_detachment_id=detachment_id,
            name=detachment_id,
            detachment_point_cost=1,
            force_disposition_ids=("take-and-hold", "purge-the-foe"),
            rule_source_ids=(),
            enhancement_ids=(),
            stratagem_ids=(),
            source_ids=(f"test:{detachment_id}",),
            construction_constraints=acrobatic.construction_constraints_for(
                faction_id="aeldari", detachment_id=detachment_id
            ),
        )
        for detachment_id in (
            "twilight-flickers",
            "fateful-performance",
            "ghosts-of-the-webway",
            "serpents-brood",
        )
    )
    return Section02Definitions(
        replace(
            base.package,
            army_catalog=replace(catalog, detachments=(*catalog.detachments, *added)),
        ),
        0.0,
    )


def _battle(phase: BattlePhase, *, troupe: bool) -> Scene:
    definitions = _publish_troupe_keywords(_definitions()) if troupe else _definitions()
    battle = scene(
        definitions,
        (selection(definitions, RANGERS, "body"),),
        (selection(definitions, INFRACTORS, "enemy"),),
        detachment_id_by_faction={"aeldari": "twilight-flickers"},
        phase=phase,
        seed="twilight-session",
    )
    locate(battle, OWNER, grid(battle.units[OWNER], 10, 10))
    locate(battle, ENEMY, grid(battle.units[ENEMY], 12, 10))
    return battle


def _advance_to_stratagem(session: LocalGameSession):
    from warhammer40k_core.engine.decision_request import DecisionRequest

    pending: DecisionRequest | None = None
    for _ in range(12):
        pending = request(session.advance_until_decision_or_terminal())
        if any(":presaged-rehearsal:" in row.option_id for row in pending.options):
            return pending
        if pending.decision_type == "select_core_ability_instance":
            option = next(
                row for row in pending.options if "dance-of-distortion" in json.dumps(row.payload)
            )
            status = session.submit_option(
                request_id=pending.request_id,
                option_id=option.option_id,
                result_id=f"twilight:stealth:{pending.request_id}",
            )
        elif pending.decision_type == "submit_movement_proposal":
            status = submit_move(session, identity=pending.request_id)
        elif pending.decision_type == "select_fight_activation":
            option = next(
                row
                for row in pending.options
                if isinstance(row.payload, dict) and row.payload.get("unit_instance_id") == OWNER
            )
            status = session.submit_option(
                request_id=pending.request_id,
                option_id=option.option_id,
                result_id="twilight:fight",
            )
        else:
            raise AssertionError(pending.decision_type)
        assert status.status_kind is not LifecycleStatusKind.INVALID
    raise AssertionError(None if pending is None else pending.decision_type)


def _publish_troupe_keywords(definitions: Section02Definitions) -> Section02Definitions:
    catalog = definitions.package.army_catalog
    sheet = catalog.datasheet_by_id(RANGERS)
    published = replace(
        sheet.keywords,
        keywords=tuple(dict.fromkeys((*sheet.keywords.keywords, "TROUPE"))),
        faction_keywords=tuple(dict.fromkeys((*sheet.keywords.faction_keywords, "HARLEQUINS"))),
    )
    updated = replace(sheet, keywords=published)
    return Section02Definitions(
        replace(
            definitions.package,
            army_catalog=replace(
                catalog,
                datasheets=tuple(
                    updated if row.datasheet_id == RANGERS else row for row in catalog.datasheets
                ),
            ),
        ),
        definitions.preparation_seconds,
    )


def _muster(definitions: Section02Definitions, detachment_ids: tuple[str, ...]):
    return muster_army(
        catalog=definitions.package.army_catalog,
        request=_request(definitions, detachment_ids),
        model_geometries=definitions.package.model_geometries,
    )


def _request(
    definitions: Section02Definitions, detachment_ids: tuple[str, ...]
) -> ArmyMusterRequest:
    catalog = definitions.package.army_catalog
    return ArmyMusterRequest(
        army_id="own",
        player_id="owner",
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection("aeldari", detachment_ids),
        force_disposition_id="take-and-hold",
        unit_selections=(selection(definitions, RANGERS, "body"),),
    )
