"""December World Eaters formations retain component ownership at muster."""

from dataclasses import replace

import pytest
from tests.factions.world_eaters.december_master import WAR, roster

from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    EnhancementAssignment,
    muster_army,
)
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

KHARN = "kharn-the-betrayer"
INVOCATUS = "lord-invocatus"
SLAUGHTERBOUND = "slaughterbound"
BERZERKERS = "khorne-berzerkers-1"
EIGHTBOUND = "eightbound-1"
EXALTED = "exalted-eightbound-1"


@pytest.mark.parametrize(
    ("leader", "targets", "rival"),
    [
        (KHARN, (BERZERKERS,), INVOCATUS),
        (INVOCATUS, (BERZERKERS, EIGHTBOUND, EXALTED), KHARN),
        (SLAUGHTERBOUND, (EIGHTBOUND, EXALTED), INVOCATUS),
    ],
)
def test_december_leader_components(leader: str, targets: tuple[str, ...], rival: str) -> None:
    name = "berzerkers"
    catalog, geometry = prices.roster_catalog(name, detachment_id=WAR)
    original = player_army_list_from_json_bytes(prices.roster_bytes(name))
    stock = {u.selection.unit_selection_id: u for u in original.units}
    template = roster(name)
    warlord = template.warlord_selection
    assert warlord is not None
    character = stock[leader]
    (profile,) = character.selection.model_profile_selections

    def formation(target: str) -> PlayerArmyList:
        body = stock[target]
        return replace(
            template,
            units=(character, body),
            declared_total_points=character.declared_points + body.declared_points,
            warlord_selection=replace(
                warlord,
                unit_selection_id=leader,
                model_profile_id=profile.model_profile_id,
            ),
            attachment_declarations=(AttachmentDeclaration(leader, target),),
        )

    def muster(value: PlayerArmyList) -> ArmyDefinition:
        request = army_muster_request_from_player_army_list(
            catalog=catalog, army_list=value, army_id="side", player_id="owner"
        )
        return muster_army(catalog=catalog, request=request, model_geometries=geometry)

    for target in targets:
        army = muster(formation(target))
        assert army.roster_legality_report.is_legal
        restored = ArmyDefinition.from_payload(army.to_payload())
        assert restored == army
        (group,) = restored.attached_units
        assert group.leader_unit_instance_ids == ("side:" + leader,)
        assert group.bodyguard_unit_instance_id == "side:" + target
    with pytest.raises(ArmyMusteringError, match="bodyguard datasheet is not allowed"):
        muster(formation("jakhals"))

    target = targets[0]
    value = formation(target)
    other = stock[rival]
    with pytest.raises(ArmyMusteringError, match="exceeds one Leader"):
        muster(
            replace(
                value,
                units=(*value.units, other),
                declared_total_points=value.declared_total_points + other.declared_points,
                attachment_declarations=(
                    *value.attachment_declarations,
                    AttachmentDeclaration(rival, target),
                ),
            )
        )

    price = (
        prices.source_package().faction_by_id("world-eaters").enhancement_by_id("berzerker-glaive")
    )
    assignment = EnhancementAssignment(
        enhancement_id="000008432002",
        target_unit_selection_id=leader,
        model_profile_id=profile.model_profile_id,
        model_index=1,
        source_id=price.source_id,
    )
    enhanced = replace(
        value,
        units=(
            replace(character, declared_points=character.declared_points + price.points),
            stock[target],
        ),
        declared_total_points=value.declared_total_points + price.points,
        detachment_selection=replace(
            value.detachment_selection, enhancement_ids=(assignment.enhancement_id,)
        ),
        enhancement_assignments=(assignment,),
    )
    if leader == SLAUGHTERBOUND:
        assert muster(enhanced).roster_legality_report.is_legal
        guard = stock[target].selection.model_profile_selections[0]
        misplaced = replace(assignment, model_profile_id=guard.model_profile_id)
        with pytest.raises(ArmyMusteringError, match="enhancement_invalid_model_selection"):
            muster(replace(enhanced, enhancement_assignments=(misplaced,)))
    else:
        with pytest.raises(ArmyMusteringError, match="epic_hero_enhancement_forbidden"):
            muster(enhanced)

    # The Rhino checks the physical passengers, including the attached Leader.
    (manifest,) = original.dedicated_transport_manifests
    rhino = stock[manifest.transport_unit_selection_id]
    cargo = replace(
        value,
        units=(*value.units, rhino),
        declared_total_points=value.declared_total_points + rhino.declared_points,
        dedicated_transport_manifests=(
            replace(manifest, embarked_unit_selection_ids=(leader, target)),
        ),
    )
    if leader == KHARN:
        assert muster(cargo).roster_legality_report.is_legal
        for partial in ((leader,), (target,)):
            with pytest.raises(
                ArmyMusteringError, match="transport_manifest_attached_unit_incomplete"
            ):
                muster(
                    replace(
                        cargo,
                        dedicated_transport_manifests=(
                            replace(manifest, embarked_unit_selection_ids=partial),
                        ),
                    )
                )
    else:
        with pytest.raises(ArmyMusteringError, match="transport_manifest_cargo_ineligible"):
            muster(cargo)
