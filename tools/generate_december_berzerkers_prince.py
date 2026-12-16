"""Rebuild the Princes, Lord on Juggernaut and Defiler in the December Berzerkers catalog.

Run python -m tools.generate_december_berzerkers_prince --check or pass
--output PATH and review the printed SHA-256 before updating the roster pin.
"""

import argparse
import json
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import cast

from tools.generate_berzerkers_development_catalog import (
    GEOMETRY_PATH,
    INTAKE_ID,
    INTAKE_VERSION,
    retained_source_rows,
)
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogJsonObject,
    DamagedEffectDefinition,
    DamagedEffectKind,
    DatasheetAbilityDescriptor,
    DatasheetDefinition,
)
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
    ModelGeometryCatalogRecord,
)
from warhammer40k_core.engine.army_points import catalog_with_mfm_attachment_allowances
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules import core_deep_strike_successor
from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_report
from warhammer40k_core.rules.objective_terminology import ObjectiveRuleScope
from warhammer40k_core.rules.rule_compiler import compile_rule_source_text
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.source_data import RuleSourceText
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    core_abilities,
    core_abilities_2026_09,
    datasheet_keyword_lexicon_2026_06_14,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_2026_12 as companion,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)
from warhammer40k_core.rules.wahapedia_bridge import build_wahapedia_canonical_bridge_artifacts
from warhammer40k_core.rules.wahapedia_bridge_defaults import ModelHeightOverride
from warhammer40k_core.rules.wahapedia_bridge_rows import SelectedSourceRows

ROOT = Path(__file__).resolve().parents[1]
ROSTER = (
    ROOT
    / "src/warhammer40k_core/rules/source_packages"
    / "warhammer_40000_11th/december_2026/berzerkers.json"
)
HEIGHTS = Path("data/source_audits/world_eaters_2026_12/geometry.json")
FOOT = december.WORLD_EATERS_FOOT_PRINCE_ID
WINGS = december.WORLD_EATERS_WINGED_PRINCE_ID
LORD = "000002625"
DEFILER = december.WORLD_EATERS_DEFILER_ID
ARMY = "faction-app:world-eaters:army-rules"


@dataclass(frozen=True)
class Card:
    uid: str
    slug: str
    points: int
    height_mm: int
    capture: str
    subsequent_points: tuple[int, ...] = ()

    @property
    def profile(self) -> str:
        return f"{self.uid}:{self.slug}"

    @property
    def page(self) -> str:
        return "faction-app:world-eaters:datasheet:" + self.slug


CARDS = (
    Card(
        DEFILER,
        "defiler",
        270,
        120,
        "cab32b6fb8943b45de92d7988fc9dbe02b632939237d57d5f3840e4995d91b44",
        (310,),
    ),
    Card(
        FOOT,
        "daemon-prince-of-khorne",
        180,
        80,
        "bfd3de56ca6f6710963a5c119669267e674800a866ac3a761598f64ee007d94d",
    ),
    Card(
        LORD,
        "lord-on-juggernaut",
        105,
        85,
        "33370c7b6c5f04c0c6bf6d4e424ba97ac259dd4d65e6e4b75d28a841736f0d26",
    ),
    Card(
        WINGS,
        "daemon-prince-of-khorne-with-wings",
        170,
        127,
        "9b2c8c8730a73badd0079dc31c055399072fa28ab9b9577b2233aea4a021a843",
    ),
)


