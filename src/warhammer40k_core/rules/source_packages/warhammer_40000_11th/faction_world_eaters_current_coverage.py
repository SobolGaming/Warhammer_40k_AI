"""Current World Eaters coverage over the retained July source inventory."""

from dataclasses import replace

from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_subrules_2026_27,
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_berzerker_warband_enhancements_v995 as warband,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_brazen_butchers_v995 as pair,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_favoured_of_khorne_v995 as favoured,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_vessels_enhancements_2026_09 as vessels,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_coverage_2026_27 import (
    Phase17ECoverageKind,
    Phase17ECoverageRow,
    Phase17ECoverageStatus,
    Phase17EFactionCoverageError,
    Phase17EFactionPdfRecord,
)


def september_pdf_record() -> Phase17EFactionPdfRecord:
    return Phase17EFactionPdfRecord(
        faction_id=source.WORLD_EATERS_FACTION_ID,
        faction_name="World Eaters",
        package_id=source.SOURCE_PACKAGE_ID,
        title="Warhammer 40,000 Faction Pack: World Eaters v1.3",
        source_date="2026-09-30",
        pdf_filename="eng_30-09_wh40k_faction_pack_world_eaters-rxxj1fzeoh-kfx1cectxb.pdf",
        sha256=source.OFFICIAL_PDF_SHA256,
        bytes=4_019_819,
    )


