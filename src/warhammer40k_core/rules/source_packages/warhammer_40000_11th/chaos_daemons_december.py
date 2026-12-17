"""December Daemonic Incursion component for the foot Prince (pack v1.3 pp. 1, 116-117)."""

from dataclasses import replace
from functools import cache
from hashlib import sha256
from typing import cast

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
    DatasheetDefinition,
)
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.rules.faction_source_governance import FactionSourceObservation
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleParameter,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
)
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import chaos_daemons_mono_god_rosters_2026_09, mfm_2026_12
from .chaos_daemons_prince_allegiance_v1008 import PAGE_ID as PAGE_ID
from .chaos_daemons_prince_allegiance_v1008 import allegiance

PRINCE_ID = "000001149"
DARKNESS_ID = f"{PRINCE_ID}:prince-of-darkness-aura"
SOURCE_ID = f"{PAGE_ID}:prince-of-darkness:v1008"
_OBSERVATION = "8d23b8b1d61f4a5d0128e75b516331685f915bc636bc0a4facaaaa3b989eebca"
_COMPONENT = "70fb3c614f478dc37718c6057f79b7daa44d4f2ae184b03399070aa29cfea658"


@cache
def prince_catalog() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]:
    """Preserve both owner lists and the historical always-on aura in their own packages."""
    catalog, geometry = mfm_2026_12.roster_catalog("monster-mash")
    return replace(catalog, catalog_id="core-v2:chaos-daemons:prince:v1008"), geometry


@cache
def reviewed_rules() -> DatasheetDefinition:
    """Build existing rule records independently of the ordinary catalog."""
    (page,) = (o for o in mfm_2026_12.source_audit().observations if o.source_id == PAGE_ID)
    raw = package_artifact_bytes(
        __name__.rpartition(".")[0], "chaos_daemons_mono_god_roster_components.json"
    )
    if page.source_observation_sha256 != _OBSERVATION or sha256(raw).hexdigest() != _COMPONENT:
        raise SourcePackageArtifactError("Daemon Prince source or retained component drifted.")
    retained = chaos_daemons_mono_god_rosters_2026_09.catalog_package()
    prince = retained.army_catalog.datasheet_by_id(PRINCE_ID)
    (previous,) = (a for a in prince.abilities if a.ability_id == DARKNESS_ID)
    text = page.operative_text.split("\nPrince of Darkness\n\n", 1)[1].split(
        "\nUnholy Vigour\n", 1
    )[0]
    darkness = replace(
        previous,
        source_id=SOURCE_ID,
        effect_description=text,
        support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
        rule_ir_payload=None,
        rule_ir_diagnostics=(),
    )
    (profile,) = prince.model_profiles
    clauses, options = allegiance(
        page=page,
        sheet=PRINCE_ID,
        profile=profile.model_profile_id,
    )
    replacements = {a.ability_id: a for a in (darkness, *clauses, *_defensive_rules(page))}
    if not replacements.keys() <= {a.ability_id for a in prince.abilities}:
        raise SourcePackageArtifactError("Daemon Prince retained ability identities drifted.")
    return replace(
        prince,
        abilities=tuple(replacements.get(a.ability_id, a) for a in prince.abilities),
        mustering_options=options,
    )


def _defensive_rules(page: FactionSourceObservation) -> tuple[DatasheetAbilityDescriptor, ...]:
    """Bind only the two personal defensive clauses from the foot Prince's audited card."""
    if page.source_id != PAGE_ID or page not in mfm_2026_12.source_audit().observations:
        raise SourcePackageArtifactError("Foot Prince defenses require the reviewed page.")

    def paragraph(name: str, expected: str) -> TextSpan:
        marker = f"\n{name}\n\n"
        before, sep, rest = page.operative_text.partition(marker)
        text, end, _ = rest.partition("\n\n")
        if not sep or not end or marker in rest or "\nSTATS\n" in before or text != expected:
            raise SourcePackageArtifactError(f"Unexpected December {name} text.")
        return TextSpan(text, 0, len(text))

    lord = paragraph(
        "Daemonic Lord",
        'While this model is within 3" of one or more friendly LEGIONES DAEMONICA INFANTRY '
        "units, this model has the Lone Operative ability.",
    )
    vigour = paragraph(
        "Unholy Vigour",
        "Once per battle, at the start of any phase, this model can use this ability. "
        "If it does, until the end of the phase, this model has a 3+ invulnerable save.",
    )

    def descriptor(name: str, slug: str, clause: RuleClause) -> DatasheetAbilityDescriptor:
        source = f"{PAGE_ID}:{slug}:v1008"
        text = clause.source_span.text
        ir = RuleIR(
            rule_id=f"{source}:rule-ir",
            source_id=source,
            parser_version="v1008-foot-prince-defenses-v1",
            normalized_text=text,
            clauses=(clause,),
        )
        return DatasheetAbilityDescriptor(
            ability_id=f"{PRINCE_ID}:{slug}",
            name=name,
            source_id=source,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            support=CatalogAbilitySupport.GENERIC_RULE_IR,
            effect_description=text,
            rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
        )

    distance = RuleCondition(
        RuleConditionKind.DISTANCE_PREDICATE,
        lord,
        (
            RuleParameter("allegiance", "friendly"),
            RuleParameter("distance_inches", 3),
            RuleParameter("object_kind", "unit"),
            RuleParameter("predicate", "within"),
            RuleParameter("required_keyword_sequence", ("LEGIONES DAEMONICA", "INFANTRY")),
        ),
    )
    grant = RuleEffectSpec(
        RuleEffectKind.GRANT_ABILITY, lord, (RuleParameter("ability", "lone_operative"),)
    )
    frequency = RuleCondition(
        RuleConditionKind.FREQUENCY_LIMIT,
        vigour,
        (
            RuleParameter("activation_kind", "optional_ability_use"),
            RuleParameter("max_uses", 1),
            RuleParameter("scope", "battle"),
            RuleParameter("usage_subject", "this_model"),
        ),
    )
    save = RuleEffectSpec(
        RuleEffectKind.SET_CHARACTERISTIC,
        vigour,
        (RuleParameter("characteristic", "invulnerable_save"), RuleParameter("value", 3)),
    )
    return (
        descriptor(
            "Daemonic Lord",
            "daemonic-lord",
            RuleClause(
                clause_id=f"{PRINCE_ID}:daemonic-lord",
                source_span=lord,
                target=RuleTargetSpec(RuleTargetKind.THIS_MODEL, lord),
                conditions=(distance,),
                duration=RuleDuration(RuleDurationKind.WHILE_CONDITION_TRUE, lord),
                effects=(grant,),
            ),
        ),
        descriptor(
            "Unholy Vigour",
            "unholy-vigour",
            RuleClause(
                clause_id=f"{PRINCE_ID}:unholy-vigour",
                source_span=vigour,
                target=RuleTargetSpec(RuleTargetKind.THIS_MODEL, vigour),
                conditions=(frequency,),
                trigger=RuleTrigger(
                    RuleTriggerKind.TIMING_WINDOW,
                    vigour,
                    (RuleParameter("edge", "start"), RuleParameter("phase", "any")),
                ),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    vigour,
                    (RuleParameter("boundary", "end"), RuleParameter("endpoint", "phase")),
                ),
                effects=(save,),
            ),
        ),
    )