def _sculpts() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...], frozenset[str]]:
    pages = {p.source_id: p for p in prices.source_audit().observations}
    estimates = json.loads((ROOT / HEIGHTS).read_bytes())
    if (estimates["reviewer_status"], estimates["evidence_kind"]) != (
        "provisional_estimate",
        "user_supplied_estimate",
    ):
        raise ValueError("Expected provisional owner heights.")
    roster = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    units: list[PlayerArmyListUnit] = []
    for card in CARDS:
        page = pages[card.page]
        if page.app_version != "1008" or page.capture_sha256 != card.capture:
            raise ValueError(f"Review the changed December card for {card.uid}.")
        row = estimates["profiles"][card.profile]
        if (row["unit_id"], row["height_mm"]) != (card.slug, card.height_mm):
            raise ValueError(f"Unexpected stock geometry for {card.uid}.")
        if card.uid == DEFILER and (
            row["base_document_sha256"] != companion.PDF
            or row["base_page"] != 93
            or row["diameter_mm"] != 160
            or tuple(item.base_statement for item in page.geometry) != ("Defiler 160mm",)
        ):
            raise ValueError("Review the December Defiler base evidence.")
        units.append(
            PlayerArmyListUnit(
                selection=UnitMusterSelection(
                    card.slug, card.uid, (ModelProfileSelection(card.profile, 1),)
                ),
                declared_points=card.points,
            )
        )
    rows = retained_source_rows(
        replace(
            roster,
            units=tuple(units),
            declared_total_points=sum(c.points for c in CARDS),
            attachment_declarations=(),
            dedicated_transport_manifests=(),
            warlord_selection=None,
        )
    )
    # The retained projection closes over the Lord's bodyguards. Supply their own
    # heights to the bridge, but never regenerate their live sheets or geometry.
    overrides = [
        ModelHeightOverride(
            datasheet_id=profile.split(":")[0],
            model_name=profile.split(":")[1].replace("-", " "),
            height=row["height_mm"],
            height_units=GeometrySourceUnits.MILLIMETERS,
            height_source_id=row["source_id"],
            height_document_reference=HEIGHTS.as_posix(),
            reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
            evidence_kind=GeometryEvidenceKind.USER_SUPPLIED_ESTIMATE,
        )
        for profile, row in estimates["profiles"].items()
        if profile.split(":")[0] in rows.datasheet_ids
    ]
    overrides.extend(
        ModelHeightOverride(
            datasheet_id=h["model_profile_id"].split(":")[0],
            model_name=h["model_name"],
            height=h["height_mm"],
            height_units=GeometrySourceUnits.MILLIMETERS,
            height_source_id=f"berzerkers-v995:geometry:{h['source']}",
            height_document_reference=GEOMETRY_PATH.relative_to(ROOT).as_posix(),
            reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
            evidence_kind=GeometryEvidenceKind(h["evidence_kind"]),
        )
        for h in json.loads(GEOMETRY_PATH.read_bytes())["heights"]
        if h["model_profile_id"].split(":")[0] in rows.datasheet_ids
        and h["model_profile_id"] not in estimates["profiles"]
    )
    package = build_canonical_catalog_report(
        package_id=INTAKE_ID,
        catalog_version=INTAKE_VERSION,
        source_artifacts=build_wahapedia_canonical_bridge_artifacts(
            source_artifacts=rows,
            bridge_package_id=INTAKE_ID,
            datasheet_ids=rows.datasheet_ids,
            height_overrides=tuple(overrides),
        ),
    ).require_success()
    bound = december.bindings_from_source_package(prices.faction_package()).bind_catalog(
        package.army_catalog
    )
    # Historical mirror rows remain auditable in the generator input. Only the
    # four selected sheets can project their canonical bridge records here.
    for card in CARDS:
        _verify_profile(
            card, bound.datasheet_by_id(card.uid), rows, pages[card.page].operative_text
        )
    ids = {card.uid for card in CARDS}
    historical = frozenset(
        row.stable_source_id()
        for _, table in rows.tables
        for row in table
        if row.source_row_id.partition(":")[0] in ids
    )
    return bound, package.model_geometries, historical


