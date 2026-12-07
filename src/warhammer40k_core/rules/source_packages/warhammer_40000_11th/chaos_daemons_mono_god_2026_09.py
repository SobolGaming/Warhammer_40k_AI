"""Typed bindings from the September Chaos Daemons faction pack, pp. 125-130."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleIRError,
    RuleParameter,
    RuleParameterValue,
    RuleTargetKind,
    RuleTargetSpec,
)

from .chaos_daemons_v995_catalog_correction_2026_12 import (
    OFFICIAL_PACK_SHA256 as OFFICIAL_PACK_SHA256,
)
from .chaos_daemons_v995_catalog_correction_2026_12 import (
    OFFICIAL_PACK_SOURCE_ID as OFFICIAL_PACK_SOURCE_ID,
)

OFFICIAL_PACK_URL: Final = (
    "https://assets.warhammer-community.com/"
    "eng_30-09_wh40k_faction_pack_chaos_daemons-e67vyzvv3x-mownb49uc3.pdf"
)
LEGION_OF_EXCESS: Final = "legion-of-excess"
PLAGUE_LEGION: Final = "plague-legion"
SCINTILLATING_LEGION: Final = "scintillating-legion"
LEGIONES_DAEMONICA: Final = "LEGIONES DAEMONICA"
FLUX_RESOURCE_KIND: Final = "flux_token"
FLUX_OWNER_ATTACK_ROLLS: Final = ("advance", "hit", "wound", "damage", "save", "hazardous")
FLUX_OPPONENT_ATTACK_ROLLS: Final = ("advance", "hit", "wound", "save")

AVATAR_OF_PERFECTION_ENHANCEMENT_ID: Final = "000009806004"
AVATAR_OF_PERFECTION_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p129:avatar-of-perfection"
AVATAR_OF_PERFECTION_ISOLATION_RANGE: Final = 6.0
SOUL_GLUTTON_ENHANCEMENT_ID: Final = "000009806005"
SOUL_GLUTTON_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p129:soul-glutton"
DREAMING_CROWN_ENHANCEMENT_ID: Final = "000009806003"
DREAMING_CROWN_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p129:dreaming-crown"
FALSE_MAJESTY_ENHANCEMENT_ID: Final = "000009806002"
FALSE_MAJESTY_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p129:false-majesty"
DRONING_SHROUD_ENHANCEMENT_ID: Final = "000009819004"
DRONING_SHROUD_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p127:droning-shroud"
DRONING_SHROUD_MAXIMUM_TARGETING_RANGE: Final = 18.0
FONT_OF_SPORES_ENHANCEMENT_ID: Final = "000009819005"
FONT_OF_SPORES_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p127:font-of-spores"

SEDUCTIVE_GAMBIT_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p129:seductive-gambit"
BEGUILING_AURA_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p129:beguiling-aura"
FEVER_VISIONS_STRATAGEM_ID: Final = "000009820003"
FEVER_VISIONS_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p128:fever-visions"
FOETID_RESURGENCE_STRATAGEM_ID: Final = "000009820004"
FOETID_RESURGENCE_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p128:foetid-resurgence"
MURKSHADOWS_STRATAGEM_ID: Final = "000009820006"
MURKSHADOWS_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p128:murkshadows"
MURKSHADOWS_NORMAL_MOVE_BONUS: Final = 5
MAGGOT_MAWS_ENHANCEMENT_ID: Final = "000009819003"
MAGGOT_MAWS_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p127:maggot-maws"
CANKERBLIGHT_ENHANCEMENT_ID: Final = "000009819002"
CANKERBLIGHT_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p127:cankerblight"
PLAGUE_OF_WOES_STRATAGEM_ID: Final = "000009820007"
PLAGUE_OF_WOES_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p128:plague-of-woes"
MELANCHOLIC_MIASMA_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p127:melancholic-miasma"
PYROGENESIS_STRATAGEM_ID: Final = "000009811003"
PYROGENESIS_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p126:pyrogenesis"
FATES_IN_FLUX_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p125:fates-in-flux"
INFERNAL_PUPPETEER_ENHANCEMENT_ID: Final = "000009810003"
INFERNAL_PUPPETEER_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p125:infernal-puppeteer"
INFERNAL_PUPPETEER_DETECTION_BONUS: Final = 9
IMPROBABLE_SHIELD_ENHANCEMENT_ID: Final = "000009810005"
IMPROBABLE_SHIELD_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p125:improbable-shield"
INESCAPABLE_EYE_ENHANCEMENT_ID: Final = "000009810002"
INESCAPABLE_EYE_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p125:inescapable-eye"
NEVERBLADE_ENHANCEMENT_ID: Final = "000009810004"
NEVERBLADE_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p125:neverblade"
FICKLEFIRE_STRATAGEM_ID: Final = "000009811006"
FICKLEFIRE_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p126:ficklefire"
IMPOSSIBLE_ECLIPSE_STRATAGEM_ID: Final = "000009811002"
IMPOSSIBLE_ECLIPSE_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p126:impossible-eclipse"
DELIRIUM_UNMADE_STRATAGEM_ID: Final = "000009811007"
DELIRIUM_UNMADE_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p126:delirium-unmade"
CAVALCADE_OF_BLADES_STRATAGEM_ID: Final = "000009807006"
CAVALCADE_OF_BLADES_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p130:cavalcade-of-blades"
SENSORY_EXCRUCIATION_STRATAGEM_ID: Final = "000009807004"
SENSORY_EXCRUCIATION_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p130:sensory-excruciation"
ARCHAGONISTS_STRATAGEM_ID: Final = "000009807003"
RETIRED_THIEVES_OF_PAIN_ID: Final = "000009807002"
RAPTUROUS_AGONY_SOURCE_ID: Final = f"{OFFICIAL_PACK_SOURCE_ID}:p130:rapturous-agony"


def avatar_of_perfection_rule_ir() -> RuleIR:
    reroll_text = "The isolated bearer may reroll its Advance and Charge rolls this phase."
    modifier_text = "It may ignore any or all of its Move, Advance and Charge modifiers."
    normalized = f"{reroll_text}\n{modifier_text}"
    rerolls = TextSpan(reroll_text, 0, len(reroll_text))
    modifiers = TextSpan(modifier_text, len(reroll_text) + 1, len(normalized))
    return RuleIR(
        rule_id=f"{AVATAR_OF_PERFECTION_SOURCE_ID}:rule-ir",
        source_id=AVATAR_OF_PERFECTION_SOURCE_ID,
        normalized_text=normalized,
        parser_version="chaos-daemons-september-2026-typed-bindings-v1",
        clauses=(
            RuleClause(
                clause_id=f"{AVATAR_OF_PERFECTION_SOURCE_ID}:rerolls",
                source_span=rerolls,
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, rerolls),
                effects=tuple(
                    RuleEffectSpec(
                        RuleEffectKind.REROLL_PERMISSION,
                        rerolls,
                        (
                            RuleParameter("roll_type", f"{roll}_roll"),
                            RuleParameter("timing_window", f"after_{roll}_roll"),
                        ),
                    )
                    for roll in ("advance", "charge")
                ),
            ),
            RuleClause(
                clause_id=f"{AVATAR_OF_PERFECTION_SOURCE_ID}:modifiers",
                source_span=modifiers,
                target=RuleTargetSpec(RuleTargetKind.THIS_MODEL, modifiers),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        modifiers,
                        (
                            RuleParameter("ability", "modifier_ignore_permission"),
                            RuleParameter("selection", "any_or_all"),
                            RuleParameter(
                                "modifier_kinds",
                                ("movement_characteristic", "advance_roll", "charge_roll"),
                            ),
                        ),
                    ),
                ),
            ),
        ),
    )


def delirium_unmade_rule_ir() -> RuleIR:
    target_text = (
        "One friendly Legiones Daemonica Tzeentch unit outside enemy Engagement Range, "
        "or spend one Flux to select up to two such friendly units including engaged units."
    )
    effect_text = "Remove the selected units from the battlefield into Strategic Reserves."
    normalized = f"{target_text}\n{effect_text}"
    target = TextSpan(target_text, 0, len(target_text))
    effect = TextSpan(effect_text, len(target_text) + 1, len(normalized))
    return RuleIR(
        rule_id=f"{DELIRIUM_UNMADE_SOURCE_ID}:rule-ir",
        source_id=DELIRIUM_UNMADE_SOURCE_ID,
        normalized_text=normalized,
        parser_version="chaos-daemons-september-2026-typed-bindings-v1",
        clauses=(
            RuleClause(
                clause_id=f"{DELIRIUM_UNMADE_SOURCE_ID}:target",
                source_span=target,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, target),
                template_id="phase17s:stratagem-activation-target-binding",
            ),
            RuleClause(
                clause_id=f"{DELIRIUM_UNMADE_SOURCE_ID}:effect",
                source_span=effect,
                target=RuleTargetSpec(RuleTargetKind.SELECTED_UNIT, effect),
                template_id="phase17c:placement-permission",
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.PLACEMENT_PERMISSION,
                        effect,
                        (
                            RuleParameter("placement_kind", "strategic_reserves"),
                            RuleParameter("operation", "remove_to_reserves"),
                            RuleParameter("reserve_origin", "during_battle_stratagem"),
                        ),
                    ),
                ),
            ),
        ),
    )


@dataclass(frozen=True, slots=True)
class TimedStratagemRule:
    detachment_id: str
    stratagem_id: str
    retained_name: str
    source_page: int
    legion_keyword: str
    effect_summary: str
    effect_kind: RuleEffectKind
    effect_parameters: tuple[tuple[str, RuleParameterValue], ...]

    def rule_ir(self, target_summary: str) -> RuleIR:
        source_id = f"{OFFICIAL_PACK_SOURCE_ID}:p{self.source_page}:stratagem:{self.stratagem_id}"
        duration = "Until the end of the phase"
        normalized = f"{target_summary}\n{duration}: {self.effect_summary}"
        target = TextSpan(target_summary, 0, len(target_summary))
        duration_start = len(target_summary) + 1
        effect_start = duration_start + len(duration) + 2
        effect = TextSpan(self.effect_summary, effect_start, len(normalized))
        return RuleIR(
            rule_id=f"{source_id}:rule-ir",
            source_id=source_id,
            normalized_text=normalized,
            parser_version="chaos-daemons-september-2026-typed-bindings-v1",
            clauses=(
                RuleClause(
                    clause_id=f"{source_id}:target",
                    source_span=target,
                    target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, target),
                    template_id="phase17s:stratagem-activation-target-binding",
                ),
                RuleClause(
                    clause_id=f"{source_id}:effect",
                    source_span=TextSpan(
                        normalized[duration_start:], duration_start, len(normalized)
                    ),
                    effects=(
                        RuleEffectSpec(
                            self.effect_kind,
                            effect,
                            tuple(
                                RuleParameter(key, value) for key, value in self.effect_parameters
                            ),
                        ),
                    ),
                    duration=RuleDuration(
                        RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                        TextSpan(duration, duration_start, duration_start + len(duration)),
                        (RuleParameter("endpoint", "phase"),),
                    ),
                ),
            ),
        )


_TERRAIN_TRANSIT_PARAMS: Final[tuple[tuple[str, RuleParameterValue], ...]] = (
    ("permission", "move_through_terrain_features_on_any_path"),
    ("terrain_features", True),
    ("movement_modes", ("normal", "advance", "fall_back", "charge")),
)
PHANTASMAL_LONGING = TimedStratagemRule(
    detachment_id=LEGION_OF_EXCESS,
    stratagem_id="000009807005",
    retained_name="PHANTASMAL LONGING",
    source_page=130,
    legion_keyword="SLAANESH",
    effect_summary="Models in the selected unit may move through terrain features",
    effect_kind=RuleEffectKind.MOVEMENT_TRANSIT_PERMISSION,
    effect_parameters=_TERRAIN_TRANSIT_PARAMS,
)
ROT_AND_RENEWAL = TimedStratagemRule(
    detachment_id=PLAGUE_LEGION,
    stratagem_id="000009820005",
    retained_name="ROT AND RENEWAL",
    source_page=128,
    legion_keyword="NURGLE",
    effect_summary="Models in the selected unit may move through terrain features",
    effect_kind=RuleEffectKind.MOVEMENT_TRANSIT_PERMISSION,
    effect_parameters=_TERRAIN_TRANSIT_PARAMS,
)
FATEBORNE_NIGHTMARES = TimedStratagemRule(
    detachment_id=SCINTILLATING_LEGION,
    stratagem_id="000009811005",
    retained_name="FATEBORNE NIGHTMARES",
    source_page=126,
    legion_keyword="TZEENTCH",
    effect_summary="Models in the selected unit may move through terrain features",
    effect_kind=RuleEffectKind.MOVEMENT_TRANSIT_PERMISSION,
    effect_parameters=_TERRAIN_TRANSIT_PARAMS,
)
OVERWHELMING_EXCESS = TimedStratagemRule(
    detachment_id=LEGION_OF_EXCESS,
    stratagem_id="000009807007",
    retained_name="OVERWHELMING EXCESS",
    source_page=130,
    legion_keyword="SLAANESH",
    effect_summary="Apply a penalty of 1 to the Hit roll of attacks targeting the selected unit",
    effect_kind=RuleEffectKind.MODIFY_DICE_ROLL,
    effect_parameters=(("attack_role", "target"), ("roll_type", "hit"), ("delta", -1)),
)
SEEPING_VIRULENCE = TimedStratagemRule(
    detachment_id=PLAGUE_LEGION,
    stratagem_id="000009820002",
    retained_name="SEEPING VIRULENCE",
    source_page=128,
    legion_keyword="NURGLE",
    effect_summary="Unmodified Hit rolls of 5 or 6 made by the selected unit are Critical Hits",
    effect_kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
    effect_parameters=(
        ("attack_role", "attacker"),
        ("roll_type", "hit"),
        ("status", "critical_hit_threshold"),
        ("critical_threshold", 5),
    ),
)


def flickering_reality_hit_failure(face: int | None = None) -> TimedStratagemRule:
    """Bind the chosen physical die face to the verified page 126 effect."""
    if face is not None and (type(face) is not int or not 1 <= face <= 6):
        raise RuleIRError("Flickering Reality requires the result of one d6.")
    return TimedStratagemRule(
        detachment_id=SCINTILLATING_LEGION,
        stratagem_id="000009811004",
        retained_name="FLICKERING REALITY",
        source_page=126,
        legion_keyword="TZEENTCH",
        effect_summary="The chosen final unmodified Hit face causes attacks to fail",
        effect_kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
        effect_parameters=(
            ("status", "exact_hit_failure"),
            ("attack_role", "target"),
            ("roll_type", "hit"),
            ("source_phase", "fight"),
            ("face", "paid_roll_final_face" if face is None else face),
        ),
    )
