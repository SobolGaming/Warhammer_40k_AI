"""Fresh source-overlay comparisons bound to finite reviewed exact-base scopes.

Historical v1/v2/v3 specifications and receipts remain separate. The role lists
are closed: every other selected byte must be identical between the two arms.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from tools import performance_tool_inputs as original
from tools import performance_tool_inputs_v2 as previous

SCHEMA = "tool-input-roles-v4"
BASE = "bc9acd8419e7b97a2c1260c7e932d2cb9c3fc370"
SPEC_PATH = "docs/performance/policy-v3/vyper-source-input-roles-v4.json"
DRIVER = "scripts/measure_vyper_source_binding.py"
PACKAGE = "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
NEW_TREATMENT = frozenset(
    {
        PACKAGE + "aeldari_vyper_title_2026_10.py",
        PACKAGE + "aeldari_vyper_title_2026_10.overlay-pack.json",
        "tools/generate_vyper_source_overlay.py",
    }
)
TREATMENT = NEW_TREATMENT | {"tools/ability_support_sources.py", "tools/aeldari_support_report.py"}
DERIVED = previous.DERIVED | {
    "data/generated/ability_coverage/ability_coverage_rows.json",
    "data/generated/ability_coverage/ability_support_category_rows.json",
    "data/generated/ability_coverage/datasheet_support_rows.json",
}
CONTROL = frozenset(
    {
        SPEC_PATH,
        original.MAP_PATH,
        DRIVER,
        "tools/performance_tool_inputs.py",
        "tools/performance_tool_inputs_v4.py",
        "tools/performance_policy.py",
        "scripts/check_performance_policy.py",
        "tests/code_quality/test_performance_tool_inputs_v2.py",
        "tests/code_quality/test_current_comparison_routing.py",
        "tests/code_quality/test_phase14a_source_identity.py",
        "tests/category_migration_preservation.py",
        "tests/code_quality/test_category_migration_preservation.py",
        "docs/performance/policy-v3/vyper-provenance-20261030/phase14a-predecessor.py.txt",
        "tests/code_quality/test_ws12_generated_data_artifacts.py",
        "tests/code_quality/test_generated_ability_support_artifacts.py",
        "tests/rules/section25/test_mfm.py",
        "data/source_audits/ci64_provenance_v1/test-cutover.json",
        "data/source_audits/supported_rules_2026_10/vyper-binding.json",
    }
)
HARNESS = frozenset(
    {
        DRIVER,
        "scripts/source_reuse_experiment.py",
        "scripts/ci_attribution_supervisor.py",
        "scripts/check_ci_attribution_supervisor.py",
        original.WORKLOAD,
        "tests/conftest.py",
        "tests/timing_plugin.py",
    }
)
REQUIRED = original.REQUIRED | (HARNESS - {DRIVER})


@dataclass(frozen=True, slots=True)
class ReviewedScope:
    base: str
    spec_path: str
    spec_raw_sha256: str
    spec_canonical_sha256: str
    report_path: str
    new_treatment: frozenset[str]
    treatment: frozenset[str]
    derived: frozenset[str]
    control: frozenset[str]
    required: frozenset[str]
    harness: frozenset[str]


EC_BASE = "105b467b1140e6d9ff6710a74ed839ad225d17ec"
EC_SPEC_PATH = "docs/performance/policy-v3/ec-profile-input-roles-v4.json"
EC_REPORT_PATH = "docs/performance/current/ec-profile-105b-v4.json"
ACTS_BASE = "2490faab2c41915c54eb26aed04902165fbfc042"
ACTS_SPEC_PATH = "docs/performance/policy-v3/acts-of-faith-input-roles-v4.json"
ACTS_REPORT_PATH = "docs/performance/current/acts-of-faith-2490-v4.json"
DEFILER_BASE = "c15bd1564bd62a7c1ba9069a5ee6bbc7a6b94ce8"
DEFILER_SPEC_PATH = "docs/performance/policy-v3/defiler-input-roles-v4.json"
DEFILER_REPORT_PATH = "docs/performance/current/defiler-c15-v4.json"
PR2_BASE = "2b640ffca912f72d74e3b08cec0c0c4b12ce776a"
PR2_SPEC_PATH = "docs/performance/policy-v3/pr2-player-boundary-input-roles-v4.json"
PR2_REPORT_PATH = "docs/performance/current/pr2-source-reuse-2b640-v4.json"
NUMERICAL_IDENTITY_BASE = "9747b9b0873b4f442d3cd81f72280b24810d952c"
NUMERICAL_IDENTITY_SPEC_PATH = "docs/performance/policy-v3/numerical-identity-input-roles-v4.json"
NUMERICAL_IDENTITY_REPORT_PATH = (
    "docs/performance/current/numerical-identity-source-reuse-9747-v4.json"
)

NUMERICAL_IDENTITY_MAIN692_BASE = "b231d7cedea54e123a9211fd775e2910c87d2f18"
NUMERICAL_IDENTITY_MAIN692_SPEC_PATH = (
    "docs/performance/policy-v3/numerical-identity-main692-input-roles-v4.json"
)
NUMERICAL_IDENTITY_MAIN692_REPORT_PATH = (
    "docs/performance/current/numerical-identity-source-reuse-b231-v4.json"
)

GAMEPLAY_MOVEMENT_BUDGET_BASE = "59959e71d95a68a4af8935d2897fd2280a8b76c2"

TERRAIN_COVER_BASE = "c61269d843e6fce49afb6ed3618e988e03d8baff"
TERRAIN_COVER_SPEC_PATH = "docs/performance/policy-v3/exact-terrain-cover-input-roles-v4.json"
TERRAIN_COVER_REPORT_PATH = "docs/performance/current/exact-terrain-cover-external-contract-v4.json"

FORGEFIEND_LOS_BASE = "bdfca2271f4bf0b179fa6ad2fb5113d385b67f99"
FORGEFIEND_LOS_SPEC_PATH = "docs/performance/policy-v3/forgefiend-los-input-roles-v4.json"
FORGEFIEND_LOS_REPORT_PATH = "docs/performance/current/forgefiend-los-external-contract-v4.json"

BERZERKERS_BASE = "a258f5f80684a3423eccc00ed01e9efc19ff54a1"
BERZERKERS_SPEC_PATH = "docs/performance/policy-v3/berzerkers-v995-input-roles-v4.json"
BERZERKERS_REPORT_PATH = "docs/performance/current/berzerkers-v995-external-contract-v4.json"

EXALTED_FLAMER_BASE = "1afe660c3de53ffd1876aee3d858a8abb97163ed"
EXALTED_FLAMER_SPEC_PATH = "docs/performance/policy-v3/exalted-flamer-input-roles-v4.json"
EXALTED_FLAMER_REPORT_PATH = "docs/performance/current/exalted-flamer-external-contract-v4.json"

SCORN_THE_WITCH_BASE = "8b1c68e1a6ec6b359d0cf2baf26429e5a0f49c82"
SCORN_THE_WITCH_SPEC_PATH = "docs/performance/policy-v3/scorn-the-witch-input-roles-v4.json"
SCORN_THE_WITCH_REPORT_PATH = "docs/performance/current/scorn-the-witch-external-contract-v4.json"

VESSELS_ENHANCEMENTS_BASE = "978b41c9c4789e2591a95c0219a4fc6d8bad338d"
VESSELS_ENHANCEMENTS_SPEC_PATH = (
    "docs/performance/policy-v3/vessels-enhancements-input-roles-v4.json"
)
VESSELS_ENHANCEMENTS_REPORT_PATH = (
    "docs/performance/current/vessels-enhancements-external-contract-v4.json"
)

RELENTLESS_RAGE_BASE = "30680ff56752a021f8d53131200a1caa33aa9141"
RELENTLESS_RAGE_SPEC_PATH = "docs/performance/policy-v3/relentless-rage-input-roles-v4.json"
RELENTLESS_RAGE_REPORT_PATH = "docs/performance/current/relentless-rage-external-contract-v4.json"

GOADED_TO_FURY_BASE = "f8ab43f3d54bc711eb4221ec15638b675a15e907"
GOADED_TO_FURY_SPEC_PATH = "docs/performance/policy-v3/goaded-to-fury-input-roles-v4.json"
GOADED_TO_FURY_REPORT_PATH = "docs/performance/current/goaded-to-fury-external-contract-v4.json"

BERZERKERS_WRATH_BASE = "c056bce480fca53fef2ff260d857bf0e150774e0"
BERZERKERS_WRATH_SPEC_PATH = "docs/performance/policy-v3/berzerkers-wrath-input-roles-v4.json"
BERZERKERS_WRATH_REPORT_PATH = "docs/performance/current/berzerkers-wrath-external-contract-v4.json"

WORLD_EATERS_FIGHT_BASE = "4b428b6e05d1778e1714da6225e4956c15042ebe"
WORLD_EATERS_FIGHT_SPEC_PATH = "docs/performance/policy-v3/world-eaters-fight-input-roles-v4.json"
WORLD_EATERS_FIGHT_REPORT_PATH = (
    "docs/performance/current/world-eaters-fight-external-contract-v4.json"
)

BERZERKER_GLAIVE_BASE = "76161c445f62a3ee1717f7b91cae7839be4f12ac"
BERZERKER_GLAIVE_SPEC_PATH = "docs/performance/policy-v3/berzerker-glaive-input-roles-v4.json"
BERZERKER_GLAIVE_REPORT_PATH = "docs/performance/current/berzerker-glaive-external-contract-v4.json"

BLOOD_OFFERING_BASE = "26ff6991e64a778ddf18a537c0f1aa0a055e1939"
BLOOD_OFFERING_SPEC_PATH = "docs/performance/policy-v3/blood-offering-input-roles-v4.json"
BLOOD_OFFERING_REPORT_PATH = (
    "docs/performance/current/blood-offering-external-contract-source-reuse.json"
)

HELM_OF_BRAZEN_IRE_BASE = "5a6156f9113ebfea86a605a7470828de5dbb65ce"
HELM_OF_BRAZEN_IRE_SPEC_PATH = "docs/performance/policy-v3/helm-of-brazen-ire-input-roles-v4.json"
HELM_OF_BRAZEN_IRE_REPORT_PATH = (
    "docs/performance/current/helm-of-brazen-ire-external-contract-source-reuse.json"
)

FAVOURED_OF_KHORNE_BASE = "a88e543113836a205c3daff6ebe2591cf0d1c3e2"
FAVOURED_OF_KHORNE_SPEC_PATH = "docs/performance/policy-v3/favoured-of-khorne-input-roles-v4.json"
FAVOURED_OF_KHORNE_REPORT_PATH = (
    "docs/performance/current/favoured-of-khorne-external-contract-source-reuse.json"
)

FAVOURED_AVALANCHE_BASE = "cc16182840ba6a8e5a45e435d07a41d1c46e45a3"
FAVOURED_AVALANCHE_SPEC_PATH = "docs/performance/policy-v3/favoured-avalanche-input-roles-v4.json"
FAVOURED_AVALANCHE_REPORT_PATH = (
    "docs/performance/current/favoured-avalanche-external-contract-source-reuse.json"
)

SKULLS_BASE = "2c80edf5d14e8fb9e117d99c45da605bdc18931d"
SKULLS_SPEC_PATH = "docs/performance/policy-v3/skulls-for-the-skull-throne-input-roles-v4.json"
SKULLS_REPORT_PATH = (
    "docs/performance/current/skulls-for-the-skull-throne-external-contract-source-reuse.json"
)

BATTLE_LUST_BASE = "efc155e6ace084cccf482f1fa9682868dc708187"
BATTLE_LUST_SPEC_PATH = "docs/performance/policy-v3/battle-lust-input-roles-v4.json"
BATTLE_LUST_REPORT_PATH = "docs/performance/current/battle-lust-external-contract-source-reuse.json"

APOPLECTIC_FRENZY_BASE = "972b0903bc6d803b63a898b81e2f1ae9d22c92e2"
APOPLECTIC_FRENZY_SPEC_PATH = "docs/performance/policy-v3/apoplectic-frenzy-input-roles-v4.json"
APOPLECTIC_FRENZY_REPORT_PATH = (
    "docs/performance/current/apoplectic-frenzy-external-contract-source-reuse.json"
)

HACK_AND_SLASH_BASE = "0bf0fe88b14eb3fecc9168926977b4c8ddea81c7"
HACK_AND_SLASH_SPEC_PATH = "docs/performance/policy-v3/hack-and-slash-input-roles-v4.json"
HACK_AND_SLASH_REPORT_PATH = (
    "docs/performance/current/hack-and-slash-external-contract-source-reuse.json"
)

_SCOPES = (
    ReviewedScope(
        FAVOURED_AVALANCHE_BASE,
        FAVOURED_AVALANCHE_SPEC_PATH,
        "48b0ff4de960a3a56d866a210db04aef5af04714a185aaad8892d0dff58d370f",
        "825f18f5b2d85d5667f907966be360d49b18e1b1fd2b34e6162a173ccbe8733b",
        FAVOURED_AVALANCHE_REPORT_PATH,
        frozenset(
            {
                "data/source_audits/berzerkers_v995/lord-of-skulls-geometry.json",
                "src/warhammer40k_core/engine/structured_wargear_allocation.py",
            }
        ),
        frozenset(
            {
                "data/source_audits/berzerkers_v995/lord-of-skulls-geometry.json",
                "src/warhammer40k_core/engine/attack_sequence_model.py",
                "src/warhammer40k_core/engine/core_ability_materialization.py",
                "src/warhammer40k_core/engine/deadly_demise.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/army_rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/blessings_reroll.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/skulls_for_the_skull_throne.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/butchers_of_khorne/rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/round_sequencing.py",
                "src/warhammer40k_core/engine/structured_wargear_allocation.py",
                "src/warhammer40k_core/engine/structured_wargear_validation.py",
                "src/warhammer40k_core/engine/unit_factory.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
                "src/warhammer40k_core/rules/wahapedia_bridge_defaults.py",
                "src/warhammer40k_core/rules/wahapedia_counted_wargear_option_bridge.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        previous.DERIVED
        | {
            "contracts/examples/decisions/family-coverage.json",
            "contracts/examples/decisions/interaction-conformance.json",
        },
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/favoured-avalanche-v1.json",
                "docs/performance/policy-v3/favoured-avalanche-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_generated_faction_docs.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/destruction_occurrence_fixture_helpers.py",
                "tests/factions/world_eaters/unit/test_berzerker_glaive.py",
                "tests/factions/world_eaters/unit/test_skulls_for_the_skull_throne.py",
                "tools/generate_faction_content_scaffold.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        SKULLS_BASE,
        SKULLS_SPEC_PATH,
        "03e66222fc54f8c74920316f72d308948fc29014e4210f40cdd2946b5703d102",
        "f89523f8f791914ac47ade1e1fd1776ac60d1150d8ca3a9c1bf645d76770cf78",
        SKULLS_REPORT_PATH,
        frozenset(
            {
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/skulls_for_the_skull_throne.py",
            }
        ),
        frozenset(
            {
                "src/warhammer40k_core/engine/attack_sequence_completion_hooks.py",
                "src/warhammer40k_core/engine/faction_content/bundle.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/army_rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/blessings_reroll.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/skulls_for_the_skull_throne.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/stratagems.py",
                "src/warhammer40k_core/engine/lifecycle.py",
                "src/warhammer40k_core/engine/lifecycle_destruction_prevalidation.py",
                "src/warhammer40k_core/engine/model_destruction_triggers.py",
                "src/warhammer40k_core/engine/rule_trigger_runtime.py",
                "src/warhammer40k_core/engine/unit_destroyed_hooks.py",
                "src/warhammer40k_core/engine/unit_destruction_sequencing.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
                "src/warhammer40k_core/engine/interaction_metadata.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        previous.DERIVED
        | {
            "contracts/examples/decisions/family-coverage.json",
            "contracts/examples/decisions/interaction-conformance.json",
        },
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/skulls-for-the-skull-throne-v1.json",
                "docs/DECISION_SUBMISSION_CATALOG.md",
                "docs/performance/policy-v3/operation-map.json",
                "docs/performance/policy-v3/skulls-for-the-skull-throne-input-roles-v4.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_generated_faction_docs.py",
                "tests/code_quality/test_order96_reroll_authority.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/gameplay_helpers.py",
                "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py",
                "tests/factions/world_eaters/unit/test_skulls_for_the_skull_throne.py",
                "tests/phase15c_fight_order_helpers.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        BATTLE_LUST_BASE,
        BATTLE_LUST_SPEC_PATH,
        "d94a7d945ec1f84ce6af0f1778c9247e23a9934f70fd81b6d71f2a990ec8582a",
        "60b1a5ac653c8ba07665d3c9ec1f1e704e76c9ea9ad01d66673a8253bca6831e",
        BATTLE_LUST_REPORT_PATH,
        frozenset(),
        frozenset(
            {
                "src/warhammer40k_core/engine/catalog_charge_roll_modifiers.py",
                "src/warhammer40k_core/engine/catalog_conditional_leader_queries.py",
                "src/warhammer40k_core/engine/catalog_rule_consumption.py",
                "src/warhammer40k_core/engine/charge_declaration.py",
                "src/warhammer40k_core/engine/charge_roll_permissions.py",
                "src/warhammer40k_core/engine/enhancement_bearers.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/enhancements.py",
                "src/warhammer40k_core/engine/source_backed_rerolls.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_berzerker_warband_enhancements_v995.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        previous.DERIVED,
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/battle-lust-v1.json",
                "docs/performance/policy-v3/battle-lust-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "scripts/measure_native_charge_rerolls.py",
                "tests/code_quality/test_generated_faction_docs.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_battle_lust.py",
                "tests/phase15c_fight_order_helpers.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        APOPLECTIC_FRENZY_BASE,
        APOPLECTIC_FRENZY_SPEC_PATH,
        "205282c297e5489c2ca3042c21cbb8bdb740cecde860b62e51de22abdf51909c",
        "67956fffb0dd94832d85b26266a6cb037ea811c29dc126b9414121c59c10d3d1",
        APOPLECTIC_FRENZY_REPORT_PATH,
        frozenset(),
        frozenset(
            {
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/stratagems.py",
                "src/warhammer40k_core/engine/phases/movement_start_candidates.py",
                "src/warhammer40k_core/engine/stratagems_generic_metadata.py",
                "src/warhammer40k_core/engine/timing_windows.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        previous.DERIVED,
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/apoplectic-frenzy-v1.json",
                "docs/performance/policy-v3/apoplectic-frenzy-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_generated_faction_docs.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_apoplectic_frenzy.py",
                "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        HACK_AND_SLASH_BASE,
        HACK_AND_SLASH_SPEC_PATH,
        "ca8883e627cee0707ad2624058d9faaf54c2d6a0bb1416897ab37829fdb5a698",
        "7407e96a6deae984de3d952ef9356ea2dd75efb036d250d2e0c7cddd9b0747b2",
        HACK_AND_SLASH_REPORT_PATH,
        frozenset(),
        frozenset(
            {
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/stratagems.py",
                "src/warhammer40k_core/engine/phases/fight.py",
                "src/warhammer40k_core/engine/sequencing.py",
                "src/warhammer40k_core/engine/stratagems_eligibility.py",
                "src/warhammer40k_core/engine/stratagems_generic_metadata.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        previous.DERIVED,
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/hack-and-slash-v1.json",
                "docs/performance/policy-v3/hack-and-slash-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_generated_faction_docs.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        FAVOURED_OF_KHORNE_BASE,
        FAVOURED_OF_KHORNE_SPEC_PATH,
        "6fd7bb8071a75b59b8bd4e70b4a1be02ee09b71f3b250b5c74ace6d01775cfe0",
        "16d1545720973b52e0ad76168b8c22a8c0ae5e162f98932d955893d20b06a39a",
        FAVOURED_OF_KHORNE_REPORT_PATH,
        frozenset(
            {
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_favoured_of_khorne_v995.py"
            }
        ),
        frozenset(
            {
                "src/warhammer40k_core/engine/battle_round_hooks.py",
                "src/warhammer40k_core/engine/boundary_rule_authority.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/army_rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/blessings_reroll.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/round_sequencing.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_favoured_of_khorne_v995.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        previous.DERIVED,
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/favoured-of-khorne-v1.json",
                "docs/performance/policy-v3/favoured-of-khorne-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_favoured_of_khorne.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        HELM_OF_BRAZEN_IRE_BASE,
        HELM_OF_BRAZEN_IRE_SPEC_PATH,
        "7190d17869d39fc93a100f2be3c6d807cd6953e13e57c0e0215c1940586d63b9",
        "5db4a55d639102d064b9097732cb269ab68367079c751e307b6e2acbb8f6da39",
        HELM_OF_BRAZEN_IRE_REPORT_PATH,
        frozenset(),
        frozenset(
            {
                "src/warhammer40k_core/engine/allocated_attack_damage_modifiers.py",
                "src/warhammer40k_core/engine/faction_content/bundle.py",
                "src/warhammer40k_core/engine/faction_content/contribution_combination.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/enhancements.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_berzerker_warband_enhancements_v995.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        previous.DERIVED,
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/helm-of-brazen-ire-v1.json",
                "docs/performance/policy-v3/helm-of-brazen-ire-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_engine_numerical_identity_admission.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_helm_of_brazen_ire.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        BLOOD_OFFERING_BASE,
        BLOOD_OFFERING_SPEC_PATH,
        "a4533522d8d4f66c4863f024a1d51f7653e7bc8b42f095c1478ef0ca1fed07b9",
        "bf758fe3c302bb67d615ba467684ea3270dd7c4e72f83dc409aabbf5d684a2f2",
        BLOOD_OFFERING_REPORT_PATH,
        frozenset(
            {
                "data/source_audits/berzerkers_v995/blood-offering.json",
                "src/warhammer40k_core/engine/destroyed_unit_objective_evidence.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/blood_offering.py",
            }
        ),
        frozenset(
            {
                "data/source_audits/berzerkers_v995/blood-offering.json",
                "src/warhammer40k_core/engine/destroyed_unit_objective_evidence.py",
                "src/warhammer40k_core/engine/faction_content/bundle.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/blood_offering.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/stratagems.py",
                "src/warhammer40k_core/engine/lifecycle_destruction_prevalidation.py",
                "src/warhammer40k_core/engine/model_destruction_triggers.py",
                "src/warhammer40k_core/engine/objective_control_record_authority.py",
                "src/warhammer40k_core/engine/primary_mission_boundary_unit_history_authority.py",
                "src/warhammer40k_core/engine/primary_mission_event_decision_authority.py",
                "src/warhammer40k_core/engine/stratagems_generic_metadata.py",
                "src/warhammer40k_core/engine/stratagems_generic_persisted.py",
                "src/warhammer40k_core/engine/unit_destroyed_hooks.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        previous.DERIVED,
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/blood-offering-v1.json",
                BLOOD_OFFERING_SPEC_PATH,
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_generated_faction_docs.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py",
                "tests/factions/world_eaters/unit/test_blood_offering.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        BERZERKER_GLAIVE_BASE,
        BERZERKER_GLAIVE_SPEC_PATH,
        "1cbbb58d0ff0930fc1f0329c1d3979563b2b698fb73fd64813734c88d400eaf4",
        "02d94bc5937764e9e39810025b2822e018a2fe35a151e9e8635007b950480119",
        BERZERKER_GLAIVE_REPORT_PATH,
        frozenset(
            {
                "src/warhammer40k_core/engine/enhancement_weapon_characteristic.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_berzerker_warband_enhancements_v995.py",
            }
        ),
        frozenset(
            {
                "src/warhammer40k_core/engine/enhancement_weapon_characteristic.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/enhancements.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_berzerker_warband_enhancements_v995.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
                "tools/generate_faction_content_scaffold.py",
            }
        ),
        previous.DERIVED,
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/berzerker-glaive-v1.json",
                BERZERKER_GLAIVE_SPEC_PATH,
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_berzerker_glaive.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        WORLD_EATERS_FIGHT_BASE,
        WORLD_EATERS_FIGHT_SPEC_PATH,
        "d29784db6e1ece3f444823d26b5f52066ddb6168ee188543c5f6d91c85481fd9",
        "24ec4a5da3881d92bb7ed969e828baf19670eadef3ca9911a804a2f81696d465",
        WORLD_EATERS_FIGHT_REPORT_PATH,
        frozenset(),
        frozenset(
            {
                "src/warhammer40k_core/engine/attack_damage_modifier_selection.py",
                "src/warhammer40k_core/engine/attack_sequence_geometry_targets.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/stratagems.py",
                "src/warhammer40k_core/engine/generic_rule_attack_hooks.py",
                "src/warhammer40k_core/rules/rule_ir.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        frozenset(
            {
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            }
        ),
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/world-eaters-fight-rules-v1.json",
                "docs/performance/policy-v3/operation-map.json",
                "docs/performance/policy-v3/world-eaters-fight-input-roles-v4.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_generated_faction_docs.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py",
                "tests/factions/world_eaters/unit/test_frenzied_resilience.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        BERZERKERS_WRATH_BASE,
        BERZERKERS_WRATH_SPEC_PATH,
        "93818e5027d6c34a959575e9ca51659585e31c372db583dafaf8ea09473a9a51",
        "e5af2e51e745fe3275aeabd53016805d2d7b5fa88478fb9d56d55d3589aeea76",
        BERZERKERS_WRATH_REPORT_PATH,
        frozenset(
            {
                "src/warhammer40k_core/engine/shooting_surge_distance.py",
            }
        ),
        frozenset(
            {
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/stratagems.py",
                "src/warhammer40k_core/engine/lifecycle.py",
                "src/warhammer40k_core/engine/lifecycle_stratagem_prevalidation.py",
                "src/warhammer40k_core/engine/phases/shooting_completion_candidates.py",
                "src/warhammer40k_core/engine/phases/shooting_reactions.py",
                "src/warhammer40k_core/engine/phases/shooting_surge_candidates.py",
                "src/warhammer40k_core/engine/rule_trigger_runtime.py",
                "src/warhammer40k_core/engine/sequencing_submission_authority.py",
                "src/warhammer40k_core/engine/shooting_surge_distance.py",
                "src/warhammer40k_core/engine/stratagem_timing_candidates.py",
                "src/warhammer40k_core/engine/stratagem_use_history_authority.py",
                "src/warhammer40k_core/engine/surge_authority.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        frozenset(
            {
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            }
        ),
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/berzerkers-wrath-v1.json",
                "docs/performance/policy-v3/berzerkers-wrath-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/berzerkers_source_test_admission.py",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_engine_numerical_identity_admission.py",
                "tests/code_quality/test_generated_faction_docs.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py",
                "tests/factions/world_eaters/unit/test_berzerkers_wrath.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        GOADED_TO_FURY_BASE,
        GOADED_TO_FURY_SPEC_PATH,
        "f99c3ed6868c0a25af77fb53b7cf7e99533dc74e82ec1aa812f331f4ae5ef865",
        "6c1308e891ccc92c7172aa64a8bb4462eec6b324b29144c8719c111d214f7435",
        GOADED_TO_FURY_REPORT_PATH,
        frozenset(),
        frozenset(
            {
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/brazen_engines/stratagems.py",
                "src/warhammer40k_core/engine/phases/shooting_completion_candidates.py",
                "src/warhammer40k_core/engine/stratagems_eligibility.py",
                "src/warhammer40k_core/engine/stratagems_generic_metadata.py",
                "src/warhammer40k_core/engine/stratagems_model.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        frozenset(
            {
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            }
        ),
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/goaded-to-fury-v1.json",
                "docs/performance/policy-v3/goaded-to-fury-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_generated_faction_docs.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_goaded_to_fury.py",
                "tools/generate_faction_content_scaffold.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        RELENTLESS_RAGE_BASE,
        RELENTLESS_RAGE_SPEC_PATH,
        "eb1125aea3784172149941840b41b7fea441c3e8b2a563247dd8d4417de83051",
        "0801423932100962cd6507ef9e6775bd49e67d7509e435716d9b57709ad1ad84",
        RELENTLESS_RAGE_REPORT_PATH,
        frozenset(),
        frozenset(
            {
                "src/warhammer40k_core/engine/detachment_weapon_characteristic.py",
                "src/warhammer40k_core/engine/faction_content/bundle.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/rule.py",
                "src/warhammer40k_core/engine/runtime_modifiers.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        frozenset(
            {
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            }
        ),
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/relentless-rage-v1.json",
                "docs/performance/policy-v3/operation-map.json",
                "docs/performance/policy-v3/relentless-rage-input-roles-v4.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/berzerkers_v995_fixtures.py",
                "tests/factions/world_eaters/unit/test_relentless_rage.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        VESSELS_ENHANCEMENTS_BASE,
        VESSELS_ENHANCEMENTS_SPEC_PATH,
        "589d84d2e2daf78c9bf3303175df1beb910e8af17fbc0716e32ff9996e237efd",
        "126f4a899ab5445e340b530786570f9aa468a3064c9f6335cc703babee7e408f",
        VESSELS_ENHANCEMENTS_REPORT_PATH,
        frozenset(
            {
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_vessels_enhancements_2026_09.py",
            }
        ),
        frozenset(
            {
                "src/warhammer40k_core/engine/army_muster_consistency.py",
                "src/warhammer40k_core/engine/catalog_any_phase_once_per_battle.py",
                "src/warhammer40k_core/engine/catalog_charge_roll_modifiers.py",
                "src/warhammer40k_core/engine/catalog_once_per_battle_support.py",
                "src/warhammer40k_core/engine/destruction_reaction_conditions.py",
                "src/warhammer40k_core/engine/enhancement_bearers.py",
                "src/warhammer40k_core/engine/enhancement_effects.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/army_rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/vessels_of_wrath/enhancements.py",
                "src/warhammer40k_core/engine/fight_resolution.py",
                "src/warhammer40k_core/engine/lifecycle_payload_consistency.py",
                "src/warhammer40k_core/engine/movement_budget_modifiers.py",
                "src/warhammer40k_core/engine/rule_frequency.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_vessels_enhancements_2026_09.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        frozenset(
            {
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            }
        ),
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/vessels-enhancements-v1.json",
                "docs/performance/policy-v3/operation-map.json",
                "docs/performance/policy-v3/vessels-enhancements-input-roles-v4.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_vessels_enhancements.py",
                "tools/generate_faction_content_scaffold.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        SCORN_THE_WITCH_BASE,
        SCORN_THE_WITCH_SPEC_PATH,
        "6090ea44cf721c2d6ad219f012957d96b273a889e629387679ea3e30f3d99843",
        "18d5b22259e658692b931997addcb6158cb403df4aaafbd20710f75bb89cadf9",
        SCORN_THE_WITCH_REPORT_PATH,
        frozenset(
            {
                "src/warhammer40k_core/engine/mortal_wound_stratagems.py",
            }
        ),
        frozenset(
            {
                "src/warhammer40k_core/engine/decision_controller.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/vessels_of_wrath/stratagems.py",
                "src/warhammer40k_core/engine/fight_model_authority_history.py",
                "src/warhammer40k_core/engine/lifecycle.py",
                "src/warhammer40k_core/engine/lifecycle_attack_prevalidation.py",
                "src/warhammer40k_core/engine/lifecycle_stratagem_prevalidation.py",
                "src/warhammer40k_core/engine/mortal_wound_allocation_permissions.py",
                "src/warhammer40k_core/engine/mortal_wound_application_authority.py",
                "src/warhammer40k_core/engine/mortal_wound_model_allocation.py",
                "src/warhammer40k_core/engine/mortal_wound_stratagems.py",
                "src/warhammer40k_core/engine/phases/fight.py",
                "src/warhammer40k_core/engine/phases/shooting_decisions.py",
                "src/warhammer40k_core/engine/phases/shooting_handler.py",
                "src/warhammer40k_core/engine/retained_destruction_dispatch.py",
                "src/warhammer40k_core/engine/stratagem_use_history_authority.py",
                "src/warhammer40k_core/engine/stratagems_generic_persisted.py",
                "src/warhammer40k_core/engine/stratagems_generic_rule_ir.py",
                "src/warhammer40k_core/engine/timing_windows.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
                "tools/generate_ability_support_matrix.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        frozenset(
            {
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            }
        ),
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/scorn-the-witch-v1.json",
                "docs/performance/policy-v3/operation-map.json",
                "docs/performance/policy-v3/scorn-the-witch-input-roles-v4.json",
                "scripts/berzerkers_source_test_admission.py",
                "scripts/dark_pact_test_admission.py",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/horrifying_beauty_test_admission.py",
                "tests/code_quality/test_engine_numerical_identity_admission.py",
                "tests/code_quality/test_generated_faction_docs.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py",
                "tests/factions/world_eaters/unit/test_scorn_the_witch.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        EXALTED_FLAMER_BASE,
        EXALTED_FLAMER_SPEC_PATH,
        "ef7f9bf478af20b3fda94b723c85b811c589bf684ec44cc358860a09fa70dc3a",
        "e6cb47e11380b0993473ef5629f3ef37ecaf1047ffd7815e09aa23985c423d91",
        EXALTED_FLAMER_REPORT_PATH,
        frozenset(
            {
                "src/warhammer40k_core/rules/datasheet_mustering_parser.py",
                "src/warhammer40k_core/rules/post_shoot_movement_status_parser.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/chaos_daemons_monster_mash_exalted_2026_11/__init__.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/chaos_daemons_monster_mash_exalted_2026_11/artifacts/exalted-flamer-layer.json",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/chaos_daemons_monster_mash_exalted_2026_11/artifacts/geometry-v1.json",
            }
        ),
        frozenset(
            {
                "src/warhammer40k_core/core/datasheet.py",
                "src/warhammer40k_core/engine/ability_coverage.py",
                "src/warhammer40k_core/engine/catalog_model_post_shoot_groups.py",
                "src/warhammer40k_core/engine/catalog_rule_selected_target_classification.py",
                "src/warhammer40k_core/engine/catalog_selected_target_effects.py",
                "src/warhammer40k_core/engine/catalog_selected_target_effects_support.py",
                "src/warhammer40k_core/engine/catalog_selected_target_history_authority.py",
                "src/warhammer40k_core/engine/catalog_selected_target_pair_support.py",
                "src/warhammer40k_core/engine/roster_bearer_validation.py",
                "src/warhammer40k_core/rules/datasheet_mustering_parser.py",
                "src/warhammer40k_core/rules/post_shoot_movement_status_parser.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/chaos_daemons_monster_mash_exalted_2026_11/__init__.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/chaos_daemons_monster_mash_exalted_2026_11/artifacts/exalted-flamer-layer.json",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/chaos_daemons_monster_mash_exalted_2026_11/artifacts/geometry-v1.json",
                "src/warhammer40k_core/rules/specialized_rule_parser.py",
                "src/warhammer40k_core/rules/wahapedia_bridge.py",
                "src/warhammer40k_core/rules/wahapedia_datasheet_ability_bridge.py",
                "tools/generate_ability_support_matrix.py",
            }
        ),
        frozenset(
            {
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "data/generated/ability_coverage/cross_source_semantic_equivalence.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            }
        ),
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/exalted-flamer-source-successor-v1.json",
                "data/source_audits/exalted_flamer_2026_11/README.md",
                "data/source_audits/exalted_flamer_2026_11/geometry-proposal-v1.json",
                "data/source_audits/exalted_flamer_2026_11/monster-mash-exalted-flamer-roster-v1.json",
                "data/source_audits/exalted_flamer_2026_11/source-review-v1.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/berzerkers_source_test_admission.py",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/exalted_flamer_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "tests/code_quality/test_ci_performance_gates.py",
                "tests/code_quality/test_engine_numerical_identity_admission.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/code_quality/test_ws12_generated_data_artifacts.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/chaos_daemons/integration/test_post_shoot_movement_status.py",
                "tests/rules/section25/test_enhancements.py",
                "tools/generate_cavalcade_v995_catalog.py",
                "tools/generate_monster_mash_exalted_v995_catalog.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/run_monster_mash_exalted_deployment.py",
                "tools/source_scope_provenance.py",
            }
        )
        | {EXALTED_FLAMER_SPEC_PATH},
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        BERZERKERS_BASE,
        BERZERKERS_SPEC_PATH,
        "dc33d868c107b207affb8bf400c599c6a26b21f8774a72906e27ca062c686b08",
        "d5838d6f14fd713af86e765da95740b334136f817a552105c668b01567b15235",
        BERZERKERS_REPORT_PATH,
        frozenset(
            {
                "data/army_lists/berzerkers.json",
                "data/source_audits/berzerkers_v995/geometry-development.json",
                "src/warhammer40k_core/engine/catalog_attack_roll_auras.py",
                "src/warhammer40k_core/engine/catalog_scoped_attack_rerolls.py",
                "src/warhammer40k_core/engine/catalog_shooting_casualty_surge.py",
                "src/warhammer40k_core/engine/detachment_weapon_characteristic.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/blessings_reroll.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/rage_eternal.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/reborn_in_blood.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/the_betrayer.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/wrathful_presence.py",
                "src/warhammer40k_core/engine/fight_activation_weapon_choice.py",
                "src/warhammer40k_core/engine/formation_core_ability_grants.py",
                "src/warhammer40k_core/engine/reactive_transport_disembark.py",
                "src/warhammer40k_core/engine/transport_keyword_eligibility.py",
                "src/warhammer40k_core/engine/while_leading_rule_effects.py",
                "src/warhammer40k_core/rules/objective_retention_source.py",
                "src/warhammer40k_core/rules/rule_template_ids.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_faction_pack_2026_09.py",
                "tools/generate_berzerkers_development_catalog.py",
            }
        ),
        frozenset(
            {
                "data/army_lists/berzerkers.json",
                "data/source_audits/berzerkers_v995/geometry-development.json",
                "docs/DECISION_SUBMISSION_CATALOG.md",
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
        ),
        frozenset(
            {
                "contracts/examples/decisions/family-coverage.json",
                "contracts/examples/decisions/interaction-conformance.json",
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "data/generated/ability_coverage/aeldari_ability_semantic_descriptions.json",
                "data/generated/ability_coverage/aeldari_datasheet_semantic_coverage.json",
                "data/generated/ability_coverage/cross_source_semantic_equivalence.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            }
        ),
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/berzerkers-v995-source-intake-v1.json",
                "data/source_manifests/aeldari_ability_semantic_description_text_v2.json",
                "docs/performance/policy-v3/berzerkers-v995-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/berzerkers_source_test_admission.py",
                "scripts/dark_pact_test_admission.py",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "tests/code_quality/test_category_migration_preservation.py",
                "tests/code_quality/test_ci_performance_gates.py",
                "tests/code_quality/test_engine_numerical_identity_admission.py",
                "tests/code_quality/test_order96_reroll_authority.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/code_quality/test_unit_model_semantics.py",
                "tests/daemons_native_source_preservation.py",
                "tests/factions/aeldari/unit/test_unit_abilities.py",
                "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py",
                "tools/generate_faction_content_scaffold.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED | {"docs/DECISION_SUBMISSION_CATALOG.md"},
        HARNESS,
    ),
    ReviewedScope(
        FORGEFIEND_LOS_BASE,
        FORGEFIEND_LOS_SPEC_PATH,
        "5a8bc6af15f3da322f9a059e15f13632bac647e589aef699e7a723bb6bc779ee",
        "78c16369d0e38832334d523234b5f9ecf2a33ab4781406077791644beaf9cde0",
        FORGEFIEND_LOS_REPORT_PATH,
        frozenset(),
        frozenset(
            {
                "src/warhammer40k_core/geometry/continuous_visibility.py",
                "src/warhammer40k_core/geometry/visibility_witnesses.py",
            }
        ),
        frozenset(
            {
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            }
        ),
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/congruent-ellipse-los-test-v1.json",
                "docs/performance/policy-v3/forgefiend-los-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/build_test_shards.py",
                "scripts/congruent_ellipse_los_test_admission.py",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/focused_shard_observation.py",
                "scripts/fortification_engagement_test_admission.py",
                "tests/code_quality/test_ci_performance_gates.py",
                "tests/code_quality/test_engine_numerical_identity_admission.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/rules/section06/test_visibility.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED,
        HARNESS,
    ),
    ReviewedScope(
        TERRAIN_COVER_BASE,
        TERRAIN_COVER_SPEC_PATH,
        "19067376e472800bf0eeee11e3a0f6bdab10761ac19e1b91cb020e2272b4619f",
        "fa1d93fe8f194f7d92dfea8a9ac1c5cbbd4bd9791b20fed59d8a0562af2a319e",
        TERRAIN_COVER_REPORT_PATH,
        frozenset(),
        frozenset(
            {
                "src/warhammer40k_core/core/visibility.py",
                "src/warhammer40k_core/geometry/visibility_occlusion.py",
            }
        ),
        frozenset(
            {
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            }
        ),
        frozenset(
            {
                "data/source_audits/ci64_provenance_v1/exact-terrain-cover-test-v1.json",
                "docs/performance/policy-v3/exact-terrain-cover-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fortification_engagement_test_admission.py",
                "scripts/terrain_cover_test_admission.py",
                "tests/code_quality/test_ci_performance_gates.py",
                "tests/code_quality/test_engine_numerical_identity_admission.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/rules/section13/test_visibility.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            }
        ),
        REQUIRED,
        HARNESS,
    ),
    ReviewedScope(
        GAMEPLAY_MOVEMENT_BUDGET_BASE,
        "docs/performance/policy-v3/gameplay-movement-budget-input-roles-v4.json",
        "86f038384eb0dd98692caf908c48d6f5e847c4afbd2e4381b5ab99a6eff2df68",
        "033e8384e523829b7b8325e1466c41f6b510e275373224e09ec1d1c45e0b646a",
        "docs/performance/current/gameplay-movement-budget-external-contract.json",
        frozenset(
            (
                "contracts/compatibility/48.0.0-shape.json",
                "contracts/migrations/47-to-48.md",
                "data/source_audits/ci64_provenance_v1/gameplay-movement-budget-test-transition-v1.json",
            )
        ),
        frozenset(
            (
                "contracts/README.md",
                "contracts/compatibility/48.0.0-shape.json",
                "contracts/migrations/47-to-48.md",
                "contracts/openapi.yaml",
                "contracts/schemas/create-session.schema.json",
                "contracts/schemas/session-metadata.schema.json",
                "contracts/schemas/session-persistence.schema.json",
                "data/source_audits/ci64_provenance_v1/gameplay-movement-budget-test-transition-v1.json",
                "src/warhammer40k_core/adapters/battlefield_projection.py",
                "src/warhammer40k_core/adapters/external_contract.py",
                "src/warhammer40k_core/adapters/linux_authority_transport.py",
                "src/warhammer40k_core/adapters/numerical_checkpoint_reconstruction.py",
                "src/warhammer40k_core/adapters/numerical_policy.py",
                "src/warhammer40k_core/ai/canonical_deployment.py",
                "src/warhammer40k_core/ai/deployment_reference_suite.py",
                "src/warhammer40k_core/ai/followthrough_scenario.py",
                "src/warhammer40k_core/ai/matched_attack_scenario.py",
                "src/warhammer40k_core/ai/normal_move_scenario.py",
                "src/warhammer40k_core/ai/opposing_shooter_scenario.py",
                "src/warhammer40k_core/ai/preserve_scenario.py",
                "src/warhammer40k_core/core/visibility.py",
                "src/warhammer40k_core/engine/battle_shock_source_family_authority.py",
                "src/warhammer40k_core/engine/catalog_setup_reactive_charge_move.py",
                "src/warhammer40k_core/engine/charge_move_event_authority.py",
                "src/warhammer40k_core/engine/decision_controller.py",
                "src/warhammer40k_core/engine/event_log.py",
                "src/warhammer40k_core/engine/game_state.py",
                "src/warhammer40k_core/engine/lifecycle.py",
                "src/warhammer40k_core/engine/model_movement_history.py",
                "src/warhammer40k_core/engine/movement_decision_authority.py",
                "src/warhammer40k_core/engine/phases/charge_proposal_flow.py",
                "src/warhammer40k_core/engine/phases/fight_movement_lifecycle.py",
                "src/warhammer40k_core/engine/phases/movement_battle_shock_continuation.py",
                "src/warhammer40k_core/engine/phases/movement_escape_mortals.py",
                "src/warhammer40k_core/engine/phases/movement_fall_back_embark.py",
                "src/warhammer40k_core/engine/phases/movement_resolution_flow.py",
                "src/warhammer40k_core/engine/phases/movement_state.py",
                "src/warhammer40k_core/engine/scout_movement.py",
                "src/warhammer40k_core/engine/setup_flow.py",
                "src/warhammer40k_core/engine/triggered_movement_handler_impl.py",
                "src/warhammer40k_core/geometry/milli_inch_symbolic.py",
                "src/warhammer40k_core/geometry/movement_envelope.py",
                "src/warhammer40k_core/geometry/numerical_identity.py",
                "src/warhammer40k_core/geometry/path_validation_result.py",
                "tests/factions/emperors_children/test_selected_consumers.py",
                "tests/infrastructure/adapters/test_canonical_deployment_coverage.py",
                "tests/infrastructure/adapters/unit/test_linux_authority.py",
                "tests/infrastructure/adapters/unit/test_numerical_policy.py",
                "tests/rules/section01/test_engine_numerical_identity.py",
                "tests/rules/section03/test_facade.py",
                "tests/rules/section09/test_fall_back.py",
                "tests/rules/section11/test_moves.py",
                "tests/rules/section18/test_facade.py",
            )
        ),
        frozenset(
            (
                "contracts/examples/battlefield/geometry-conformance.json",
                "contracts/examples/events/initial-player-a.json",
                "contracts/examples/events/initial-player-b.json",
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/projections/attached_charge_view.json",
                "contracts/examples/projections/hidden_secondary_redaction_view.json",
                "contracts/examples/projections/initial_setup_view_player1.json",
                "contracts/examples/projections/initial_setup_view_player2.json",
                "contracts/examples/projections/post_deployment_view.json",
                "contracts/examples/projections/terrain_snapshot_hidden_reserve_view_player_a.json",
                "contracts/examples/projections/terrain_snapshot_hidden_reserve_view_player_b.json",
                "contracts/examples/projections/visible_modifier_datacard_view.json",
                "contracts/examples/replay-metadata.json",
                "contracts/examples/sessions/create-session.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-create.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            )
        ),
        frozenset(
            (
                "conformance/typescript/src/contract.ts",
                "conformance/typescript/src/generated/openapi.ts",
                "docs/performance/policy-v3/gameplay-movement-budget-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/measure_player_boundary.py",
                "scripts/measure_private_rng_reconstruction.py",
                "tests/code_quality/test_d07_geometry_containment.py",
                "tests/code_quality/test_engine_numerical_identity_admission.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/rules/section07/coverage.json",
                "tests/rules/section18/coverage.json",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            )
        ),
        REQUIRED,
        HARNESS,
    ),
    ReviewedScope(
        NUMERICAL_IDENTITY_MAIN692_BASE,
        NUMERICAL_IDENTITY_MAIN692_SPEC_PATH,
        "0c643bf07f4a7b7c96274f4545b6872a76cc4910b37dcb7d9c82b6f5d4bf53f5",
        "d4b459d606fbe0f6358dcb059feababc332b2eda1ae49ecd66ea6bb82b9608a5",
        NUMERICAL_IDENTITY_MAIN692_REPORT_PATH,
        frozenset(
            [
                "contracts/compatibility/47.0.0-shape.json",
                "contracts/migrations/46-to-47.md",
                "data/source_audits/ci64_provenance_v1/engine-numerical-identity-test-transition-v1.json",
                "src/warhammer40k_core/adapters/numerical_checkpoint_reconstruction.py",
                "src/warhammer40k_core/engine/numerical_identity.py",
                "src/warhammer40k_core/geometry/numerical_identity.py",
                "tests/rules/section01/test_engine_numerical_identity.py",
            ]
        ),
        frozenset(
            [
                "contracts/README.md",
                "contracts/compatibility/47.0.0-shape.json",
                "contracts/migrations/46-to-47.md",
                "contracts/openapi.yaml",
                "contracts/schemas/create-session.schema.json",
                "contracts/schemas/game-view.schema.json",
                "contracts/schemas/replay-metadata.schema.json",
                "contracts/schemas/session-command-outcome.schema.json",
                "contracts/schemas/session-command-result.schema.json",
                "contracts/schemas/session-create.schema.json",
                "contracts/schemas/session-metadata.schema.json",
                "contracts/schemas/session-persistence.schema.json",
                "data/source_audits/ci64_provenance_v1/engine-numerical-identity-test-transition-v1.json",
                "src/warhammer40k_core/adapters/battlefield_projection.py",
                "src/warhammer40k_core/adapters/external_contract.py",
                "src/warhammer40k_core/adapters/linux_authority_transport.py",
                "src/warhammer40k_core/adapters/linux_authority_worker.py",
                "src/warhammer40k_core/adapters/local_session.py",
                "src/warhammer40k_core/adapters/numerical_checkpoint_reconstruction.py",
                "src/warhammer40k_core/adapters/server_sync.py",
                "src/warhammer40k_core/ai/canonical_deployment.py",
                "src/warhammer40k_core/ai/deployment_reference_suite.py",
                "src/warhammer40k_core/ai/followthrough_scenario.py",
                "src/warhammer40k_core/ai/matched_attack_scenario.py",
                "src/warhammer40k_core/ai/normal_move_scenario.py",
                "src/warhammer40k_core/ai/opposing_shooter_scenario.py",
                "src/warhammer40k_core/ai/preserve_scenario.py",
                "src/warhammer40k_core/core/visibility.py",
                "src/warhammer40k_core/engine/game_state.py",
                "src/warhammer40k_core/engine/game_state_payloads.py",
                "src/warhammer40k_core/engine/lifecycle_payload_consistency.py",
                "src/warhammer40k_core/engine/numerical_identity.py",
                "src/warhammer40k_core/engine/replay.py",
                "src/warhammer40k_core/geometry/numerical_identity.py",
                "src/warhammer40k_core/geometry/pathing.py",
                "src/warhammer40k_core/geometry/pose.py",
                "tests/infrastructure/adapters/test_canonical_deployment_coverage.py",
                "tests/infrastructure/adapters/unit/test_linux_authority.py",
                "tests/rules/section01/test_engine_numerical_identity.py",
                "tests/rules/section18/test_facade.py",
                "tests/support/a32_recovery.py",
            ]
        ),
        frozenset(
            [
                "contracts/examples/battlefield/geometry-conformance.json",
                "contracts/examples/events/initial-player-a.json",
                "contracts/examples/events/initial-player-b.json",
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/projections/attached_charge_view.json",
                "contracts/examples/projections/hidden_secondary_redaction_view.json",
                "contracts/examples/projections/initial_setup_view_player1.json",
                "contracts/examples/projections/initial_setup_view_player2.json",
                "contracts/examples/projections/post_deployment_view.json",
                "contracts/examples/projections/terrain_snapshot_hidden_reserve_view_player_a.json",
                "contracts/examples/projections/terrain_snapshot_hidden_reserve_view_player_b.json",
                "contracts/examples/projections/visible_modifier_datacard_view.json",
                "contracts/examples/replay-metadata.json",
                "contracts/examples/sessions/create-session.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-create.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            ]
        ),
        frozenset(
            [
                "conformance/typescript/src/client.ts",
                "conformance/typescript/src/contract.ts",
                "conformance/typescript/src/generated/openapi.operations.ts",
                "conformance/typescript/src/generated/openapi.ts",
                "conformance/typescript/src/proposal-schema.test.ts",
                "docs/performance/policy-v3/numerical-identity-input-roles-v4.json",
                "docs/performance/policy-v3/numerical-identity-main692-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/build_test_shards.py",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/measure_numerical_identity_canonical_preflight.py",
                "scripts/measure_player_boundary.py",
                "scripts/measure_private_rng_reconstruction.py",
                "scripts/reconstruct_local_checkpoint.py",
                "tests/code_quality/test_ci_performance_gates.py",
                "tests/code_quality/test_engine_numerical_identity_admission.py",
                "tests/code_quality/test_qualification40_measurements.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/rules/section07/coverage.json",
                "tests/rules/section18/coverage.json",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            ]
        ),
        frozenset(
            [
                "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Abilities.json",
                "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Datasheets.json",
                "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Datasheets_abilities.json",
                "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Datasheets_keywords.json",
                "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Datasheets_leader.json",
                "docs/source_rules/faq-warhammer-open-tacoma-2026-dtb3ingprd-cvcl2agtfd.pdf",
                "docs/source_rules/tacoma-open-2026-source-package.json",
                "pyproject.toml",
                "scripts/check_ci_attribution_supervisor.py",
                "scripts/ci_attribution_supervisor.py",
                "scripts/source_reuse_experiment.py",
                "tests/code_quality/test_phase18m_conformance_boundary.py",
                "tests/conftest.py",
                "tests/timing_plugin.py",
                "uv.lock",
            ]
        ),
        frozenset(
            [
                "scripts/check_ci_attribution_supervisor.py",
                "scripts/ci_attribution_supervisor.py",
                "scripts/measure_vyper_source_binding.py",
                "scripts/source_reuse_experiment.py",
                "tests/code_quality/test_phase18m_conformance_boundary.py",
                "tests/conftest.py",
                "tests/timing_plugin.py",
            ]
        ),
    ),
    ReviewedScope(
        NUMERICAL_IDENTITY_BASE,
        NUMERICAL_IDENTITY_SPEC_PATH,
        "5e25f3da9242053a216417fde60f1a89d7d1996a8507e150af34a327a5493470",
        "87863d0b5586eb605125944393801dc3703b63c4ee0ab74e6f15f0928d3e4c65",
        NUMERICAL_IDENTITY_REPORT_PATH,
        frozenset(
            [
                "contracts/compatibility/47.0.0-shape.json",
                "contracts/migrations/46-to-47.md",
                "data/source_audits/ci64_provenance_v1/engine-numerical-identity-test-transition-v1.json",
                "src/warhammer40k_core/adapters/numerical_checkpoint_reconstruction.py",
                "src/warhammer40k_core/engine/numerical_identity.py",
                "src/warhammer40k_core/geometry/numerical_identity.py",
                "tests/rules/section01/test_engine_numerical_identity.py",
            ]
        ),
        frozenset(
            [
                "contracts/README.md",
                "contracts/compatibility/47.0.0-shape.json",
                "contracts/migrations/46-to-47.md",
                "contracts/openapi.yaml",
                "contracts/schemas/create-session.schema.json",
                "contracts/schemas/game-view.schema.json",
                "contracts/schemas/replay-metadata.schema.json",
                "contracts/schemas/session-command-outcome.schema.json",
                "contracts/schemas/session-command-result.schema.json",
                "contracts/schemas/session-create.schema.json",
                "contracts/schemas/session-metadata.schema.json",
                "contracts/schemas/session-persistence.schema.json",
                "data/source_audits/ci64_provenance_v1/engine-numerical-identity-test-transition-v1.json",
                "src/warhammer40k_core/adapters/battlefield_projection.py",
                "src/warhammer40k_core/adapters/external_contract.py",
                "src/warhammer40k_core/adapters/linux_authority_worker.py",
                "src/warhammer40k_core/adapters/local_session.py",
                "src/warhammer40k_core/adapters/numerical_checkpoint_reconstruction.py",
                "src/warhammer40k_core/ai/canonical_deployment.py",
                "src/warhammer40k_core/ai/deployment_reference_suite.py",
                "src/warhammer40k_core/ai/followthrough_scenario.py",
                "src/warhammer40k_core/ai/matched_attack_scenario.py",
                "src/warhammer40k_core/ai/normal_move_scenario.py",
                "src/warhammer40k_core/ai/opposing_shooter_scenario.py",
                "src/warhammer40k_core/ai/preserve_scenario.py",
                "README.md",
                "src/warhammer40k_core/adapters/linux_authority_transport.py",
                "src/warhammer40k_core/core/visibility.py",
                "src/warhammer40k_core/engine/game_state.py",
                "src/warhammer40k_core/engine/game_state_payloads.py",
                "src/warhammer40k_core/engine/lifecycle_payload_consistency.py",
                "src/warhammer40k_core/engine/numerical_identity.py",
                "src/warhammer40k_core/engine/replay.py",
                "src/warhammer40k_core/geometry/numerical_identity.py",
                "src/warhammer40k_core/geometry/pathing.py",
                "src/warhammer40k_core/geometry/pose.py",
                "tests/infrastructure/adapters/test_canonical_deployment_coverage.py",
                "tests/infrastructure/adapters/unit/test_linux_authority.py",
                "tests/rules/section01/test_engine_numerical_identity.py",
                "tests/rules/section18/test_facade.py",
                "tests/support/a32_recovery.py",
            ]
        ),
        frozenset(
            [
                "contracts/examples/battlefield/geometry-conformance.json",
                "contracts/examples/events/initial-player-a.json",
                "contracts/examples/events/initial-player-b.json",
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/projections/attached_charge_view.json",
                "contracts/examples/projections/hidden_secondary_redaction_view.json",
                "contracts/examples/projections/initial_setup_view_player1.json",
                "contracts/examples/projections/initial_setup_view_player2.json",
                "contracts/examples/projections/post_deployment_view.json",
                "contracts/examples/projections/terrain_snapshot_hidden_reserve_view_player_a.json",
                "contracts/examples/projections/terrain_snapshot_hidden_reserve_view_player_b.json",
                "contracts/examples/projections/visible_modifier_datacard_view.json",
                "contracts/examples/replay-metadata.json",
                "contracts/examples/sessions/create-session.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-create.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            ]
        ),
        frozenset(
            [
                "docs/performance/policy-v3/numerical-identity-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/build_test_shards.py",
                "scripts/current_shard_assignment.py",
                "scripts/current_shard_compatibility.py",
                "scripts/engine_numerical_identity_shard_admission.py",
                "scripts/engine_numerical_identity_test_admission.py",
                "scripts/fetch_scheduling_sources.py",
                "scripts/measure_numerical_identity_canonical_preflight.py",
                "scripts/measure_player_boundary.py",
                "scripts/measure_private_rng_reconstruction.py",
                "scripts/reconstruct_local_checkpoint.py",
                "tests/code_quality/test_ci_performance_gates.py",
                "tests/code_quality/test_engine_numerical_identity_shard_admission.py",
                "tests/code_quality/test_exact_contact_shard_admission.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/daemons_native_source_preservation.py",
                "tests/rules/section07/coverage.json",
                "tests/rules/section18/coverage.json",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            ]
        ),
        frozenset(
            [
                "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Abilities.json",
                "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Datasheets.json",
                "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Datasheets_abilities.json",
                "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Datasheets_keywords.json",
                "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Datasheets_leader.json",
                "docs/source_rules/faq-warhammer-open-tacoma-2026-dtb3ingprd-cvcl2agtfd.pdf",
                "docs/source_rules/tacoma-open-2026-source-package.json",
                "pyproject.toml",
                "scripts/check_ci_attribution_supervisor.py",
                "scripts/ci_attribution_supervisor.py",
                "scripts/source_reuse_experiment.py",
                "tests/code_quality/test_phase18m_conformance_boundary.py",
                "tests/conftest.py",
                "tests/timing_plugin.py",
                "uv.lock",
            ]
        ),
        frozenset(
            [
                "scripts/check_ci_attribution_supervisor.py",
                "scripts/ci_attribution_supervisor.py",
                "scripts/measure_vyper_source_binding.py",
                "scripts/source_reuse_experiment.py",
                "tests/code_quality/test_phase18m_conformance_boundary.py",
                "tests/conftest.py",
                "tests/timing_plugin.py",
            ]
        ),
    ),
    ReviewedScope(
        BASE,
        SPEC_PATH,
        "76d0e3bc6cd71c5205cabf30c990f16bf190632953d5fec2978ac660abb7c37f",
        "0df4b51388949aa86d8fd0cc4f0952e49341d80a6bd1c57754971209576fd258",
        "docs/performance/current/vyper-source-bc9-v4.json",
        NEW_TREATMENT,
        TREATMENT,
        DERIVED,
        CONTROL,
        REQUIRED,
        HARNESS,
    ),
    ReviewedScope(
        EC_BASE,
        EC_SPEC_PATH,
        "27a4bbd23a55f34672dcfb36767bb424b285d0ae65ad6ea08fb5c8e9f6484020",
        "9d656dd9200d0d692c9fe3bfd7b1f0ecacaa805e8dd5d610f93ad92a27c40e05",
        EC_REPORT_PATH,
        frozenset(
            [
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/emperors_children_profiles_2026_10.overlay-pack.json",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/emperors_children_profiles_2026_10.py",
                "tools/generate_emperors_children_current_profiles.py",
            ]
        ),
        frozenset(
            [
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/emperors_children_profiles_2026_10.overlay-pack.json",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/emperors_children_profiles_2026_10.py",
                "tools/ability_support_sources.py",
                "tools/generate_emperors_children_current_profiles.py",
            ]
        ),
        frozenset(
            [
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            ]
        ),
        frozenset(
            [
                "data/source_audits/ci64_provenance_v1/test-cutover.json",
                "data/source_audits/supported_rules_2026_10/ec-profiles.json",
                "docs/performance/policy-v3/ec-profile-input-roles-v4.json",
                "docs/performance/policy-v3/ec-provenance-20261031/phase14a-predecessor.py.txt",
                "docs/performance/policy-v3/operation-map.json",
                "scripts/check_performance_policy.py",
                "scripts/measure_vyper_source_binding.py",
                "tests/category_migration_preservation.py",
                "tests/code_quality/test_category_migration_preservation.py",
                "tests/code_quality/test_current_comparison_routing.py",
                "tests/code_quality/test_performance_tool_inputs.py",
                "tests/code_quality/test_phase14a_source_identity.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/factions/aeldari/unit/test_battle_focus_consumers.py",
                "tests/factions/emperors_children/test_selected_consumers.py",
                "tests/factions/emperors_children/test_shared_attack_consumers.py",
                "tests/rules/section02/test_02_04_01_constructed_contract.py",
                "tests/rules/section02/test_02_04_weapons.py",
                "tests/rules/section05/coverage.json",
                "tests/rules/section05/test_rolls.py",
                "tests/rules/section05/test_toughness.py",
                "tests/rules/section18/coverage.json",
                "tests/rules/section18/test_emergency_status.py",
                "tests/support/section05_fixtures.py",
                "tools/performance_tool_inputs.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            ]
        ),
        REQUIRED,
        HARNESS,
    ),
    ReviewedScope(
        ACTS_BASE,
        ACTS_SPEC_PATH,
        "1321bb30199f34a0baff2ede6b58b543113e99fc1d59fb3f42e5547a1e2724ae",
        "0609643f0ac6d04f9ff8e9ea38d51baec2ef75d24f18c38f68f5b0dac4fa4d42",
        ACTS_REPORT_PATH,
        frozenset(
            [
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/adepta_sororitas/turn_sequencing.py"
            ]
        ),
        frozenset(
            [
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/adepta_sororitas/army_rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/adepta_sororitas/destruction_sequencing.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/adepta_sororitas/round_sequencing.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/adepta_sororitas/turn_sequencing.py",
                "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/faction_coverage_2026_27.py",
                "tools/generate_ability_support_matrix.py",
            ]
        ),
        frozenset(
            [
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "data/generated/ability_coverage/cross_source_semantic_equivalence.json",
                "data/generated/ability_coverage/runtime_content_semantic_coverage.json",
                "data/generated/ability_coverage/ability_coverage_rows.json",
                "data/generated/ability_coverage/ability_support_category_rows.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            ]
        ),
        frozenset(
            [
                ".gitattributes",
                "FACTION_INTEGRATION.md",
                "ci/quality_shards/all.txt",
                "ci/quality_shards/shard-1.txt",
                "ci/quality_shards/shard-4.txt",
                "data/source_audits/ci64_provenance_v1/test-cutover.json",
                "data/source_audits/supported_rules_2026_10/acts-of-faith-timing.json",
                "docs/performance/policy-v3/acts-of-faith-input-roles-v4.json",
                "docs/performance/policy-v3/acts-provenance-20261031/runtime-hook-predecessor.py.txt",
                "docs/performance/policy-v3/acts-provenance-20261031/source-scope-predecessor.py.txt",
                "docs/performance/policy-v3/operation-map.json",
                "tests/category_migration_preservation.py",
                "tests/code_quality/test_category_migration_preservation.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/infrastructure/runtime_hooks/unit/test_runtime_hook_bindings.py",
                "docs/performance/policy-v3/acts-provenance-20261031/runtime-consumer-predecessor.py.txt",
                "tests/shared/category_migration/reporting__test_runtime_consumer_evidence.py",
                "docs/performance/policy-v3/acts-provenance-20261031/inactive-acts-api-recipe.json",
                "docs/performance/policy-v3/acts-provenance-20261031/inactive-acts-predecessor.py.txt",
                "scripts/build_test_shards.py",
                "tests/unit/test_phase17g_adepta_sororitas_army_rule.py",
                "tests/support/acts_of_faith.py",
                "tests/support/acts_preservation.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            ]
        ),
        REQUIRED,
        HARNESS,
    ),
    ReviewedScope(
        DEFILER_BASE,
        DEFILER_SPEC_PATH,
        "e8ffff573fad9ae0e065061bf2de00cd1999fd1a77a3d80419709920cc596553",
        "faee397a17a5ae4ea1d536640334d49c75824ac73b487a2eb05b02a0609aa9de",
        DEFILER_REPORT_PATH,
        frozenset(),
        frozenset(
            [
                "src/warhammer40k_core/rules/wahapedia_bridge.py",
                "src/warhammer40k_core/rules/wahapedia_replacement_option_bridge.py",
                "tools/maulerfiend_cross_faction_support.py",
            ]
        ),
        frozenset(
            [
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "data/generated/ability_coverage/maulerfiend_cross_faction_support.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            ]
        ),
        frozenset(
            [
                "ci/quality_shards/all.txt",
                "ci/quality_shards/shard-1.txt",
                "ci/quality_shards/shard-4.txt",
                "data/source_audits/ci64_provenance_v1/test-cutover.json",
                "data/source_audits/supported_rules_2026_10/defiler-replacement.json",
                "docs/performance/policy-v3/defiler-input-roles-v4.json",
                "docs/performance/policy-v3/operation-map.json",
                "tests/category_migration_preservation.py",
                "tests/code_quality/test_category_migration_preservation.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/rules/section22/test_wargear.py",
                "tests/support/acts_preservation.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            ]
        ),
        REQUIRED,
        HARNESS,
    ),
    ReviewedScope(
        PR2_BASE,
        PR2_SPEC_PATH,
        "70668f98b890a5ae16ead39d2469f7e01e9684389df45c777041d98bd189b9c5",
        "782982e6bec27e0e5bb51b6b0aa2dd7f952a60c3a43a3fe8a5a04644737d27a6",
        PR2_REPORT_PATH,
        frozenset(
            [
                "contracts/compatibility/46.0.0-shape.json",
                "contracts/migrations/45-to-46.md",
                "src/warhammer40k_core/adapters/viewer_identity.py",
                "src/warhammer40k_core/ai/player_policy.py",
                "src/warhammer40k_core/ai/runner.py",
                "src/warhammer40k_core/engine/private_randomness.py",
                "tests/support/private_randomness.py",
            ]
        ),
        frozenset(
            [
                "src/warhammer40k_core/engine/setup_flow.py",
                "contracts/README.md",
                "contracts/compatibility-policy.md",
                "contracts/compatibility/46.0.0-shape.json",
                "contracts/migrations/45-to-46.md",
                "contracts/openapi.yaml",
                "contracts/schemas/create-session.schema.json",
                "contracts/schemas/decision-request-view.schema.json",
                "contracts/schemas/event-delta.schema.json",
                "contracts/schemas/game-view.schema.json",
                "contracts/schemas/lifecycle-status.schema.json",
                "contracts/schemas/replay-metadata.schema.json",
                "contracts/schemas/session-command-envelope.schema.json",
                "contracts/schemas/session-command-outcome.schema.json",
                "contracts/schemas/session-command-result.schema.json",
                "contracts/schemas/session-create.schema.json",
                "contracts/schemas/session-metadata.schema.json",
                "contracts/schemas/session-persistence.schema.json",
                "contracts/schemas/session-projection.schema.json",
                "scripts/export_ui_contract_fixtures.py",
                "src/warhammer40k_core/adapters/checkpoint_reconstruction.py",
                "src/warhammer40k_core/adapters/command_protocol.py",
                "src/warhammer40k_core/adapters/contracts.py",
                "src/warhammer40k_core/adapters/decisions.py",
                "src/warhammer40k_core/adapters/event_stream.py",
                "src/warhammer40k_core/adapters/external_contract.py",
                "src/warhammer40k_core/adapters/headless.py",
                "src/warhammer40k_core/adapters/local_session.py",
                "src/warhammer40k_core/adapters/network.py",
                "src/warhammer40k_core/adapters/projection.py",
                "src/warhammer40k_core/adapters/redaction.py",
                "src/warhammer40k_core/adapters/server.py",
                "src/warhammer40k_core/adapters/server_commands.py",
                "src/warhammer40k_core/adapters/server_mutations.py",
                "src/warhammer40k_core/adapters/server_responses.py",
                "src/warhammer40k_core/adapters/server_sync.py",
                "src/warhammer40k_core/adapters/session_events.py",
                "src/warhammer40k_core/adapters/session_protocol.py",
                "src/warhammer40k_core/adapters/session_recovery.py",
                "src/warhammer40k_core/adapters/session_revision.py",
                "src/warhammer40k_core/adapters/setup_smoke.py",
                "src/warhammer40k_core/adapters/ui.py",
                "src/warhammer40k_core/adapters/viewer_identity.py",
                "src/warhammer40k_core/ai/player_policy.py",
                "src/warhammer40k_core/ai/runner.py",
                "src/warhammer40k_core/engine/attack_completion_triggers.py",
                "src/warhammer40k_core/engine/attack_sequence_damage_rerolls.py",
                "src/warhammer40k_core/engine/attack_sequence_destroyed_transport.py",
                "src/warhammer40k_core/engine/attack_sequence_dice_rerolls.py",
                "src/warhammer40k_core/engine/attack_sequence_dispatch.py",
                "src/warhammer40k_core/engine/attack_sequence_group_selection.py",
                "src/warhammer40k_core/engine/battle_shock_modifier_continuation.py",
                "src/warhammer40k_core/engine/battle_shock_outcome_triggers.py",
                "src/warhammer40k_core/engine/battle_shock_resolution.py",
                "src/warhammer40k_core/engine/battle_shock_resolution_authority.py",
                "src/warhammer40k_core/engine/catalog_command_point_test_evaluation.py",
                "src/warhammer40k_core/engine/catalog_command_restoration_runtime.py",
                "src/warhammer40k_core/engine/catalog_fall_back_denial_sequencing.py",
                "src/warhammer40k_core/engine/catalog_fight_end_triggered_movement_runtime.py",
                "src/warhammer40k_core/engine/catalog_poisoned_status_runtime.py",
                "src/warhammer40k_core/engine/catalog_selected_target_mortal_wounds.py",
                "src/warhammer40k_core/engine/catalog_setup_reactive_shoot_charge.py",
                "src/warhammer40k_core/engine/charge_roll_flow.py",
                "src/warhammer40k_core/engine/charge_roll_reroll_requests.py",
                "src/warhammer40k_core/engine/command_battle_shock_history.py",
                "src/warhammer40k_core/engine/desperate_escape_mortal_wounds.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/adepta_sororitas/army_rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/aeldari/detachments/corsair_coterie/stratagems.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/aeldari/detachments/path_of_the_outcast/stratagems.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/chaos_daemons/datasheets.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/chaos_daemons/detachments/shadow_legion/enhancements.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/chaos_knights/army_rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/imperial_knights/army_rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/necrons/army_rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/thousand_sons/army_rule.py",
                "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/round_sequencing.py",
                "src/warhammer40k_core/engine/faction_resources.py",
                "src/warhammer40k_core/engine/fight_attack_completion.py",
                "src/warhammer40k_core/engine/fight_unit_selected_grant_resolution.py",
                "src/warhammer40k_core/engine/game_state.py",
                "src/warhammer40k_core/engine/game_state_payloads.py",
                "src/warhammer40k_core/engine/hazardous_completion.py",
                "src/warhammer40k_core/engine/lifecycle.py",
                "src/warhammer40k_core/engine/lifecycle_payload_consistency.py",
                "src/warhammer40k_core/engine/melee_weapon_commitment.py",
                "src/warhammer40k_core/engine/missions.py",
                "src/warhammer40k_core/engine/model_shooting_completion.py",
                "src/warhammer40k_core/engine/move_keyword_completion.py",
                "src/warhammer40k_core/engine/movement_phase_end_mortal_wounds.py",
                "src/warhammer40k_core/engine/phases/command.py",
                "src/warhammer40k_core/engine/phases/command_battle_shock_rerolls.py",
                "src/warhammer40k_core/engine/phases/fight_melee.py",
                "src/warhammer40k_core/engine/phases/movement_action_decisions.py",
                "src/warhammer40k_core/engine/phases/movement_completion_candidates.py",
                "src/warhammer40k_core/engine/phases/movement_options_dice.py",
                "src/warhammer40k_core/engine/phases/movement_rules_unit_disembark.py",
                "src/warhammer40k_core/engine/phases/shooting_declaration_validation.py",
                "src/warhammer40k_core/engine/phases/shooting_handler.py",
                "src/warhammer40k_core/engine/phases/shooting_reactions.py",
                "src/warhammer40k_core/engine/phases/shooting_surge_candidates.py",
                "src/warhammer40k_core/engine/private_randomness.py",
                "src/warhammer40k_core/engine/random_profile_evaluation.py",
                "src/warhammer40k_core/engine/random_weapon_range.py",
                "src/warhammer40k_core/engine/replay.py",
                "src/warhammer40k_core/engine/retained_destruction_attack.py",
                "src/warhammer40k_core/engine/retained_destruction_cleanup.py",
                "src/warhammer40k_core/engine/retained_destruction_rule.py",
                "src/warhammer40k_core/engine/return_on_death.py",
                "src/warhammer40k_core/engine/rule_model_destruction.py",
                "src/warhammer40k_core/engine/shooting_selection_completion.py",
                "src/warhammer40k_core/engine/stratagems_core_handlers.py",
                "src/warhammer40k_core/engine/stratagems_effect_handlers.py",
                "src/warhammer40k_core/engine/stratagems_generic_rule_ir.py",
                "src/warhammer40k_core/engine/stratagems_generic_rule_ir_runtime.py",
                "src/warhammer40k_core/engine/surge_authority.py",
                "src/warhammer40k_core/engine/surge_history.py",
                "src/warhammer40k_core/engine/transports.py",
                "src/warhammer40k_core/engine/triggered_movement_selection.py",
                "src/warhammer40k_core/engine/unit_move_completed_hooks.py",
                "src/warhammer40k_core/interfaces/cli.py",
                "tests/phase15a_charge_config_helpers.py",
                "tests/phase15a_charge_declaration_helpers.py",
                "tests/support/private_randomness.py",
            ]
        ),
        frozenset(
            [
                "contracts/examples/decisions/families/select_movement_action.json",
                "contracts/examples/decisions/families/select_movement_unit.json",
                "contracts/examples/decisions/families/select_secondary_missions.json",
                "contracts/examples/decisions/families/submit_movement_proposal.json",
                "contracts/examples/decisions/pending_movement_request.json",
                "contracts/examples/events/initial-player-a.json",
                "contracts/examples/events/initial-player-b.json",
                "contracts/examples/persistence/session-persistence.json",
                "contracts/examples/projections/attached_charge_view.json",
                "contracts/examples/projections/hidden_secondary_redaction_view.json",
                "contracts/examples/projections/initial_setup_view_player1.json",
                "contracts/examples/projections/initial_setup_view_player2.json",
                "contracts/examples/projections/post_deployment_view.json",
                "contracts/examples/projections/terrain_snapshot_hidden_reserve_view_player_a.json",
                "contracts/examples/projections/terrain_snapshot_hidden_reserve_view_player_b.json",
                "contracts/examples/projections/visible_modifier_datacard_view.json",
                "contracts/examples/replay-metadata.json",
                "contracts/examples/sessions/create-session.json",
                "contracts/examples/sessions/session-command-envelope.json",
                "contracts/examples/sessions/session-command-outcome.json",
                "contracts/examples/sessions/session-command-started.json",
                "contracts/examples/sessions/session-create.json",
                "contracts/examples/sessions/session-metadata-created.json",
                "contracts/examples/statuses/advanced.json",
                "contracts/examples/statuses/invalid.json",
                "contracts/examples/statuses/terminal.json",
                "contracts/examples/statuses/unsupported.json",
                "contracts/examples/statuses/waiting-for-decision.json",
                "contracts/examples/support-profile-player-a-redacted.json",
                "contracts/examples/support-profile-player-b-redacted.json",
                "contracts/examples/support-profile.json",
                "contracts/manifest.json",
                "src/warhammer40k_core/_engine_build_manifest.json",
            ]
        ),
        frozenset(
            [
                "tests/infrastructure/setup/unit/test_setup_completion.py",
                "pyproject.toml",
                "tests/code_quality/test_quality_runtime.py",
                "tests/code_quality/test_section08_native_mission_source.py",
                "ci/quality_shards/all.txt",
                "ci/quality_shards/shard-1.txt",
                "ci/quality_shards/shard-3.txt",
                "ci/quality_shards/shard-4.txt",
                "data/source_audits/ci64_provenance_v1/test-cutover.json",
                "data/source_audits/private_rng_fixture_preimages_v1.json",
                "docs/performance/policy-v3/operation-map.json",
                "docs/performance/policy-v3/pr2-player-boundary-input-roles-v4.json",
                "scripts/build_test_shards.py",
                "scripts/measure_player_boundary.py",
                "scripts/measure_private_rng_reconstruction.py",
                "scripts/measure_private_tactical_draw.py",
                "scripts/mock_event_layout_ui.py",
                "tests/action_battle_shock_helpers.py",
                "tests/category_migration_preservation.py",
                "tests/code_quality/test_adapter_decision_contract.py",
                "tests/code_quality/test_category_migration_preservation.py",
                "tests/code_quality/test_ci_performance_gates.py",
                "tests/code_quality/test_order84_dice_authority.py",
                "tests/code_quality/test_performance_policy.py",
                "tests/code_quality/test_performance_reconstruction_campaign.py",
                "tests/code_quality/test_phase18e_server_network_audit.py",
                "tests/code_quality/test_registered_source_scopes.py",
                "tests/code_quality/test_starfang_source_policy.py",
                "tests/conftest.py",
                "tests/core_stratagem_helpers.py",
                "tests/daemons_native_source_helpers.py",
                "tests/daemons_native_source_preservation.py",
                "tests/dice_result_semantics_helpers.py",
                "tests/disembark_eligibility_helpers.py",
                "tests/factions/aeldari/army_rule_helpers.py",
                "tests/factions/aeldari/lhykhis_helpers.py",
                "tests/factions/aeldari/mandiblasters_helpers.py",
                "tests/factions/aeldari/unit/test_battle_focus_consumers.py",
                "tests/factions/aeldari/unit/test_lhykhis.py",
                "tests/factions/aeldari/unit/test_mandiblasters.py",
                "tests/factions/aeldari/unit/test_unit_abilities.py",
                "tests/factions/chaos_daemons/integration/test_cavalcade_v995_roster.py",
                "tests/factions/chaos_daemons/integration/test_horror_split_materialization.py",
                "tests/factions/chaos_daemons/unit/test_chaos_daemons_army_rule.py",
                "tests/factions/death_guard/army_rule_helpers.py",
                "tests/factions/emperors_children/test_selected_consumers.py",
                "tests/factions/grey_knights/unit/test_grey_knights_army_rule.py",
                "tests/factions/leagues_of_votann/unit/test_leagues_of_votann_army_rule.py",
                "tests/factions/necrons/unit/test_necrons_army_rule.py",
                "tests/factions/orks/unit/test_orks_army_rule.py",
                "tests/factions/tau_empire/unit/test_tau_empire_army_rule.py",
                "tests/factions/tyranids/unit/test_tyranids_army_rule.py",
                "tests/factions/world_eaters/attack_helpers.py",
                "tests/factions/world_eaters/unit/test_blessings_gameplay.py",
                "tests/factions/world_eaters/unit/test_icon_gameplay.py",
                "tests/factions/world_eaters/unit/test_total_carnage_gameplay.py",
                "tests/factions/world_eaters/unit/test_world_eaters_army_rule.py",
                "tests/factions/world_eaters/world_eaters_helpers.py",
                "tests/infrastructure/adapters/unit/test_session_commands.py",
                "tests/infrastructure/decisions/unit/test_physical_proposal_prevalidation.py",
                "tests/infrastructure/lifecycle/unit/test_lifecycle.py",
                "tests/infrastructure/missions/unit/test_event_companion_part2.py",
                "tests/infrastructure/rule_execution/unit/test_rule_execution.py",
                "tests/order127_helpers.py",
                "tests/order57_destroyed_referent_helpers.py",
                "tests/order59_empty_dedicated_transport_helpers.py",
                "tests/order63_reserve_transport_helpers.py",
                "tests/order79_choice_helpers.py",
                "tests/phase10p_reserves_helpers.py",
                "tests/phase11c_command_phase_helpers.py",
                "tests/phase13b_shooting_declaration_helpers.py",
                "tests/phase15c_fight_order_helpers.py",
                "tests/phase17n_step5g_pairing_certification_helpers.py",
                "tests/rules/rules24/unit/test_return_on_death.py",
                "tests/rules/section01/test_01_05_choice.py",
                "tests/rules/section04/test_completion_boundaries.py",
                "tests/rules/section09/coverage.json",
                "tests/rules/section09/test_distances.py",
                "tests/rules/section09/test_fall_back.py",
                "tests/rules/section09/test_focused_checkpoint.py",
                "tests/rules/section11/coverage.json",
                "tests/rules/section11/test_selection.py",
                "tests/rules/section15/coverage.json",
                "tests/rules/section15/test_mortals.py",
                "tests/rules/section15/test_reactions.py",
                "tests/rules/section15/test_reroll.py",
                "tests/rules/section15/test_snap_faqs.py",
                "tests/rules/section18/coverage.json",
                "tests/rules/section18/test_emergency_status.py",
                "tests/rules/section18/test_facade.py",
                "tests/rules/section21/coverage.json",
                "tests/rules/section21/test_boundaries.py",
                "tests/rules/section22/coverage.json",
                "tests/rules/section22/test_damage.py",
                "tests/rules/section24/test_damaged.py",
                "tests/rules/section25/coverage.json",
                "tests/rules/section25/test_facade.py",
                "tests/shared/category_migration/generic_rule_ability_registry.py",
                "tests/shared/category_migration/horror_split_materialization.py",
                "tests/shared/category_migration/phase10d_battlefield_transitions.py",
                "tests/shared/category_migration/phase11a_mission_pack.py",
                "tests/shared/category_migration/phase11e_mission_scoring_cleanup_configuration.py",
                "tests/shared/category_migration/phase11f_game_end_scoring.py",
                "tests/shared/category_migration/phase16a_deployment.py",
                "tests/shared/category_migration/phase16b_prebattle.py",
                "tests/shared/category_migration/phase16e_setup_completion.py",
                "tests/shared/category_migration/phase17d_rule_execution.py",
                "tests/shared/category_migration/phase17g_black_templars_army_rule.py",
                "tests/shared/category_migration/phase17g_runtime_content.py",
                "tests/shared/category_migration/phase17n_primary_scoring_grammar.py",
                "tests/shared/category_migration/phase17n_primary_scoring_spatial_evidence.py",
                "tests/shared/category_migration/phase18f_session_commands.py",
                "tests/shared/category_migration/phase18l_session_persistence.py",
                "tests/shared/category_migration/phase9b_lifecycle.py",
                "tests/shared/category_migration/primary_boundary_scoring_builders.py",
                "tests/shared/category_migration/primary_boundary_state_and_geometry.py",
                "tests/shared/category_migration/return_on_death.py",
                "tests/shared/category_migration/tracked_targets.py",
                "tests/shared/category_migration/ws14_generic_ir_lifecycle_court.py",
                "tests/shared/category_migration/ws14_generic_ir_lifecycle_more_dakka.py",
                "tests/shared/category_migration/ws14_generic_ir_lifecycle_spectacle.py",
                "tests/support/a32_transport.py",
                "tests/support/battle_shock_batch04.py",
                "tests/support/catalog_runtime_fixtures.py",
                "tests/support/faction_batch01.py",
                "tests/support/faction_layout_preservation.py",
                "tests/support/fight_phase_reconstruction.py",
                "tests/support/fixtures/player_boundary_config.json",
                "tests/support/fixtures/private_rng_reconstruction_config.json",
                "tests/rules/section07/coverage.json",
                "tests/support/private_rng_fixture_preservation.py",
                "tests/support/section02_fixtures.py",
                "tests/support/section03_session.py",
                "tests/support/section05_rule_effect_retention.py",
                "tests/support/section08_fixtures.py",
                "tests/support/section11_fixtures.py",
                "tests/support/section12_fixtures.py",
                "tests/support/section15_fixtures.py",
                "tests/support/sorcerer_native.py",
                "tests/support/viewer_identity_fixtures.py",
                "tests/unit/test_phase11e_mission_scoring_cleanup.py",
                "tools/performance_policy.py",
                "tools/performance_private_randomness.py",
                "tools/performance_tool_inputs_v4.py",
                "tools/source_scope_provenance.py",
            ]
        ),
        REQUIRED,
        HARNESS,
    ),
)


def registered_scope(base: str = BASE) -> ReviewedScope:
    matches = [scope for scope in _SCOPES if scope.base == base]
    if len(matches) != 1:
        raise ValueError("V4 requires an exact PR600 or registered reviewed base.")
    return matches[0]


def scope_for_specification(path: str) -> ReviewedScope:
    matches = [scope for scope in _SCOPES if scope.spec_path == path]
    if len(matches) != 1:
        raise ValueError("Unknown v4 reviewed role specification.")
    return matches[0]


def registered_declarations() -> tuple[dict[str, str], ...]:
    return tuple({"schema": SCHEMA, "role_specification": scope.spec_path} for scope in _SCOPES)


def validate_scope_binding(base: str, binding: dict[str, object]) -> ReviewedScope:
    scope = registered_scope(base)
    if (
        binding.get("schema") != SCHEMA
        or binding.get("role_spec_sha256") != scope.spec_canonical_sha256
    ):
        raise ValueError("V4 report does not bind the exact registered scope.")
    return scope


def selected(path: str, *, scope_base: str = BASE) -> bool:
    """Complete code, source-data, schema and copied-output input boundaries.

    Current reports live only under docs/performance/current; neither reports nor
    the assessment recursively hash themselves. The fixed role spec is included.
    """
    scope = registered_scope(scope_base)
    return (
        path.startswith(("src/", "tests/", "scripts/", "tools/", "contracts/", "schemas/", "data/"))
        or path in scope.required | scope.control
    )


def validate_spec(spec: dict[str, object], *, scope_base: str = BASE) -> None:
    scope = registered_scope(scope_base)
    if spec.keys() != {
        "schema",
        "family",
        "workload",
        "base",
        "treatment",
        "derived_outputs",
        "control_plane",
        "required_dependencies",
        "harness",
    } or (spec["schema"], spec["family"], spec["workload"], spec["base"]) != (
        SCHEMA,
        original.FAMILY,
        original.WORKLOAD,
        scope.base,
    ):
        raise ValueError("Unsupported v4 exact-base role specification.")
    control = original.input_object(spec["control_plane"])
    original.input_paths(list(control))
    if (
        frozenset(original.input_paths(spec["treatment"])) != scope.treatment
        or frozenset(original.input_paths(spec["derived_outputs"])) != scope.derived
        or control.keys() != scope.control
        or frozenset(original.input_paths(spec["required_dependencies"])) != scope.required
        or frozenset(original.input_paths(spec["harness"])) != scope.harness
    ):
        raise ValueError("V4 roles differ from the exact reviewed workload scope.")
    if scope.treatment & (scope.derived | scope.control) or scope.derived & scope.control:
        raise ValueError("Overlapping v4 roles.")
    if any(not isinstance(reason, str) or len(reason.strip()) < 20 for reason in control.values()):
        raise ValueError("Every v4 control requires an explicit workload-role reason.")

    if original.digest(spec) != scope.spec_canonical_sha256:
        raise ValueError("V4 specification differs from its registered canonical digest.")


def read_role_spec(root: Path, *, scope_base: str = BASE) -> dict[str, object]:
    scope = registered_scope(scope_base)
    path = root / scope.spec_path
    if path.is_symlink() or not path.is_file():
        raise ValueError("V4 specification must be a regular reviewed file.")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != scope.spec_raw_sha256:
        raise ValueError("V4 specification raw bytes differ from its reviewed registration.")
    spec = original.input_object(json.loads(raw, object_pairs_hook=original.unique_input_object))
    validate_spec(spec, scope_base=scope.base)
    return spec


def classify_inputs(
    *,
    spec: dict[str, object],
    base: dict[str, str],
    head: dict[str, str],
    base_revision: str,
    head_revision: str,
    head_input_digest: str,
    harness_base: dict[str, str],
    harness_head: dict[str, str],
) -> dict[str, object]:
    scope = registered_scope(base_revision)
    validate_spec(spec, scope_base=scope.base)
    for identity, length in ((base_revision, 40), (head_revision, 40), (head_input_digest, 64)):
        if len(identity) != length or any(c not in "0123456789abcdef" for c in identity):
            raise ValueError("Missing actual v4 revision/input digest.")
    if base_revision != scope.base or head_revision == scope.base:
        raise ValueError("V4 requires the exact PR600 base and a fresh head.")
    for inventory in (base, head, harness_base, harness_head):
        original.input_paths(list(inventory))
        if any(
            len(value) != 64 or any(c not in "0123456789abcdef" for c in value)
            for value in inventory.values()
        ):
            raise ValueError("V4 inputs require complete raw-byte SHA256 identities.")
    if (
        not base.keys() >= scope.required | scope.derived | (scope.treatment - scope.new_treatment)
        or base.keys() & scope.new_treatment
    ):
        raise ValueError("V4 base source/dependency presence differs from the reviewed base.")
    if not head.keys() >= scope.required | scope.treatment | scope.derived | scope.control:
        raise ValueError("V4 head lacks required source/dependency inputs.")
    common_base = {
        p: v for p, v in base.items() if p not in scope.treatment | scope.derived | scope.control
    }
    common_head = {
        p: v for p, v in head.items() if p not in scope.treatment | scope.derived | scope.control
    }
    if common_base != common_head:
        raise ValueError("True common source/fixture/workload/dependency inputs changed.")
    if (
        harness_base.keys() != scope.harness
        or harness_base != harness_head
        or harness_head != {p: head[p] for p in scope.harness}
    ):
        raise ValueError("V4 requires the same independently bound harness on both arms.")
    sides: dict[str, object] = {}
    for name, inventory, revision in (("base", base, base_revision), ("head", head, head_revision)):
        sides[name] = {
            "revision": revision,
            "inventory": inventory,
            "inventory_sha256": original.digest(inventory),
            "implementation": {p: inventory.get(p) for p in sorted(scope.treatment)},
            "derived_outputs": {p: inventory[p] for p in sorted(scope.derived)},
            "control_plane": {p: inventory.get(p) for p in sorted(scope.control)},
        }
    return {
        "schema": SCHEMA,
        "family": original.FAMILY,
        "role_spec_sha256": original.digest(spec),
        "head_input_digest": head_input_digest,
        "common": common_head,
        "common_sha256": original.digest(common_head),
        "sides": sides,
        "harness": {
            "base": harness_base,
            "head": harness_head,
            "sha256": original.digest(harness_head),
        },
    }


def git_inventory(
    root: Path, revision: str, *, scope_base: str = BASE
) -> tuple[dict[str, str], dict[str, str]]:
    """Hash independently fetched Git blobs in bounded batches, without checkout."""
    git = ["git", "-c", f"safe.directory={root.as_posix()}"]
    entries = subprocess.check_output([*git, "ls-tree", "-r", "-z", revision], cwd=root)
    objects: dict[str, str] = {}
    for row in entries.decode().split("\0"):
        if row:
            metadata, path = row.split("\t", 1)
            mode, kind, oid = metadata.split()
            if selected(path, scope_base=scope_base):
                if kind != "blob" or mode not in {"100644", "100755"}:
                    raise ValueError("V4 inputs must be regular Git blobs.")
                objects[path] = oid
    inventory: dict[str, str] = {}
    paths = sorted(objects)
    for offset in range(0, len(paths), 32):
        batch = paths[offset : offset + 32]
        payload = subprocess.check_output(
            [*git, "cat-file", "--batch"],
            input="".join(objects[p] + "\n" for p in batch).encode(),
            cwd=root,
        )
        cursor = 0
        for path in batch:
            boundary = payload.index(b"\n", cursor)
            oid, kind, length = payload[cursor:boundary].decode().split()
            start, end = boundary + 1, boundary + 1 + int(length)
            if oid != objects[path] or kind != "blob" or payload[end : end + 1] != b"\n":
                raise ValueError("V4 Git input identity or framing drifted.")
            inventory[path] = hashlib.sha256(payload[start:end]).hexdigest()
            cursor = end + 1
        if cursor != len(payload):
            raise ValueError("Unexpected trailing v4 Git input bytes.")
    return inventory, objects


def current_inventory(
    root: Path, *, scope_base: str = BASE
) -> tuple[dict[str, str], dict[str, str]]:
    names = set(
        subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root
        )
        .decode()
        .split("\0")
    ) - {""}
    # Both the runtime source scanner and the copied output tree see ignored files.
    names.update(
        p.relative_to(root).as_posix()
        for p in (root / "src").rglob("*")
        if p.is_file()
        and (p.suffix in {".py", ".json"} or p.name == "py.typed")
        and not {"__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache"}.intersection(
            p.relative_to(root / "src").parts
        )
    )
    for directory in ("contracts", "data", "schemas"):
        names.update(
            p.relative_to(root).as_posix() for p in (root / directory).rglob("*") if p.is_file()
        )
    inventory: dict[str, str] = {}
    blobs: dict[str, str] = {}
    for name in sorted(names):
        if selected(name, scope_base=scope_base):
            path = root / name
            if path.is_symlink():
                raise ValueError("V4 current inputs must be regular files.")
            if path.is_file():
                content = path.read_bytes()
                inventory[name] = hashlib.sha256(content).hexdigest()
                blobs[name] = hashlib.sha1(
                    f"blob {len(content)}\0".encode() + content, usedforsecurity=False
                ).hexdigest()
    return inventory, blobs


def comparison_inputs(
    root: Path, *, base: str, head_input_digest: str, measured_head: str | None
) -> dict[str, object]:
    scope = registered_scope(base)
    # Preserve original entry signatures for the historical scope and its controls.
    options = {} if base == BASE else {"scope_base": base}
    spec = read_role_spec(root, **options)
    before, _ = git_inventory(root, base, **options)
    after, blobs = current_inventory(root, **options)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root).decode().strip()
    if measured_head is not None:
        if len(measured_head) != 40 or any(c not in "0123456789abcdef" for c in measured_head):
            raise ValueError("Invalid v4 measured revision selector.")
        # Squash-merged main may not descend from the measured branch commit.
        # The retained Git object is a locator; independently equal bytes admit it.
        _, measured_blobs = git_inventory(root, measured_head, **options)
        if measured_blobs != blobs:
            raise ValueError("V4 measured head bytes differ from the current source inventory.")
        revision = measured_head
    harness = {p: after[p] for p in scope.harness}
    return classify_inputs(
        spec=spec,
        base=before,
        head=after,
        base_revision=base,
        head_revision=revision,
        head_input_digest=head_input_digest,
        harness_base=harness,
        harness_head=harness,
    )


def validate_generated_evidence(observed: object, binding: dict[str, object]) -> None:
    records = original.input_object(observed)
    if records.keys() != {"base", "head"} or binding.get("schema") != SCHEMA:
        raise ValueError("Missing v4 generated-output parity evidence.")
    sides = original.input_object(binding["sides"])
    for side in ("base", "head"):
        inventory = original.input_object(original.input_object(sides[side])["inventory"])
        expected = {
            p.removeprefix("contracts/"): value
            for p, value in inventory.items()
            if p.startswith("contracts/")
        }
        if not expected or records[side] != [expected, expected, expected]:
            raise ValueError("V4 requires all three complete exact generated trees per arm.")
