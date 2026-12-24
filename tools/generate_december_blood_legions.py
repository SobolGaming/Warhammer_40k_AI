"""Generate and verify an isolated December World Eaters component set.

Run python -m tools.generate_december_blood_legions --check or --write.
This offline projection has no roster, source-registration or gameplay authority.
"""

import argparse
import json
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import TypedDict, cast

from warhammer40k_core.core import model_geometry_catalog as geo
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.content_scope import CatalogContentScope
from warhammer40k_core.core.datasheet import (
    BaseSizeDefinition,
    BaseSizeKind,
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DamagedEffectDefinition,
    DamagedEffectKind,
    DamagedWeaponScope,
    DatasheetAbilityDescriptor,
    DatasheetDefinition,
    DatasheetDefinitionPayload,
    DatasheetKeywordSet,
    DatasheetWargearOption,
    DatasheetWargearOptionCondition,
    DatasheetWargearOptionEffect,
    ModelProfileDefinition,
    UnitCompositionDefinition,
    WargearOptionConditionKind,
    WargearOptionEffectKind,
)
from warhammer40k_core.core.wargear import Wargear, WargearPayload
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    RangeProfile,
    WeaponKeyword,
    WeaponProfile,
)
from warhammer40k_core.rules import catalog_generation_values as values
from warhammer40k_core.rules import core_deep_strike_successor as deep_strike
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceObservation,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.mfm_source import source_label_slug
from warhammer40k_core.rules.parsed_tokens import parse_normalized_tokens
from warhammer40k_core.rules.rule_compiler import compile_normalized_rule_text
from warhammer40k_core.rules.rule_ir import (
    RuleCondition,
    RuleConditionKind,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleIR,
    RuleParameter,
    RuleTargetKind,
    parameter_payload,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    core_abilities_2026_09,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_2026_12 as companion,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.text_normalization import normalize_rule_text

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "data/source_audits/world_eaters_2026_12"
OUTPUT = FOLDER / "blood-legions-catalog-v1008.json"
PAGES = "2b963dfd4d7e554fd911c3c5f38cb8c2b7e5b5d068b5059eb3a56faf21b12f22"
HEIGHTS = "2a69c56e1084b104d39f73e3a5a62e5e4949a239cb50ab25f71e376a617e5648"
PDF = "a71bb5889d3b254ce8e76aaee99f0a4fca9b1fe651d5fe8798ad505de135114c"
OWNER = "faction-app:blood-legions"
_COLLAR = ("000004108", "Collar of Khorne")
_HUNTERS = ("000004108", "Hunters from the Warp")
_LORD = ("000004105", "Daemon Lord of Khorne")
_COMPILED_CARDS = {
    _LORD: ("bloodthirster", "d3b2e7263ce6c637062c7976906b0fb6f52a513bb18fa8058855fa035e50e37a"),
    _COLLAR: (
        "flesh-hounds",
        "633fe03446772c0ebf159da87d2965f22289f22351845e956c37dacc212e2f7f",
    ),
    ("000004104", "Rage Embodied"): (
        "skarbrand",
        "b6e3b12da4e491ec3326ab6e35abbb6802bd56dd9da1732caa4a854d074532cd",
    ),
    ("000004104", "Murderlust"): (
        "skarbrand",
        "b6e3b12da4e491ec3326ab6e35abbb6802bd56dd9da1732caa4a854d074532cd",
    ),
    ("000004106", "Bane of Cowards"): (
        "bloodletters",
        "d040b7704e9a21facae113fc05f1c359eb2f99dcb77988b158ff74fc59334431",
    ),
    ("000004107", "Brass Stampede"): (
        "bloodcrushers",
        "108ca66c84bb4b3785f7c48f51abaac288aac5694e9bea5a3f42d6dfda8aa01c",
    ),
}
_STANDARDS = {
    (uid, name): _COMPILED_CARDS[uid, unit_ability]
    for uid, unit_ability in (
        ("000004106", "Bane of Cowards"),
        ("000004107", "Brass Stampede"),
    )
    for name in ("Daemonic Icon", "Instrument of Chaos")
}
_COMPILED_CARDS.update(_STANDARDS)
_COMPILED_CARDS[_HUNTERS] = _COMPILED_CARDS[_COLLAR]


# December Companion v1.4 p. 93. Never inherit the historical 52 mm minor axis.
@dataclass(frozen=True)
class Stock:
    uid: str
    slug: str
    length: float
    width: float | None = None

    def key(self, name: str) -> str:
        return f"{self.uid}:{source_label_slug(name.replace('\u2019', ''))}"

    def base(self) -> BaseSizeDefinition:
        if self.width is None:
            return BaseSizeDefinition(BaseSizeKind.CIRCULAR, diameter_mm=self.length)
        return BaseSizeDefinition(BaseSizeKind.OVAL, length_mm=self.length, width_mm=self.width)


STOCK = (
    Stock("000004104", "skarbrand", 100),
    Stock("000004105", "bloodthirster", 120, 92),
    Stock("000004106", "bloodletters", 32),
    Stock("000004107", "bloodcrushers", 90, 52.5),
    Stock("000004108", "flesh-hounds", 60, 35.5),
)


class CandidatePayload(TypedDict):
    schema: str
    audit_sha256: str
    heights_sha256: str
    companion_sha256: str
    permission: str
    pact: str
    sheets: list[DatasheetDefinitionPayload]
    gear: list[WargearPayload]
    geometry: list[geo.ModelGeometryCatalogRecordPayload]


@dataclass(frozen=True)
class Candidate:
    permission: str
    pact: str
    sheets: tuple[DatasheetDefinition, ...]
    gear: tuple[Wargear, ...]
    geometry: tuple[geo.ModelGeometryCatalogRecord, ...]


def _geometry(stock: Stock, profile: str, height: int) -> geo.ModelGeometryCatalogRecord:
    shape = geo.ModelFootprintKind(stock.base().kind.value)
    dims: tuple[tuple[str, float], ...] = (
        (("diameter", stock.length),)
        if stock.width is None
        else (("length", stock.length), ("width", stock.width))
    )
    base = geo.ModelGeometrySourceEvidence.from_source_dimensions(
        evidence_id=profile + ":base",
        evidence_kind=geo.GeometryEvidenceKind.OFFICIAL_BASE_SIZE,
        measurement_kind=geo.GeometryMeasurementKind.FOOTPRINT,
        source_id=f"{companion.SOURCE_PACKAGE_ID}:p93:{stock.slug}",
        source_units=geo.GeometrySourceUnits.MILLIMETERS,
        source_dimensions=dims,
        document_reference=f"Event Companion v1.4 p. 93 sha256:{PDF}",
        url="https://assets.warhammer-community.com/eng_09-12_warhammer40k_event_companion-nhuujbdwr1-bkjc4crzf4.pdf#page=93",
    )
    estimate = geo.ModelGeometrySourceEvidence.from_source_dimensions(
        evidence_id=profile + ":height",
        evidence_kind=geo.GeometryEvidenceKind.USER_SUPPLIED_ESTIMATE,
        measurement_kind=geo.GeometryMeasurementKind.HEIGHT,
        source_id=f"world-eaters:2026-12:height:blood-legions:{stock.slug}",
        source_units=geo.GeometrySourceUnits.MILLIMETERS,
        source_dimensions=(("height", height),),
        document_reference=(FOLDER / "geometry.json").relative_to(ROOT).as_posix(),
        reviewer_status=geo.GeometryReviewStatus.PROVISIONAL_ESTIMATE,
    )
    part = geo.ModelFootprintPartDefinition.from_evidence(
        part_id=profile + ":part", footprint_kind=shape, evidence=base
    )
    footprint = geo.ModelFootprintDefinition.single_part(
        footprint_id=profile + ":footprint", footprint_kind=shape, part=part
    )
    return geo.ModelGeometryCatalogRecord(
        profile + ":geometry",
        profile,
        geo.GeometryRulesFootprintPolicy.USE_FOOTPRINT,
        footprint,
        None,
        None,
        geo.ModelHeightDefinition.from_evidence(estimate),
        (base, estimate),
        (base.source_id, estimate.source_id),
    )


def _models(
    stock: Stock, card: FactionSourceObservation, sources: tuple[str, ...]
) -> tuple[tuple[ModelProfileDefinition, ...], tuple[UnitCompositionDefinition, ...]]:
    text = card.operative_text
    profiles: list[ModelProfileDefinition] = []
    rows: list[UnitCompositionDefinition] = []
    composition = text.split("\nUNIT COMPOSITION\n")[1].split("\n\n")[0].splitlines()
    size = (
        f"{stock.length:g}mm"
        if stock.width is None
        else f"{stock.length:g}x{stock.width:g}mm Oval Base"
    )
    stats = (
        Characteristic.MOVEMENT,
        Characteristic.TOUGHNESS,
        Characteristic.SAVE,
        Characteristic.WOUNDS,
        Characteristic.LEADERSHIP,
        Characteristic.OBJECTIVE_CONTROL,
    )
    for role, line in zip(card.geometry, composition, strict=True):
        count, name = line.split(" ", 1)
        low, _, high = count.partition("-")
        if (
            role.base_statement is None
            or role.base_statement != f"{role.model_role} {size}"
            or name.removesuffix(" \u2013 EPIC HERO")
            not in (role.model_role, role.model_role + "s")
        ):
            raise ValueError(f"Review stock identity for {stock.uid}.")
        block = text.split(role.base_statement + "\n\nInvulnerable save: ")[1].splitlines()
        pid = stock.key(role.model_role)
        characteristics = tuple(
            CharacteristicValue.from_raw(k, int(token.rstrip('"+')))
            for k, token in zip(stats, block[2:8], strict=True)
        )
        profiles.append(
            ModelProfileDefinition(
                pid,
                role.model_role,
                (
                    *characteristics,
                    CharacteristicValue.from_raw(
                        Characteristic.INVULNERABLE_SAVE, int(block[0].removesuffix("+"))
                    ),
                    CharacteristicValue.source_dash(Characteristic.WEAPON_SKILL),
                    CharacteristicValue.source_dash(Characteristic.BALLISTIC_SKILL),
                ),
                stock.base(),
                sources,
                requires_geometry_record=True,
            )
        )
        rows.append(UnitCompositionDefinition(pid, int(low), int(high or low)))
    return tuple(profiles), tuple(rows)


def _weapons(stock: Stock, text: str, sources: tuple[str, ...]) -> tuple[Wargear, ...]:
    # Exact v1008 columns. Both profiles of a mode weapon share one equipment ID.
    ranged, melee = text.split("\nMELEE WEAPONS\nA\nWS\nS\nAP\nD\n")
    ranged = ranged.partition("\nRANGED WEAPONS\nRNG\nA\nBS\nS\nAP\nD\n")[2]
    melee = melee.split("\nKEYWORDS\n")[0]
    keywords = {kw.value.upper(): kw for kw in WeaponKeyword}
    groups: dict[str, list[WeaponProfile]] = {}
    for distance, table in ((True, ranged), (False, melee)):
        lines = table.splitlines()
        while lines:
            name, _, mode = lines.pop(0).removeprefix("➤ ").partition(" (")
            mode = mode.removesuffix(")")
            tags: list[WeaponKeyword] = []
            while lines[0] in keywords:
                tags.append(keywords[lines.pop(0)])
            reach = (
                RangeProfile.distance(int(lines.pop(0).removesuffix('"')))
                if distance
                else RangeProfile.melee()
            )
            attacks, skill, strength, ap, damage = lines[:5]
            del lines[:5]
            groups.setdefault(name, []).append(
                WeaponProfile(
                    stock.key(name) + ":" + (mode or "standard"),
                    f"{name} - {mode}" if mode else name,
                    reach,
                    values.attack_profile_from_raw_text(attacks),
                    values.characteristic_value_from_raw_text(
                        characteristic=Characteristic.BALLISTIC_SKILL
                        if distance
                        else Characteristic.WEAPON_SKILL,
                        raw_text=skill.removesuffix("+"),
                        source_id=sources[0],
                    ),
                    CharacteristicValue.from_raw(Characteristic.STRENGTH, int(strength)),
                    CharacteristicValue.from_raw(Characteristic.ARMOR_PENETRATION, int(ap)),
                    values.damage_profile_from_raw_text(damage),
                    tuple(tags),
                    abilities=(AbilityDescriptor.devastating_wounds(),)
                    if WeaponKeyword.DEVASTATING_WOUNDS in tags
                    else (),
                    source_ids=sources,
                )
            )
    return tuple(
        Wargear(stock.key(name), name, tuple(profiles), sources)
        for name, profiles in groups.items()
    )


def _options(
    stock: Stock, models: tuple[ModelProfileDefinition, ...], sources: tuple[str, ...]
) -> tuple[DatasheetWargearOption, ...]:
    fixed = {
        "skarbrand": ("bellow-of-endless-fury", "slaughter-and-carnage"),
        "bloodthirster": ("hellfire-breath", "great-axe-of-khorne"),
        "bloodletters": ("hellblade",),
        "bloodcrushers": ("hellblade", "juggernauts-bladed-horn"),
        "flesh-hounds": ("gore-drenched-fangs", "collar-of-khorne"),
    }
    options: list[DatasheetWargearOption] = []
    for model in models:
        defaults = fixed[stock.slug]
        if model.model_profile_id == stock.key("gore-hound"):
            defaults = (*defaults, "burning-roar")
        for item in defaults:
            ids = (stock.key(item),)
            options.append(
                DatasheetWargearOption(
                    model.model_profile_id + ":default:" + item,
                    model.model_profile_id,
                    ids,
                    ids,
                    1,
                    1,
                    sources,
                )
            )
    if stock.slug not in ("bloodthirster", "bloodletters", "bloodcrushers"):
        return tuple(options)
    axe = stock.slug == "bloodthirster"
    # Only the regular role can take an icon/instrument. Both swaps consume the great axe.
    pair = ("bloodflail", "lash-of-khorne") if axe else ("daemonic-icon", "instrument-of-chaos")
    for current, other in (pair, pair[::-1]):
        items: tuple[str, ...] = (stock.key(current),)
        effects: tuple[DatasheetWargearOptionEffect, ...] = (
            DatasheetWargearOptionEffect(WargearOptionEffectKind.ADD_WARGEAR, items[0], 1, 1),
        )
        if axe:
            items = (stock.key("axe-of-khorne"), *items)
            effects = (
                DatasheetWargearOptionEffect(
                    WargearOptionEffectKind.REPLACE_WARGEAR,
                    items[0],
                    1,
                    1,
                    stock.key("great-axe-of-khorne"),
                ),
                *effects,
            )
        condition = DatasheetWargearOptionCondition(
            WargearOptionConditionKind.MODEL_NOT_EQUIPPED_WITH, (stock.key(other),)
        )
        options.append(
            DatasheetWargearOption(
                stock.key(current) + ":option",
                models[-1].model_profile_id,
                (),
                items,
                0,
                len(items),
                sources,
                (condition,),
                effects,
            )
        )
    return tuple(options)


def _daemon_lord_aura(rule: RuleIR) -> RuleIR:
    # Pin the full source and compiler output. The parser retains “melee” only
    # in the trigger span. Project it into the existing melee attack aura.
    if rule.ir_hash() != "b885181f51abb7e3795a3600c71410e3fcbca71479e543e79d97499d68f9e9a3":
        raise ValueError("Review Blood Legions Daemon Lord of Khorne before projection.")
    (clause,) = rule.clauses
    (effect,) = clause.effects
    if clause.target is None:
        raise ValueError("Missing Blood Legions aura target.")
    return replace(
        rule,
        clauses=(
            replace(
                clause,
                trigger=None,
                conditions=(
                    RuleCondition(
                        RuleConditionKind.TARGET_CONSTRAINT,
                        clause.source_span,
                        (
                            RuleParameter("excluded_target_keywords", ()),
                            RuleParameter("target_below_half_strength", False),
                        ),
                    ),
                ),
                target=replace(
                    clause.target,
                    kind=RuleTargetKind.AURA_UNITS,
                    parameters=(
                        RuleParameter("allegiance", "friendly"),
                        RuleParameter("range_inches", 6),
                        RuleParameter("required_faction_keyword", "BLOOD LEGIONS"),
                    ),
                ),
                effects=(
                    replace(
                        effect,
                        parameters=(*effect.parameters, RuleParameter("attack_kind", "melee")),
                    ),
                ),
            ),
        ),
    )


def _rage_embodied_aura(rule: RuleIR) -> RuleIR:
    # The historical compiler retains all the text but labels this as a contextual
    # characteristic modifier, not a continuous model-anchored Aura.
    (clause,) = rule.clauses
    keyword, distance = clause.conditions
    target = clause.target
    if (
        not rule.normalized_text.startswith("While a friendly BLOOD LEGIONS unit is within ")
        or target is None
        or target.kind is not RuleTargetKind.FRIENDLY_UNIT
        or keyword.kind is not RuleConditionKind.KEYWORD_GATE
        or parameter_payload(keyword.parameters) != {"required_keyword": "BLOOD_LEGIONS"}
        or distance.kind is not RuleConditionKind.DISTANCE_PREDICATE
        or parameter_payload(distance.parameters)
        != {
            "distance_inches": 6.0,
            "negated": False,
            "object_kind": "model",
            "object_reference": "this",
            "predicate": "within",
            "qualifier": None,
            "range_kind": "numeric_range",
        }
    ):
        raise ValueError("Review Blood Legions Rage Embodied in the pinned December source.")
    return replace(
        rule,
        clauses=(
            replace(
                clause,
                clause_id=f"{rule.source_id}:rage-embodied:aura",
                template_id="phase17p:unconditional-blood-legions-melee-attacks-aura",
                conditions=(
                    RuleCondition(RuleConditionKind.AURA, target.source_span),
                    replace(
                        distance,
                        parameters=(
                            RuleParameter("distance_inches", 6),
                            RuleParameter("object_kind", "unit"),
                            RuleParameter("object_reference", "this_model"),
                            RuleParameter("predicate", "within"),
                        ),
                    ),
                    keyword,
                ),
                target=replace(
                    target,
                    kind=RuleTargetKind.AURA_UNITS,
                    parameters=(
                        RuleParameter("allegiance", "friendly"),
                        RuleParameter("include_source_unit", True),
                    ),
                ),
                duration=RuleDuration(RuleDurationKind.WHILE_CONDITION_TRUE, target.source_span),
            ),
        ),
    )


def _abilities(
    stock: Stock, card: FactionSourceObservation, pact: FactionSourceObservation
) -> tuple[DatasheetAbilityDescriptor, ...]:
    text = card.operative_text
    core = text.split("\nCORE ABILITIES\n")[1].split("\nFACTION ABILITIES\nPACT OF BLOOD\n")[0]
    grants = [
        DatasheetAbilityDescriptor(
            deep_strike.ABILITY_ID,
            "Deep Strike",
            deep_strike.SOURCE_ID,
            CatalogAbilitySupport.DESCRIPTOR_ONLY,
            CatalogAbilitySourceKind.CORE,
            deep_strike.CURRENT_TEXT,
        )
    ]
    if core == "DEADLY DEMISE D6\nDEEP STRIKE":
        demise = core_abilities_2026_09.source_rule_record()
        grants.append(
            DatasheetAbilityDescriptor(
                "000008339",
                "Deadly Demise",
                demise.source_id,
                CatalogAbilitySupport.DESCRIPTOR_ONLY,
                CatalogAbilitySourceKind.CORE,
                demise.source_text,
                parameter_tokens=("D6",),
            )
        )
    elif core != "DEEP STRIKE":
        raise ValueError("Review the December core grants.")
    grants.append(
        DatasheetAbilityDescriptor(
            "blood-legions:pact-of-blood",
            "Pact of Blood",
            pact.source_id,
            CatalogAbilitySupport.DESCRIPTOR_ONLY,
            CatalogAbilitySourceKind.FACTION,
            pact.operative_text.split("\n\n")[1],
        )
    )
    for kind, block in (
        (
            CatalogAbilitySourceKind.DATASHEET,
            text.split("\nUNIT ABILITIES\n")[1].split("\n\nDAMAGED:")[0],
        ),
        (
            CatalogAbilitySourceKind.WARGEAR,
            text.partition("\nWARGEAR\n")[2].split("\n\nCORE ABILITIES")[0],
        ),
    ):
        if block:
            parts = block.strip().split("\n\n")
            for name, body in zip(parts[::2], parts[1::2], strict=True):
                payload: CatalogJsonObject | None = None
                source_id = card.source_id
                pin = _COMPILED_CARDS.get((stock.uid, name))
                if pin is not None:
                    slug, capture = pin
                    collar = (stock.uid, name) == _COLLAR
                    standard = (stock.uid, name) in _STANDARDS
                    expected = (
                        CatalogAbilitySourceKind.WARGEAR
                        if collar or standard
                        else CatalogAbilitySourceKind.DATASHEET
                    )
                    if (
                        kind is not expected
                        or card.source_id != f"{OWNER}:datasheet:{slug}"
                        or card.capture_sha256 != capture
                    ):
                        raise ValueError(f"Review the Blood Legions {name} source.")
                    # Preserve the printed hyphen and possessive apostrophe in the
                    # descriptor. Normalize only the text supplied to the compiler.
                    bane = (stock.uid, name) == ("000004106", "Bane of Cowards")
                    hunters = (stock.uid, name) == _HUNTERS
                    # Reserve entry requires one authoritative ability per source.
                    # Keep the shared page pin and qualify this grant by its stable ID.
                    if hunters:
                        source_id = f"{card.source_id}:{stock.key(name)}"
                    normalized = normalize_rule_text(body) if bane or standard or hunters else body
                    rule = compile_normalized_rule_text(
                        source_id=source_id,
                        normalized_text=normalized,
                        parsed_tokens=parse_normalized_tokens(normalized),
                        source_keyword_sequence_parts=("BLOOD LEGIONS",),
                    )
                    if (
                        rule.diagnostics
                        or len(rule.clauses) != (2 if bane else 1)
                        or not all(clause.is_supported for clause in rule.clauses)
                    ):
                        raise ValueError(f"Review the compiled {name} clause.")
                    # Pin the optional opponent turn-end transfer and negated engagement gate.
                    if hunters and rule.ir_hash() != (
                        "d20413b27eaba4dd814fb6bd244d18a51e9301bc12c520978a3002b9bb08ca7b"
                    ):
                        raise ValueError("Review the pinned Hunters from the Warp clause.")
                    if collar:
                        _validate_collar(rule)
                    if (stock.uid, name) == _LORD:
                        rule = _daemon_lord_aura(rule)
                    if name == "Rage Embodied":
                        rule = _rage_embodied_aura(rule)
                    payload = cast(CatalogJsonObject, rule.to_payload())
                grants.append(
                    DatasheetAbilityDescriptor(
                        stock.key(name),
                        name,
                        source_id,
                        CatalogAbilitySupport.GENERIC_RULE_IR
                        if payload is not None
                        else CatalogAbilitySupport.UNSUPPORTED,
                        kind,
                        body,
                        rule_ir_payload=payload,
                        source_wargear_id=stock.key(name)
                        if kind is CatalogAbilitySourceKind.WARGEAR
                        else None,
                    )
                )
    return tuple(grants)


def _validate_collar(rule: RuleIR) -> None:
    (clause,) = rule.clauses
    (effect,) = clause.effects
    if (
        clause.trigger is not None
        or clause.conditions
        or clause.duration is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or effect.kind is not RuleEffectKind.GRANT_ABILITY
        or parameter_payload(effect.parameters)
        != {"ability": "Feel No Pain", "attack_condition": "psychic_attack", "threshold": 3}
    ):
        raise ValueError("Review the Blood Legions bearer-only Psychic defence.")


def _damaged(stock: Stock, source: str) -> tuple[DamagedEffectDefinition, ...]:
    if stock.slug == "skarbrand":
        return (
            DamagedEffectDefinition(
                stock.key("damaged"),
                stock.key(stock.slug),
                1,
                7,
                DamagedEffectKind.WEAPON_ATTACKS_MODIFIER,
                source,
                2,
                DamagedWeaponScope.NAMED,
                ("Slaughter and Carnage - strike", "Slaughter and Carnage - sweep"),
            ),
        )
    if stock.slug == "bloodthirster":
        return (
            DamagedEffectDefinition(
                stock.key("damaged"),
                stock.key(stock.slug),
                1,
                6,
                DamagedEffectKind.HIT_ROLL_MODIFIER,
                source,
                -1,
            ),
        )
    return ()


def _capture(page: FactionSourceObservation) -> str:
    return "v1008:sha256:" + page.capture_sha256


def _project() -> CandidatePayload:
    raw = (FOLDER / "blood-legions-v1008.json").read_bytes()
    estimates = (FOLDER / "geometry.json").read_bytes()
    if (sha256(raw).hexdigest(), sha256(estimates).hexdigest(), companion.PDF) != (
        PAGES,
        HEIGHTS,
        PDF,
    ):
        raise ValueError("Review the changed Blood Legions evidence.")
    audit = validate_faction_source_audit_bytes(raw)
    pages = {page.source_id: page for page in audit.observations}
    pact = pages[OWNER + ":army-rules"]
    permission = pages[OWNER + ":detachment:khorne-daemonkin"]
    mfm = prices.source_package()
    if audit.app_version != "1008" or mfm.source_version != "v1.7":
        raise ValueError("Expected the December source versions.")
    faction = mfm.faction_by_id("world-eaters")
    result = CandidatePayload(
        schema="world-eaters-blood-legions-review-v1",
        audit_sha256=PAGES,
        heights_sha256=HEIGHTS,
        companion_sha256=PDF,
        permission=_capture(permission),
        pact=_capture(pact),
        sheets=[],
        gear=[],
        geometry=[],
    )
    heights = json.loads(estimates)["blood_legions"]
    for stock in STOCK:
        card = pages[OWNER + ":datasheet:" + stock.slug]
        price = faction.unit_by_record_id("blood-legions-" + stock.slug)
        text = card.operative_text
        if (
            price.raw_name != card.captured_text.splitlines()[3].upper()
            or heights[stock.slug]["geometry_owner"] != "chaos-daemons"
        ):
            raise ValueError(f"Review the physical unit and points record for {stock.uid}.")
        sources = (card.source_id, _capture(card), price.source_id)
        models, composition = _models(stock, card, sources)
        abilities = _abilities(stock, card, pact)
        gear = _weapons(stock, text, sources)
        extras = tuple(
            Wargear(a.source_wargear_id, a.name, source_ids=sources)
            for a in abilities
            if a.source_wargear_id
        )
        keywords = tuple(text.split("\nKEYWORDS\n")[1].split("\nCOSTS\n")[0].splitlines())
        sheet = DatasheetDefinition(
            stock.uid,
            card.captured_text.splitlines()[3],
            CatalogContentScope.MATCHED_PLAY,
            DatasheetKeywordSet(keywords, ("BLOOD LEGIONS",)),
            models,
            composition,
            max_unit_models=sum(c.max_models for c in composition),
            wargear_options=_options(stock, models, sources),
            abilities=abilities,
            damaged_effects=_damaged(stock, card.source_id),
            source_ids=sources,
        )
        result["sheets"].append(sheet.to_payload())
        result["gear"].extend(w.to_payload() for w in (*gear, *extras))
        for role in models:
            record = _geometry(
                stock, role.model_profile_id, heights[stock.slug]["supplied_height_mm"]
            )
            result["geometry"].append(record.to_payload())
    return result


def _encode(payload: CandidatePayload) -> bytes:
    return (
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    ).encode()


def load_candidate() -> Candidate:
    """Require byte-exact reconstruction before deserializing any staged components."""
    raw = OUTPUT.read_bytes()
    if raw != _encode(_project()):
        raise ValueError("Blood Legions review components differ from the pinned projection.")
    payload: CandidatePayload = json.loads(raw)
    return Candidate(
        payload["permission"],
        payload["pact"],
        tuple(DatasheetDefinition.from_payload(s) for s in payload["sheets"]),
        tuple(Wargear.from_payload(w) for w in payload["gear"]),
        tuple(geo.ModelGeometryCatalogRecord.from_payload(g) for g in payload["geometry"]),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    if parser.parse_args().write:
        OUTPUT.write_bytes(_encode(_project()))
    load_candidate()
    print(sha256(OUTPUT.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
