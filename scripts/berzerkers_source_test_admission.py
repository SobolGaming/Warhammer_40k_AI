"""Byte-bound source-intake test successor for the World Eaters roster."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypedDict, cast

from scripts.behavioral_selection_members import (
    _selection_members,  # pyright: ignore[reportPrivateUsage]
    _selection_no_links,  # pyright: ignore[reportPrivateUsage]
    _selection_object,  # pyright: ignore[reportPrivateUsage]
)

RECEIPT = "data/source_audits/ci64_provenance_v1/berzerkers-v995-source-intake-v1.json"
RECEIPT_SHA256 = "d2da96dd19c641323a6665b48a75306d681d488fb68f5520626b48f470a56b7b"
BASE = "a258f5f80684a3423eccc00ed01e9efc19ff54a1"
OWNER = "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py"
RANGERS_OWNER = "tests/factions/aeldari/unit/test_unit_abilities.py"
SETUP_FLOW = "src/warhammer40k_core/engine/setup_flow.py"
CATALOG_RULE_SUPPORT = "src/warhammer40k_core/engine/catalog_datasheet_rule_support.py"
SOURCES = frozenset(
    {
        "data/army_lists/berzerkers.json",
        "data/source_audits/berzerkers_v995/geometry-development.json",
        "src/warhammer40k_core/core/dice.py",
        "src/warhammer40k_core/core/wargear_selection_limits.py",
        "src/warhammer40k_core/engine/army_mustering.py",
        "src/warhammer40k_core/engine/base_contact_charge_history.py",
        "src/warhammer40k_core/engine/catalog_attack_context_rule_runtime.py",
        "src/warhammer40k_core/engine/catalog_attack_roll_auras.py",
        "src/warhammer40k_core/engine/catalog_datasheet_rule_runtime.py",
        "src/warhammer40k_core/engine/catalog_datasheet_rule_support.py",
        "src/warhammer40k_core/engine/catalog_movement_end_reactive_normal_move_runtime.py",
        "src/warhammer40k_core/engine/catalog_nested_attack_reroll_runtime.py",
        "src/warhammer40k_core/engine/catalog_return_on_death_runtime.py",
        "src/warhammer40k_core/engine/catalog_rule_consumption.py",
        "src/warhammer40k_core/engine/catalog_scoped_attack_rerolls.py",
        "src/warhammer40k_core/engine/catalog_shooting_casualty_surge.py",
        "src/warhammer40k_core/engine/catalog_triggered_movement_support.py",
        "src/warhammer40k_core/engine/catalog_unit_move_completed_mortal_wounds_runtime.py",
        "src/warhammer40k_core/engine/charge_move_resolution.py",
        "src/warhammer40k_core/engine/combat_disembark_battle_shock.py",
        "src/warhammer40k_core/engine/damaged_effects.py",
        "src/warhammer40k_core/engine/decision.py",
        "src/warhammer40k_core/engine/detachment_weapon_characteristic.py",
        "src/warhammer40k_core/engine/faction_content/bundle.py",
        "src/warhammer40k_core/engine/faction_content/catalog_generic_hooks.py",
        "src/warhammer40k_core/engine/faction_content/phase_end_hook_registries.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/army_rule.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/blessings_reroll.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/rule.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/stratagems.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/vessels_of_wrath/rule.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/vessels_of_wrath/stratagems.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/rage_eternal.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/reborn_in_blood.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/round_sequencing.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/the_betrayer.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/wrathful_presence.py",
        "src/warhammer40k_core/engine/fight_activation_weapon_choice.py",
        "src/warhammer40k_core/engine/fight_model_authority_history.py",
        "src/warhammer40k_core/engine/formation_core_ability_grants.py",
        "src/warhammer40k_core/engine/generic_rule_attack_hooks.py",
        "src/warhammer40k_core/engine/interaction_metadata.py",
        "src/warhammer40k_core/engine/lifecycle.py",
        "src/warhammer40k_core/engine/list_validation.py",
        "src/warhammer40k_core/engine/phases/movement_completion_candidates.py",
        "src/warhammer40k_core/engine/phases/movement_reinforcements.py",
        "src/warhammer40k_core/engine/phases/movement_resolvers.py",
        "src/warhammer40k_core/engine/phases/movement_rules_unit_disembark.py",
        "src/warhammer40k_core/engine/phases/shooting_surge_candidates.py",
        "src/warhammer40k_core/engine/primary_historical_events.py",
        "src/warhammer40k_core/engine/primary_mission_boundary_physical_authority.py",
        "src/warhammer40k_core/engine/primary_reserve_arrival_integrity.py",
        "src/warhammer40k_core/engine/primary_reserve_entry_lifecycle_integrity.py",
        "src/warhammer40k_core/engine/primary_reserve_entry_provider.py",
        "src/warhammer40k_core/engine/primary_reserve_entry_provider_defaults.py",
        "src/warhammer40k_core/engine/reactive_transport_disembark.py",
        "src/warhammer40k_core/engine/reserve_declarations.py",
        "src/warhammer40k_core/engine/reserves.py",
        "src/warhammer40k_core/engine/scaled_wargear_limits.py",
        "src/warhammer40k_core/engine/setup_flow.py",
        "src/warhammer40k_core/engine/shooting_end_surge_hooks.py",
        "src/warhammer40k_core/engine/source_backed_rerolls.py",
        "src/warhammer40k_core/engine/stratagems_eligibility.py",
        "src/warhammer40k_core/engine/stratagems_geometry.py",
        "src/warhammer40k_core/engine/surge_authority.py",
        "src/warhammer40k_core/engine/transport_keyword_eligibility.py",
        "src/warhammer40k_core/engine/transports.py",
        "src/warhammer40k_core/engine/unit_destroyed_hooks.py",
        "src/warhammer40k_core/engine/unit_keyword_queries.py",
        "src/warhammer40k_core/engine/unit_move_completed_hooks.py",
        "src/warhammer40k_core/engine/wargear_bearer_assignment_validation.py",
        "src/warhammer40k_core/engine/while_leading_rule_effects.py",
        "src/warhammer40k_core/rules/catalog_generation.py",
        "src/warhammer40k_core/rules/objective_retention_source.py",
        "src/warhammer40k_core/rules/rule_compiler.py",
        "src/warhammer40k_core/rules/rule_template_ids.py",
        "src/warhammer40k_core/rules/rule_templates.py",
        "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
        "src/warhammer40k_core/rules/wahapedia_bridge.py",
        "src/warhammer40k_core/rules/wahapedia_bridge_columns.py",
        "src/warhammer40k_core/rules/wahapedia_bridge_patterns.py",
        "src/warhammer40k_core/rules/wahapedia_counted_wargear_option_bridge.py",
        "src/warhammer40k_core/rules/wahapedia_equipment_choice_bridge.py",
        "src/warhammer40k_core/rules/wahapedia_loadout_bridge.py",
        "src/warhammer40k_core/rules/wahapedia_model_profile_mapping.py",
        "src/warhammer40k_core/rules/wahapedia_replacement_option_bridge.py",
        "src/warhammer40k_core/rules/wahapedia_unit_wargear_option_bridge.py",
        "src/warhammer40k_core/rules/weapon_keyword_values.py",
        "tools/generate_berzerkers_development_catalog.py",
    }
)
CASES = frozenset(
    (
        "test_native_roster_preserves_export_and_opening_manifest",
        "test_source_geometry_report_blocks_without_fabricating_measurements",
        "test_retained_rows_resolve_submitted_based_profiles_and_reject_second_icon",
        "test_rhino_capacity_requires_faction_and_infantry_in_mustering_and_formations",
        "test_submitted_roster_strictly_musters_with_provisional_geometry",
        "test_submitted_roster_forms_rhino_cargo_in_native_purge_the_foe_setup",
        "test_native_deployment_keeps_kharn_in_rhino_and_places_invocatus_separately",
        "test_relentless_rage_applies_to_native_melee_profiles_without_charge",
        "test_meet_any_challenge_uses_hull_range_and_only_qualifying_enemy_endpoints",
        "test_native_meatgrinder_turn_end_scores_control_of_the_enemy_home",
        "test_native_rhino_firing_deck_selects_actual_cargo_and_enforces_two_model_limit",
        "test_murderous_charge_uses_completed_charge_scope_on_the_native_formation",
        "test_loping_speed_uses_native_reactive_move_source_and_distance",
        "test_development_stratagems_offer_one_current_attached_fight_target",
        "test_wrath_of_khorne_fight_grants_are_exclusive_character_only_and_activation_scoped",
        "test_reborn_in_blood_enters_deep_strike_and_preserves_wrath_of_khorne",
        "test_rend_and_tear_follows_the_source_unit_and_its_attached_leader",
        "test_blood_surge_requires_an_attack_casualty_and_surviving_source",
        "test_wrathful_presence_binds_one_mode_and_rerolls_at_most_six_existing_dice",
        "test_bloody_stampede_targets_the_physical_bearer_and_has_one_tiered_d6",
        "test_legendary_killer_and_beacons_use_the_native_melee_modifier_scopes",
        "test_furious_onslaught_rerolls_only_against_the_nearest_eligible_ranged_target",
        "test_berzerker_and_jakhal_icons_add_two_dice_only_after_unit_destruction",
        "test_lord_of_the_eightbound_enables_deep_strike_in_native_reserve_setup",
        "test_fire_riders_grant_only_the_living_leaders_formation_deep_strike",
    )
)


class BerzerkersSourceIntakeReceipt(TypedDict):
    schema: str
    base: str
    retained_congruent_ellipse_los_sha256: str
    runtime_manifest: dict[str, str]
    runtime_fingerprint: dict[str, str]
    sources: dict[str, str]
    historical_sources: dict[str, dict[str, str]]
    added_files: dict[str, dict[str, object]]
    added_cases: list[str]
    rangers_test: dict[str, dict[str, object]]


def _load_receipt(root: Path) -> tuple[BerzerkersSourceIntakeReceipt, bytes] | None:
    from scripts.engine_numerical_identity_test_admission import (
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
    )

    path = root / RECEIPT
    _selection_no_links(root, path)
    if not path.exists():
        return None
    raw = _checked_bytes(root, RECEIPT, RECEIPT_SHA256)
    return cast(
        BerzerkersSourceIntakeReceipt, json.loads(raw, object_pairs_hook=_selection_object)
    ), raw


def berzerkers_retained_source_successors(
    root: Path, *, predecessor_sha256: str, previous_sources: dict[str, str]
) -> dict[str, dict[str, str]]:
    from scripts.engine_numerical_identity_test_admission import (
        COUNTEROFFENSIVE_FIGHT_TYPE_SHA256,
        DAEMONIC_TERROR_TRANSITION_SHA256,
        GAMEPLAY_BUDGET_SHA256,
        GROTESQUE_REGENERATION_SHA256,
        SKULLS_BEGET_BLOOD_TRANSITION_SHA256,
        _retained_source,  # pyright: ignore[reportPrivateUsage]
    )
    from scripts.fortification_engagement_test_admission import RETRY_RECEIPT_SHA256

    loaded = _load_receipt(root)
    if loaded is None:
        return {}
    receipt, _ = loaded
    expected_sources = {
        COUNTEROFFENSIVE_FIGHT_TYPE_SHA256: {"src/warhammer40k_core/engine/lifecycle.py"},
        GAMEPLAY_BUDGET_SHA256: {SETUP_FLOW},
        RETRY_RECEIPT_SHA256: {"src/warhammer40k_core/engine/phases/movement_resolvers.py"},
        DAEMONIC_TERROR_TRANSITION_SHA256: {
            "src/warhammer40k_core/engine/faction_content/bundle.py"
        },
        SKULLS_BEGET_BLOOD_TRANSITION_SHA256: {
            "src/warhammer40k_core/engine/stratagems_eligibility.py",
            "src/warhammer40k_core/engine/stratagems_geometry.py",
        },
        GROTESQUE_REGENERATION_SHA256: {
            CATALOG_RULE_SUPPORT,
            "src/warhammer40k_core/engine/faction_content/phase_end_hook_registries.py",
        },
    }
    history = receipt["historical_sources"]
    sources = expected_sources.get(predecessor_sha256)
    if (
        receipt["base"] != BASE
        or sources is None
        or history.keys() != expected_sources.keys()
        or history[predecessor_sha256].keys() != sources
        or not sources <= previous_sources.keys()
    ):
        raise SystemExit("Berzerkers source differs from its exact retained predecessor.")
    successors: dict[str, dict[str, str]] = {}
    for source in sorted(sources):
        before = previous_sources[source]
        after = receipt["sources"][source]
        if history[predecessor_sha256][source] != before or after == before:
            raise SystemExit("Berzerkers retained source preimage differs.")
        _retained_source(root, source, after, {})
        successors[source] = {"before": before, "after": after}
    return successors


def berzerkers_source_test_addition(
    root: Path,
    *,
    predecessor_receipt: str,
    predecessor_manifest: str,
    predecessor_fingerprint: str,
) -> tuple[BerzerkersSourceIntakeReceipt, dict[str, dict[str, object]], bytes] | None:
    from scripts.engine_numerical_identity_test_admission import (
        _retained_source,  # pyright: ignore[reportPrivateUsage]
        move_crossing_source_successors,
    )

    loaded = _load_receipt(root)
    if loaded is None:
        return None
    receipt, raw = loaded
    if (
        receipt.keys() != BerzerkersSourceIntakeReceipt.__required_keys__
        or receipt["schema"] != "finite-berzerkers-v995-source-intake-v1"
        or receipt["base"] != BASE
        or receipt["retained_congruent_ellipse_los_sha256"] != predecessor_receipt
        or receipt["sources"].keys() != SOURCES
        or receipt["added_files"].keys() != {OWNER}
        or len(receipt["added_cases"]) != len(CASES)
        or set(receipt["added_cases"]) != {f"{OWNER}::{case}" for case in CASES}
        or any(
            change.keys() != {"before", "after"}
            or change["before"] != old
            or change["after"] == old
            for change, old in (
                (receipt["runtime_manifest"], predecessor_manifest),
                (receipt["runtime_fingerprint"], predecessor_fingerprint),
            )
        )
    ):
        raise SystemExit("Berzerkers source test successor differs from the exact predecessor.")
    from scripts.exalted_flamer_test_admission import BRIDGE, retained_exalted_sources

    successors, _ = move_crossing_source_successors(root)
    exalted = retained_exalted_sources(root, frozenset({BRIDGE}))
    if successors.keys() & exalted.keys():
        raise SystemExit("Exalted Flamer bridge successor overlaps move-crossing sources.")
    successors.update(exalted)
    for name, digest in receipt["sources"].items():
        _retained_source(root, name, digest, successors)
    from scripts.horrifying_beauty_test_admission import (
        punish_the_craven_admission,
        scorn_the_witch_admission,
    )

    admission = scorn_the_witch_admission(root) or punish_the_craven_admission(root)
    tests = None if admission is None else {**admission.tests, **admission.live_tests}
    return receipt, _selection_members(receipt["added_files"], root, current=tests), raw


def berzerkers_rangers_test_successor(
    root: Path, *, retained_cutover_sha256: str
) -> dict[str, dict[str, object]]:
    from scripts.build_test_shards import CUTOVER_PATH
    from scripts.engine_numerical_identity_test_admission import (
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
    )

    loaded = _load_receipt(root)
    if loaded is None:
        return {}
    receipt, _ = loaded
    cutover = json.loads(
        _checked_bytes(root, CUTOVER_PATH, retained_cutover_sha256),
        object_pairs_hook=_selection_object,
    )
    change = receipt["rangers_test"]
    if (
        change.keys() != {"before", "after"}
        or change["before"] != cutover["active_files"][RANGERS_OWNER]
        or change["before"] == change["after"]
    ):
        raise SystemExit("Berzerkers Rangers reaction test predecessor differs.")
    return _selection_members({RANGERS_OWNER: change["after"]}, root)
