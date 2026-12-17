"""The foot Prince's required keyword and four conditional effects on the reviewed v1008 page."""

from typing import cast

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
    DatasheetMusteringOption,
    DatasheetMusteringOptionEffect,
    DatasheetMusteringOptionEffectKind,
)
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
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError

from . import mfm_2026_12

PAGE_ID = "faction-app:chaos-daemons:datasheet:daemon-prince-of-chaos"

_EFFECTS: dict[str, tuple[Characteristic, int, tuple[str, ...]]] = {
    "KHORNE": (
        Characteristic.STRENGTH,
        2,
        ("Hellforged weapons - strike", "Hellforged weapons - sweep"),
    ),
    "TZEENTCH": (Characteristic.ATTACKS, 3, ("Infernal cannon",)),
    "NURGLE": (Characteristic.TOUGHNESS, 1, ()),
    "SLAANESH": (Characteristic.MOVEMENT, 2, ()),
}


def allegiance(
    *,
    page: FactionSourceObservation,
    sheet: str,
    profile: str,
) -> tuple[tuple[DatasheetAbilityDescriptor, ...], tuple[DatasheetMusteringOption, ...]]:
    """Use the pinned page's paragraphs in order. Never reuse the older overleaf wording or IR."""
    if page.source_id != PAGE_ID or page not in mfm_2026_12.source_audit().observations:
        raise SourcePackageArtifactError(
            "Daemon Prince allegiance requires the reviewed December page."
        )
    group = f"{sheet}:daemonic-allegiance"
    option_source = f"{PAGE_ID}:daemonic-allegiance:v1008"
    options = tuple(
        DatasheetMusteringOption(
            option_id=f"{group}:{god.lower()}",
            selection_group_id=group,
            label=god,
            required=True,
            model_profile_id=profile,
            effects=(
                DatasheetMusteringOptionEffect(
                    DatasheetMusteringOptionEffectKind.ADD_KEYWORD, keyword=god
                ),
            ),
            source_ids=(option_source,),
        )
        for god in _EFFECTS
    )
    section = (
        page.operative_text.split("\nDAEMONIC ALLEGIANCE\n\n", 1)[1]
        .split("\nSTATS\n", 1)[0]
        .strip()
    )
    selection, *paragraphs = section.split("\n\nDaemon Prince of ")
    if selection.split("\n\n")[1].splitlines() != list(_EFFECTS) or len(paragraphs) != len(options):
        raise SourcePackageArtifactError("Daemon Prince allegiance choices drifted.")
    span = TextSpan(selection, 0, len(selection))
    choice = RuleClause(
        clause_id=group,
        source_span=span,
        target=RuleTargetSpec(RuleTargetKind.THIS_MODEL, span),
        duration=RuleDuration(RuleDurationKind.PERMANENT, span),
        trigger=RuleTrigger(
            RuleTriggerKind.SETUP, span, (RuleParameter("timing_window", "army_mustering"),)
        ),
        effects=(
            RuleEffectSpec(
                RuleEffectKind.MUSTERING_SELECTION,
                span,
                (
                    RuleParameter("required", True),
                    RuleParameter("selection_group_id", group),
                    RuleParameter("selection_option_ids", tuple(o.option_id for o in options)),
                ),
            ),
        ),
    )
    descriptors = [_ability(choice, "DAEMONIC ALLEGIANCE", option_source)]
    for (god, (characteristic, delta, weapons)), paragraph in zip(
        _EFFECTS.items(), paragraphs, strict=True
    ):
        label, _, text = paragraph.partition(": ")
        if label != god.title() or not text.startswith(f"If this model has the {god} keyword, "):
            raise SourcePackageArtifactError("Daemon Prince allegiance modifier drifted.")
        span = TextSpan(text, 0, len(text))
        gate = RuleParameter("required_keyword", god)
        slug = f"daemon-prince-of-{god.lower()}"
        clause = RuleClause(
            clause_id=f"{sheet}:{slug}",
            source_span=span,
            target=RuleTargetSpec(RuleTargetKind.THIS_MODEL, span),
            conditions=(RuleCondition(RuleConditionKind.KEYWORD_GATE, span, (gate,)),),
            duration=RuleDuration(RuleDurationKind.WHILE_CONDITION_TRUE, span),
            effects=(
                RuleEffectSpec(
                    RuleEffectKind.MODIFY_CHARACTERISTIC,
                    span,
                    (
                        RuleParameter("characteristic", characteristic.value),
                        RuleParameter("delta", delta),
                        gate,
                        *((RuleParameter("weapon_names", weapons),) if weapons else ()),
                    ),
                ),
            ),
        )
        descriptors.append(_ability(clause, f"Daemon Prince of {label}", f"{PAGE_ID}:{slug}:v1008"))
    return tuple(descriptors), options


def _ability(clause: RuleClause, name: str, source_id: str) -> DatasheetAbilityDescriptor:
    text = clause.source_span.text
    ir = RuleIR(
        rule_id=f"{source_id}:rule-ir",
        source_id=source_id,
        parser_version="v1008-daemonic-allegiance-v1",
        normalized_text=text,
        clauses=(clause,),
    )
    return DatasheetAbilityDescriptor(
        ability_id=clause.clause_id,
        name=name,
        source_id=source_id,
        source_kind=CatalogAbilitySourceKind.DATASHEET,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        effect_description=text,
        rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
    )
