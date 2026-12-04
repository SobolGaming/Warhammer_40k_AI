"""Byte-bound admission of the native Fortification regressions."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import NamedTuple, TypedDict, cast

from scripts.behavioral_selection_members import (
    _selection_members,  # pyright: ignore[reportPrivateUsage]
    _selection_no_links,  # pyright: ignore[reportPrivateUsage]
    _selection_object,  # pyright: ignore[reportPrivateUsage]
)
from scripts.berzerkers_source_test_admission import RECEIPT as BERZERKERS_RECEIPT
from scripts.casualty_policy_admission import casualty_policy_runtime
from scripts.congruent_ellipse_los_test_admission import (
    congruent_ellipse_los_test_successor,
    current_ellipse_los_runtime,
)
from scripts.engine_numerical_identity_test_admission import (
    _fight_start_admission_scope,  # pyright: ignore[reportPrivateUsage]
)
from scripts.milli_inch_test_admission import MANIFEST
from scripts.terrain_cover_test_admission import terrain_cover_test_successor

RECEIPT = "data/source_audits/ci64_provenance_v1/fortification-engagement-test-v1.json"
RECEIPT_SHA256 = "aaa5fe2e0078d0b63ed6bd67b01cd3e4c4369a2460045695a9c5201de4a4a7be"
BASE = "767c5f2a09f10ec1fe6216ac2c3785fe12f48670"
ROTATION_RECEIPT = "data/source_audits/ci64_provenance_v1/fortification-rotation-test-v1.json"
ROTATION_RECEIPT_SHA256 = "13d8d42dfc5f317238e78ebe1f978b21c1b77c88dc41d56a20f6a6139cb54d20"
ROTATION_BASE = "2a5bb77fd6eb1a04c276037ea159a5ef850f1668"
RETRY_RECEIPT = "data/source_audits/ci64_provenance_v1/fortification-survivor-retry-test-v1.json"
RETRY_RECEIPT_SHA256 = "68735efb653722f33d34525bd2fe85fca4ea543e7dde169b65498ba7547d197b"
RETRY_BASE = "6b6ba4bbf412d4b3b62ba91562c8476cbbb344b1"
DEVELOPMENT_RECEIPT = "data/source_audits/ci64_provenance_v1/gnarlmaw-development-test-v1.json"
DEVELOPMENT_RECEIPT_SHA256 = "c08d2e6861d2e552cdb012a66e94f668fd3d1ee6302105240dfc4cdaf52a2158"
DEVELOPMENT_BASE = "73d8de5e163908c832cad7d6a2fd5428ed7d9c80"
DEVELOPMENT_PREIMAGES = {
    "src/warhammer40k_core/engine/attack_sequence_hazardous.py": (
        "fd0ca164bfe944b2d0d526d67bf1c2271128ec2b0d2f396ad156bc13bba89c98"
    ),
    "src/warhammer40k_core/engine/deployment_geometry.py": (
        "e3eb1851835eeef4f0b88bf443cf74fcd47257e7024fb06044777c602145deee"
    ),
}
ALLOCATION_RECEIPT = "data/source_audits/ci64_provenance_v1/gnarlmaw-allocation-test-v1.json"
ALLOCATION_RECEIPT_SHA256 = "f55d16d2594073381a50616806ddf5358d9f75be2cdad1d98a45e6b5db9b3935"
ALLOCATION_BASE = "f106e9d80b7d9170bdf08c6cad8189dcdff8e169"
ALLOCATION_PREIMAGES = {
    "src/warhammer40k_core/engine/ability_coverage.py": (
        "01f751c83cfcc153547830ee37f304b0e1d9479bbd855f1d6ddbc313d35c216d"
    ),
}
TYPING_RECEIPT = "data/source_audits/ci64_provenance_v1/gnarlmaw-test-typing-v1.json"
TYPING_RECEIPT_SHA256 = "3edf827ba489182f3522315588789e03b22957a047887195dc36ec976c94c01d"
TYPING_BASE = "e8f79d797aa99c1f4e40b1609df7580a480bb3f2"
TYPING_INACTIVE_OWNER = "tests/unit/test_skull_altar_runtime_regressions.py"
CATALOG_SOURCE_RECEIPT = "data/source_audits/ci64_provenance_v1/gnarlmaw-source-test-v1.json"
CATALOG_SOURCE_RECEIPT_SHA256 = "5e395e78befc9c49490658852563516e3da2d144f8d6b9e3e6ec4966fdb3f7e3"
CATALOG_SOURCE_BASE = "dffa47e8ab1d8243028c878da4a7a28a3b843c6d"
GNARLMAW_PACKAGE_PATH = (
    "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
    "chaos_daemons_gnarlmaw_2026_11"
)
CATALOG_SOURCE_PREIMAGES = {
    f"{GNARLMAW_PACKAGE_PATH}/__init__.py": (
        "01efb3ac32057e2c1784f43082f094908d8fc5ed5b4ba32d2248b3bc7915baa5"
    ),
    f"{GNARLMAW_PACKAGE_PATH}/artifacts/catalog.json": (
        "15864f07cf2a3a0d179cf43f74f5b4b8a712748c388566d1f70b0cffc25e329a"
    ),
}
PRE_HIT_COVER_RECEIPT = "data/source_audits/ci64_provenance_v1/gnarlmaw-pre-hit-cover-test-v1.json"
PRE_HIT_COVER_RECEIPT_SHA256 = "19d00acf6fac25c07e4e7953626425f049edbb5af414a776581a95ada1ca5aac"
PRE_HIT_COVER_BASE = "7f157a5aae0cd289430f794615d0ebb05e074aca"
PRE_HIT_COVER_PREIMAGES = {
    "src/warhammer40k_core/engine/ability_coverage.py": (
        "2ae0a9cfb06f4b03c03184627b0198294edba799e378071af06feabe662754eb"
    ),
    "src/warhammer40k_core/engine/attack_modifier_snapshots.py": (
        "baa4aa7e63014cf75b675fed541b90e301b37c07133981a86a5a4417784e9192"
    ),
    "src/warhammer40k_core/engine/attack_sequence_group_selection.py": (
        "f9a8846b62b5879589c98b38dbe572c585194d2a976888c4a7421e3a66176db9"
    ),
    "src/warhammer40k_core/engine/attack_sequence_hazardous.py": (
        "45f2b0f2485b5c1cbb78c1f86fb5768e320ac8db51bbbb14e24c1f1ef926ba35"
    ),
    "src/warhammer40k_core/engine/attack_sequence_hit_wound.py": (
        "d677e50e2bf25c4bb852e9f131a2f1b4b797e5a51a6ec85808b9e32a3070db69"
    ),
    "src/warhammer40k_core/engine/native_gathering_cover_rules.py": (
        "66a976554ff0398ba2f1dbbf88d329d31eec4713e9716582ae8db20d3546e1bc"
    ),
    f"{GNARLMAW_PACKAGE_PATH}/__init__.py": (
        "09ea0fabc13ca2cc53c00a02d3f5a88327ba7737a27e182842decd81a2dd106c"
    ),
}
REACHABILITY_RECEIPT = (
    "data/source_audits/ci64_provenance_v1/gnarlmaw-allocation-reachability-test-v1.json"
)
REACHABILITY_RECEIPT_SHA256 = "0ccdc779a4509f95af377e77008cf0e24afb1e96194c6a76b37b773591439fcf"
REACHABILITY_BASE = "f35492594d11bf8cf7db432acbb63f63c5e7defc"
REACHABILITY_PREIMAGES = {
    "src/warhammer40k_core/engine/attack_modifier_evaluation.py": (
        "b163d6938b8cef90fbe19f33604b6689262a8a1d6d77a18f742a7cfaa9f2d702"
    ),
    "src/warhammer40k_core/engine/attack_modifier_snapshots.py": (
        "11f07f79e6f516a7e2eda01ba5cc9e008f16ec0a58dd966da4e629c258ae1b16"
    ),
    "src/warhammer40k_core/engine/attack_sequence_dice_rerolls.py": (
        "d763fb03b4aac8d1117d7e6f52148766ac1ea0dfe47ed69f06f78c9cf3908dbd"
    ),
    "src/warhammer40k_core/engine/attack_sequence_group_selection.py": (
        "8e6f1c375a8310b717e8789acb60c8b482d859f35650f1372e25e356977a7a59"
    ),
    "src/warhammer40k_core/engine/attack_sequence_grouped_allocation.py": (
        "5db61014d8c863253333a125b6d5f754d567d8a1d36cb30b7984ef428407bc57"
    ),
    "src/warhammer40k_core/engine/attack_sequence_hazardous.py": (
        "4103e059e2043ab4ca73c3361c6d4fd9ac322149c4b79f49ce193738cdd8f264"
    ),
    "src/warhammer40k_core/engine/attack_sequence_hit_wound.py": (
        "4a16c9e62535884b7317684aeec1424b47a79272c37a079379cf8f8c168c7b3a"
    ),
    "src/warhammer40k_core/engine/attack_sequence_psychic_modifiers.py": (
        "2e8ae6413a3c9b66bae3cdaa921461f9683886ad74231c7681878630321e5f69"
    ),
    "src/warhammer40k_core/engine/damage_allocation.py": (
        "524a0aa87e0f7dac45d6e603caadff8259ceb86904d609b7f9864767784c5d14"
    ),
    "src/warhammer40k_core/engine/gathered_attack_dice.py": (
        "9ddd68d856559fc2327cbd94d22b984a0db258404a6c935be327415b230e8241"
    ),
    "src/warhammer40k_core/engine/native_gathering_cover_rules.py": (
        "5f0872125ff2f5d437033c9d3c75f2e44a7a705e8ffc6c45a2c347a2269f0670"
    ),
}
GROUP_BOUNDS_RECEIPT = (
    "data/source_audits/ci64_provenance_v1/gnarlmaw-allocation-group-bounds-test-v1.json"
)
GROUP_BOUNDS_RECEIPT_SHA256 = "0002be4a267ec21738049fa3df0ceecdc56d166e0fc418fd230264d9e77cc694"
GROUP_BOUNDS_BASE = "e0aa8ed420b82f11c2f8c129b44d067c5f60f7f3"
GROUP_BOUNDS_PREIMAGES = {
    "src/warhammer40k_core/engine/attack_sequence_group_selection.py": (
        "4f52c77b1346c7e63f56b9d2d7d416d1a68095eeb2d0a6f9a76e0536d81a1e21"
    ),
    "src/warhammer40k_core/engine/attack_sequence_hazardous.py": (
        "5238279a34a608d3c72372e67665a2997a63dc0040745d384cc3618e6454d196"
    ),
}
SAVE_SUBGROUP_RECEIPT = (
    "data/source_audits/ci64_provenance_v1/gnarlmaw-native-save-subgroups-test-v1.json"
)
SAVE_SUBGROUP_RECEIPT_SHA256 = "9de8528df9b8a24b2bf2c00d0fb8d65c31a54163b72c5b519005c9932610b947"
SAVE_SUBGROUP_BASE = "516ff80f3b354cc3c82f51404ae1cb875e78d53a"
SAVE_SUBGROUP_PREIMAGES = {
    "src/warhammer40k_core/engine/attack_modifier_snapshots.py": (
        "85de8bfd4091fd2dae462c34e50c3e710d1049271a76b99e2e86878d580781d1"
    ),
    "src/warhammer40k_core/engine/attack_sequence_group_selection.py": (
        "74da755b5e362546e54494c291d532a4591d2a609721453ec2bd7cb99a4f830a"
    ),
    "src/warhammer40k_core/engine/attack_sequence_grouped_allocation.py": (
        "cdc9bb084666e941de47d8d32e88c0410c45e8657cb0520ec41c8514c974fa4d"
    ),
    "src/warhammer40k_core/engine/attack_sequence_hazardous.py": (
        "2f28376e3ea2847a772fccdcbd4962a2313985e518886b5197f7343a94cbc0f6"
    ),
    "src/warhammer40k_core/engine/native_gathering_cover_rules.py": (
        "a3ba1b26904532627d05fd1546817625be4bee344fe30f30902157842b08b757"
    ),
}
PROJECTION_SPLIT_RECEIPT = (
    "data/source_audits/ci64_provenance_v1/gnarlmaw-allocation-projection-split-test-v1.json"
)
PROJECTION_SPLIT_RECEIPT_SHA256 = "4f85dd056b26aff4fcade4599bcb2a049c109f5f962be57d17bb6da8016040e9"
PROJECTION_SPLIT_BASE = "432bc2af668b7596ec33ef5944c5f1fb0f0d4598"
PROJECTION_SPLIT_SOURCES = {
    "src/warhammer40k_core/engine/attack_sequence_group_selection.py",
    "src/warhammer40k_core/engine/attack_sequence_hazardous.py",
}
ROTATION_SOURCES = {
    "src/warhammer40k_core/engine/phases/movement_geometry.py",
    "src/warhammer40k_core/geometry/physical_predicates.py",
}
RETRY_PREIMAGES = {
    "src/warhammer40k_core/engine/phases/movement_fall_back_embark.py": (
        "54092610a2f236c9400b03c42d09de5cfa6338ba10338cc967a22352bbefc296"
    ),
}
RETRY_SOURCES = {
    *RETRY_PREIMAGES,
    "src/warhammer40k_core/engine/phases/movement_escape_mortals.py",
    "src/warhammer40k_core/engine/phases/movement_geometry.py",
    "src/warhammer40k_core/engine/phases/movement_resolution_flow.py",
    "src/warhammer40k_core/engine/phases/movement_rules_units.py",
}
OWNER = "tests/rules/section09/test_fortification_engagement.py"
SOURCES = frozenset(
    {
        "src/warhammer40k_core/engine/catalog_contextual_status_consumption.py",
        "src/warhammer40k_core/engine/desperate_escape_mortal_wounds.py",
        "src/warhammer40k_core/engine/movement_decision_authority.py",
        "src/warhammer40k_core/engine/phases/movement_escape_mortals.py",
        "src/warhammer40k_core/engine/phases/movement_geometry.py",
        "src/warhammer40k_core/engine/phases/movement_options_dice.py",
        "src/warhammer40k_core/engine/phases/movement_resolution_flow.py",
        "src/warhammer40k_core/engine/phases/movement_resolvers.py",
        "src/warhammer40k_core/engine/phases/movement_rules_units.py",
        "src/warhammer40k_core/engine/phases/movement_validation.py",
        "src/warhammer40k_core/engine/shooting_targets.py",
        "src/warhammer40k_core/geometry/physical_predicates.py",
        "src/warhammer40k_core/rules/rule_parser_selected_target_extensions.py",
        "src/warhammer40k_core/rules/specialized_rule_parser.py",
        "tests/support/fortification_fixtures.py",
    }
)


TERROR_SOURCE_SUCCESSORS = frozenset(
    {
        "src/warhammer40k_core/engine/movement_decision_authority.py",
        "src/warhammer40k_core/engine/phases/movement_escape_mortals.py",
    }
)


class FortificationTestReceipt(TypedDict):
    schema: str
    base: str
    retained_shroud_sha256: str
    historical_sources: dict[str, dict[str, str]]
    runtime_manifest: dict[str, str]
    runtime_fingerprint: dict[str, str]
    sources: dict[str, str]
    added_files: dict[str, dict[str, object]]
    added_cases: list[str]


class FortificationSuccessorReceipt(TypedDict):
    schema: str
    base: str
    retained_fortification_sha256: str
    runtime_manifest: dict[str, str]
    runtime_fingerprint: dict[str, str]
    sources: dict[str, dict[str, str]]
    test: dict[str, dict[str, object]]
    added_cases: list[str]


class _Successor(NamedTuple):
    path: str
    sha256: str
    base: str
    schema: str
    prior_sha256: str
    added_count: int
    sources: set[str]
    additional_preimages: dict[str, str]


def _fortification_successor(
    root: Path,
    previous: FortificationTestReceipt,
    transition: _Successor,
) -> tuple[FortificationTestReceipt, bytes] | None:
    from scripts.engine_numerical_identity_test_admission import (
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
    )

    path = root / transition.path
    _selection_no_links(root, path)
    if not path.exists():
        return None
    raw = _checked_bytes(root, transition.path, transition.sha256)
    receipt = cast(
        FortificationSuccessorReceipt, json.loads(raw, object_pairs_hook=_selection_object)
    )
    keys = FortificationSuccessorReceipt.__required_keys__
    if transition.path == TYPING_RECEIPT:
        keys = keys | {"inactive_test"}
    additions = receipt["added_cases"]
    source_preimages = {**previous["sources"], **transition.additional_preimages}
    if (
        receipt.keys() != keys
        or receipt["schema"] != transition.schema
        or receipt["base"] != transition.base
        or receipt["retained_fortification_sha256"] != transition.prior_sha256
        or receipt["sources"].keys() != transition.sources
        or receipt["test"].keys() != {"before", "after"}
        or receipt["test"]["before"] != previous["added_files"][OWNER]
        or receipt["test"]["before"] == receipt["test"]["after"]
        or len(additions) != transition.added_count
        or len(set(additions)) != transition.added_count
        or set(additions).intersection(previous["added_cases"])
        or any(not node.startswith(f"{OWNER}::") for node in additions)
        or any(
            change.keys() != {"before", "after"}
            or change["before"] != old_digest
            or (change["after"] != old_digest) != bool(transition.sources)
            for change, old_digest in (
                (receipt["runtime_manifest"], previous["runtime_manifest"]["after"]),
                (receipt["runtime_fingerprint"], previous["runtime_fingerprint"]["after"]),
                *((change, source_preimages[name]) for name, change in receipt["sources"].items()),
            )
        )
    ):
        raise SystemExit("Fortification successor differs from the exact predecessor.")
    current: FortificationTestReceipt = {
        **previous,
        "runtime_manifest": {
            **previous["runtime_manifest"],
            "after": receipt["runtime_manifest"]["after"],
        },
        "runtime_fingerprint": {
            **previous["runtime_fingerprint"],
            "after": receipt["runtime_fingerprint"]["after"],
        },
        "sources": {
            **previous["sources"],
            **{name: change["after"] for name, change in receipt["sources"].items()},
        },
        "added_files": {OWNER: receipt["test"]["after"]},
        "added_cases": [*previous["added_cases"], *additions],
    }
    return current, raw


def _fortification_current_receipt(
    root: Path, receipt: FortificationTestReceipt, raw: bytes
) -> tuple[FortificationTestReceipt, bytes]:
    rotation = _fortification_successor(
        root,
        receipt,
        _Successor(
            ROTATION_RECEIPT,
            ROTATION_RECEIPT_SHA256,
            ROTATION_BASE,
            "finite-fortification-rotation-test-v1",
            RECEIPT_SHA256,
            5,
            ROTATION_SOURCES,
            {},
        ),
    )
    if rotation is None:
        if (root / RETRY_RECEIPT).exists():
            raise SystemExit("Fortification survivor retry requires its rotation predecessor.")
        return receipt, raw
    receipt, successor_raw = rotation
    raw += b"\0" + successor_raw
    retry = _fortification_successor(
        root,
        receipt,
        _Successor(
            RETRY_RECEIPT,
            RETRY_RECEIPT_SHA256,
            RETRY_BASE,
            "finite-fortification-survivor-retry-test-v1",
            ROTATION_RECEIPT_SHA256,
            1,
            RETRY_SOURCES,
            RETRY_PREIMAGES,
        ),
    )
    if retry is None:
        if (root / DEVELOPMENT_RECEIPT).exists():
            raise SystemExit(
                "Gnarlmaw development requires the exact Fortification retry predecessor."
            )
        return receipt, raw
    receipt, successor_raw = retry
    raw += b"\0" + successor_raw
    development = _fortification_successor(
        root,
        receipt,
        _Successor(
            DEVELOPMENT_RECEIPT,
            DEVELOPMENT_RECEIPT_SHA256,
            DEVELOPMENT_BASE,
            "finite-gnarlmaw-development-test-v1",
            RETRY_RECEIPT_SHA256,
            2,
            set(DEVELOPMENT_PREIMAGES),
            DEVELOPMENT_PREIMAGES,
        ),
    )
    if development is None:
        if (root / ALLOCATION_RECEIPT).exists():
            raise SystemExit("Gnarlmaw allocation requires the exact development predecessor.")
        return receipt, raw
    receipt, successor_raw = development
    raw += b"\0" + successor_raw
    allocation = _fortification_successor(
        root,
        receipt,
        _Successor(
            ALLOCATION_RECEIPT,
            ALLOCATION_RECEIPT_SHA256,
            ALLOCATION_BASE,
            "finite-gnarlmaw-allocation-test-v1",
            DEVELOPMENT_RECEIPT_SHA256,
            1,
            set(ALLOCATION_PREIMAGES),
            ALLOCATION_PREIMAGES,
        ),
    )
    if allocation is None:
        if (root / TYPING_RECEIPT).exists():
            raise SystemExit("Gnarlmaw test typing requires the exact allocation predecessor.")
        return receipt, raw
    receipt, successor_raw = allocation
    raw += b"\0" + successor_raw
    typing = _fortification_successor(
        root,
        receipt,
        _Successor(
            TYPING_RECEIPT,
            TYPING_RECEIPT_SHA256,
            TYPING_BASE,
            "finite-gnarlmaw-test-typing-v1",
            ALLOCATION_RECEIPT_SHA256,
            0,
            set(),
            {},
        ),
    )
    if typing is None:
        if (root / CATALOG_SOURCE_RECEIPT).exists():
            raise SystemExit("Gnarlmaw catalog sources require the exact typing predecessor.")
        return receipt, raw
    receipt, successor_raw = typing
    raw += b"\0" + successor_raw
    source = _fortification_successor(
        root,
        receipt,
        _Successor(
            CATALOG_SOURCE_RECEIPT,
            CATALOG_SOURCE_RECEIPT_SHA256,
            CATALOG_SOURCE_BASE,
            "finite-gnarlmaw-source-test-v1",
            TYPING_RECEIPT_SHA256,
            0,
            set(CATALOG_SOURCE_PREIMAGES),
            CATALOG_SOURCE_PREIMAGES,
        ),
    )
    if source is None:
        if (root / PRE_HIT_COVER_RECEIPT).exists():
            raise SystemExit("Gnarlmaw pre-Hit cover requires the exact catalog predecessor.")
        return receipt, raw
    receipt, successor_raw = source
    raw += b"\0" + successor_raw
    pre_hit_cover = _fortification_successor(
        root,
        receipt,
        _Successor(
            PRE_HIT_COVER_RECEIPT,
            PRE_HIT_COVER_RECEIPT_SHA256,
            PRE_HIT_COVER_BASE,
            "finite-gnarlmaw-pre-hit-cover-test-v1",
            CATALOG_SOURCE_RECEIPT_SHA256,
            7,
            set(PRE_HIT_COVER_PREIMAGES),
            PRE_HIT_COVER_PREIMAGES,
        ),
    )
    if pre_hit_cover is None:
        if (root / REACHABILITY_RECEIPT).exists():
            raise SystemExit("Gnarlmaw reachability requires the exact pre-Hit predecessor.")
        return receipt, raw
    receipt, successor_raw = pre_hit_cover
    raw += b"\0" + successor_raw
    reachability = _fortification_successor(
        root,
        receipt,
        _Successor(
            REACHABILITY_RECEIPT,
            REACHABILITY_RECEIPT_SHA256,
            REACHABILITY_BASE,
            "finite-gnarlmaw-allocation-reachability-test-v1",
            PRE_HIT_COVER_RECEIPT_SHA256,
            7,
            set(REACHABILITY_PREIMAGES),
            REACHABILITY_PREIMAGES,
        ),
    )
    if reachability is None:
        if (root / GROUP_BOUNDS_RECEIPT).exists():
            raise SystemExit("Gnarlmaw group bounds require the exact reachability predecessor.")
        return receipt, raw
    receipt, successor_raw = reachability
    raw += b"\0" + successor_raw
    group_bounds = _fortification_successor(
        root,
        receipt,
        _Successor(
            GROUP_BOUNDS_RECEIPT,
            GROUP_BOUNDS_RECEIPT_SHA256,
            GROUP_BOUNDS_BASE,
            "finite-gnarlmaw-allocation-group-bounds-test-v1",
            REACHABILITY_RECEIPT_SHA256,
            5,
            set(GROUP_BOUNDS_PREIMAGES),
            GROUP_BOUNDS_PREIMAGES,
        ),
    )
    if group_bounds is None:
        if (root / SAVE_SUBGROUP_RECEIPT).exists():
            raise SystemExit(
                "Native Save subgroup proof requires the exact group bounds predecessor."
            )
        return receipt, raw
    receipt, successor_raw = group_bounds
    raw += b"\0" + successor_raw
    save_subgroups = _fortification_successor(
        root,
        receipt,
        _Successor(
            SAVE_SUBGROUP_RECEIPT,
            SAVE_SUBGROUP_RECEIPT_SHA256,
            SAVE_SUBGROUP_BASE,
            "finite-gnarlmaw-native-save-subgroups-test-v1",
            GROUP_BOUNDS_RECEIPT_SHA256,
            1,
            set(SAVE_SUBGROUP_PREIMAGES),
            SAVE_SUBGROUP_PREIMAGES,
        ),
    )
    if save_subgroups is None:
        if (root / PROJECTION_SPLIT_RECEIPT).exists():
            raise SystemExit(
                "Allocation projection split requires the exact Save subgroup predecessor."
            )
        return receipt, raw
    receipt, successor_raw = save_subgroups
    raw += b"\0" + successor_raw
    projection_split = _fortification_successor(
        root,
        receipt,
        _Successor(
            PROJECTION_SPLIT_RECEIPT,
            PROJECTION_SPLIT_RECEIPT_SHA256,
            PROJECTION_SPLIT_BASE,
            "finite-gnarlmaw-allocation-projection-split-test-v1",
            SAVE_SUBGROUP_RECEIPT_SHA256,
            0,
            PROJECTION_SPLIT_SOURCES,
            {},
        ),
    )
    if projection_split is not None:
        receipt, successor_raw = projection_split
        raw += b"\0" + successor_raw
    return receipt, raw


def gnarlmaw_inactive_test_successor(
    root: Path, retained: dict[str, object]
) -> dict[str, dict[str, object]]:
    """Validate the shared cover helper repair in its existing inactive fixture."""
    from scripts.engine_numerical_identity_test_admission import (
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
    )

    path = root / TYPING_RECEIPT
    _selection_no_links(root, path)
    if not path.exists():
        return {}
    raw = _checked_bytes(root, TYPING_RECEIPT, TYPING_RECEIPT_SHA256)
    record = json.loads(raw, object_pairs_hook=_selection_object)
    row = record["inactive_test"]
    if (
        not isinstance(row, dict)
        or row.keys() != {"before", "after"}
        or row["before"] != retained.get(TYPING_INACTIVE_OWNER)
    ):
        raise SystemExit("Gnarlmaw inactive test preimage does not match retained membership.")
    return _selection_members({TYPING_INACTIVE_OWNER: row["after"]}, root)


def move_crossing_inactive_test_successor(
    root: Path, retained: dict[str, object]
) -> dict[str, dict[str, object]]:
    """Admit the event import repair without changing the inactive selection."""
    from scripts.engine_numerical_identity_test_admission import move_crossing_receipt

    receipt, _ = move_crossing_receipt(root)
    if not receipt:
        return {}
    owner = "tests/unit/test_phase17g_aeldari_corsair_coterie.py"
    row = receipt.get("inactive_test")
    if (
        not isinstance(row, dict)
        or row.keys() != {"before", "after"}
        or row["before"] != retained.get(owner)
    ):
        raise SystemExit("Move-crossing inactive test preimage does not match retained membership.")
    return _selection_members({owner: row["after"]}, root)


def _fortification_receipt(root: Path) -> tuple[FortificationTestReceipt, bytes] | None:
    from scripts.engine_numerical_identity_test_admission import (
        DAEMONIC_TERROR_TRANSITION_SHA256,
        GORE_HUNGRY_ONSLAUGHT_SHA256,
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
    )

    path = root / RECEIPT
    _selection_no_links(root, path)
    if not path.exists():
        return None
    raw = _checked_bytes(root, RECEIPT, RECEIPT_SHA256)
    receipt = cast(FortificationTestReceipt, json.loads(raw, object_pairs_hook=_selection_object))
    historical_owners = {
        DAEMONIC_TERROR_TRANSITION_SHA256: TERROR_SOURCE_SUCCESSORS,
        GORE_HUNGRY_ONSLAUGHT_SHA256: frozenset(
            {"src/warhammer40k_core/engine/phases/movement_resolution_flow.py"}
        ),
    }
    if (
        receipt.keys() != FortificationTestReceipt.__required_keys__
        or receipt["schema"] != "finite-fortification-engagement-test-v1"
        or receipt["base"] != BASE
        or receipt["historical_sources"].keys() != historical_owners.keys()
        or any(
            receipt["historical_sources"][sha256].keys() != expected
            for sha256, expected in historical_owners.items()
        )
        or receipt["sources"].keys() != SOURCES
    ):
        raise SystemExit("Fortification test admission source inventory differs.")
    return receipt, raw


def fortification_historical_source_successors(
    root: Path, *, previous_sha256: str, previous_sources: dict[str, dict[str, str]]
) -> dict[str, dict[str, str]]:
    """Admit current owner bytes against the exact historical receipt that pinned them."""
    from scripts.engine_numerical_identity_test_admission import (
        DAEMONIC_TERROR_TRANSITION_SHA256,
        _retained_source,  # pyright: ignore[reportPrivateUsage]
    )

    loaded = _fortification_receipt(root)
    if loaded is None:
        return {}
    receipt, raw = loaded
    historical = receipt["historical_sources"].get(previous_sha256)
    receipt, _ = _fortification_current_receipt(root, receipt, raw)
    if historical is None:
        raise SystemExit("Fortification retry source preimage differs from its historical receipt.")
    if previous_sha256 == DAEMONIC_TERROR_TRANSITION_SHA256 and RETRY_PREIMAGES.keys() <= (
        receipt["sources"].keys()
    ):
        historical = {**historical, **RETRY_PREIMAGES}
    if any(
        name not in previous_sources or previous_sources[name]["after"] != before
        for name, before in historical.items()
    ):
        raise SystemExit("Fortification retry source preimage differs from its historical receipt.")
    successors: dict[str, dict[str, str]] = {}
    for name, before in historical.items():
        after = receipt["sources"][name]
        if before == after:
            raise SystemExit("Fortification retry source successor did not change: " + name)
        _retained_source(root, name, after, {})
        successors[name] = {"before": before, "after": after}
    return successors


@_fight_start_admission_scope()
def fortification_test_addition(
    root: Path,
    *,
    predecessor_manifest: str,
    predecessor_fingerprint: str,
) -> tuple[FortificationTestReceipt, dict[str, dict[str, object]], bytes] | None:
    from scripts.engine_numerical_identity_test_admission import (
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
    )
    from scripts.shroud_of_flies_test_admission import RECEIPT_SHA256 as SHROUD_SHA256

    loaded = _fortification_receipt(root)
    if loaded is None:
        return None
    receipt, raw = loaded
    if (
        receipt["retained_shroud_sha256"] != SHROUD_SHA256
        or receipt["added_files"].keys() != {OWNER}
        or len(receipt["added_cases"]) != 17
        or len(set(receipt["added_cases"])) != 17
        or any(not node.startswith(f"{OWNER}::") for node in receipt["added_cases"])
        or any(
            change.keys() != {"before", "after"} or change["before"] == change["after"]
            for change in (receipt["runtime_manifest"], receipt["runtime_fingerprint"])
        )
        or receipt["runtime_manifest"]["before"] != predecessor_manifest
        or receipt["runtime_fingerprint"]["before"] != predecessor_fingerprint
    ):
        raise SystemExit("Fortification test admission differs from the exact Shroud predecessor.")
    receipt, raw = _fortification_current_receipt(root, receipt, raw)
    cover = terrain_cover_test_successor(root)
    ellipse = congruent_ellipse_los_test_successor(root)
    if ellipse is not None and cover is None:
        raise SystemExit("Congruent ellipse LOS tests require the exact terrain cover runtime.")
    if cover is not None:
        terrain_receipt, _ = cover
        predecessor = raw.rsplit(b"\0", 1)[-1]
        if (
            terrain_receipt["retained_fortification_sha256"]
            != hashlib.sha256(predecessor).hexdigest()
            or terrain_receipt["runtime_manifest"]["before"] != receipt["runtime_manifest"]["after"]
            or terrain_receipt["runtime_fingerprint"]["before"]
            != receipt["runtime_fingerprint"]["after"]
        ):
            raise SystemExit(
                "Exact terrain cover tests require the admitted Fortification runtime."
            )
        manifest_after = terrain_receipt["runtime_manifest"]["after"]
        fingerprint_after = terrain_receipt["runtime_fingerprint"]["after"]
        if ellipse is not None:
            geometry, _ = ellipse
            if (
                geometry["runtime_manifest"]["before"] != manifest_after
                or geometry["runtime_fingerprint"]["before"] != fingerprint_after
            ):
                raise SystemExit("Congruent ellipse LOS runtime predecessor differs.")
            manifest_after = geometry["runtime_manifest"]["after"]
            fingerprint_after = geometry["runtime_fingerprint"]["after"]
        current: FortificationTestReceipt = {
            **receipt,
            "runtime_manifest": {
                **receipt["runtime_manifest"],
                "after": manifest_after,
            },
            "runtime_fingerprint": {
                **receipt["runtime_fingerprint"],
                "after": fingerprint_after,
            },
        }
        receipt = current
        raw += b"\0" + cover[1]
        if ellipse is not None:
            raw += b"\0" + ellipse[1]
    if (root / BERZERKERS_RECEIPT).exists() and ellipse is None:
        raise SystemExit("Berzerkers tests require the exact congruent ellipse LOS runtime.")

    from scripts.berzerkers_source_test_admission import (
        berzerkers_retained_source_successors,
        berzerkers_source_test_addition,
    )
    from scripts.engine_numerical_identity_test_admission import (
        _retained_source,  # pyright: ignore[reportPrivateUsage]
        move_crossing_receipt,
    )

    berzerkers_addition = berzerkers_source_test_addition(
        root,
        predecessor_receipt=hashlib.sha256(raw.rsplit(b"\0", 1)[-1]).hexdigest(),
        predecessor_manifest=receipt["runtime_manifest"]["after"],
        predecessor_fingerprint=receipt["runtime_fingerprint"]["after"],
    )
    successor_tests: dict[str, dict[str, object]] = {}
    historical_successors: dict[str, dict[str, str]] = {}
    if berzerkers_addition is not None:
        historical_successors = berzerkers_retained_source_successors(
            root,
            predecessor_sha256=RETRY_RECEIPT_SHA256,
            previous_sources=receipt["sources"],
        )
        source_receipt, successor_tests, source_raw = berzerkers_addition
        current_manifest = source_receipt["runtime_manifest"]["after"]
        current_fingerprint = source_receipt["runtime_fingerprint"]["after"]
        updated_receipt: FortificationTestReceipt = {
            **receipt,
            "runtime_manifest": {
                **receipt["runtime_manifest"],
                "after": current_manifest,
            },
            "runtime_fingerprint": {
                **receipt["runtime_fingerprint"],
                "after": current_fingerprint,
            },
        }
        receipt = updated_receipt
        raw += b"\0" + source_raw
    crossing, crossing_raw = move_crossing_receipt(root)
    if crossing:
        if berzerkers_addition is None:
            raise SystemExit("Move-crossing runtime requires the exact Berzerkers predecessor.")
        manifest_change = cast(dict[str, str], crossing["runtime_manifest"])
        fingerprint_change = cast(dict[str, str], crossing["runtime_fingerprint"])
        if (
            manifest_change["before"] != receipt["runtime_manifest"]["after"]
            or fingerprint_change["before"] != receipt["runtime_fingerprint"]["after"]
        ):
            raise SystemExit("Move-crossing runtime predecessor differs.")
        receipt = {
            **receipt,
            "runtime_manifest": {**receipt["runtime_manifest"], "after": manifest_change["after"]},
            "runtime_fingerprint": {
                **receipt["runtime_fingerprint"],
                "after": fingerprint_change["after"],
            },
        }
        crossing_tests = _selection_members(crossing["added_files"], root)
        if successor_tests.keys() & crossing_tests.keys():
            raise SystemExit("Move-crossing tests overlap the retained Berzerkers selection.")
        successor_tests.update(crossing_tests)
        raw += b"\0" + crossing_raw
    from scripts.exalted_flamer_test_admission import (
        FORTIFICATION_SOURCES,
        exalted_flamer_receipt,
        retained_exalted_sources,
    )

    exalted, exalted_raw = exalted_flamer_receipt(root)
    if exalted is not None:
        if not crossing:
            raise SystemExit("Exalted Flamer requires the move-crossing predecessor.")
        exact = exalted["runtime"]
        receipt = {
            **receipt,
            "runtime_manifest": {
                **receipt["runtime_manifest"],
                "after": exact["manifest_sha256"],
            },
            "runtime_fingerprint": {
                **receipt["runtime_fingerprint"],
                "after": exact["fingerprint"],
            },
        }
        exalted_tests = _selection_members(exalted["added_files"], root)
        if exalted_tests.keys() & successor_tests.keys():
            raise SystemExit("Exalted Flamer test overlaps the retained selection.")
        successor_tests.update(exalted_tests)
        exalted_sources = retained_exalted_sources(root, FORTIFICATION_SOURCES)
        if exalted_sources.keys() & historical_successors.keys():
            raise SystemExit("Exalted Flamer source successor overlaps the retained selection.")
        historical_successors.update(exalted_sources)
        raw += b"\0" + exalted_raw
    from scripts.horrifying_beauty_test_admission import (
        apoplectic_frenzy_admission,
        attached_strategic_reserves_admission,
        avalanche_admission,
        battle_lust_admission,
        berzerker_glaive_admission,
        berzerkers_wrath_admission,
        blood_offering_admission,
        dark_master_admission,
        disease_of_mirth_admission,
        favoured_of_khorne_admission,
        fractured_fronts_runtime_admission,
        goaded_to_fury_admission,
        hack_and_slash_admission,
        helm_of_brazen_ire_admission,
        horrifying_beauty_admission,
        pickup_layout_runtime_admission,
        primary_choice_source_runtime_admission,
        punish_the_craven_admission,
        relentless_rage_admission,
        scorn_the_witch_admission,
        secured_objective_expiry_runtime_admission,
        skulls_admission,
        stage4_turn_end_primary_runtime_admission,
        vessels_enhancements_admission,
        viewer_marker_runtime_admission,
        world_eaters_fight_admission,
    )

    pickup_layout_runtime = pickup_layout_runtime_admission(root)
    horrifying_beauty = horrifying_beauty_admission(root)
    disease_of_mirth = disease_of_mirth_admission(root)
    dark_master = dark_master_admission(root)
    if horrifying_beauty is not None and (exalted is None or berzerkers_addition is None):
        raise SystemExit("Horrifying Beauty requires the exact Exalted base.")
    if berzerkers_addition is not None:
        # Authenticate the retained engine with its rule successors before verifying
        # the independently admitted AI runner overlay on the live build.
        live_manifest, live_fingerprint = casualty_policy_runtime(
            root,
            retained_manifest=receipt["runtime_manifest"]["after"],
            retained_fingerprint=receipt["runtime_fingerprint"]["after"],
            manifest_bytes=None if horrifying_beauty is None else horrifying_beauty.base_manifest,
        )
        expected_live = (
            exalted["live_runtime"] if exalted is not None else crossing.get("live_runtime")
        )
        if crossing and expected_live != {
            "manifest_sha256": live_manifest,
            "fingerprint": live_fingerprint,
        }:
            raise SystemExit("Live runtime differs from its exact successor.")
        for admission in (horrifying_beauty, disease_of_mirth, dark_master, pickup_layout_runtime):
            if admission is None:
                continue
            if successor_tests.keys() & admission.tests.keys():
                raise SystemExit("Fight-start tests overlap the retained selection.")
            successor_tests.update(admission.tests)
            raw += b"\0" + admission.raw
            live_manifest = admission.manifest_sha256
            live_fingerprint = admission.fingerprint
        craven = punish_the_craven_admission(root)
        if craven is not None:
            if not craven.tests.keys() <= successor_tests.keys():
                raise SystemExit("Punish the Craven requires the exact admitted roster test.")
            successor_tests.update(craven.tests)
            live_manifest = craven.manifest_sha256
            live_fingerprint = craven.fingerprint
            raw += b"\0" + craven.raw
        fractured_fronts_runtime = fractured_fronts_runtime_admission(root)
        viewer_marker_runtime = viewer_marker_runtime_admission(root)
        primary_choice_source_runtime = primary_choice_source_runtime_admission(root)
        for admission in (
            fractured_fronts_runtime,
            viewer_marker_runtime,
            primary_choice_source_runtime,
        ):
            if admission is None:
                continue
            live_manifest = admission.manifest_sha256
            live_fingerprint = admission.fingerprint
            raw += b"\0" + admission.raw
        scorn = scorn_the_witch_admission(root)
        if scorn is not None:
            if (
                craven is None
                or fractured_fronts_runtime is None
                or viewer_marker_runtime is None
                or primary_choice_source_runtime is None
                or successor_tests.keys() & scorn.tests.keys() != scorn.test_preimages.keys()
            ):
                raise SystemExit("Scorn the Witch requires the exact admitted roster test.")
            successor_tests.update(scorn.tests)
            live_manifest = scorn.manifest_sha256
            live_fingerprint = scorn.fingerprint
            raw += b"\0" + scorn.raw
        vessels = vessels_enhancements_admission(root)
        if vessels is not None:
            if scorn is None or successor_tests.keys() & vessels.tests.keys():
                raise SystemExit("Vessels Enhancements require the exact Scorn predecessor.")
            successor_tests.update(vessels.tests)
            live_manifest = vessels.manifest_sha256
            live_fingerprint = vessels.fingerprint
            raw += b"\0" + vessels.raw
        relentless_rage = relentless_rage_admission(root)
        if relentless_rage is not None:
            if vessels is None or successor_tests.keys() & relentless_rage.tests.keys():
                raise SystemExit("Relentless Rage requires the exact Vessels predecessor.")
            successor_tests.update(relentless_rage.tests)
            live_manifest = relentless_rage.manifest_sha256
            live_fingerprint = relentless_rage.fingerprint
            raw += b"\0" + relentless_rage.raw
        goaded_to_fury = goaded_to_fury_admission(root)
        if goaded_to_fury is not None:
            if relentless_rage is None or successor_tests.keys() & goaded_to_fury.tests.keys():
                raise SystemExit("Goaded to Fury requires the exact Relentless Rage predecessor.")
            successor_tests.update(goaded_to_fury.tests)
            live_manifest = goaded_to_fury.manifest_sha256
            live_fingerprint = goaded_to_fury.fingerprint
            raw += b"\0" + goaded_to_fury.raw
        berzerkers_wrath = berzerkers_wrath_admission(root)
        if berzerkers_wrath is not None:
            if (
                goaded_to_fury is None
                or successor_tests.keys() & berzerkers_wrath.tests.keys()
                != berzerkers_wrath.test_preimages.keys()
            ):
                raise SystemExit("Berzerker's Wrath requires the exact Goaded to Fury predecessor.")
            successor_tests.update(berzerkers_wrath.tests)
            live_manifest = berzerkers_wrath.manifest_sha256
            live_fingerprint = berzerkers_wrath.fingerprint
            raw += b"\0" + berzerkers_wrath.raw
        primary_action = stage4_turn_end_primary_runtime_admission(root)
        if primary_action is not None:
            if berzerkers_wrath is None:
                raise SystemExit(
                    "Stage 4 Turn-End Primary requires the exact Berzerker's Wrath predecessor."
                )
            live_manifest = primary_action.manifest_sha256
            live_fingerprint = primary_action.fingerprint
            raw += b"\0" + primary_action.raw
        world_eaters_fight = world_eaters_fight_admission(root)
        if world_eaters_fight is not None:
            if (
                primary_action is None
                or successor_tests.keys() & world_eaters_fight.tests.keys()
                != world_eaters_fight.test_preimages.keys()
                or any(
                    successor_tests.get(path) != preimage
                    for path, preimage in world_eaters_fight.test_preimages.items()
                )
            ):
                raise SystemExit("World Eaters Fight rules require the exact Stage 4 predecessor.")
            successor_tests.update(world_eaters_fight.tests)
            live_manifest = world_eaters_fight.manifest_sha256
            live_fingerprint = world_eaters_fight.fingerprint
            raw += b"\0" + world_eaters_fight.raw
        glaive = berzerker_glaive_admission(root)
        if glaive is not None:
            if world_eaters_fight is None or successor_tests.keys() & glaive.tests.keys():
                raise SystemExit(
                    "Berzerker Glaive requires the exact World Eaters Fight predecessor."
                )
            successor_tests.update(glaive.tests)
            live_manifest = glaive.manifest_sha256
            live_fingerprint = glaive.fingerprint
            raw += b"\0" + glaive.raw
        secured = secured_objective_expiry_runtime_admission(root)
        if secured is not None:
            if glaive is None:
                raise SystemExit("Secured objective expiry requires the exact Glaive predecessor.")
            live_manifest = secured.manifest_sha256
            live_fingerprint = secured.fingerprint
            raw += b"\0" + secured.raw
        blood_offering = blood_offering_admission(root)
        if blood_offering is not None:
            if (
                secured is None
                or successor_tests.keys() & blood_offering.tests.keys()
                != blood_offering.test_preimages.keys()
                or any(
                    successor_tests.get(path) != preimage
                    for path, preimage in blood_offering.test_preimages.items()
                )
            ):
                raise SystemExit(
                    "Blood Offering requires the exact Secured objective expiry predecessor."
                )
            successor_tests.update(blood_offering.tests)
            live_manifest = blood_offering.manifest_sha256
            live_fingerprint = blood_offering.fingerprint
            raw += b"\0" + blood_offering.raw
        helm = helm_of_brazen_ire_admission(root)
        if helm is not None:
            if blood_offering is None or successor_tests.keys() & helm.tests.keys():
                raise SystemExit(
                    "Helm of Brazen Ire requires the exact Blood Offering predecessor."
                )
            successor_tests.update(helm.tests)
            live_manifest = helm.manifest_sha256
            live_fingerprint = helm.fingerprint
            raw += b"\0" + helm.raw
        favoured = favoured_of_khorne_admission(root)
        if favoured is not None:
            if helm is None or successor_tests.keys() & favoured.tests.keys():
                raise SystemExit("Favoured of Khorne requires the exact Helm predecessor.")
            successor_tests.update(favoured.tests)
            live_manifest = favoured.manifest_sha256
            live_fingerprint = favoured.fingerprint
            raw += b"\0" + favoured.raw
        attached_reserves = attached_strategic_reserves_admission(root)
        if attached_reserves is not None:
            if (
                favoured is None
                or successor_tests.keys() & attached_reserves.tests.keys()
                != attached_reserves.test_preimages.keys()
                or any(
                    successor_tests.get(path) != preimage
                    for path, preimage in attached_reserves.test_preimages.items()
                )
            ):
                raise SystemExit(
                    "Attached Strategic Reserves requires the exact Favoured predecessor."
                )
            successor_tests.update(attached_reserves.tests)
            live_manifest = attached_reserves.manifest_sha256
            live_fingerprint = attached_reserves.fingerprint
            raw += b"\0" + attached_reserves.raw
        hack_and_slash = hack_and_slash_admission(root)
        if hack_and_slash is not None:
            if (
                attached_reserves is None
                or successor_tests.keys() & hack_and_slash.tests.keys()
                != hack_and_slash.test_preimages.keys()
                or any(
                    successor_tests.get(path) != preimage
                    for path, preimage in hack_and_slash.test_preimages.items()
                )
            ):
                raise SystemExit(
                    "Hack and Slash requires the exact Attached Strategic Reserves predecessor."
                )
            successor_tests.update(hack_and_slash.tests)
            live_manifest = hack_and_slash.manifest_sha256
            live_fingerprint = hack_and_slash.fingerprint
            raw += b"\0" + hack_and_slash.raw
        frenzy = apoplectic_frenzy_admission(root)
        if frenzy is not None:
            if (
                hack_and_slash is None
                or successor_tests.keys() & frenzy.tests.keys() != frenzy.test_preimages.keys()
                or any(
                    successor_tests.get(path) != preimage
                    for path, preimage in frenzy.test_preimages.items()
                )
            ):
                raise SystemExit("Apoplectic Frenzy requires the exact Hack and Slash predecessor.")
            successor_tests.update(frenzy.tests)
            live_manifest = frenzy.manifest_sha256
            live_fingerprint = frenzy.fingerprint
            raw += b"\0" + frenzy.raw
        battle_lust = battle_lust_admission(root)
        if battle_lust is not None:
            if frenzy is None or successor_tests.keys() & battle_lust.tests.keys():
                raise SystemExit("Battle-lust requires the exact Apoplectic Frenzy predecessor.")
            successor_tests.update(battle_lust.tests)
            live_manifest = battle_lust.manifest_sha256
            live_fingerprint = battle_lust.fingerprint
            raw += b"\0" + battle_lust.raw
        skulls = skulls_admission(root)
        if skulls is not None:
            if (
                battle_lust is None
                or successor_tests.keys() & skulls.tests.keys() != skulls.test_preimages.keys()
                or any(
                    successor_tests.get(path) != preimage
                    for path, preimage in skulls.test_preimages.items()
                )
            ):
                raise SystemExit("Skulls requires the exact Battle-lust predecessor.")
            successor_tests.update(skulls.tests)
            live_manifest = skulls.manifest_sha256
            live_fingerprint = skulls.fingerprint
            raw += b"\0" + skulls.raw
        avalanche = avalanche_admission(root)
        if avalanche is not None:
            if (
                skulls is None
                or successor_tests.keys() & avalanche.tests.keys()
                != avalanche.test_preimages.keys()
                or any(
                    successor_tests.get(path) != preimage
                    for path, preimage in avalanche.test_preimages.items()
                )
            ):
                raise SystemExit("Favoured and Avalanche require the exact Skulls predecessor.")
            successor_tests.update(avalanche.tests)
            live_manifest = avalanche.manifest_sha256
            live_fingerprint = avalanche.fingerprint
            raw += b"\0" + avalanche.raw
        receipt = {
            **receipt,
            "runtime_manifest": {**receipt["runtime_manifest"], "after": live_manifest},
            "runtime_fingerprint": {**receipt["runtime_fingerprint"], "after": live_fingerprint},
        }
    oval_wall = (
        current_ellipse_los_runtime(
            root,
            ellipse[0],
            manifest=receipt["runtime_manifest"]["after"],
            fingerprint=receipt["runtime_fingerprint"]["after"],
        )
        if ellipse is not None
        else None
    )
    if oval_wall is not None:
        live_manifest, live_fingerprint, oval_wall_raw = oval_wall
        receipt = {
            **receipt,
            "runtime_manifest": {**receipt["runtime_manifest"], "after": live_manifest},
            "runtime_fingerprint": {**receipt["runtime_fingerprint"], "after": live_fingerprint},
        }
        raw += b"\0" + oval_wall_raw
    manifest = _checked_bytes(root, MANIFEST, receipt["runtime_manifest"]["after"])
    if (
        json.loads(manifest, object_pairs_hook=_selection_object)["fingerprint"]
        != (receipt["runtime_fingerprint"]["after"])
    ):
        raise SystemExit("Fortification runtime fingerprint differs from its manifest.")
    for name, digest in receipt["sources"].items():
        _retained_source(root, name, digest, historical_successors)
    tests = _selection_members(receipt["added_files"], root)
    if successor_tests.keys() & tests.keys():
        raise SystemExit("Berzerkers tests overlap the retained Fortification selection.")
    return receipt, {**tests, **successor_tests}, raw