def _verify_profile(
    card: Card, sheet: DatasheetDefinition, rows: SelectedSourceRows, page: str
) -> None:
    """Require the reviewed profile and every weapon mode before reusing bridge data."""
    tables = dict(rows.tables)
    (model,) = (
        dict(row.fields)
        for row in tables["Datasheets_models"]
        if dict(row.fields)["datasheet_id"] == card.uid
    )
    stats = "\n".join(model[key] for key in ("M", "T", "Sv", "W", "Ld", "OC"))
    (composition,) = sheet.composition
    if (
        f"Invulnerable save: {model['inv_sv']}+\n\n{stats}\nRANGED WEAPONS" not in page
        or sheet.keywords.faction_keywords != ("WORLD EATERS",)
        or tuple(page.split("\nKEYWORDS\n")[1].split("\nCOSTS\n")[0].splitlines())
        != sheet.keywords.keywords
        or (composition.min_models, composition.max_models) != (1, 1)
        or composition.model_profile_id != card.profile
    ):
        raise ValueError(f"December profile or keyword drift for {card.uid}.")
    weapons = [
        dict(row.fields)
        for row in tables["Datasheets_wargear"]
        if dict(row.fields)["datasheet_id"] == card.uid
    ]
    if len(weapons) != {FOOT: 3, WINGS: 3, LORD: 4, DEFILER: 12}[card.uid]:
        raise ValueError(f"December weapon inventory drift for {card.uid}.")
    for weapon in weapons:
        name, _, mode = weapon["name"].partition(" - ")
        header = f"➤ {name} ({mode})" if mode else name
        tags = weapon["description"].upper().split(", ") if weapon["description"] else []
        reach = [weapon["range"] + '"'] if weapon["type"] == "Ranged" else []
        skill = weapon["BS_WS"] + "+" if weapon["BS_WS"].isdigit() else "-"
        block = "\n".join(
            (header, *tags, *reach, weapon["A"], skill, weapon["S"], weapon["AP"], weapon["D"])
        )
        if "\n" + block + "\n" not in page:
            raise ValueError(f"December weapon drift for {card.uid} {header}.")


def _defiler_sources(sheet: DatasheetDefinition) -> DatasheetDefinition:
    """Recompile from the reviewed page and prove the bridge has identical semantics."""
    source = december.DEFILER_SOURCE
    page = prices.faction_package().source_catalog.source_text_by_id(source)
    lines = page.normalized_text.splitlines()
    (walker,) = (a for a in sheet.abilities if a.ability_id == DEFILER + ":scuttling-walker")
    (damage,) = sheet.damaged_effects
    start = lines.index("Scuttling Walker") + 1
    text = " ".join(lines[start : lines.index("Unleash Wrath", start)])
    start = lines.index("DAMAGED: 1-6 WOUNDS REMAINING") + 1
    penalty = " ".join(lines[start : lines.index("STATS", start)])
    current_damage = DamagedEffectDefinition(
        damaged_effect_id=DEFILER + ":damaged:001",
        model_profile_id=None,
        wounds_min=1,
        wounds_max=6,
        effect_kind=DamagedEffectKind.HIT_ROLL_MODIFIER,
        source_id=source,
        modifier=-1,
    )
    if (
        text != walker.effect_description
        or penalty
        != "While this model has 1-6 wounds remaining, each time this model makes "
        "an attack, subtract 1 from the Hit roll."
        or replace(damage, source_id=source) != current_damage
    ):
        raise ValueError("December Defiler movement or damaged effect drift.")
    previous = RuleIR.from_payload(cast(RuleIRPayload, walker.rule_ir_payload))
    rule_id = source + ":scuttling-walker"
    compiled = compile_rule_source_text(
        RuleSourceText.from_raw(
            source_id=rule_id, raw_text=text, objective_scope=ObjectiveRuleScope.NON_CORE_RULES
        ),
        source_keyword_sequence_parts=(
            datasheet_keyword_lexicon_2026_06_14.canonical_datasheet_keyword_sequence_parts()
        ),
    ).rule_ir
    if compiled.diagnostics or compiled.semantic_hash() != previous.semantic_hash():
        raise ValueError("Scuttling Walker no longer matches the canonical movement rule.")
    active = replace(compiled, source_id=source)
    descriptor = replace(
        walker, source_id=source, rule_ir_payload=cast(CatalogJsonObject, active.to_payload())
    )
    return replace(
        sheet,
        abilities=tuple(descriptor if a == walker else a for a in sheet.abilities),
        damaged_effects=(current_damage,),
    )


def _current_core_grant(ability: DatasheetAbilityDescriptor) -> DatasheetAbilityDescriptor:
    """The sheet supplies the grant and parameters, Core supplies the description."""
    if ability.source_kind is not CatalogAbilitySourceKind.CORE:
        return ability
    if ability.ability_id == core_deep_strike_successor.ABILITY_ID:
        if ability.effect_description != core_deep_strike_successor.HISTORICAL_TEXT:
            raise ValueError("Review the changed Deep Strike bridge input.")
        return replace(
            ability,
            source_id=core_deep_strike_successor.SOURCE_ID,
            effect_description=core_deep_strike_successor.CURRENT_TEXT,
        )
    if ability.ability_id == "000008339":
        demise = core_abilities_2026_09.source_rule_record()
        return replace(ability, source_id=demise.source_id, effect_description=demise.source_text)
    if ability.ability_id == "000008346":
        (leader,) = (r for r in core_abilities.core_ability_rows() if r.ability_id == "core-leader")
        return replace(
            ability, source_id=leader.source_id, effect_description=leader.effect_descriptor
        )
    raise ValueError(f"Unreviewed December Core grant {ability.ability_id}.")


