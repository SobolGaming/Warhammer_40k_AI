"""v1008 Harlequin datasheets used to field Twilight Flickers.

Pages read 18 December 2026, when 40k.app latest was v1008:

- https://www.40k.app/1008/factions/harlequins/units/troupe
- https://www.40k.app/1008/factions/harlequins/units/starweaver

Default weapons only. The size-gated pistol swaps are not selectable here.
The Starweaver page equips two shuriken cannons, each with Lethal Hits.
Geometry uses the owner measurements: Troupe models 42 mm tall on 25 mm
bases, Starweaver 70 mm from the flying base to the canopy on a 65 mm
nominal outer diameter.
"""

from dataclasses import replace

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.content_scope import CatalogContentScope
from warhammer40k_core.core.datasheet import (
    BaseSizeDefinition,
    DatasheetDefinition,
    DatasheetKeywordSet,
    DatasheetWargearOption,
    ModelProfileDefinition,
    UnitCompositionDefinition,
)
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryCoordinateFrame,
    GeometryEvidenceKind,
    GeometryMeasurementKind,
    GeometryOrigin,
    GeometryReviewStatus,
    GeometryRulesFootprintPolicy,
    GeometrySourceUnits,
    ModelFootprintDefinition,
    ModelFootprintKind,
    ModelFootprintPartDefinition,
    ModelGeometryCatalogRecord,
    ModelGeometrySourceEvidence,
    ModelHeightDefinition,
)
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    AttackProfile,
    DamageProfile,
    RangeProfile,
    WeaponKeyword,
    WeaponProfile,
)

TROUPE = "000002536"
STARWEAVER = "000002541"
TROUPE_URL = "https://www.40k.app/1008/factions/harlequins/units/troupe"
STARWEAVER_URL = "https://www.40k.app/1008/factions/harlequins/units/starweaver"
LEAD = f"{TROUPE}:lead-player"
PLAYER = f"{TROUPE}:player"
HULL = f"{STARWEAVER}:starweaver"
PISTOL = f"{TROUPE}:shuriken-pistol"
BLADE = f"{TROUPE}:harlequins-blade"
CANNON = f"{STARWEAVER}:shuriken-cannon"
CLOSE = f"{STARWEAVER}:close-combat-weapon"


def wargear() -> tuple[Wargear, ...]:
    return (
        _ranged(
            PISTOL,
            "Shuriken pistol",
            12,
            1,
            3,
            4,
            -1,
            1,
            (WeaponKeyword.ASSAULT, WeaponKeyword.PISTOL),
        ),
        _melee(BLADE, "Harlequin's blade", 5, 3, 3, -1, 1, (WeaponKeyword.DEVASTATING_WOUNDS,)),
        _ranged(
            CANNON,
            "Shuriken cannon",
            24,
            3,
            3,
            6,
            -1,
            2,
            (WeaponKeyword.LETHAL_HITS,),
        ),
        _melee(CLOSE, "Close combat weapon", 4, 3, 3, 0, 1, ()),
    )


def troupe_sheet() -> DatasheetDefinition:
    return DatasheetDefinition(
        datasheet_id=TROUPE,
        name="Troupe",
        content_scope=CatalogContentScope.MATCHED_PLAY,
        keywords=DatasheetKeywordSet(
            keywords=("AELDARI", "GRENADES", "INFANTRY", "TROUPE"),
            faction_keywords=("HARLEQUINS",),
        ),
        model_profiles=(
            _profile(LEAD, "Lead Player", 25.0, TROUPE_URL),
            _profile(PLAYER, "Player", 25.0, TROUPE_URL),
        ),
        composition=(
            UnitCompositionDefinition(model_profile_id=LEAD, min_models=1, max_models=1),
            UnitCompositionDefinition(model_profile_id=PLAYER, min_models=4, max_models=11),
        ),
        wargear_options=tuple(
            _equipped(TROUPE, profile, weapon)
            for profile in (LEAD, PLAYER)
            for weapon in (PISTOL, BLADE)
        ),
        source_ids=(TROUPE_URL,),
    )


