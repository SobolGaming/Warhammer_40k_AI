"""Authenticate consecutive Fight-start runtime and test additions."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NotRequired, TypedDict, cast

from scripts.behavioral_selection_members import (
    _selection_members,  # pyright: ignore[reportPrivateUsage]
    _selection_no_links,  # pyright: ignore[reportPrivateUsage]
    _selection_object,  # pyright: ignore[reportPrivateUsage]
)
from scripts.milli_inch_test_admission import MANIFEST
from warhammer40k_core.build_identity import (
    ENGINE_BUILD_ID_PREFIX,
    EngineBuildManifestPayload,
    EngineBuildResourcePayload,
    canonical_engine_build_manifest_text,
)

BASE = "3709156d3d80b7f1b0dbea80a34dcf235305a4a7"
RECEIPT = "data/source_audits/ci64_provenance_v1/horrifying-beauty-fight-start-v1.json"
RECEIPT_SHA256 = "48c357662de49ac97b9733d7ef7ba4db9780f4f92c929d4c7fd20d2c4b629814"
OWNER = "tests/factions/chaos_daemons/integration/test_horrifying_beauty.py"
DISEASE_BASE = "b4c47e76b61c4b9fc67e9a1931c83c4a08144f82"
DISEASE_RECEIPT = "data/source_audits/ci64_provenance_v1/disease-of-mirth-fight-start-v1.json"
DISEASE_RECEIPT_SHA256 = "3bb2ed5c45b064f8c79ea4a0f89bc609cc4656c5c303e98aca8d4e415ea6e52f"
DISEASE_OWNER = "tests/factions/chaos_daemons/integration/test_disease_of_mirth.py"
DARK_MASTER_BASE = "0735816f1e3bcfb11bc1d5386461a4aa6cf3ac95"
DARK_MASTER_RECEIPT = "data/source_audits/ci64_provenance_v1/dark-master-shadow-v1.json"
DARK_MASTER_RECEIPT_SHA256 = "1cb82bfc614191c263f040613729f45f2457d1d575b081cab0bf3d019e5d4070"
DARK_MASTER_OWNER = "tests/factions/chaos_daemons/integration/test_dark_master.py"
CRAVEN_BASE = "6b9cfb8ebb00d74b2dd23212dffbab7a60a20025"
CRAVEN_RECEIPT = "data/source_audits/ci64_provenance_v1/punish-the-craven-v1.json"
CRAVEN_RECEIPT_SHA256 = "7c53a527a8eb2763e24dcb241325498abccac1e59a1b03287f0294e8d4ce3ff7"
CRAVEN_OWNER = "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py"
CRAVEN_TOOL = "tools/generate_berzerkers_development_catalog.py"
SCORN_BASE = "8b1c68e1a6ec6b359d0cf2baf26429e5a0f49c82"
SCORN_RECEIPT = "data/source_audits/ci64_provenance_v1/scorn-the-witch-v1.json"
SCORN_RECEIPT_SHA256 = "e704913692fe8b93b31394178d7196b0cc01b20a264d89fa9257db2504fb4d9f"
SCORN_OWNER = "tests/factions/world_eaters/unit/test_scorn_the_witch.py"
VESSELS_ENHANCEMENTS_BASE = "978b41c9c4789e2591a95c0219a4fc6d8bad338d"
VESSELS_ENHANCEMENTS_RECEIPT = "data/source_audits/ci64_provenance_v1/vessels-enhancements-v1.json"
VESSELS_ENHANCEMENTS_RECEIPT_SHA256 = (
    "cab9b588e1d129441771e1c35cdec35bcfb14cb3eeff29d692790f88a868d529"
)
VESSELS_ENHANCEMENTS_OWNER = "tests/factions/world_eaters/unit/test_vessels_enhancements.py"
RELENTLESS_RAGE_BASE = "30680ff56752a021f8d53131200a1caa33aa9141"
RELENTLESS_RAGE_RECEIPT = "data/source_audits/ci64_provenance_v1/relentless-rage-v1.json"
RELENTLESS_RAGE_RECEIPT_SHA256 = "46559d0530593211ab707ef102be47a3ec78f688371fa74f0c5dc0692da7099a"
RELENTLESS_RAGE_OWNER = "tests/factions/world_eaters/unit/test_relentless_rage.py"
RELENTLESS_RAGE_FIXTURE = "tests/factions/world_eaters/berzerkers_v995_fixtures.py"
RELENTLESS_RAGE_FIXTURE_SHA256 = "fa657e4495a64b4171c42603b24bf63e6c32da08fd2da15aeda24986f9abf9e8"

GOADED_TO_FURY_BASE = "f8ab43f3d54bc711eb4221ec15638b675a15e907"
GOADED_TO_FURY_RECEIPT = "data/source_audits/ci64_provenance_v1/goaded-to-fury-v1.json"
GOADED_TO_FURY_RECEIPT_SHA256 = "9c2cc28e88722d8881ba9c28baf76a86c21e77e7e3bbc0c34a03a0653573710d"
GOADED_TO_FURY_OWNER = "tests/factions/world_eaters/unit/test_goaded_to_fury.py"

BERZERKERS_WRATH_BASE = "94de55b09cad4e27730612e25e97efeca1f0dfdb"
BERZERKERS_WRATH_RECEIPT = "data/source_audits/ci64_provenance_v1/berzerkers-wrath-v1.json"
BERZERKERS_WRATH_RECEIPT_SHA256 = "2aec633619724edcfde262af4da7c064b7a01dbf12e05939b2bb8927b65c0780"
BERZERKERS_WRATH_OWNER = "tests/factions/world_eaters/unit/test_berzerkers_wrath.py"


STAGE4_TURN_END_PRIMARY_RUNTIME_BASE = "41ed220a9bf2f3d7b3f438c8345f47f0effbf410"
STAGE4_TURN_END_PRIMARY_RUNTIME_RECEIPT = (
    "data/source_audits/ci64_provenance_v1/stage4-turn-end-primary-runtime-v1.json"
)
STAGE4_TURN_END_PRIMARY_RUNTIME_SHA256 = (
    "0c7543184158a6a5889d47138ce332bed7c115c6e763917424d071b794b2433d"
)

SKULLS_BASE = "2c80edf5d14e8fb9e117d99c45da605bdc18931d"
SKULLS_RECEIPT = "data/source_audits/ci64_provenance_v1/skulls-for-the-skull-throne-v1.json"
SKULLS_SHA256 = "f9116d0dfb96d8d113cee191b5b42dce6ac7f259faa3c3fefcb83101085d0b7b"
SKULLS_OWNER = "tests/factions/world_eaters/unit/test_skulls_for_the_skull_throne.py"

AVALANCHE_BASE = "cc16182840ba6a8e5a45e435d07a41d1c46e45a3"
AVALANCHE_RECEIPT = "data/source_audits/ci64_provenance_v1/favoured-avalanche-v1.json"
AVALANCHE_SHA256 = "118ed5b507310adcb698522ef5d0a8cbc116c7338fa54d1074921ac9c990cd06"

BATTLE_LUST_BASE = "efc155e6ace084cccf482f1fa9682868dc708187"
BATTLE_LUST_RECEIPT = "data/source_audits/ci64_provenance_v1/battle-lust-v1.json"
BATTLE_LUST_SHA256 = "9390478782f30034763257d37b95c49c61521810ffc345981028b65da54e4d7d"
BATTLE_LUST_OWNER = "tests/factions/world_eaters/unit/test_battle_lust.py"

APOPLECTIC_FRENZY_BASE = "972b0903bc6d803b63a898b81e2f1ae9d22c92e2"
APOPLECTIC_FRENZY_RECEIPT = "data/source_audits/ci64_provenance_v1/apoplectic-frenzy-v1.json"
APOPLECTIC_FRENZY_SHA256 = "34e7e73a6769c3d96a298388db62bac4c00881a9121a9337ee0260ac0fd00b6a"
APOPLECTIC_FRENZY_OWNER = "tests/factions/world_eaters/unit/test_apoplectic_frenzy.py"

HACK_AND_SLASH_BASE = "0bf0fe88b14eb3fecc9168926977b4c8ddea81c7"
HACK_AND_SLASH_RECEIPT = "data/source_audits/ci64_provenance_v1/hack-and-slash-v1.json"
HACK_AND_SLASH_SHA256 = "36b2700f9e95b02d0b9d59e3ee9fda957e634593bed5f664d605fb5253331c60"

ATTACHED_STRATEGIC_RESERVES_BASE = "cdb3b9c98f852377ccb3ff21177028f34fdd23ed"
ATTACHED_STRATEGIC_RESERVES_RECEIPT = (
    "data/source_audits/ci64_provenance_v1/attached-strategic-reserves-v1.json"
)
ATTACHED_STRATEGIC_RESERVES_SHA256 = (
    "414d0145361179c25a6ef0ae3409482264d14ca94465834913462f24fe05e999"
)

FAVOURED_OF_KHORNE_BASE = "a88e543113836a205c3daff6ebe2591cf0d1c3e2"
FAVOURED_OF_KHORNE_RECEIPT = "data/source_audits/ci64_provenance_v1/favoured-of-khorne-v1.json"
FAVOURED_OF_KHORNE_SHA256 = "77a94dfac79093c262433c6e2a6ace869c6c4bc5a35a9464d6f56950ade7d66d"
FAVOURED_OF_KHORNE_OWNER = "tests/factions/world_eaters/unit/test_favoured_of_khorne.py"
FAVOURED_BLESSINGS_REROLL_SOURCE = (
    "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/"
    "blessings_reroll.py"
)

HELM_OF_BRAZEN_IRE_BASE = "5a6156f9113ebfea86a605a7470828de5dbb65ce"
HELM_OF_BRAZEN_IRE_RECEIPT = "data/source_audits/ci64_provenance_v1/helm-of-brazen-ire-v1.json"
HELM_OF_BRAZEN_IRE_SHA256 = "8dc907031f5d2d7f86c9adb9fb59cdf2d7dd593e206f94b28f03e25e2f9aa36f"
HELM_OF_BRAZEN_IRE_OWNER = "tests/factions/world_eaters/unit/test_helm_of_brazen_ire.py"

BLOOD_OFFERING_BASE = "26ff6991e64a778ddf18a537c0f1aa0a055e1939"
BLOOD_OFFERING_RUNTIME_RECEIPT = "data/source_audits/ci64_provenance_v1/blood-offering-v1.json"
BLOOD_OFFERING_RUNTIME_SHA256 = "48e23cc1d5f72c0cc63d6800002e9c193614929ec03df6a877a8a8a49906d4af"
BLOOD_OFFERING_OWNER = "tests/factions/world_eaters/unit/test_blood_offering.py"

SECURED_OBJECTIVE_EXPIRY_BASE = "397b919752a5c78b20fb20b47dcaf8c4042ff03d"
SECURED_OBJECTIVE_EXPIRY_RUNTIME_RECEIPT = (
    "data/source_audits/ci64_provenance_v1/secured-objective-expiry-runtime-v1.json"
)
SECURED_OBJECTIVE_EXPIRY_RUNTIME_SHA256 = (
    "85c213408c53a81d2b07260df423c2667dca1b4dc33e79caff52410e12887991"
)

BERZERKER_GLAIVE_BASE = "76161c445f62a3ee1717f7b91cae7839be4f12ac"
BERZERKER_GLAIVE_RECEIPT = "data/source_audits/ci64_provenance_v1/berzerker-glaive-v1.json"
BERZERKER_GLAIVE_RECEIPT_SHA256 = "2e4f8b60383766aff6c242c10edf93eeeb16b5f7fc455a8ee7f0cfaee0035394"
BERZERKER_GLAIVE_OWNER = "tests/factions/world_eaters/unit/test_berzerker_glaive.py"


FRENZIED_RESILIENCE_OWNER = "tests/factions/world_eaters/unit/test_frenzied_resilience.py"
WORLD_EATERS_FIGHT_BASE = "4b428b6e05d1778e1714da6225e4956c15042ebe"
WORLD_EATERS_FIGHT_RECEIPT = (
    "data/source_audits/ci64_provenance_v1/world-eaters-fight-rules-v1.json"
)
WORLD_EATERS_FIGHT_SHA256 = "dc567b2e4e49e82fd52ff092732fd2ad7ff18337dfb6b91050a5ad6de8eb7328"


DARK_MASTER_BEHAVIOR_RECEIPT = (
    "data/source_audits/ci64_provenance_v1/dark-master-behavior-fix-v1.json"
)
DARK_MASTER_BEHAVIOR_SHA256 = "b022681779508a879b3e012e384222cbe6a52aa25464a135d9dec86b1ca3b8d0"
CHARGE_POLICY_OWNER = "tests/infrastructure/adapters/test_charge_cp_policy.py"
DEADLY_DEMISE_OWNER = "tests/infrastructure/source/unit/test_deadly_demise_descriptions.py"


def dark_master_behavior_test_successors(
    root: Path,
    *,
    charge_tests: dict[str, dict[str, object]],
    retained_cutover_sha256: str,
) -> tuple[dict[str, dict[str, object]], bytes]:
    from scripts.build_test_shards import CUTOVER_PATH

    path = root / DARK_MASTER_BEHAVIOR_RECEIPT
    _selection_no_links(root, path)
    if not path.exists():
        return {}, b""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DARK_MASTER_BEHAVIOR_SHA256:
        raise SystemExit("Dark Master behavioral test receipt drifted.")
    record = json.loads(raw, object_pairs_hook=_selection_object)
    if (
        record.keys() != {"schema", "base", "tests"}
        or record["schema"] != "finite-dark-master-behavior-fix-v1"
        or record["base"] != DARK_MASTER_BASE
        or record["tests"].keys() != {CHARGE_POLICY_OWNER, DEADLY_DEMISE_OWNER}
    ):
        raise SystemExit("Dark Master behavioral test inventory drifted.")

    cutover = root / CUTOVER_PATH
    _selection_no_links(root, cutover)
    cutover_raw = cutover.read_bytes()
    if hashlib.sha256(cutover_raw).hexdigest() != retained_cutover_sha256:
        raise SystemExit("Dark Master behavioral test cutover preimage drifted.")
    historical = json.loads(cutover_raw, object_pairs_hook=_selection_object)
    before = {
        CHARGE_POLICY_OWNER: charge_tests[CHARGE_POLICY_OWNER],
        DEADLY_DEMISE_OWNER: historical["active_files"][DEADLY_DEMISE_OWNER],
    }
    after = {}
    for owner, old in before.items():
        change = record["tests"][owner]
        if (
            change.keys() != {"before", "after"}
            or change["before"] != old
            or change["after"] == old
        ):
            raise SystemExit(f"Dark Master behavioral test predecessor differs: {owner}")
        after[owner] = change["after"]
    return _selection_members(after, root), raw


class _ManifestIdentity(TypedDict):
    sha256: str
    fingerprint: str


class _Receipt(TypedDict):
    schema: str
    base: str
    base_manifest: _ManifestIdentity
    manifest: _ManifestIdentity
    sources: dict[str, EngineBuildResourcePayload | None]
    tests: dict[str, dict[str, object]]
    source_tools: NotRequired[dict[str, dict[str, str]]]
    raw_sources: NotRequired[dict[str, dict[str, str]]]
    test_preimages: NotRequired[dict[str, dict[str, object]]]


@dataclass(frozen=True, slots=True)
class FightStartAdmission:
    raw: bytes
    base_manifest: bytes
    manifest_sha256: str
    fingerprint: str
    sources: dict[str, str | None]
    tests: dict[str, dict[str, object]]
    source_preimages: dict[str, str | None]
    test_preimages: dict[str, dict[str, object]]
    live_tests: dict[str, dict[str, object]]


def skulls_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_skulls_admission)


def avalanche_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_avalanche_admission)


def _validate_avalanche_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=AVALANCHE_RECEIPT,
        receipt_digest=AVALANCHE_SHA256,
        name="Favoured of Khorne and Adamantine Avalanche",
        schema="finite-favoured-avalanche-v1",
        base=AVALANCHE_BASE,
        owner=SKULLS_OWNER,
    )


def _avalanche_test_successor(root: Path, owner: str) -> FightStartAdmission | None:
    admission = avalanche_admission(root)
    if admission is None:
        return None
    # Each predecessor authenticates its own preimage; final admission binds both.
    return replace(
        admission,
        tests={owner: admission.tests[owner]},
        test_preimages={owner: admission.test_preimages[owner]},
    )


def _validate_skulls_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=SKULLS_RECEIPT,
        receipt_digest=SKULLS_SHA256,
        name="Skulls for the Skull Throne!",
        schema="finite-skulls-for-the-skull-throne-v1",
        base=SKULLS_BASE,
        owner=SKULLS_OWNER,
        successor=avalanche_admission(root),
        test_successor=_avalanche_test_successor(root, SKULLS_OWNER),
    )


def battle_lust_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_battle_lust_admission)


def _validate_battle_lust_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=BATTLE_LUST_RECEIPT,
        receipt_digest=BATTLE_LUST_SHA256,
        name="Battle-lust",
        schema="finite-battle-lust-v1",
        base=BATTLE_LUST_BASE,
        owner=BATTLE_LUST_OWNER,
        successor=skulls_admission(root),
    )


def apoplectic_frenzy_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_apoplectic_frenzy_admission)


def _validate_apoplectic_frenzy_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=APOPLECTIC_FRENZY_RECEIPT,
        receipt_digest=APOPLECTIC_FRENZY_SHA256,
        name="Apoplectic Frenzy",
        schema="finite-apoplectic-frenzy-v1",
        base=APOPLECTIC_FRENZY_BASE,
        owner=APOPLECTIC_FRENZY_OWNER,
        successor=battle_lust_admission(root),
        test_successor=skulls_admission(root),
    )


def hack_and_slash_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_hack_and_slash_admission)


def _validate_hack_and_slash_admission(root: Path) -> FightStartAdmission | None:
    frenzy = apoplectic_frenzy_admission(root)
    return _load_admission(
        root,
        receipt_name=HACK_AND_SLASH_RECEIPT,
        receipt_digest=HACK_AND_SLASH_SHA256,
        name="Hack and Slash",
        schema="finite-hack-and-slash-v1",
        base=HACK_AND_SLASH_BASE,
        owner=CRAVEN_OWNER,
        successor=frenzy,
        test_successor=frenzy,
    )


def attached_strategic_reserves_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_attached_strategic_reserves_admission)


def _validate_attached_strategic_reserves_admission(root: Path) -> FightStartAdmission | None:
    hack_and_slash = hack_and_slash_admission(root)
    return _load_admission(
        root,
        receipt_name=ATTACHED_STRATEGIC_RESERVES_RECEIPT,
        receipt_digest=ATTACHED_STRATEGIC_RESERVES_SHA256,
        name="Attached Strategic Reserves",
        schema="finite-attached-strategic-reserves-v1",
        base=ATTACHED_STRATEGIC_RESERVES_BASE,
        owner=CRAVEN_OWNER,
        successor=hack_and_slash,
        test_successor=hack_and_slash,
    )


def favoured_of_khorne_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_favoured_of_khorne_admission)


def _validate_favoured_of_khorne_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=FAVOURED_OF_KHORNE_RECEIPT,
        receipt_digest=FAVOURED_OF_KHORNE_SHA256,
        name="Favoured of Khorne",
        schema="finite-favoured-of-khorne-v1",
        base=FAVOURED_OF_KHORNE_BASE,
        owner=FAVOURED_OF_KHORNE_OWNER,
        successor=attached_strategic_reserves_admission(root),
    )


def helm_of_brazen_ire_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_helm_of_brazen_ire_admission)


def _validate_helm_of_brazen_ire_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=HELM_OF_BRAZEN_IRE_RECEIPT,
        receipt_digest=HELM_OF_BRAZEN_IRE_SHA256,
        name="Helm of Brazen Ire",
        schema="finite-helm-of-brazen-ire-v1",
        base=HELM_OF_BRAZEN_IRE_BASE,
        owner=HELM_OF_BRAZEN_IRE_OWNER,
        successor=favoured_of_khorne_admission(root),
    )


def blood_offering_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_blood_offering_admission)


def _validate_blood_offering_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=BLOOD_OFFERING_RUNTIME_RECEIPT,
        receipt_digest=BLOOD_OFFERING_RUNTIME_SHA256,
        name="Blood Offering",
        schema="finite-blood-offering-v1",
        base=BLOOD_OFFERING_BASE,
        owner=BLOOD_OFFERING_OWNER,
        successor=helm_of_brazen_ire_admission(root),
        test_successor=attached_strategic_reserves_admission(root),
    )


def secured_objective_expiry_runtime_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_secured_objective_expiry_runtime)


def _validate_secured_objective_expiry_runtime(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=SECURED_OBJECTIVE_EXPIRY_RUNTIME_RECEIPT,
        receipt_digest=SECURED_OBJECTIVE_EXPIRY_RUNTIME_SHA256,
        name="Secured objective expiry",
        schema="finite-secured-objective-expiry-runtime-v1",
        base=SECURED_OBJECTIVE_EXPIRY_BASE,
        owner=None,
        successor=blood_offering_admission(root),
    )


def berzerker_glaive_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_berzerker_glaive_admission)


def _validate_berzerker_glaive_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=BERZERKER_GLAIVE_RECEIPT,
        receipt_digest=BERZERKER_GLAIVE_RECEIPT_SHA256,
        name="Berzerker Glaive",
        schema="finite-berzerker-glaive-v1",
        base=BERZERKER_GLAIVE_BASE,
        owner=BERZERKER_GLAIVE_OWNER,
        successor=secured_objective_expiry_runtime_admission(root),
        test_successor=_avalanche_test_successor(root, BERZERKER_GLAIVE_OWNER),
    )


def world_eaters_fight_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_world_eaters_fight_admission)


def _validate_world_eaters_fight_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=WORLD_EATERS_FIGHT_RECEIPT,
        receipt_digest=WORLD_EATERS_FIGHT_SHA256,
        name="World Eaters Fight rules",
        schema="finite-world-eaters-fight-rules-v1",
        base=WORLD_EATERS_FIGHT_BASE,
        owner=FRENZIED_RESILIENCE_OWNER,
        successor=berzerker_glaive_admission(root),
        test_successor=blood_offering_admission(root),
    )


def stage4_turn_end_primary_runtime_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(
        root, _validate_stage4_turn_end_primary_runtime_admission
    )


def _validate_stage4_turn_end_primary_runtime_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=STAGE4_TURN_END_PRIMARY_RUNTIME_RECEIPT,
        receipt_digest=STAGE4_TURN_END_PRIMARY_RUNTIME_SHA256,
        name="Stage 4 Turn-End Primary",
        schema="finite-stage4-turn-end-primary-runtime-v1",
        base=STAGE4_TURN_END_PRIMARY_RUNTIME_BASE,
        owner=None,
        successor=world_eaters_fight_admission(root),
    )


def berzerkers_wrath_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_berzerkers_wrath_admission)


def _validate_berzerkers_wrath_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=BERZERKERS_WRATH_RECEIPT,
        receipt_digest=BERZERKERS_WRATH_RECEIPT_SHA256,
        name="Berzerker's Wrath",
        schema="finite-berzerkers-wrath-v1",
        base=BERZERKERS_WRATH_BASE,
        owner=BERZERKERS_WRATH_OWNER,
        successor=stage4_turn_end_primary_runtime_admission(root),
        test_successor=world_eaters_fight_admission(root),
    )


def goaded_to_fury_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_goaded_to_fury_admission)


def _validate_goaded_to_fury_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=GOADED_TO_FURY_RECEIPT,
        receipt_digest=GOADED_TO_FURY_RECEIPT_SHA256,
        name="Goaded to Fury",
        schema="finite-goaded-to-fury-v1",
        base=GOADED_TO_FURY_BASE,
        owner=GOADED_TO_FURY_OWNER,
        successor=berzerkers_wrath_admission(root),
    )


def relentless_rage_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_relentless_rage_admission)


def _validate_relentless_rage_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import (
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
    )

    admission = _load_admission(
        root,
        receipt_name=RELENTLESS_RAGE_RECEIPT,
        receipt_digest=RELENTLESS_RAGE_RECEIPT_SHA256,
        name="Relentless Rage",
        schema="finite-relentless-rage-v1",
        base=RELENTLESS_RAGE_BASE,
        owner=RELENTLESS_RAGE_OWNER,
        successor=goaded_to_fury_admission(root),
    )
    if admission is not None:
        _checked_bytes(root, RELENTLESS_RAGE_FIXTURE, RELENTLESS_RAGE_FIXTURE_SHA256)
    return admission


def vessels_enhancements_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_vessels_enhancements_admission)


def _validate_vessels_enhancements_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=VESSELS_ENHANCEMENTS_RECEIPT,
        receipt_digest=VESSELS_ENHANCEMENTS_RECEIPT_SHA256,
        name="Vessels Enhancements",
        schema="finite-vessels-enhancements-v1",
        base=VESSELS_ENHANCEMENTS_BASE,
        owner=VESSELS_ENHANCEMENTS_OWNER,
        successor=relentless_rage_admission(root),
    )


def scorn_the_witch_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_scorn_the_witch_admission)


def _validate_scorn_the_witch_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=SCORN_RECEIPT,
        receipt_digest=SCORN_RECEIPT_SHA256,
        name="Scorn the Witch",
        schema="finite-scorn-the-witch-v1",
        base=SCORN_BASE,
        owner=SCORN_OWNER,
        successor=vessels_enhancements_admission(root),
        test_successor=berzerkers_wrath_admission(root),
    )


def primary_choice_source_runtime_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name="data/source_audits/ci64_provenance_v1/stage4-primary-choice-source-runtime-v1.json",
        receipt_digest="75f73c71e329fe246902058a786d1067aaab0d6e8c6d687ad9519eef0dc9e1ce",
        name="Stage 4 Primary choice source",
        schema="finite-stage4-primary-choice-source-runtime-v1",
        base="9c76b72915cd354b6114be23e2417bd268a77cf0",
        owner=None,
        successor=scorn_the_witch_admission(root),
    )


def viewer_marker_runtime_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name="data/source_audits/ci64_provenance_v1/stage4-viewer-marker-runtime-v1.json",
        receipt_digest="f47788fa4de34a54026a89f1c936414e94c9c914fa2f6d7922a2aff8d0359baf",
        name="Stage 4 viewer marker",
        schema="finite-stage4-viewer-marker-runtime-v1",
        base="13b1f6fac2546df626b077bf4795f6620581430f",
        owner=None,
        successor=primary_choice_source_runtime_admission(root),
    )


def fractured_fronts_runtime_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name="data/source_audits/ci64_provenance_v1/stage4-fractured-fronts-runtime-v1.json",
        receipt_digest="f959c4d36521e4848796f482116acd223b3ff8f2aa59d4e0838fd0d63d07b309",
        name="Stage 4 Fractured Fronts",
        schema="finite-stage4-fractured-fronts-runtime-v1",
        base="a82b1485ad273587c7bf77da4d6240bc6d625ab6",
        owner=None,
        successor=viewer_marker_runtime_admission(root),
    )


def punish_the_craven_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_fight_start_admission

    return selection_fight_start_admission(root, _validate_punish_the_craven_admission)


def _validate_punish_the_craven_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=CRAVEN_RECEIPT,
        receipt_digest=CRAVEN_RECEIPT_SHA256,
        name="Punish the Craven",
        schema="finite-punish-the-craven-v1",
        base=CRAVEN_BASE,
        owner=CRAVEN_OWNER,
        successor=fractured_fronts_runtime_admission(root),
        test_successor=scorn_the_witch_admission(root),
    )


def pickup_layout_runtime_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name="data/source_audits/ci64_provenance_v1/stage4-pickup-layout-runtime-v1.json",
        receipt_digest="23987c9b1be5f0a5e84f8bf9ffc8d9302ecb1c99578f366e404f6bd9bbe882ba",
        name="Stage 4 pickup layout",
        schema="finite-stage4-pickup-layout-runtime-v1",
        base="00769a90e7e0c23afda7281de42d5b2ddf65f71c",
        owner=None,
        successor=punish_the_craven_admission(root),
    )


def dark_master_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=DARK_MASTER_RECEIPT,
        receipt_digest=DARK_MASTER_RECEIPT_SHA256,
        name="Dark Master",
        schema="finite-dark-master-shadow-v1",
        base=DARK_MASTER_BASE,
        owner=DARK_MASTER_OWNER,
        successor=pickup_layout_runtime_admission(root),
    )


def disease_of_mirth_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=DISEASE_RECEIPT,
        receipt_digest=DISEASE_RECEIPT_SHA256,
        name="Disease of Mirth",
        schema="finite-disease-of-mirth-fight-start-v1",
        base=DISEASE_BASE,
        owner=DISEASE_OWNER,
        successor=dark_master_admission(root),
    )


def horrifying_beauty_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=RECEIPT,
        receipt_digest=RECEIPT_SHA256,
        name="Horrifying Beauty",
        schema="finite-horrifying-beauty-fight-start-v1",
        base=BASE,
        owner=OWNER,
        successor=disease_of_mirth_admission(root),
    )


def _load_admission(
    root: Path,
    *,
    receipt_name: str,
    receipt_digest: str,
    name: str,
    schema: str,
    base: str,
    owner: str | None,
    successor: FightStartAdmission | None = None,
    test_successor: FightStartAdmission | None = None,
) -> FightStartAdmission | None:
    receipt = root / receipt_name
    _selection_no_links(root, receipt)
    if not receipt.exists():
        if successor is not None:
            raise SystemExit(f"{name} admission is required by its successor.")
        return None
    raw = receipt.read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt_digest:
        raise SystemExit(f"{name} admission source receipt drifted.")
    data = cast(_Receipt, json.loads(raw, object_pairs_hook=_selection_object))
    expected_keys = _Receipt.__required_keys__ - {"raw_sources", "source_tools", "test_preimages"}
    has_raw_blessings_source = base in (FAVOURED_OF_KHORNE_BASE, SKULLS_BASE, AVALANCHE_BASE)
    if has_raw_blessings_source:
        expected_keys |= {"raw_sources"}
    raw_sources = data.get("raw_sources", {})
    if raw_sources.keys() != (
        {FAVOURED_BLESSINGS_REROLL_SOURCE} if has_raw_blessings_source else set()
    ):
        raise SystemExit(f"{name} raw runtime source inventory drifted.")
    expected_tests: set[str] = {owner} if owner is not None else set()
    tracks_berzerkers_catalog_tool = base in (
        CRAVEN_BASE,
        SCORN_BASE,
        VESSELS_ENHANCEMENTS_BASE,
        RELENTLESS_RAGE_BASE,
        GOADED_TO_FURY_BASE,
        BERZERKERS_WRATH_BASE,
        WORLD_EATERS_FIGHT_BASE,
        BERZERKER_GLAIVE_BASE,
        BLOOD_OFFERING_BASE,
        HELM_OF_BRAZEN_IRE_BASE,
        FAVOURED_OF_KHORNE_BASE,
        HACK_AND_SLASH_BASE,
        APOPLECTIC_FRENZY_BASE,
        BATTLE_LUST_BASE,
        SKULLS_BASE,
        AVALANCHE_BASE,
    )
    if tracks_berzerkers_catalog_tool:
        expected_keys |= {"source_tools"}
    has_roster_test_preimage = base in {
        SKULLS_BASE,
        APOPLECTIC_FRENZY_BASE,
        HACK_AND_SLASH_BASE,
        ATTACHED_STRATEGIC_RESERVES_BASE,
        SCORN_BASE,
        BERZERKERS_WRATH_BASE,
        WORLD_EATERS_FIGHT_BASE,
        BLOOD_OFFERING_BASE,
    }
    if has_roster_test_preimage:
        expected_keys |= {"test_preimages"}
        expected_tests.add(CRAVEN_OWNER)
    updated_tests = {CRAVEN_OWNER} if has_roster_test_preimage else set()
    if base == AVALANCHE_BASE:
        expected_keys |= {"test_preimages"}
        expected_tests.add(BERZERKER_GLAIVE_OWNER)
        updated_tests.update((BERZERKER_GLAIVE_OWNER, SKULLS_OWNER))
    test_preimages = data.get("test_preimages", {})
    if (
        data.keys() != expected_keys
        or data["schema"] != schema
        or data["base"] != base
        or data["tests"].keys() != expected_tests
        or test_preimages.keys() != updated_tests
        or any(test_preimages[path] == data["tests"][path] for path in test_preimages)
    ):
        raise SystemExit(f"{name} admission inventory drifted.")
    path = root / MANIFEST
    _selection_no_links(root, path)
    raw_manifest = path.read_bytes() if successor is None else successor.base_manifest
    if base == AVALANCHE_BASE:
        from scripts.congruent_ellipse_los_test_admission import oval_wall_los_manifest_preimage

        raw_manifest = oval_wall_los_manifest_preimage(root, raw_manifest)
    manifest = _checked_manifest(raw_manifest, data["manifest"], name)
    live = {entry["path"]: entry for entry in manifest["resources"]}
    retained = dict(live)
    sources: dict[str, str | None] = {}
    inherited_preimages = {} if successor is None else successor.source_preimages
    for relative, previous in data["sources"].items():
        if relative.startswith("warhammer40k_core/contracts/schemas/"):
            relative_source = relative.removeprefix("warhammer40k_core/")
        else:
            relative_source = "src/" + relative
        path = root / relative_source
        _selection_no_links(root, path)
        current = live.get(relative)
        observed = (
            inherited_preimages[relative_source]
            if relative_source in inherited_preimages
            else hashlib.sha256(path.read_bytes()).hexdigest()
        )
        raw_source = raw_sources.get(relative_source)
        if raw_source is not None:
            # The retained Blessings file uses CRLF. The engine manifest uses LF.
            if (
                raw_source.keys() != {"before", "after"}
                or raw_source["before"] == raw_source["after"]
                or raw_source["after"] != observed
                or current is None
                or previous is None
            ):
                raise SystemExit(f"{name} raw runtime source drifted: {relative_source}")
            if (
                relative_source not in inherited_preimages
                and current["sha256"]
                != hashlib.sha256(
                    path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
                ).hexdigest()
            ):
                raise SystemExit(f"{name} normalized runtime source drifted: {relative_source}")
            observed = current["sha256"]
        if current is None or current == previous or current["sha256"] != observed:
            raise SystemExit(f"{name} runtime source drifted: {relative_source}")
        if previous is None:
            del retained[relative]
            sources[relative_source] = None
        else:
            retained[relative] = previous
            sources[relative_source] = (
                previous["sha256"] if raw_source is None else raw_source["before"]
            )
    if tracks_berzerkers_catalog_tool:
        tools = data.get("source_tools")
        if tools is None or tools.keys() != {CRAVEN_TOOL}:
            raise SystemExit(f"{name} source tool inventory drifted.")
        tool = root / CRAVEN_TOOL
        _selection_no_links(root, tool)
        change = tools[CRAVEN_TOOL]
        observed = (
            inherited_preimages[CRAVEN_TOOL]
            if CRAVEN_TOOL in inherited_preimages
            else hashlib.sha256(tool.read_bytes()).hexdigest()
        )
        if (
            change.keys() != {"before", "after"}
            or change["before"] == change["after"]
            or observed != change["after"]
        ):
            raise SystemExit(f"{name} source tool drifted.")
        sources[CRAVEN_TOOL] = change["before"]
        if base == CRAVEN_BASE and successor is not None:
            # The earlier pickup receipt needs the verified registry preimage
            # across this intervening transition.
            sources = {**successor.sources, **sources}
    fingerprint = data["base_manifest"]["fingerprint"]
    before = canonical_engine_build_manifest_text(
        {
            **manifest,
            "fingerprint": fingerprint,
            "build_id": ENGINE_BUILD_ID_PREFIX + fingerprint,
            "resource_count": len(retained),
            "resources": [retained[name] for name in sorted(retained)],
        }
    ).encode()
    # The reviewed preimages must reconstruct the exact base manifest without
    # relying on a base commit object in a shallow test checkout.
    # The reconstructed bytes are digest-pinned, including the fingerprint just written.
    if data["base_manifest"] != {
        "sha256": hashlib.sha256(before).hexdigest(),
        "fingerprint": fingerprint,
    }:
        raise SystemExit(f"{name} runtime manifest identity drifted.")
    current_tests = None
    if test_successor is not None:
        if any(
            data["tests"].get(path) != row for path, row in test_successor.test_preimages.items()
        ):
            raise SystemExit(f"{name} retained test preimage drifted.")
        current_tests = {**test_successor.tests, **test_successor.live_tests}
    return FightStartAdmission(
        raw,
        before,
        data["manifest"]["sha256"],
        data["manifest"]["fingerprint"],
        sources,
        {} if owner is None else _selection_members(data["tests"], root, current=current_tests),
        {**inherited_preimages, **sources},
        test_preimages,
        {} if current_tests is None else current_tests,
    )


def _checked_manifest(
    raw: bytes, identity: _ManifestIdentity, name: str
) -> EngineBuildManifestPayload:
    data = cast(EngineBuildManifestPayload, json.loads(raw, object_pairs_hook=_selection_object))
    if identity != {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "fingerprint": data["fingerprint"],
    }:
        raise SystemExit(f"{name} runtime manifest identity drifted.")
    return data