def generate(raw: bytes) -> bytes:
    payload = json.loads(raw)
    catalog = ArmyCatalog.from_payload(payload["catalog"])
    bound, geometry, historical = _sculpts()

    def active_sources(values: tuple[str, ...]) -> tuple[str, ...]:
        # Keep the existing canonical identity on each typed bridge record.
        # A historical row alone cannot supply authority in an active roster.
        current = tuple(value for value in values if value not in historical)
        if current != values and not any(
            value.startswith(INTAKE_ID.stable_identity() + ":") for value in current
        ):
            raise ValueError("Missing canonical Berzerkers bridge identity.")
        return current

    faction = prices.source_package().faction_by_id("world-eaters")
    ids = {c.uid for c in CARDS}
    sheets = [s for s in catalog.datasheets if s.datasheet_id not in ids]
    items = [w for w in catalog.wargear if w.wargear_id.split(":")[0] not in ids]
    geometries = [
        g for g in payload["geometries"] if g["model_profile_id"].split(":")[0] not in ids
    ]
    (blessing,) = {
        a
        for s in sheets
        for a in s.abilities
        if a.ability_id == "000008428" and a.source_id == ARMY
    }
    commander = december.bindings_from_source_package(prices.faction_package()).strategic_commander
    pages = {p.source_id: p.operative_text for p in prices.source_audit().observations}
    core = tuple(
        ability
        for existing in sheets
        for ability in existing.abilities
        if ability.source_kind is CatalogAbilitySourceKind.CORE
    )
    sources = set(active_sources(catalog.source_ids))
    for card in CARDS:
        sheet = bound.datasheet_by_id(card.uid)
        (profile,) = sheet.model_profiles
        (cost,) = (u for u in faction.units if u.record_id == "units-" + card.slug)
        if (
            tuple(b.rows[0].points for b in cost.cost_brackets)
            != (card.points, *card.subsequent_points)
            or profile.model_profile_id != card.profile
        ):
            raise ValueError(f"December profile or price drift for {card.uid}.")
        if card.uid == DEFILER and (
            profile.base_size.diameter_mm != 160
            or {w.wargear_id: w.points_per_item for w in cost.wargear_costs}
            != {"hades-lascannon": 10, "heavy-reaper-autocannon": 15}
        ):
            raise ValueError("December Defiler base or wargear drift.")
        (record,) = (g for g in geometry if g.model_profile_id == card.profile)
        height_id = f"world-eaters:2026-12:height:{card.profile}"
        if card.uid == DEFILER:
            sheet = _defiler_sources(sheet)
            # Preserve the inherited base evidence and independently cite the
            # matched December table. It specifies no physical hull dimensions.
            record = replace(
                record,
                source_ids=(
                    *record.source_ids,
                    companion.SOURCE_PACKAGE_ID + ":page-93:world-eaters:defiler",
                ),
            )
        geometries.append(
            replace(
                record,
                source_ids=tuple(
                    sorted(
                        {*active_sources(record.source_ids), card.page, cost.source_id, height_id}
                    )
                ),
            ).to_payload()
        )
        abilities = tuple(
            blessing if a.ability_id == blessing.ability_id else a for a in sheet.abilities
        )
        if card.uid in (LORD, WINGS):
            abilities = (
                *abilities,
                replace(commander, ability_id=card.uid + ":strategic-commander"),
            )
        # Core definitions must already be present with the same parameters
        # in the admitted catalog. The reviewed page independently grants them.
        text = pages[card.page]
        granted = text.split("\nCORE ABILITIES\n")[1].split("\nFACTION ABILITIES\n")[0]
        descriptors = tuple(a for a in abilities if a.source_kind is CatalogAbilitySourceKind.CORE)
        if sorted(granted.splitlines()) != sorted(
            " ".join((a.name.upper(), *a.parameter_tokens)) for a in descriptors
        ) or any(
            not any(replace(a, source_id=other.source_id) == other for other in core)
            for a in descriptors
        ):
            raise ValueError(f"Unverified core grant for {card.uid}.")
        abilities = tuple(_current_core_grant(a) for a in abilities)
        sources.update(
            a.source_id for a in abilities if a.source_kind is CatalogAbilitySourceKind.CORE
        )
        if card.uid == WINGS:
            sources.add(core_deep_strike_successor.DEPENDENCY_ID)
        source_ids = tuple(sorted({*active_sources(sheet.source_ids), card.page, ARMY}))
        sources.update(source_ids)
        if card.uid == LORD:
            # Bind roster origin to the exact reviewed card. Retain the intake
            # evidence on its model, weapons and catalog, separate from this identity.
            source_ids = (card.page, "v1008:sha256:" + card.capture)
            sources.update(source_ids)
        sheet = replace(
            sheet,
            abilities=abilities,
            wargear_options=tuple(
                replace(option, source_ids=(*active_sources(option.source_ids), card.page))
                for option in sheet.wargear_options
            ),
            attachment_eligibilities=tuple(
                replace(
                    link,
                    targets=tuple(
                        replace(target, source_ids=(*active_sources(target.source_ids), card.page))
                        for target in link.targets
                    ),
                )
                for link in sheet.attachment_eligibilities
            ),
            model_profiles=(
                replace(
                    profile,
                    requires_geometry_record=True,
                    source_ids=tuple(
                        sorted({*active_sources(profile.source_ids), card.page, cost.source_id})
                    ),
                ),
            ),
            source_ids=source_ids,
        )
        sheets.append(sheet)
        items.extend(
            replace(
                w,
                source_ids=(*active_sources(w.source_ids), card.page),
                weapon_profiles=tuple(
                    replace(p, source_ids=(*active_sources(p.source_ids), card.page))
                    for p in w.weapon_profiles
                ),
            )
            for w in bound.wargear
            if w.wargear_id.startswith(card.uid + ":")
        )
    updated = replace(
        catalog,
        datasheets=tuple(sorted(sheets, key=lambda s: s.datasheet_id)),
        wargear=tuple(sorted(items, key=lambda w: w.wargear_id)),
        detachments=tuple(
            replace(det, unit_datasheet_ids=tuple(sorted({*det.unit_datasheet_ids, *ids})))
            if det.detachment_id in ("berzerker-warband", "vessels-of-wrath")
            else det
            for det in catalog.detachments
        ),
        source_ids=tuple(sorted(sources)),
    )
    lord = catalog_with_mfm_attachment_allowances(
        catalog=updated, faction_id="world-eaters", source_package=prices.source_package()
    ).datasheet_by_id(LORD)
    updated = replace(
        updated, datasheets=tuple(lord if s.datasheet_id == LORD else s for s in updated.datasheets)
    )
    # Retain unrelated source order and any earlier optional-field omissions.
    raw_catalog = payload["catalog"]
    serialized = updated.to_payload()
    raw_catalog["datasheets"] = serialized["datasheets"]
    raw_catalog["wargear"] = serialized["wargear"]
    raw_catalog["source_ids"] = serialized["source_ids"]
    for serialized_detachment, detachment in zip(
        raw_catalog["detachments"], updated.detachments, strict=True
    ):
        if serialized_detachment["detachment_id"] != detachment.detachment_id:
            raise ValueError("Unexpected December detachment order.")
        serialized_detachment["unit_datasheet_ids"] = list(detachment.unit_datasheet_ids)
    (owner,) = raw_catalog["factions"]
    if owner["faction_id"] != "world-eaters":
        raise ValueError("Expected a World Eaters roster.")
    for card in CARDS:
        if card.page not in owner["source_ids"]:
            owner["source_ids"].append(card.page)
    ArmyCatalog.from_payload(raw_catalog)
    payload["geometries"] = sorted(geometries, key=lambda g: g["model_profile_id"])
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--output", type=Path)
    args = parser.parse_args()
    raw = ROSTER.read_bytes()
    result = generate(raw)
    if args.check:
        if raw != result:
            raise SystemExit("Stale December Berzerkers catalog.")
        prices.roster_catalog("berzerkers")
    else:
        args.output.write_bytes(result)
    print(sha256(result).hexdigest())


if __name__ == "__main__":
    main()
