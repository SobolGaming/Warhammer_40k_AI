"""Ordinary December Master of Executions roster shared by muster and gameplay tests."""

from dataclasses import replace

from warhammer40k_core.engine.army_mustering import (
    WarlordSelection,
)
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListUnit,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

MASTER = "000002626"
PROFILE = MASTER + ":master-of-executions"
WAR = "berzerker-warband"


def roster(name: str, *, paid: int = 60, target: str = "khorne-berzerkers-1") -> PlayerArmyList:
    original = player_army_list_from_json_bytes(prices.roster_bytes(name))
    (body,) = (x for x in original.units if x.selection.unit_selection_id == target)
    leader = PlayerArmyListUnit(
        UnitMusterSelection("master", MASTER, (ModelProfileSelection(PROFILE, 1),)), paid
    )
    return replace(
        original,
        army_list_id="master-" + name,
        units=(leader, body),
        declared_total_points=paid + body.declared_points,
        warlord_selection=WarlordSelection(PROFILE, 1, "master", "player-army-list:master:warlord"),
        detachment_selection=DetachmentSelection("world-eaters", (WAR,)),
        force_disposition_id="purge-the-foe",
        enhancement_assignments=(),
        attachment_declarations=(AttachmentDeclaration("master", target),),
        dedicated_transport_manifests=(),
        provenance=replace(original.provenance, source_format="reviewed-december-test-subset"),
    )