def starweaver_sheet() -> DatasheetDefinition:
    return DatasheetDefinition(
        datasheet_id=STARWEAVER,
        name="Starweaver",
        content_scope=CatalogContentScope.MATCHED_PLAY,
        keywords=DatasheetKeywordSet(
            keywords=(
                "AELDARI",
                "DEDICATED TRANSPORT",
                "FLY",
                "FRAME",
                "SMOKE",
                "STARWEAVER",
                "TRANSPORT",
                "VEHICLE",
            ),
            faction_keywords=("HARLEQUINS",),
        ),
        model_profiles=(
            _profile(
                HULL,
                "Starweaver",
                65.0,
                STARWEAVER_URL,
                toughness=6,
                save=4,
                wounds=6,
                objective_control=2,
                movement=14,
            ),
        ),
        composition=(UnitCompositionDefinition(model_profile_id=HULL, min_models=1, max_models=1),),
        wargear_options=(
            _equipped(STARWEAVER, HULL, CANNON, copy=1),
            _equipped(STARWEAVER, HULL, CANNON, copy=2),
            _equipped(STARWEAVER, HULL, CLOSE),
        ),
        source_ids=(STARWEAVER_URL,),
    )


def geometries() -> tuple[ModelGeometryCatalogRecord, ...]:
    return (
        _geometry(LEAD, 25.0, 42.0, "troupe-lead", TROUPE_URL, official_base=True),
        _geometry(PLAYER, 25.0, 42.0, "troupe-player", TROUPE_URL, official_base=True),
        _geometry(HULL, 65.0, 70.0, "starweaver", STARWEAVER_URL, official_base=False),
    )


def install(catalog: ArmyCatalog) -> ArmyCatalog:
    gear = wargear()
    known = {item.wargear_id for item in catalog.wargear}
    factions = tuple(
        replace(
            faction,
            faction_keywords=tuple(dict.fromkeys((*faction.faction_keywords, "HARLEQUINS"))),
        )
        if faction.faction_id == "aeldari"
        else faction
        for faction in catalog.factions
    )
    return replace(
        catalog,
        datasheets=(*catalog.datasheets, troupe_sheet(), starweaver_sheet()),
        wargear=(*catalog.wargear, *(item for item in gear if item.wargear_id not in known)),
        factions=factions,
    )


def _profile(
    profile_id: str,
    name: str,
    base_mm: float,
    source: str,
    *,
    toughness: int = 3,
    save: int = 6,
    wounds: int = 1,
    objective_control: int = 1,
    movement: int = 8,
) -> ModelProfileDefinition:
    return ModelProfileDefinition(
        model_profile_id=profile_id,
        name=name,
        characteristics=(
            CharacteristicValue.from_raw(Characteristic.BALLISTIC_SKILL, 3),
            CharacteristicValue.from_raw(Characteristic.INVULNERABLE_SAVE, 4),
            CharacteristicValue.from_raw(Characteristic.LEADERSHIP, 6),
            CharacteristicValue.from_raw(Characteristic.MOVEMENT, movement),
            CharacteristicValue.from_raw(Characteristic.OBJECTIVE_CONTROL, objective_control),
            CharacteristicValue.from_raw(Characteristic.SAVE, save),
            CharacteristicValue.from_raw(Characteristic.TOUGHNESS, toughness),
            CharacteristicValue.from_raw(Characteristic.WEAPON_SKILL, 3),
            CharacteristicValue.from_raw(Characteristic.WOUNDS, wounds),
        ),
        base_size=BaseSizeDefinition.circular(base_mm),
        source_ids=(source,),
    )


def _geometry(
    profile_id: str,
    diameter_mm: float,
    height_mm: float,
    stem: str,
    page: str,
    *,
    official_base: bool,
) -> ModelGeometryCatalogRecord:
    footprint = _evidence(
        f"{stem}-base",
        GeometryMeasurementKind.FOOTPRINT,
        (("diameter", diameter_mm),),
        GeometryEvidenceKind.OFFICIAL_BASE_SIZE
        if official_base
        else GeometryEvidenceKind.MANUAL_MEASUREMENT,
        page,
    )
    height = _evidence(
        f"{stem}-height",
        GeometryMeasurementKind.HEIGHT,
        (("height", height_mm),),
        GeometryEvidenceKind.MANUAL_MEASUREMENT,
        page,
    )
    part = ModelFootprintPartDefinition.from_evidence(
        part_id=f"{stem}-part",
        footprint_kind=ModelFootprintKind.CIRCULAR,
        evidence=footprint,
    )
    return ModelGeometryCatalogRecord(
        model_geometry_id=f"v1008:{stem}",
        model_profile_id=profile_id,
        rules_footprint_policy=GeometryRulesFootprintPolicy.USE_FOOTPRINT,
        footprint=ModelFootprintDefinition.single_part(
            footprint_id=f"{stem}-footprint",
            footprint_kind=ModelFootprintKind.CIRCULAR,
            part=part,
        ),
        support_base=None,
        z_offset=None,
        height=ModelHeightDefinition.from_evidence(height),
        evidence=(footprint, height),
        source_ids=(page,),
    )