def promote_world_eaters_rows(
    rows: tuple[Phase17ECoverageRow, ...],
) -> tuple[Phase17ECoverageRow, ...]:
    warband_id = source.BERZERKER_WARBAND_ID
    vessels_id = source.VESSELS_OF_WRATH_ID
    owner = source.WORLD_EATERS_FACTION_ID
    rule_prefix = f"phase17e:{owner}"
    vessel_rule_id = f"{rule_prefix}:{vessels_id}:rule"
    wrath = source.wrath_of_khorne_rule_ir()
    battle_lust = warband.battle_lust_rule_ir()
    gateways = vessels.gateways_to_glory_charge_rule_ir()

    # The keys retain the July descriptors used to authenticate each predecessor.
    # The value records the current source and its native binding or catalog record IDs.
    bindings = {
        f"{rule_prefix}:{warband_id}:rule": (
            source.RELENTLESS_RAGE_SOURCE_ID,
            (f"{source.RELENTLESS_RAGE_SOURCE_ID}:weapon-profile",),
        ),
        vessel_rule_id: (
            wrath.source_id,
            tuple(f"{wrath.rule_id}:{clause.clause_id}" for clause in wrath.clauses),
        ),
        f"phase17e:enhancement:{owner}:{warband_id}:{warband.BERZERKER_GLAIVE_ID}": (
            warband.BERZERKER_GLAIVE_SOURCE_ID,
            (f"{warband.BERZERKER_GLAIVE_SOURCE_ID}:weapon-profile",),
        ),
        f"phase17e:enhancement:{owner}:{warband_id}:{warband.HELM_OF_BRAZEN_IRE_ID}": (
            warband.HELM_OF_BRAZEN_IRE_SOURCE_ID,
            (warband.HELM_OF_BRAZEN_IRE_SOURCE_ID,),
        ),
        f"phase17e:enhancement:{owner}:{warband_id}:{favoured.ENHANCEMENT_ID}": (
            favoured.SOURCE_ID,
            ("warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne",),
        ),
        f"phase17e:enhancement:{owner}:{warband_id}:{warband.BATTLE_LUST_ID}": (
            battle_lust.source_id,
            (battle_lust.rule_id,),
        ),
        f"phase17e:enhancement:{owner}:{vessels_id}:{vessels.ARCHSLAUGHTERER_ID}": (
            vessels.ARCHSLAUGHTERER_SOURCE_ID,
            (vessels.archslaughterer_rule_ir().rule_id,),
        ),
        f"phase17e:enhancement:{owner}:{vessels_id}:{vessels.GATEWAYS_TO_GLORY_ID}": (
            gateways.source_id,
            (gateways.rule_id, f"{gateways.source_id}:movement-keyword"),
        ),
    }
    for detachment_id, rule_id, source_id in (
        (warband_id, source.BLOOD_OFFERING_STRATAGEM_ID, source.BLOOD_OFFERING_SOURCE_ID),
        (warband_id, source.HACK_AND_SLASH_STRATAGEM_ID, source.HACK_AND_SLASH_SOURCE_ID),
        (warband_id, source.FRENZIED_RESILIENCE_STRATAGEM_ID, source.FRENZIED_RESILIENCE_SOURCE_ID),
        (
            warband_id,
            source.SKULLS_FOR_THE_SKULL_THRONE_STRATAGEM_ID,
            source.SKULLS_FOR_THE_SKULL_THRONE_SOURCE_ID,
        ),
        (warband_id, source.APOPLECTIC_FRENZY_STRATAGEM_ID, source.APOPLECTIC_FRENZY_SOURCE_ID),
        (warband_id, "000008431007", source.BERZERKERS_WRATH_SOURCE_ID),
        (vessels_id, source.ASPIRE_TO_INFAMY_STRATAGEM_ID, source.ASPIRE_TO_INFAMY_SOURCE_ID),
        (vessels_id, source.PUNISH_THE_CRAVEN_STRATAGEM_ID, source.PUNISH_THE_CRAVEN_SOURCE_ID),
    ):
        bindings[f"phase17e:stratagem:{owner}:{detachment_id}:{rule_id}"] = (
            source_id,
            (source_id,),
        )

    # September p. 4 replaces the July Vessels inventory with two Enhancements
    # and three Stratagems. The archived bridge source still retains all July rows.
    retired = {
        *(
            f"phase17e:enhancement:{owner}:{vessels_id}:{rule_id}"
            for rule_id in ("000009847003", "000009847004")
        ),
        *(
            f"phase17e:stratagem:{owner}:{vessels_id}:{rule_id}"
            for rule_id in ("000009848003", "000009848004", "000009848006", "000009848007")
        ),
    }
    by_descriptor = {row.descriptor_id: row for row in rows}
    if not (bindings.keys() | retired) <= by_descriptor.keys():
        raise Phase17EFactionCoverageError("World Eaters successor has missing July predecessors.")

    current: list[Phase17ECoverageRow] = []
    engine_consumed = faction_subrules_2026_27.SourceSubruleRuntimeStatus.ENGINE_CONSUMED
    for row in rows:
        if row.descriptor_id in retired:
            continue
        binding = bindings.get(row.descriptor_id)
        if binding is None:
            current.append(row)
            continue
        source_id, consumers = binding
        is_september = source_id.startswith(f"{source.SOURCE_PACKAGE_ID}:")
        current.append(
            replace(
                row,
                status=Phase17ECoverageStatus.NATIVE_RUNTIME_BOUND,
                source_ids=(source_id,) if is_september else (source_id, *row.source_ids),
                source_pdf_package_id=source.SOURCE_PACKAGE_ID
                if is_september
                else row.source_pdf_package_id,
                timing_descriptor="just_after_friendly_unit_selected_to_advance:movement"
                if source_id == source.APOPLECTIC_FRENZY_SOURCE_ID
                else row.timing_descriptor,
                rule_category="epic_deed"
                if source_id == source.ASPIRE_TO_INFAMY_SOURCE_ID
                else row.rule_category,
                rule_id=source.BERZERKERS_WRATH_STRATAGEM_ID
                if row.rule_id == "000008431007"
                else row.rule_id,
                runtime_support_status=engine_consumed,
                runtime_consumer_ids=consumers,
                handler_id=None,
            )
        )
    vessel_rule = by_descriptor[vessel_rule_id]
    current.append(
        replace(
            vessel_rule,
            descriptor_id=f"phase17e:stratagem:{owner}:{vessels_id}:{source.SCORN_THE_WITCH_STRATAGEM_ID}",
            coverage_kind=Phase17ECoverageKind.DETACHMENT_STRATAGEM,
            status=Phase17ECoverageStatus.NATIVE_RUNTIME_BOUND,
            source_ids=(source.SCORN_THE_WITCH_SOURCE_ID,),
            source_pdf_package_id=source.SOURCE_PACKAGE_ID,
            rule_name="Scorn the Witch",
            rule_id=source.SCORN_THE_WITCH_STRATAGEM_ID,
            timing_descriptor="unit_suffers_mortal_wound",
            rule_category="epic_deed",
            runtime_support_status=engine_consumed,
            runtime_consumer_ids=(source.SCORN_THE_WITCH_SOURCE_ID,),
            handler_id=None,
        )
    )
    return _promote_brazen_butchers_rows(tuple(current))


