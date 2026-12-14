"""Explicit World Eaters v1008 catalog input for the admitted faction pages.

The caller supplies a verified source package and chooses the development
catalog. The ordinary package and lifecycle loaders do not select this overlay.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import cast

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
    DatasheetDefinition,
)
from warhammer40k_core.rules.objective_terminology import ObjectiveRuleScope
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_compiler import compile_rule_source_text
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
from warhammer40k_core.rules.source_data import RuleSourceText
from warhammer40k_core.rules.source_evidence import RuleSourcePackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    datasheet_keyword_lexicon_2026_06_14,
)


class WorldEatersDecemberBindingError(ValueError):
    """A selected source or baseline ability cannot support the staged binding."""


WORLD_EATERS_RHINO_ID = "000002640"
WORLD_EATERS_DEFILER_ID = "000004207"
WORLD_EATERS_FOOT_PRINCE_ID = "000002624"

_ARMY_SOURCE = "faction-app:world-eaters:army-rules"
RHINO_SOURCE = "faction-app:world-eaters:datasheet:chaos-rhino"
DEFILER_SOURCE = "faction-app:world-eaters:datasheet:defiler"
_FOOT_PRINCE_SOURCE = "faction-app:world-eaters:datasheet:daemon-prince-of-khorne"
_MOVE_REACTION_ABILITY_ID = f"{WORLD_EATERS_RHINO_ID}:meet-any-challenge"
_SETUP_REACTION_ABILITY_ID = f"{WORLD_EATERS_DEFILER_ID}:unleash-wrath"
_OLD_PRINCE_DISCOUNT_ID = f"{WORLD_EATERS_FOOT_PRINCE_ID}:direct-the-slaughter"


@dataclass(frozen=True, slots=True)
class WorldEatersDecemberBindings:
    meet_any_challenge: DatasheetAbilityDescriptor
    unleash_wrath: DatasheetAbilityDescriptor
    strategic_commander: DatasheetAbilityDescriptor
    tactical_leader: DatasheetAbilityDescriptor
    lord_of_murder: DatasheetAbilityDescriptor
    devastating_assault: DatasheetAbilityDescriptor

    def bind_catalog(self, catalog: ArmyCatalog) -> ArmyCatalog:
        """Apply the reviewed ability deltas to the owning sheets in this catalog."""
        return replace(
            catalog,
            datasheets=tuple(self._bind_datasheet(sheet) for sheet in catalog.datasheets),
        )

    def _bind_datasheet(self, sheet: DatasheetDefinition) -> DatasheetDefinition:
        if sheet.datasheet_id == WORLD_EATERS_RHINO_ID:
            return _replace_ability(sheet, _MOVE_REACTION_ABILITY_ID, (self.meet_any_challenge,))
        if sheet.datasheet_id == WORLD_EATERS_DEFILER_ID:
            return _replace_ability(sheet, _SETUP_REACTION_ABILITY_ID, (self.unleash_wrath,))
        if sheet.datasheet_id == WORLD_EATERS_FOOT_PRINCE_ID:
            for replacement in (self.lord_of_murder, self.devastating_assault):
                sheet = _replace_ability(sheet, replacement.ability_id, (replacement,))
            return _replace_ability(
                sheet, _OLD_PRINCE_DISCOUNT_ID, (self.strategic_commander, self.tactical_leader)
            )
        return sheet


def bindings_from_source_package(package: RuleSourcePackage) -> WorldEatersDecemberBindings:
    if package.source_authority_scope != "warhammer_40000_11th_factions":
        raise WorldEatersDecemberBindingError("December bindings require reviewed faction sources.")

    rhino = _reviewed_lines(package, RHINO_SOURCE)
    defiler = _reviewed_lines(package, DEFILER_SOURCE)
    army = _reviewed_lines(package, _ARMY_SOURCE)
    prince = _reviewed_lines(package, _FOOT_PRINCE_SOURCE)
    prince_grants = _section(prince, "FACTION ABILITIES", following="UNIT ABILITIES")
    if "STRATEGIC COMMANDER" not in prince_grants or "Direct the Slaughter" in prince:
        raise WorldEatersDecemberBindingError(
            "The foot Prince's December grant or retirement drifted."
        )

    rhino_text = _clause(rhino, "Meet Any Challenge", following="TRANSPORT")
    reaction = _descriptor(
        _MOVE_REACTION_ABILITY_ID, "Meet Any Challenge", RHINO_SOURCE, rhino_text
    )
    if reaction != MEET_ANY_CHALLENGE:
        raise WorldEatersDecemberBindingError("The Rhino's December transport clause drifted.")
    defiler_text = _clause(defiler, "Unleash Wrath", following="DAMAGED: 1-6 WOUNDS REMAINING")
    defiler_ir = _compile_setup_reaction(defiler_text)
    commander_text = _clause(army, "STRATEGIC COMMANDER", following=None)
    leader_heading = "Tactical Leader (Once per battle round, per army)"
    leader_text = _clause(prince, leader_heading, following="STATS")

    return WorldEatersDecemberBindings(
        lord_of_murder=_prince_ability(
            "lord-of-murder",
            "Lord of Murder",
            _clause(prince, "Lord of Murder", following="Devastating Assault"),
        ),
        devastating_assault=_prince_ability(
            "devastating-assault",
            "Devastating Assault",
            _clause(prince, "Devastating Assault", following=leader_heading),
        ),
        meet_any_challenge=reaction,
        unleash_wrath=_descriptor(
            _SETUP_REACTION_ABILITY_ID,
            "Unleash Wrath",
            DEFILER_SOURCE,
            defiler_text,
            defiler_ir,
            support=CatalogAbilitySupport.GENERIC_RULE_IR,
        ),
        strategic_commander=_descriptor(
            f"{WORLD_EATERS_FOOT_PRINCE_ID}:strategic-commander",
            "Strategic Commander",
            _ARMY_SOURCE,
            commander_text,
        ),
        tactical_leader=_descriptor(
            f"{WORLD_EATERS_FOOT_PRINCE_ID}:tactical-leader",
            leader_heading,
            _FOOT_PRINCE_SOURCE,
            leader_text,
        ),
    )


def _prince_ability(slug: str, name: str, text: str) -> DatasheetAbilityDescriptor:
    span = TextSpan(text=text, start=0, end=len(text))
    target = RuleTargetSpec(RuleTargetKind.THIS_MODEL, span)
    ability_id = f"{WORLD_EATERS_FOOT_PRINCE_ID}:{slug}"
    if slug == "lord-of-murder" and text == (
        'While this model is within 3" of one or more friendly WORLD EATERS INFANTRY '
        "units, this model has the Lone Operative ability."
    ):
        clause = RuleClause(
            clause_id=ability_id,
            template_id="phase17c:conditional-ability-grant",
            source_span=span,
            target=target,
            conditions=(
                RuleCondition(
                    RuleConditionKind.DISTANCE_PREDICATE,
                    span,
                    (
                        RuleParameter("allegiance", "friendly"),
                        RuleParameter("distance_inches", 3),
                        RuleParameter("predicate", "within"),
                        RuleParameter("object_kind", "unit"),
                        RuleParameter("required_keyword_sequence", ("WORLD EATERS", "INFANTRY")),
                    ),
                ),
            ),
            effects=(
                RuleEffectSpec(
                    RuleEffectKind.GRANT_ABILITY,
                    span,
                    (
                        RuleParameter("ability", "lone_operative"),
                        RuleParameter("target_scope", "this_model"),
                    ),
                ),
            ),
            duration=RuleDuration(RuleDurationKind.WHILE_CONDITION_TRUE, span),
        )
    elif slug == "devastating-assault" and text == (
        "Each time this model makes a Charge move, until the end of the turn, "
        "its hellforged weapons have the [Devastating Wounds] ability."
    ):
        clause = RuleClause(
            clause_id=ability_id,
            template_id="charge-end:model-weapon-ability",
            source_span=span,
            target=target,
            trigger=RuleTrigger(
                RuleTriggerKind.TIMING_WINDOW,
                span,
                (
                    RuleParameter("edge", "after"),
                    RuleParameter("subject", "this_model"),
                    RuleParameter("timing_window", "charge_move_end"),
                ),
            ),
            effects=(
                RuleEffectSpec(
                    RuleEffectKind.GRANT_WEAPON_ABILITY,
                    span,
                    (
                        RuleParameter(
                            "weapon_profile_ids",
                            (
                                f"{WORLD_EATERS_FOOT_PRINCE_ID}:hellforged-weapons:strike",
                                f"{WORLD_EATERS_FOOT_PRINCE_ID}:hellforged-weapons:sweep",
                            ),
                        ),
                        RuleParameter("weapon_ability", "Devastating Wounds"),
                    ),
                ),
            ),
            duration=RuleDuration(
                RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                span,
                (
                    RuleParameter("endpoint", "turn"),
                    RuleParameter("boundary", "end"),
                ),
            ),
        )
    else:
        raise WorldEatersDecemberBindingError(f"Unreviewed December clause for {name}.")
    rule = RuleIR(
        rule_id=f"{_FOOT_PRINCE_SOURCE}:{slug}",
        source_id=_FOOT_PRINCE_SOURCE,
        normalized_text=text,
        parser_version="reviewed-v1008",
        clauses=(clause,),
    )
    return _descriptor(
        ability_id,
        name,
        _FOOT_PRINCE_SOURCE,
        text,
        rule,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
    )


def _reviewed_lines(package: RuleSourcePackage, source_id: str) -> tuple[str, ...]:
    records = package.source_evidence_catalog.records_for_source_id(source_id)
    if not any(
        record.authority == "project_authoritative_app_mirror"
        and record.verification_status == "authoritative_app_mirror"
        and record.app_version == "1008"
        for record in records
    ):
        raise WorldEatersDecemberBindingError(
            f"Missing reviewed v1008 observation for {source_id}."
        )
    return tuple(package.source_catalog.source_text_by_id(source_id).normalized_text.splitlines())


def _section(lines: tuple[str, ...], heading: str, *, following: str | None) -> tuple[str, ...]:
    if lines.count(heading) != 1:
        raise WorldEatersDecemberBindingError(f"Source heading changed for {heading}.")
    body = lines[lines.index(heading) + 1 :]
    if following is not None:
        if body.count(following) != 1:
            raise WorldEatersDecemberBindingError(f"Source boundary changed for {heading}.")
        body = body[: body.index(following)]
    if not body:
        raise WorldEatersDecemberBindingError(f"Source section is empty for {heading}.")
    return body


def _clause(lines: tuple[str, ...], heading: str, *, following: str | None) -> str:
    return " ".join(_section(lines, heading, following=following))


def _compile_setup_reaction(text: str) -> RuleIR:
    result = compile_rule_source_text(
        RuleSourceText.from_raw(
            source_id=DEFILER_SOURCE,
            raw_text=text,
            objective_scope=ObjectiveRuleScope.NON_CORE_RULES,
        ),
        source_keyword_sequence_parts=(
            datasheet_keyword_lexicon_2026_06_14.canonical_datasheet_keyword_sequence_parts()
        ),
    )
    ir = result.rule_ir
    actions = [
        {parameter.key: parameter.value for parameter in effect.parameters}
        for clause in ir.clauses
        for effect in clause.effects
        if effect.kind is RuleEffectKind.OUT_OF_PHASE_ACTION
    ]
    if (
        ir.diagnostics
        or len(ir.clauses) != 1
        or [action.get("action") for action in actions] != ["shoot", "charge"]
        or actions[1].get("suppress_charge_bonus") is not False
    ):
        raise WorldEatersDecemberBindingError("The December Defiler clause did not compile.")
    return ir


def _descriptor(
    ability_id: str,
    name: str,
    source_id: str,
    effect: str,
    ir: RuleIR | None = None,
    *,
    support: CatalogAbilitySupport = CatalogAbilitySupport.DESCRIPTOR_ONLY,
) -> DatasheetAbilityDescriptor:
    return DatasheetAbilityDescriptor(
        ability_id=ability_id,
        name=name,
        source_id=source_id,
        support=support,
        source_kind=CatalogAbilitySourceKind.DATASHEET,
        effect_description=effect,
        rule_ir_payload=None if ir is None else cast("CatalogJsonObject", ir.to_payload()),
    )


# Both source admission and the runtime require the complete reviewed descriptor.
MEET_ANY_CHALLENGE_RANGE_INCHES = 8
MEET_ANY_CHALLENGE_TRIGGER_ACTIONS = frozenset({"normal_move", "advance", "fall_back"})
MEET_ANY_CHALLENGE = _descriptor(
    _MOVE_REACTION_ABILITY_ID,
    "Meet Any Challenge",
    RHINO_SOURCE,
    "In your opponent's Movement phase, when an enemy unit ends a "
    f'move within {MEET_ANY_CHALLENGE_RANGE_INCHES}" of this model, units embarked within '
    "this model can make a disembark move using the rapid disembark mode.",
)


def _replace_ability(
    sheet: DatasheetDefinition,
    prior_ability_id: str,
    replacements: tuple[DatasheetAbilityDescriptor, ...],
) -> DatasheetDefinition:
    if "WORLD EATERS" not in sheet.keywords.faction_keywords:
        raise WorldEatersDecemberBindingError(f"Unexpected faction for {sheet.datasheet_id}.")
    if sum(item.ability_id == prior_ability_id for item in sheet.abilities) != 1:
        raise WorldEatersDecemberBindingError(f"Expected one retained ability {prior_ability_id}.")
    return replace(
        sheet,
        abilities=tuple(
            replacement
            for ability in sheet.abilities
            for replacement in (
                replacements if ability.ability_id == prior_ability_id else (ability,)
            )
        ),
    )