def _evidence(
    evidence_id: str,
    kind: GeometryMeasurementKind,
    dimensions: tuple[tuple[str, float], ...],
    evidence_kind: GeometryEvidenceKind,
    page: str,
) -> ModelGeometrySourceEvidence:
    return ModelGeometrySourceEvidence.from_source_dimensions(
        evidence_id=f"v1008:{evidence_id}",
        evidence_kind=evidence_kind,
        measurement_kind=kind,
        source_id=f"v1008:{evidence_id}",
        source_units=GeometrySourceUnits.MILLIMETERS,
        source_dimensions=dimensions,
        coordinate_frame=GeometryCoordinateFrame.MODEL_CENTERED_Z_UP,
        origin=GeometryOrigin.FOOTPRINT_CENTER_TABLE_SURFACE,
        document_reference=page,
        reviewer_status=(
            GeometryReviewStatus.ACCEPTED
            if evidence_kind is GeometryEvidenceKind.OFFICIAL_BASE_SIZE
            else GeometryReviewStatus.PROVISIONAL_ESTIMATE
        ),
    )


def _equipped(
    datasheet_id: str, profile_id: str, wargear_id: str, *, copy: int | None = None
) -> DatasheetWargearOption:
    copy_suffix = "" if copy is None else f":{copy}"
    return DatasheetWargearOption(
        option_id=f"{datasheet_id}:{profile_id}:{wargear_id}{copy_suffix}",
        model_profile_id=profile_id,
        default_wargear_ids=(wargear_id,),
        allowed_wargear_ids=(wargear_id,),
        min_selections=1,
        max_selections=1,
        source_ids=(TROUPE_URL if datasheet_id == TROUPE else STARWEAVER_URL,),
    )


def _ranged(
    wargear_id: str,
    name: str,
    range_inches: int,
    attacks: int,
    skill: int,
    strength: int,
    penetration: int,
    damage: int,
    keywords: tuple[WeaponKeyword, ...],
) -> Wargear:
    return Wargear(
        wargear_id=wargear_id,
        name=name,
        weapon_profiles=(
            WeaponProfile(
                profile_id=f"{wargear_id}:standard",
                name=name,
                range_profile=RangeProfile.distance(range_inches),
                attack_profile=AttackProfile.fixed(attacks),
                skill=CharacteristicValue.from_raw(Characteristic.BALLISTIC_SKILL, skill),
                strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, strength),
                armor_penetration=CharacteristicValue.from_raw(
                    Characteristic.ARMOR_PENETRATION, penetration
                ),
                damage_profile=DamageProfile.fixed(damage),
                keywords=keywords,
                abilities=(
                    (AbilityDescriptor.lethal_hits(),)
                    if WeaponKeyword.LETHAL_HITS in keywords
                    else ()
                ),
            ),
        ),
        source_ids=(TROUPE_URL if wargear_id.startswith(TROUPE) else STARWEAVER_URL,),
    )


def _melee(
    wargear_id: str,
    name: str,
    attacks: int,
    skill: int,
    strength: int,
    penetration: int,
    damage: int,
    keywords: tuple[WeaponKeyword, ...],
) -> Wargear:
    return Wargear(
        wargear_id=wargear_id,
        name=name,
        weapon_profiles=(
            WeaponProfile(
                profile_id=f"{wargear_id}:standard",
                name=name,
                range_profile=RangeProfile.melee(),
                attack_profile=AttackProfile.fixed(attacks),
                skill=CharacteristicValue.from_raw(Characteristic.WEAPON_SKILL, skill),
                strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, strength),
                armor_penetration=CharacteristicValue.from_raw(
                    Characteristic.ARMOR_PENETRATION, penetration
                ),
                damage_profile=DamageProfile.fixed(damage),
                keywords=keywords,
                abilities=(
                    (AbilityDescriptor.devastating_wounds(),)
                    if WeaponKeyword.DEVASTATING_WOUNDS in keywords
                    else ()
                ),
            ),
        ),
        source_ids=(TROUPE_URL if wargear_id.startswith(TROUPE) else STARWEAVER_URL,),
    )