def _promote_brazen_butchers_rows(
    rows: tuple[Phase17ECoverageRow, ...],
) -> tuple[Phase17ECoverageRow, ...]:
    brazen = source.BRAZEN_ENGINES_ID
    butchers = source.BUTCHERS_OF_KHORNE_ID
    rule_data = {
        brazen: (
            "Rampaging Terrors",
            pair.RAMPAGING_TERRORS_SOURCE_ID,
            pair.rampaging_terrors_rule_ir().rule_id,
        ),
        butchers: (
            "Adamantine Avalanche",
            source.ADAMANTINE_AVALANCHE_SOURCE_ID,
            source.ADAMANTINE_AVALANCHE_SOURCE_ID,
        ),
    }
    owner = source.WORLD_EATERS_FACTION_ID
    points = {
        row.detachment_id: row
        for row in mfm_2026_10.faction_record(owner).detachments
        if row.detachment_id in rule_data
    }
    upgrades = {
        pair.MURDER_FORGED_ENTITY_ID: ("muster_armies", "keyword"),
        pair.TALONS_OF_BUTCHERY_ID: ("melee_weapon_profile", "weapon-profile"),
        pair.GORE_STAINED_VETERANS_ID: ("melee_weapon_profile", "weapon-profile"),
        pair.SANCTIFIED_IN_SLAUGHTER_ID: ("objective_control", "objective-control"),
    }
    card_timing = {
        pair.APOPLECTIC_CLARITY.stratagem_id: (
            "just_after_friendly_unit_selected_to_shoot:shooting/"
            "just_after_friendly_unit_selected_to_fight:fight",
            "battle_tactic",
        ),
        pair.TRAIL_OF_DESTRUCTION.stratagem_id: (
            "just_after_friendly_unit_selected_to_move:movement:own-turn",
            "strategic_ploy",
        ),
        source.GOADED_TO_FURY_STRATAGEM_ID: (
            "just_after_enemy_unit_has_shot:shooting",
            "strategic_ploy",
        ),
        pair.FOCUSED_FEROCITY.stratagem_id: (
            "just_after_friendly_unit_selected_to_fight:fight",
            "battle_tactic",
        ),
        pair.A_TROPHY_FOR_THE_THRONE.stratagem_id: (
            "just_after_friendly_unit_selected_to_fight:fight",
            "battle_tactic",
        ),
        pair.WRATH_BEYOND_REASON.stratagem_id: (
            "after_unit_selected_as_target:shooting",
            "battle_tactic",
        ),
    }
    current: list[Phase17ECoverageRow] = []
    for row in rows:
        detachment_id = row.detachment_id
        if (
            row.faction_id != owner
            or detachment_id is None
            or detachment_id not in rule_data
            or row.coverage_kind is not Phase17ECoverageKind.DETACHMENT_RULE
        ):
            current.append(row)
            continue
        rule_name, source_id, consumer = rule_data[detachment_id]
        primary = replace(
            row,
            rule_name=rule_name,
            source_ids=(source_id,),
            source_pdf_package_id=source.SOURCE_PACKAGE_ID,
            status=Phase17ECoverageStatus.NATIVE_RUNTIME_BOUND,
            runtime_support_status=faction_subrules_2026_27.SourceSubruleRuntimeStatus.ENGINE_CONSUMED,
            runtime_consumer_ids=(consumer,),
            detachment_point_cost=points[detachment_id].detachment_point_cost,
            force_disposition_id=points[detachment_id].force_disposition_id,
            handler_id=None,
            unsupported_reason=None,
        )
        current.append(primary)
        for upgrade in pair.upgrade_definitions(detachment_id):
            upgrade_id = upgrade.enhancement_id
            timing, effect_suffix = upgrades[upgrade_id]
            current.append(
                replace(
                    primary,
                    descriptor_id=f"phase17e:enhancement:{owner}:{detachment_id}:{upgrade_id}",
                    coverage_kind=Phase17ECoverageKind.DETACHMENT_ENHANCEMENT,
                    rule_id=upgrade_id,
                    rule_name=upgrade.name,
                    source_ids=(upgrade.source_id,),
                    timing_descriptor=timing,
                    rule_category="upgrade",
                    runtime_consumer_ids=(f"{upgrade.source_id}:{effect_suffix}",),
                )
            )
        for card in pair.STRATAGEMS_BY_DETACHMENT[detachment_id]:
            card_id = card.stratagem_id
            timing, category = card_timing[card_id]
            consumers = (
                (f"{card.source_id}:fight", f"{card.source_id}:shooting")
                if card is pair.APOPLECTIC_CLARITY
                else (card.source_id,)
            )
            current.append(
                replace(
                    primary,
                    descriptor_id=f"phase17e:stratagem:{owner}:{detachment_id}:{card_id}",
                    coverage_kind=Phase17ECoverageKind.DETACHMENT_STRATAGEM,
                    rule_id=card_id,
                    rule_name=card.name,
                    source_ids=(card.source_id,),
                    timing_descriptor=timing,
                    rule_category=category,
                    runtime_consumer_ids=consumers,
                )
            )
    return tuple(current)
