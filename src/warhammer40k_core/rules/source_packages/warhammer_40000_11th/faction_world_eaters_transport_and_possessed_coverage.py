"""Native v995 coverage for Goretrack Onslaught and Possessed Slaughterband."""

from dataclasses import replace

from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_subrules_2026_27,
    world_eaters_faction_pack_2026_09,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_goretrack_v995 as goretrack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_slaughterband_v995 as slaughterband,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_coverage_2026_27 import (
    Phase17ECoverageRow,
    Phase17ECoverageStatus,
    Phase17EFactionCoverageError,
)


def promote_goretrack_and_slaughterband_rows(
    rows: tuple[Phase17ECoverageRow, ...],
) -> tuple[Phase17ECoverageRow, ...]:
    owner = world_eaters_faction_pack_2026_09.WORLD_EATERS_FACTION_ID
    goretrack_id = goretrack.DETACHMENT_ID
    slaughterband_id = slaughterband.DETACHMENT_ID
    bindings = {
        f"phase17e:{owner}:{goretrack_id}:rule": goretrack.RUSH_TO_THE_FRAY_SOURCE_ID,
        f"phase17e:{owner}:{slaughterband_id}:rule": slaughterband.BRAZEN_FURY_SOURCE_ID,
        **{
            f"phase17e:enhancement:{owner}:{detachment_id}:{card_id}": source_id
            for detachment_id, card_id, source_id in (
                (goretrack_id, "000010086002", goretrack.MURDEROUS_ONSLAUGHT_SOURCE_ID),
                (goretrack_id, "000010086003", goretrack.AGGRESSIVE_DEPLOYMENT_SOURCE_ID),
                (goretrack_id, "000010086004", goretrack.UNLEASH_HELL_SOURCE_ID),
                (goretrack_id, "000010086005", goretrack.INFERNAL_INFUSION_SOURCE_ID),
                (slaughterband_id, "000010082002", slaughterband.MALICIOUS_VIGOUR_SOURCE_ID),
                (slaughterband_id, "000010082003", slaughterband.KILLING_CLARITY_SOURCE_ID),
                (slaughterband_id, "000010082004", slaughterband.FRENZIED_FOCUS_SOURCE_ID),
                (slaughterband_id, "000010082005", slaughterband.VIOLENT_DEMISE_SOURCE_ID),
            )
        },
        **{
            f"phase17e:stratagem:{owner}:{detachment_id}:{card_id}": source_id
            for detachment_id, card_id, source_id in (
                (goretrack_id, goretrack.ENDLESS_PURSUIT_ID, goretrack.ENDLESS_PURSUIT_SOURCE_ID),
                (goretrack_id, goretrack.SMASH_THROUGH_ID, goretrack.SMASH_THROUGH_SOURCE_ID),
                (
                    goretrack_id,
                    goretrack.AGGRESSIVE_DISEMBARKATION_ID,
                    goretrack.AGGRESSIVE_DISEMBARKATION_SOURCE_ID,
                ),
                (
                    goretrack_id,
                    goretrack.FULL_THROTTLE_ASSAULT_ID,
                    goretrack.FULL_THROTTLE_ASSAULT_SOURCE_ID,
                ),
                (
                    goretrack_id,
                    goretrack.UNRELENTING_ADVANCE_ID,
                    goretrack.UNRELENTING_ADVANCE_SOURCE_ID,
                ),
                (goretrack_id, goretrack.FURY_UNLEASHED_ID, goretrack.FURY_UNLEASHED_SOURCE_ID),
                (
                    slaughterband_id,
                    slaughterband.DAEMONIC_RESISTANCE_ID,
                    slaughterband.DAEMONIC_RESISTANCE_SOURCE_ID,
                ),
                (
                    slaughterband_id,
                    slaughterband.DAEMONIC_STRENGTH_ID,
                    slaughterband.DAEMONIC_STRENGTH_SOURCE_ID,
                ),
                (
                    slaughterband_id,
                    slaughterband.IMMORTAL_FURY_ID,
                    slaughterband.IMMORTAL_FURY_SOURCE_ID,
                ),
                (
                    slaughterband_id,
                    slaughterband.RAPID_MANIFESTATION_ID,
                    slaughterband.RAPID_MANIFESTATION_SOURCE_ID,
                ),
                (
                    slaughterband_id,
                    slaughterband.WARP_STALKERS_ID,
                    slaughterband.WARP_STALKERS_SOURCE_ID,
                ),
                (
                    slaughterband_id,
                    slaughterband.HORRIFYING_VIOLENCE_ID,
                    slaughterband.HORRIFYING_VIOLENCE_SOURCE_ID,
                ),
            )
        },
    }
    if not bindings.keys() <= {row.descriptor_id for row in rows}:
        raise Phase17EFactionCoverageError(
            "Goretrack and Slaughterband require all retained rule rows."
        )

    native_consumers = {
        goretrack.RUSH_TO_THE_FRAY_SOURCE_ID: (
            f"{goretrack.RUSH_TO_THE_FRAY_SOURCE_ID}:charge",
            f"{goretrack.RUSH_TO_THE_FRAY_SOURCE_ID}:lance",
        ),
        goretrack.UNLEASH_HELL_SOURCE_ID: tuple(
            f"{goretrack.UNLEASH_HELL_SOURCE_ID}:{suffix}"
            for suffix in ("vehicle", "suppression", "hit")
        ),
        goretrack.ENDLESS_PURSUIT_SOURCE_ID: (f"{goretrack.ENDLESS_PURSUIT_SOURCE_ID}:apply",),
        goretrack.FULL_THROTTLE_ASSAULT_SOURCE_ID: (
            f"{goretrack.FULL_THROTTLE_ASSAULT_SOURCE_ID}:apply",
        ),
        slaughterband.DAEMONIC_STRENGTH_SOURCE_ID: (
            slaughterband.DAEMONIC_STRENGTH_SOURCE_ID,
            f"{slaughterband.DAEMONIC_STRENGTH_SOURCE_ID}:allocated-damage",
        ),
    }
    current: list[Phase17ECoverageRow] = []
    for row in rows:
        source_id = bindings.get(row.descriptor_id)
        if source_id is None:
            current.append(row)
            continue
        september_package = world_eaters_faction_pack_2026_09.SOURCE_PACKAGE_ID
        current.append(
            replace(
                row,
                status=Phase17ECoverageStatus.NATIVE_RUNTIME_BOUND,
                source_ids=tuple(dict.fromkeys((source_id, *row.source_ids))),
                source_pdf_package_id=(
                    september_package
                    if source_id.startswith(f"{september_package}:")
                    else row.source_pdf_package_id
                ),
                timing_descriptor=(
                    "end_phase:fight"
                    if source_id == goretrack.ENDLESS_PURSUIT_SOURCE_ID
                    else row.timing_descriptor
                ),
                runtime_support_status=faction_subrules_2026_27.SourceSubruleRuntimeStatus.ENGINE_CONSUMED,
                runtime_consumer_ids=native_consumers.get(source_id, (source_id,)),
                handler_id=None,
            )
        )
    return tuple(current)
