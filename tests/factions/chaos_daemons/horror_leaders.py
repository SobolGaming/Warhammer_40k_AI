"""Strict December Horror leader and bodyguard rosters for native gameplay tests."""

from dataclasses import replace

from tests.factions.chaos_daemons.enrapturess import enrapturess_config
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection

FLUX = "000001464"
CASTER = "000001462"
PINK = "000002584"
BLUE = "000002583"


def horror_roster(
    leader: str, body: str, *, attached: bool, duplicate: bool = False, seed: str = "01"
) -> GameConfig:
    base = enrapturess_config(attached=False, solo=True, seed=seed)
    assert not base.allow_legacy_non_strict_rosters
    catalog = base.army_catalog
    assert catalog is not None
    ours, theirs = base.army_muster_requests
    assert ours.warlord_selection is not None
    assert ours.roster_legality_required
    entries = [("leader", leader), ("guard", body)]
    if duplicate:
        entries.append(("second", CASTER))
    request = replace(
        ours,
        unit_selections=tuple(
            UnitMusterSelection(
                unit_selection_id=key,
                datasheet_id=sheet,
                model_profile_selections=tuple(
                    ModelProfileSelection(p.model_profile_id, p.min_models)
                    for p in catalog.datasheet_by_id(sheet).composition
                ),
            )
            for key, sheet in entries
        ),
        warlord_selection=replace(
            ours.warlord_selection,
            unit_selection_id="leader",
            model_profile_id=catalog.datasheet_by_id(leader).composition[0].model_profile_id,
        ),
        attachment_declarations=tuple(
            AttachmentDeclaration(key, "guard") for key, _ in entries if attached and key != "guard"
        ),
        points_source_package_id=None,
        unit_points=(),
    )
    cost = calculate_mfm_army_points(catalog=catalog, request=request)
    request = replace(
        request,
        points_source_package_id=ours.points_source_package_id,
        unit_points=cost.roster_unit_point_values(),
    )
    return replace(base, army_muster_requests=(request, theirs))
