"""Helbrute on the two December World Eaters Warband catalog paths."""

import json
from dataclasses import replace
from functools import cache
from hashlib import sha256

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.datasheet import (
    DatasheetDefinition,
    DatasheetWargearOption,
    DatasheetWargearOptionEffect,
    WargearOptionEffectKind,
)
from warhammer40k_core.core.dice import DiceExpression
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.core.wargear_selection_limits import DatasheetWargearSelectionLimit
from warhammer40k_core.core.weapon_profiles import (
    AttackProfile,
    DamageProfile,
    RangeProfile,
    WeaponProfile,
)
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    FactionSourceError,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.faction_source_package import faction_source_package_from_audit
from warhammer40k_core.rules.source_evidence import RuleSourcePackage
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import event_companion_2026_12, mfm_2026_12
from .world_eaters_master_v1008 import with_master

SHEET = "faction-app:world-eaters:datasheet:helbrute"
UNIT = "000002632"
ROW = SHEET + ":app-data-1008"
_AUDIT = "6dfb1b6370043f2fd9a221d103d544cfa6b9838b6ed7ce02210a59fbb540cab1"
_COMPONENT = "05abc72eb6f1d9e2d38b8b49569c9d35525aa3ca79fff586dd0bae07564b5a63"
_HEIGHTS = "2a69c56e1084b104d39f73e3a5a62e5e4949a239cb50ab25f71e376a617e5648"
_DEMISE = "gw-11e-core-abilities:core:deadly-demise"
_PACKAGE = __name__.rpartition(".")[0]
type Catalog = tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]


@cache
def source_audit() -> FactionSourceAudit:
    raw = package_artifact_bytes(_PACKAGE, "december_2026/we-helbrute-v1008.json")
    if sha256(raw).hexdigest() != _AUDIT:
        raise FactionSourceError("Helbrute observation drifted.")
    audit = validate_faction_source_audit_bytes(raw)
    if audit.app_version != "1008" or audit.selected_source_ids != (SHEET,):
        raise FactionSourceError("Unexpected Helbrute source set.")
    return audit


@cache
def faction_package() -> RuleSourcePackage:
    return faction_source_package_from_audit(
        source_audit(), package_name="december-v1008-we-helbrute"
    )


def with_warband(base: Catalog) -> Catalog:
    """Keep the existing native leader and add the walker with its melee replacements."""
    catalog, geometry = with_master(base)
    package = faction_package()
    raw = package_artifact_bytes(_PACKAGE, "december_2026/we-helbrute-stock-v1008.json")
    if sha256(raw).hexdigest() != _COMPONENT:
        raise SourcePackageArtifactError("Helbrute component drifted.")
    data = json.loads(raw)
    if (data["audit_sha256"], data["companion_sha256"], data["heights_sha256"]) != (
        _AUDIT,
        event_companion_2026_12.PDF,
        _HEIGHTS,
    ):
        raise SourcePackageArtifactError("Helbrute source binding drifted.")
    sheet = DatasheetDefinition.from_payload(data["sheet"])
    gear = tuple(Wargear.from_payload(w) for w in data["gear"])
    (model,) = (ModelGeometryCatalogRecord.from_payload(x) for x in data["models"])
    validate_sheet(sheet, model)
    sheet, extra = _melee_replacements(sheet)
    return replace(
        catalog,
        catalog_id=catalog.catalog_id + ":helbrute-melee:v1008",
        datasheets=(*catalog.datasheets, sheet),
        wargear=(*catalog.wargear, *gear, *extra),
        source_ids=tuple(
            sorted(set(catalog.source_ids).union(package.evidence_required_source_ids, {_DEMISE}))
        ),
    ), (*geometry, model)


def validate_sheet(sheet: DatasheetDefinition, model: ModelGeometryCatalogRecord) -> None:
    (page,) = source_audit().observations
    price = (
        mfm_2026_12.source_package()
        .faction_by_id("world-eaters")
        .unit_by_record_id("units-helbrute")
    )
    (cost,) = price.cost_bracket_for_unit_number(1).rows
    if (
        page.source_id != SHEET
        or page.observation_id != ROW
        or sheet.datasheet_id != UNIT
        or sheet.keywords.faction_keywords != ("WORLD EATERS",)
        or set(sheet.source_ids) != {SHEET, "v1008:sha256:" + page.capture_sha256, price.source_id}
        or (cost.model_count, cost.points) != (1, 120)
        or sheet.attachment_eligibilities
        or model.model_profile_id != UNIT + ":helbrute"
    ):
        raise SourcePackageArtifactError("Helbrute owner, source, price or profile mismatch.")


FIST = UNIT + ":helbrute-fist"
HAMMER = UNIT + ":helbrute-hammer"
SCOURGE = UNIT + ":power-scourge"
MELTA = UNIT + ":multi-melta"
LAUNCHER = UNIT + ":missile-launcher"


def _melee_replacements(
    sheet: DatasheetDefinition,
) -> tuple[DatasheetDefinition, tuple[Wargear, ...]]:
    """One replacement per printed slot. A fist in each slot is legal."""
    sources = sheet.source_ids
    gear: list[Wargear] = []
    for key, name, attacks, skill, strength, ap, damage in (
        (FIST, "Helbrute fist", 6, 3, 12, -2, DamageProfile(fixed_damage=3)),
        (
            HAMMER,
            "Helbrute hammer",
            6,
            4,
            14,
            -3,
            DamageProfile(dice_expression=DiceExpression(1, 6, 1)),
        ),
        (SCOURGE, "Power scourge", 10, 3, 7, -1, DamageProfile(fixed_damage=2)),
    ):
        profile = WeaponProfile(
            profile_id=key + ":standard",
            name=name,
            range_profile=RangeProfile.melee(),
            attack_profile=AttackProfile(fixed_attacks=attacks),
            skill=CharacteristicValue.from_raw(Characteristic.WEAPON_SKILL, skill),
            strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, strength),
            armor_penetration=CharacteristicValue.from_raw(Characteristic.ARMOR_PENETRATION, ap),
            damage_profile=damage,
            source_ids=sources,
        )
        gear.append(Wargear(key, name, (profile,), sources))
    options = tuple(
        DatasheetWargearOption(
            option_id=slot + ":replace:" + key,
            model_profile_id=UNIT + ":helbrute",
            default_wargear_ids=(),
            allowed_wargear_ids=(key,),
            source_ids=sources,
            effects=(
                DatasheetWargearOptionEffect(
                    kind=WargearOptionEffectKind.REPLACE_WARGEAR,
                    wargear_id=key,
                    model_count=1,
                    wargear_count=1,
                    replaced_wargear_id=slot,
                ),
            ),
            selection_limit=DatasheetWargearSelectionLimit(
                selection_group_id=slot + ":replacement",
                models_per_increment=1,
                max_group_selections_per_increment=1,
                max_option_selections_per_increment=1,
            ),
        )
        for slot, key in ((MELTA, FIST), (LAUNCHER, FIST), (LAUNCHER, HAMMER), (LAUNCHER, SCOURGE))
    )
    return replace(sheet, wargear_options=(*sheet.wargear_options, *options)), tuple(gear)
