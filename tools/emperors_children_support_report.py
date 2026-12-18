from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__:
    from tools.emperors_children_39k_pro_audit import (
        emperors_children_thirty_nine_k_pro_audit,
    )
    from tools.emperors_children_december_inventory import CAPTURE, observed_cards
else:
    from emperors_children_39k_pro_audit import emperors_children_thirty_nine_k_pro_audit
    from emperors_children_december_inventory import CAPTURE, observed_cards

EMPERORS_CHILDREN_FACTION_ID = "emperors-children"

_EMPERORS_CHILDREN_GROUP = "Emperor's Children"
_VEHICLES_GROUP = "Vehicles and Daemon Engines"
_SLAANESH_DAEMONS_GROUP = "Slaanesh Daemons"


@dataclass(frozen=True, slots=True)
class EmperorsChildrenDatasheetReviewRow:
    group: str
    datasheet: str
    datasheet_id: str
    ir_coverage: str
    supported_semantics: str
    semantics_needed: str
    catalog_blockers: str


_DATASHEET_GROUP_INTROS = {
    _EMPERORS_CHILDREN_GROUP: (
        "This table covers Emperor's Children characters and infantry from the pinned "
        "predecessor source, with the Faction Pack Rules Updates applied where cited."
    ),
    _VEHICLES_GROUP: (
        "This table covers the Emperor's Children transports, vehicles, daemon engines, and "
        "other non-infantry support units from the pinned predecessor source, plus the complete "
        "Defiler datasheet reprinted in the Faction Pack."
    ),
    _SLAANESH_DAEMONS_GROUP: (
        "This table covers the Slaanesh Daemon datasheets retained by the Emperor's Children "
        "source scope. The Faction Pack does not reprint or update these rows, so the pinned "
        "predecessor rows remain authoritative for this review."
    ),
}

_NO_GENERATED_SUPPORT_ROW = (
    "No generated DatasheetSupportRow; active catalog, model, wargear, geometry, and "
    "playability evidence is not yet proven."
)

_DATASHEET_REVIEW_ROWS = (
    EmperorsChildrenDatasheetReviewRow(
        group=_EMPERORS_CHILDREN_GROUP,
        datasheet="Fulgrim",
        datasheet_id="000004077",
        ir_coverage="All consumed",
        supported_semantics=(
            "Deadly Demise D6, Daemonic Poisons post-Shooting and post-Fight selection plus "
            "persistent Command-phase mortal wounds, Daemon Primarch of Slaanesh mode "
            "selection, Beguiling Form hit modifier, Daemonic Speed Fights First, Deep Strike, "
            "Enthralling Hypnosis (Aura) Fall Back Leadership denial, current MOBILE terrain "
            "transit (retired Serpentine superseded), Supreme Commander mustering, and the "
            "Thrill Seekers army-rule handler "
            "are implemented source-backed generic or faction paths."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Fulgrim blocker; catalog, model geometry, wargear, weapon-keyword, "
            "datasheet-ability, and Thrill Seekers component evidence is complete. The "
            "historical rollup token is `Playable`, but selected-game capabilities remain "
            "separate while detachment coverage is partial."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_EMPERORS_CHILDREN_GROUP,
        datasheet="Lord Exultant",
        datasheet_id="000004078",
        ir_coverage="All consumed",
        supported_semantics=(
            "Leader, Perfectionists led-unit Lethal Hits, once-per-battle Euphoric Strikes "
            "melee Attacks and Armour Penetration modifiers, Lord of the Host conditional "
            "Infiltrators and Scouts 6-inch grants, and the Thrill Seekers army-rule handler "
            "are implemented source-backed generic or faction paths."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Lord Exultant blocker; catalog, model geometry, wargear, "
            "weapon-keyword, datasheet-ability, and Thrill Seekers component evidence is "
            "complete."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_EMPERORS_CHILDREN_GROUP,
        datasheet="Tormentors",
        datasheet_id="000004079",
        ir_coverage="All consumed",
        supported_semantics=(
            "Infiltrators, Objective Defiled Command-phase sticky-objective control, Icon of "
            "Excess enemy-destruction gating plus unit Leadership test and Command point gain, "
            "and the Thrill Seekers army-rule handler are implemented source-backed paths; the "
            "source overlay applies the updated power sword Strength."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Tormentors blocker; catalog, model geometry, wargear, weapon-keyword, "
            "datasheet-ability, and Thrill Seekers component evidence is complete. The "
            "historical rollup token is `Playable`, but selected-game capabilities remain "
            "separate while detachment coverage is partial."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_EMPERORS_CHILDREN_GROUP,
        datasheet="Infractors",
        datasheet_id="000004080",
        ir_coverage="All consumed",
        supported_semantics=(
            'Scouts 6", Excessive Assault melee Wound re-rolls with the objective-range '
            "upgrade, Icon of Excess enemy-destruction gating plus unit Leadership test and "
            "Command point gain, and the Thrill Seekers army-rule handler are implemented "
            "source-backed paths; the source overlay applies the updated power sword Strength."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Infractors blocker; catalog, model geometry, wargear, weapon-keyword, "
            "datasheet-ability, and Thrill Seekers component evidence is complete. The "
            "historical rollup token is `Playable`, but selected-game capabilities remain "
            "separate while detachment coverage is partial."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_EMPERORS_CHILDREN_GROUP,
        datasheet="Chaos Terminators",
        datasheet_id="000004081",
        ir_coverage="All consumed",
        supported_semantics=(
            "Deep Strike, the Thrill Seekers army-rule handler, and Lethal Obsession are "
            "implemented source-backed paths. Lethal Obsession uses the generic post-shoot "
            "selected-target decision, persists through the turn, blocks the Charge declaration "
            "if every current successor of the marked enemy is not a legal target, coalesces "
            "repeated uses into one Charge-roll re-roll while preserving all source effects, "
            "and requires a PathWitness ending the Charge Move engaged with every current marked "
            "successor. Historical source and target identities remain canonical across "
            "Attached Unit component loss and replay round-trips."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Chaos Terminators blocker; catalog, model geometry, wargear, "
            "weapon-keyword, datasheet-ability, and Thrill Seekers component evidence is "
            "complete. The historical rollup token is `Playable`, but selected-game "
            "capabilities remain separate while detachment coverage is partial."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_EMPERORS_CHILDREN_GROUP,
        datasheet="Lucius the Eternal",
        datasheet_id="000004083",
        ir_coverage="All consumed",
        supported_semantics=(
            "Feel No Pain 5+, Leader, Lone Operative, A Challenge Worthy of Skill Hit and "
            "Wound re-rolls against CHARACTER, MONSTER, or WALKER targets, Duellist's Hubris "
            "Fights First while not leading a unit, and the Thrill Seekers army-rule handler "
            "are implemented source-backed generic or faction paths."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Lucius blocker; catalog, model geometry, wargear, weapon-keyword, "
            "datasheet-ability, and Thrill Seekers component evidence is complete. The "
            "historical rollup token is `Playable`, but selected-game capabilities remain "
            "separate while detachment coverage is partial."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_EMPERORS_CHILDREN_GROUP,
        datasheet="Lord Kakophonist",
        datasheet_id="000004084",
        ir_coverage="All consumed",
        supported_semantics=(
            "Leader, the Obsessive Annunciation ranged Sustained Hits 1 grant, Doom Siren's "
            "post-shoot Infantry selection, three-D6 mortal-wound pool, conditional "
            "Battle-shock test, Feel No Pain continuation, and the Thrill Seekers army-rule "
            "handler are implemented paths."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Lord Kakophonist blocker; catalog, model geometry, wargear, "
            "weapon-keyword, datasheet-ability, and Thrill Seekers component evidence is "
            "complete."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_EMPERORS_CHILDREN_GROUP,
        datasheet="Sorcerer",
        datasheet_id="000004085",
        ir_coverage="All consumed",
        supported_semantics=(
            "Leader and Thrill Seekers use existing native paths. Warped Interference grants "
            "ranged Cover through generic leading-unit source ownership and attack modifiers. "
            "Wracking Agonies selects one INFANTRY unit actually hit by this model's Agonising "
            "Energies in its own Shooting phase and persists Move -2 and Charge -2 until the "
            "next own turn starts. Both weapon profiles use native post-shoot decisions."
        ),
        semantics_needed="None in the exact current source ability rows.",
        catalog_blockers=(
            "Current T5 and bolt pistol S5/AP-1 are source-bound; MFM remains 55 points. "
            "The standard plastic foot Sorcerer uses an explicitly provisional 65 mm overall "
            "height estimate relayed from another AI and accepted by the owner, with a 40 mm "
            "base. This is not a verified assembled measurement. Its typed required geometry "
            "record preserves provenance and rejects omission; selected-game detachment "
            "capabilities remain separate. The original legal lone-target shooting scene now "
            "completes through exact rear-plane and unequal-circle hidden-part proofs, including "
            "real attacks, save/load and exact replay. Generic raw quantified-solver timeouts "
            "remain retained diagnostics; final qualification and matched performance gates "
            "remain required. See data/source_audits/sorcerer_2026_11/review.json and "
            "visibility-correction.json."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_EMPERORS_CHILDREN_GROUP,
        datasheet="Noise Marines",
        datasheet_id="000004088",
        ir_coverage="All consumed",
        supported_semantics=(
            "Terrifying Crescendo persists separate Battle-shock and Leadership test penalties "
            "until the source player's next Shooting phase, and repeated applications to the "
            "same enemy unit stack as clarified by the Faction Pack FAQ. The Thrill Seekers "
            "army-rule handler is also implemented."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Noise Marines blocker; catalog, model geometry, wargear, "
            "datasheet-ability and Thrill Seekers component evidence is complete."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_EMPERORS_CHILDREN_GROUP,
        datasheet="Flawless Blades",
        datasheet_id="000004089",
        ir_coverage="All consumed",
        supported_semantics=(
            "Daemonic Patrons uses an optional selected-to-fight decision, persists a Critical "
            "Wound 3+ threshold through the Fight phase, groups repeated uses into one liability "
            "per current rules unit, attributes enemy model destruction only to that unit's "
            "attacks in the current player's Fight phase, preserves Attached Unit component "
            "lineage, and destroys one controller-selected model through the shared "
            "destruction-reaction path if no qualifying enemy model was destroyed. The Thrill "
            "Seekers army-rule handler and the updated Blissblade Attacks characteristic are "
            "also implemented."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Flawless Blades blocker; catalog, model geometry, wargear, "
            "weapon-keyword, datasheet-ability, and Thrill Seekers component evidence is "
            "complete. The historical rollup token is `Playable`, but selected-game "
            "capabilities remain separate while detachment coverage is partial."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_VEHICLES_GROUP,
        datasheet="Chaos Land Raider",
        datasheet_id="000004082",
        ir_coverage="Bridge/catalog blocked",
        supported_semantics=(
            "Deadly Demise D6 and the Thrill Seekers army-rule handler are implemented paths; "
            "the source overlay adds the Frame keyword."
        ),
        semantics_needed="Assault Ramp post-Normal-move disembark and Charge eligibility.",
        catalog_blockers=_NO_GENERATED_SUPPORT_ROW,
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_VEHICLES_GROUP,
        datasheet="Chaos Rhino",
        datasheet_id="000004093",
        ir_coverage="All consumed",
        supported_semantics=(
            "Deadly Demise D3, Firing Deck 2, Thrill Seekers and the Frame keyword. "
            "Assault Vehicle allows post-Advance Rapid Disembark without charge permission. "
            "The passenger counts as having made a Normal move. The Court catalog admits "
            "12 eligible infantry and retains the disembarkation history after carrier removal."
        ),
        semantics_needed="None for the reviewed December Court loadout.",
        catalog_blockers=(
            "The raised-launcher envelope is provisional. Select actual starting cargo."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_VEHICLES_GROUP,
        datasheet="Chaos Spawn",
        datasheet_id="000004090",
        ir_coverage="All consumed",
        supported_semantics=(
            "Feel No Pain 5+, the fixed 6-inch PathWitness-backed Scuttling Horrors Normal "
            "move after an enemy move ends within 8 inches, and the Thrill Seekers army-rule "
            "handler are implemented source-backed paths; the source overlay applies the "
            "official updated trigger text."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Chaos Spawn blocker; catalog, model geometry, wargear, weapon-keyword, "
            "datasheet-ability, and Thrill Seekers component evidence is complete."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_VEHICLES_GROUP,
        datasheet="Maulerfiend",
        datasheet_id="000004091",
        ir_coverage="All consumed",
        supported_semantics=(
            "Deadly Demise D3, Glutton for Punishment's source-unit Hit modifier below "
            "Starting Strength and Wound modifier Below Half-strength, and the Thrill Seekers "
            "army-rule handler are implemented source-backed paths."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Maulerfiend blocker; catalog, model geometry, counted replacement "
            "wargear, weapon-keyword, datasheet-ability, and Thrill Seekers component evidence "
            "is complete."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_VEHICLES_GROUP,
        datasheet="Heldrake",
        datasheet_id="000004092",
        ir_coverage="Bridge/catalog blocked",
        supported_semantics=(
            "Deadly Demise D3, Hover, and the Thrill Seekers army-rule handler are implemented "
            "paths; the overlay applies Movement, Save, Objective Control, and Aircraft-removal "
            "updates."
        ),
        semantics_needed=(
            "Airborne Predator moved-over target detection with PathWitness evidence and its "
            "Fly-sensitive mortal-wound rolls."
        ),
        catalog_blockers=_NO_GENERATED_SUPPORT_ROW,
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_VEHICLES_GROUP,
        datasheet="Defiler",
        datasheet_id="000004208",
        ir_coverage="All consumed",
        supported_semantics=(
            "Deadly Demise D6, Revel in Desecration hit modifier, Scuttling Walker movement "
            "transit, and the exact Thrill Seekers source ability row are implemented and "
            "engine-consumed."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Defiler blocker; catalog, model geometry, wargear, weapon-keyword, "
            "datasheet-ability, and Thrill Seekers component evidence is complete. The "
            "historical rollup token is `Playable`, but selected-game capabilities remain "
            "separate while detachment coverage is partial."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_SLAANESH_DAEMONS_GROUP,
        datasheet="Daemon Prince of Slaanesh",
        datasheet_id="000004086",
        ir_coverage="All consumed",
        supported_semantics=(
            "Deadly Demise D3, Lord of Excess conditional Lone Operative, Excessive Vigour "
            "(Aura) charged-unit melee Armour Penetration aura, Ecstatic Death fight-on-death, "
            "and the Thrill Seekers army-rule handler are engine-consumed."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=(
            "No known Daemon Prince of Slaanesh blocker; catalog, model geometry, wargear, "
            "datasheet-ability, and Thrill Seekers component evidence is complete. The "
            "historical rollup token is `Playable`, but selected-game capabilities remain "
            "separate while detachment coverage is partial."
        ),
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_SLAANESH_DAEMONS_GROUP,
        datasheet="Daemon Prince of Slaanesh with Wings",
        datasheet_id="000004087",
        ir_coverage="Bridge/catalog blocked",
        supported_semantics=(
            "Deadly Demise D3, Deep Strike, Stimulated by Pain incoming Damage reduction, and "
            "the Thrill Seekers army-rule handler are implemented paths."
        ),
        semantics_needed=("Daemonic Destruction charge-end mortal wounds capped at six."),
        catalog_blockers=_NO_GENERATED_SUPPORT_ROW,
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_SLAANESH_DAEMONS_GROUP,
        datasheet="Daemonettes",
        datasheet_id="000004095",
        ir_coverage="Bridge/catalog blocked",
        supported_semantics=(
            "Deep Strike, Fights First, Daemonic Icon Leadership, Instrument of Chaos Charge "
            "modifier, and Pact of Excess mustering restrictions are implemented paths."
        ),
        semantics_needed=(
            "Horrifying Beauty Fight-start Battle-shock tests with the Below Half-strength "
            "modifier."
        ),
        catalog_blockers=_NO_GENERATED_SUPPORT_ROW,
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_SLAANESH_DAEMONS_GROUP,
        datasheet="Fiends",
        datasheet_id="000004096",
        ir_coverage="All known ability semantics consumed; catalog blocked",
        supported_semantics=(
            "Deep Strike, Soporific Musk Fall Back Desperate Escape tests and modifiers, and "
            "Pact of Excess mustering restrictions are implemented paths. Soporific Musk is "
            "engine-consumed through source-equivalent content-neutral RuleIR."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=_NO_GENERATED_SUPPORT_ROW,
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_SLAANESH_DAEMONS_GROUP,
        datasheet="Keeper of Secrets",
        datasheet_id="000004097",
        ir_coverage="Bridge/catalog blocked",
        supported_semantics=(
            "Deadly Demise D6, Deep Strike, hit-roll modifiers, Shining Aegis Save override, and "
            "Pact of Excess mustering restrictions are implemented generic paths."
        ),
        semantics_needed=(
            "Daemon Lord of Slaanesh (Aura) melee Armour Penetration for Legions of Excess units "
            "and exact Mesmerising Form source binding."
        ),
        catalog_blockers=_NO_GENERATED_SUPPORT_ROW,
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_SLAANESH_DAEMONS_GROUP,
        datasheet="Seekers",
        datasheet_id="000004098",
        ir_coverage="All known ability semantics consumed; catalog blocked",
        supported_semantics=(
            'Deep Strike, Scouts 9", Daemonic Icon Leadership, Instrument of Chaos Charge '
            "modifier, Unholy Speed Advance- and Charge-roll re-rolls, and Pact of Excess "
            "mustering restrictions are implemented paths. Unholy Speed is engine-consumed "
            "through source-equivalent content-neutral RuleIR."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=_NO_GENERATED_SUPPORT_ROW,
    ),
    EmperorsChildrenDatasheetReviewRow(
        group=_SLAANESH_DAEMONS_GROUP,
        datasheet="Shalaxi Helbane",
        datasheet_id="000004094",
        ir_coverage="All known ability semantics consumed; catalog blocked",
        supported_semantics=(
            "Deadly Demise D6, Deep Strike, No Prey Can Evade Advance- and Charge-roll re-rolls, "
            "Monarch of the Hunt deterministic quarry selection, Hit and Wound re-rolls, "
            "destruction tracking and reselection, and Pact of Excess mustering restrictions "
            "are implemented paths. Both datasheet abilities are engine-consumed through the "
            "same source-equivalent content-neutral RuleIR as Chaos Daemons Shalaxi."
        ),
        semantics_needed="None in the exact source ability rows.",
        catalog_blockers=_NO_GENERATED_SUPPORT_ROW,
    ),
)


def emperors_children_secondary_reference_audit_markdown(
    *,
    review_rows: tuple[tuple[str, str], ...],
) -> list[str]:
    audit = emperors_children_thirty_nine_k_pro_audit()
    review_by_id = dict(review_rows)
    observations_by_id = {row.source_datasheet_id: row for row in audit.datasheets}
    audited_review_rows = {
        source_id: row.source_datasheet_name for source_id, row in observations_by_id.items()
    }
    if review_by_id != audited_review_rows:
        raise ValueError(
            "Emperor's Children 39k PRO evidence must cover every reviewed datasheet exactly."
        )
    matched_assignments = sum(row.match_status == "matched" for row in audit.assignments)
    discrepancy_count = len(audit.assignment_discrepancies)
    audit_date = audit.provider.audit_date
    rendered_audit_date = f"{audit_date.day} {audit_date:%B %Y}"

    lines = [
        "",
        "## Secondary-reference Audit",
        "",
        (
            f"Observed {rendered_audit_date} from the verified "
            f"[Emperor's Children faction reference]({audit.provider.faction_url}). The "
            "provider is secondary corroboration only: the hashed GW Faction Pack and pinned "
            "predecessor snapshot above remain authoritative, and no provider content is loaded "
            "by the runtime."
        ),
        "",
        (
            "The checked-in [observation artifact](../../data/source_audits/39k_pro/"
            "emperors_children_2026_07_31.audit.json) retains the provider asset SHA-256 "
            f"`{audit.provider.asset_sha256}`, every source/provider datasheet identity, and "
            "every assignment-level comparison used below."
        ),
        "",
        (
            f"The retained non-Legends inventory matches all {len(audit.datasheets)} reviewed "
            f"datasheet names. Of {len(audit.assignments)} exact source assignment identities, "
            f"{matched_assignments} have observed provider relationships and {discrepancy_count} "
            "has a fail-closed discrepancy."
        ),
        "",
        "| Ability surface | Authoritative reviewed rows | 39k PRO assignment audit |",
        "| --- | ---: | --- |",
    ]
    for category, source_count, result in audit.ability_category_rows():
        lines.append(f"| {_markdown_text(category)} | {source_count} | {_markdown_text(result)} |")
    lines.extend(
        (
            "",
            "The retained July datasheet-delta observations compare as follows.",
            "",
            (
                "| Source operation | Subject | Field | Provider record | Provider parent | "
                "Comparison |"
            ),
            "| --- | --- | --- | --- | --- | --- |",
        )
    )
    for delta in audit.datasheet_deltas:
        lines.append(
            f"| `{delta.source_operation_id}` | {_markdown_text(delta.subject)} | "
            f"`{_markdown_text(delta.field)}` | "
            f"`{delta.observed_provider_record_kind}:{delta.observed_provider_record_id}` | "
            f"`{delta.observed_provider_datasheet_id}` | "
            f"{_markdown_text(delta.comparison_result)} |"
        )
    lines.append("")
    for discrepancy in audit.assignment_discrepancies:
        lines.extend(
            (
                (
                    f"**{_markdown_text(discrepancy.source_assignment_name)}:** "
                    f"{_markdown_text(discrepancy.discrepancy_reason)} This is a historical "
                    "provider comparison. The current preferred App capture supersedes "
                    "Fulgrim Serpentine with MOBILE; the current catalog does not grant "
                    "the retired rule."
                ),
                "",
            )
        )
    lines.extend(
        (
            "| Source datasheet | Source ID | Observed provider identity | Comparison |",
            "| --- | --- | --- | --- |",
        )
    )
    for source_id, datasheet_name in sorted(
        review_by_id.items(), key=lambda item: (item[1].lower(), item[0])
    ):
        observation = observations_by_id[source_id]
        lines.append(
            f"| {_markdown_text(datasheet_name)} | `{source_id}` | "
            f"[{_markdown_text(observation.observed_provider_name)}]"
            f"({observation.observed_provider_url}) | "
            f"`{observation.comparison_result}` |"
        )
    return lines


_DETACHMENT_PDF_REFERENCE_BY_ID = {
    "elegant-brutes": "Physical PDF page 2",
    "frenzied-host": "Physical PDF page 3",
    "spectacle-of-slaughter": "Physical PDF page 4",
    "court-of-the-phoenician": "Physical PDF pages 5-6",
}

_DETACHMENT_CONTENT_BY_ID = {
    "elegant-brutes": (
        ("Eager to Kill",),
        ("Cacophonic Accompaniment", "Frenzied Ferocity Upgrade"),
        ("Delight in Agony", "Psychedelic Soulflame", "Warp Plunge"),
    ),
    "frenzied-host": (
        ("Frantic Focus",),
        ("Euphoric Crown", "Howling Plate"),
        ("Possessive Mania", "Agonised Cacophony", "Absolute Sensory Overload"),
    ),
    "spectacle-of-slaughter": (
        ("Entitled to Victory",),
        ("Eager Patrons Upgrade", "Beguiling Grotesquerie Upgrade"),
        ("Honour Is for Fools", "Single-minded Strike", "Intoxicated by Triumph"),
    ),
    "court-of-the-phoenician": (
        ("Sensational Performance", "Master of the Pageant"),
        ("Tears of the Phoenix", "Exalted Patron", "Soulstain Made Manifest", "Spiritsliver"),
        (
            "Contemptuous Disregard",
            "Prideful Superiority",
            "Sinuous Breach",
            "Close-quarters Excruciation",
            "Euphoric Inspiration",
            "Catalytic Stimulus",
        ),
    ),
}

# Phase17E has the two rule slots but none of the December option rows.
_DECEMBER_DISPOSITIONS = {"elegant-brutes": "take-and-hold", "frenzied-host": "reconnaissance"}
EC_DECEMBER_ENHANCEMENTS = tuple(
    (key.replace("-", " ").title(), name, True)
    for key in _DECEMBER_DISPOSITIONS
    for name in _DETACHMENT_CONTENT_BY_ID[key][1]
)
EC_DECEMBER_STRATAGEMS = tuple(
    (key.replace("-", " ").title(), name, True)
    for key in _DECEMBER_DISPOSITIONS
    for name in _DETACHMENT_CONTENT_BY_ID[key][2]
)


# The historical import skipped these options under "slaanesh-s-chosen".
_CHOSEN = "Slaanesh's Chosen"


def chosen_source_options() -> tuple[tuple[str, ...], tuple[str, ...]]:
    chosen = observed_cards()["slaaneshs-chosen"]
    return chosen.enhancement_names, tuple(name for name, _ in chosen.stratagem_costs)


def december_source_summary(detachments: tuple[tuple[str, str], ...]) -> list[str]:
    """Keep rule and option coverage separate from source admission."""
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

    package = mfm_2026_12.source_package()
    faction = package.faction_by_id(EMPERORS_CHILDREN_FACTION_ID)
    rows = {d.detachment_id: d for d in faction.detachments}
    lines = [
        "[Emperor\u2019s Children faction pack v1.4, 9 December 2026]"
        "(https://assets.warhammer-community.com/eng_09-12_warhammer_40000_faction_pack_"
        "emperor_s_children-o6qrh1sdv7-x6x4lzlllh.pdf) · "
        f"[MFM {package.source_version}]({package.source_url}) · "
        "[Retained v1008 cards](../../src/warhammer40k_core/rules/source_packages/"
        "warhammer_40000_11th/december_2026/ec-detachments.json)",
        "",
        "The [four rendered cards](../../src/warhammer40k_core/rules/source_packages/"
        "warhammer_40000_11th/december_2026/ec-additional-detachments.json) agree with the "
        f"[Chrome observations](../../{CAPTURE}) on rule text and the MFM on dispositions, DP "
        "and all 16 Enhancement costs. The faction pack updates and FAQ are on pages 9 and 10.",
        "",
        "| December detachment | DP | Force dispositions | Executable here |",
        "| --- | ---: | --- | --- |",
    ]
    inventory = observed_cards()
    if not inventory.keys() <= {key for key, _ in detachments}:
        raise ValueError("A December detachment is missing from the support report.")
    for key, name in detachments:
        if key not in inventory:
            continue
        row = rows[key]
        if row.name != name.upper() or row.detachment_point_cost is None:
            raise ValueError(f"December identity or price mismatch for {key}.")
        url = inventory[key].source_url
        dispositions = ", ".join(row.allowed_force_disposition_ids)
        status = {
            "peerless-bladesmen": (
                "Exquisite Swordsmanship, all four Enhancements and all six Stratagems"
            ),
            "rapid-evisceration": (
                "Mechanised Murder and Ceaseless Onslaught. "
                "[Chaos Rhino](https://www.40k.app/1008/"
                "factions/emperors-children/units/chaos-rhino) "
                "is also in the ordinary Court catalog. Its [provisional kit geometry]"
                "(../../data/source_audits/emperors_children_2026_12/chaos-rhino-geometry.json) "
                "uses a 115 \u00d7 75 mm footprint and 75 mm overall height. Exhaust and launcher "
                "positions are unmodeled. Choose eligible starting passengers before muster."
            ),
            "carnival-of-excess": "Source only. Requires allied mustering and Empowered effects.",
            "slaaneshs-chosen": (
                "Source only. Requires modifier choices and Favoured Champions transfers."
            ),
        }[key]
        lines.append(
            f"| [{name}]({url}) | {row.detachment_point_cost} | {dispositions} | {status} |"
        )
    return lines


def december_card_counts() -> tuple[int, int, int]:
    """Check the opt-in inventory before including its counts in either report."""
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        ec_detachments_v1008 as ec,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

    ec.source_audit()
    faction = mfm_2026_12.source_package().faction_by_id(ec.FACTION)
    rows = {d.detachment_id: d for d in faction.detachments if d.detachment_id in ec.RULES}
    if rows.keys() != _DECEMBER_DISPOSITIONS.keys():
        raise ValueError("December detachment inventory changed.")
    for key, row in rows.items():
        rules, enhancements, stratagems = _DETACHMENT_CONTENT_BY_ID[key]
        if (
            row.allowed_force_disposition_ids != (_DECEMBER_DISPOSITIONS[key],)
            or tuple(name.lower().replace(" ", "-") for name in rules) != (ec.RULES[key],)
            or set(enhancements)
            != {e.name.replace("(Upgrade)", "Upgrade") for e in row.enhancements}
            or {s.upper() for s in stratagems} != {c.name for c in ec.CARDS if c.detachment == key}
        ):
            raise ValueError(f"December support inventory changed for {key}.")
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import ec_additional_v1008

    ec_additional_v1008.faction_package()
    return (
        len(rows) + len(ec_additional_v1008.RULES),
        len(EC_DECEMBER_ENHANCEMENTS) + len(ec_additional_v1008.PEERLESS_ENHANCEMENTS),
        len(EC_DECEMBER_STRATAGEMS)
        + len(ec_additional_v1008.PEERLESS_CARDS)
        + len(ec_additional_v1008.RAPID_CARDS),
    )


_DETACHMENT_SEMANTICS_NEEDED_BY_ID = {
    "carnival-of-excess": (
        "IR still needed: Legions of Excess mustering limits, reciprocal six-inch Empowered "
        "states, Sustained Hits 1 grants, and the upgraded Critical Hit threshold for weapons "
        "that already have Sustained Hits."
    ),
    "coterie-of-the-conceited": (
        "IR still needed: battle-round pledge selection, a replay-safe Pact point ledger, failed-"
        "pledge mortal wounds, and the cumulative Hit, Wound, weapon-keyword, and Critical Hit "
        "threshold bonuses."
    ),
    "peerless-bladesmen": (
        "IR still needed: after charging, a unit selected to fight must choose between Lethal Hits "
        "and Sustained Hits 1 for its melee weapons while resolving those attacks."
    ),
    "rapid-evisceration": (
        "IR still needed: Transport models and models that disembarked this turn must reroll Hit "
        "rolls of 1 and Wound rolls of 1, using the Faction Pack's updated Mechanised Murder text."
    ),
    "slaaneshs-chosen": (
        "IR still needed: Character movement-modifier immunity, deterministic Favoured Champions "
        "ownership transfers after destruction, and Favoured Champions Wound-roll rerolls."
    ),
}

_RULES_UPDATE_ROWS = (
    (
        "Detachment",
        "Carnival of Excess - Empyric Suffusion",
        "Heroic Intervention targeting the bearer's unit costs 1CP less.",
    ),
    (
        "Detachment",
        "Coterie of the Conceited - Armour of Abhorrence",
        "Worsen incoming Armour Penetration by 1 until the attacking unit finishes its attacks.",
    ),
    (
        "Detachment",
        "Mercurial Host - Dark Vigour",
        "The Stratagem's target range changes from 9 inches to 8 inches.",
    ),
    (
        "Detachment",
        "Peerless Bladesmen - Faultless Opportunist",
        "Heroic Intervention can be reused on the bearer's unit, costs 1CP less, and does not "
        "block other uses that phase.",
    ),
    (
        "Detachment",
        "Rapid Evisceration - On to the Next",
        "At the end of the Fight phase, a unit that destroyed an enemy can embark in an eligible "
        "friendly Transport.",
    ),
    (
        "Detachment",
        "Rapid Evisceration - Mechanised Murder",
        "Transport models and models that disembarked this turn reroll Hit rolls of 1 and Wound "
        "rolls of 1.",
    ),
    (
        "Detachment",
        "Slaanesh's Chosen - Vengeful Surge",
        "The unit makes a D6-inch surge move; non-Favoured Champions can reroll the distance.",
    ),
    (
        "Detachment",
        "Slaanesh's Chosen - Refusal to be Outdone",
        "A nearby Character that declares a charge rerolls the Charge roll and must finish engaged "
        "with one of the specified enemy units.",
    ),
    (
        "Datasheet",
        "Chaos Spawn - Scuttling Horrors",
        "After an enemy ends a move within 8 inches, an unengaged unit can make a Normal move of "
        "up to 6 inches.",
    ),
    (
        "Datasheet",
        "Chaos Terminators - Lethal Obsession",
        "After shooting, track a hit enemy for a charge reroll that must finish engaged with that "
        "enemy.",
    ),
    (
        "Datasheet",
        "Flawless Blades - Blissblade",
        "The weapon's Attacks characteristic changes to 4.",
    ),
    (
        "Datasheet",
        "Fulgrim - MOBILE",
        "Current source grants MOBILE through the generic classified-terrain authority; "
        "Serpentine is retired.",
    ),
    (
        "Datasheet",
        "Heldrake",
        "Movement becomes 12 inches, Save becomes 3+, Objective Control becomes '-', and the "
        "Aircraft keyword is removed.",
    ),
    (
        "Datasheet",
        "Infractors and Tormentors - power sword",
        "The weapon's Strength characteristic changes to 5.",
    ),
    (
        "Datasheet",
        "Chaos Land Raider and Chaos Rhino",
        "Both datasheets gain the Frame keyword.",
    ),
)

_FAQ_ROWS = (
    (
        "Coterie of the Conceited",
        "Unbound Arrogance can be used while the Warlord is off the battlefield; the pledge rises "
        "from 0 to 1.",
    ),
    (
        "Noise Marines",
        "Terrifying Crescendo can affect the same enemy unit more than once, so its test modifiers "
        "stack.",
    ),
    (
        "Carnival of Excess",
        "Daemonic Empowerment makes an unmodified Hit roll of 5+ a Critical Hit even when the "
        "weapon already has a higher Sustained Hits value.",
    ),
)


def emperors_children_faction_pack_review_markdown(
    *,
    detachment_rows: tuple[tuple[str, str, str, int, bool, bool], ...],
) -> list[str]:
    lines = [
        "",
        "## Faction Pack Review",
        "",
        (
            "The PDF references, updates and FAQ below describe the historical June pack v1.0. "
            "The July ledger records later source changes. Elegant Brutes and Frenzied Host "
            "use the opt-in December v1008 rules and MFM v1.7 dispositions."
        ),
        "",
        "### Detachments in the Faction Pack",
        "",
        (
            "The 11th-edition source catalog marks Elegant Brutes, Frenzied Host, and Spectacle "
            "of Slaughter as new. The pack also reprints Court of the Phoenician with its complete "
            "detachment rule, Enhancements, and Stratagems."
        ),
        "",
        (
            "| Detachment | New for 11th | PDF reference | Force Disposition | Detachment points | "
            "Rules | Enhancements | Stratagems | Semantic execution |"
        ),
        "| --- | --- | --- | --- | ---: | --- | --- | --- | --- |",
    ]
    rows_by_id = {row[0]: row for row in detachment_rows}
    for detachment_id in _DETACHMENT_PDF_REFERENCE_BY_ID:
        source_row = rows_by_id.get(detachment_id)
        if source_row is None:
            raise ValueError(
                "Emperor's Children Faction Pack detachment review is missing a source row."
            )
        _, name, force_disposition, points, is_new, supported = source_row
        rules, enhancements, stratagems = _DETACHMENT_CONTENT_BY_ID[detachment_id]
        status = "Implemented" if supported else "Still needs semantic support"
        if detachment_id in _DECEMBER_DISPOSITIONS:
            if not supported:
                raise ValueError("December detachment is missing runtime evidence.")
            force_disposition = _DECEMBER_DISPOSITIONS[detachment_id]
            status = "Implemented (v1008 opt-in)"
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(name),
                    "Yes" if is_new else "No - reprinted/updated",
                    _DETACHMENT_PDF_REFERENCE_BY_ID[detachment_id],
                    f"`{_markdown_text(force_disposition)}`",
                    str(points),
                    _markdown_line_list(rules),
                    _markdown_line_list(enhancements),
                    _markdown_line_list(stratagems),
                    status,
                )
            )
            + " |"
        )
    lines.extend(
        (
            "",
            (
                "The December v1.4 PDF retains a HOST restriction. The pinned Frenzied Host "
                "card omits it and the observed app does not enforce it. "
                "Pairing checks are unchanged."
            ),
        )
    )
    lines.extend(
        (
            "",
            "### Rules Updates",
            "",
            (
                "Physical PDF page 9 carries forward the following predecessor-to-11th-edition "
                "changes. The summaries identify the effective rule shape without making a "
                "separate engine-support claim."
            ),
            "",
            "| Scope | Rule or profile | Effective update |",
            "| --- | --- | --- |",
        )
    )
    for scope, subject, summary in _RULES_UPDATE_ROWS:
        lines.append(
            f"| {_markdown_text(scope)} | {_markdown_text(subject)} | {_markdown_text(summary)} |"
        )
    lines.extend(
        (
            "",
            "### FAQ Clarifications",
            "",
            "Physical PDF page 10 records three interaction clarifications.",
            "",
            "| Subject | Clarification |",
            "| --- | --- |",
        )
    )
    for subject, clarification in _FAQ_ROWS:
        lines.append(f"| {_markdown_text(subject)} | {_markdown_text(clarification)} |")
    return lines


def emperors_children_semantic_snapshot_markdown(
    *,
    detachment_rows: tuple[tuple[str, bool], ...],
    enhancement_rows: tuple[tuple[str, str, bool], ...],
    stratagem_rows: tuple[tuple[str, str, bool], ...],
) -> list[str]:
    december_names = {row[0] for row in EC_DECEMBER_ENHANCEMENTS}
    if any(name in december_names for name, _, _ in (*enhancement_rows, *stratagem_rows)):
        raise ValueError("The base inventory overlaps December opt-in cards.")
    if any(name == _CHOSEN for name, _, _ in (*enhancement_rows, *stratagem_rows)):
        raise ValueError("Reconcile newly imported Chosen options before counting them.")
    enhancements, stratagems = chosen_source_options()
    enhancement_rows += EC_DECEMBER_ENHANCEMENTS + tuple(
        (_CHOSEN, name, False) for name in enhancements
    )
    stratagem_rows += EC_DECEMBER_STRATAGEMS + tuple((_CHOSEN, name, False) for name in stratagems)
    # The previous import joined the first two words of this title.
    stratagem_rows = tuple(
        (name, "ON TO THE NEXT", supported)
        if (name, title) == ("Rapid Evisceration", "ONTO THE NEXT")
        else (name, title, supported)
        for name, title, supported in stratagem_rows
    )
    for card in observed_cards().values():
        label = card.label
        for rows, titles in (
            (enhancement_rows, card.enhancement_names),
            (stratagem_rows, tuple(title for title, _ in card.stratagem_costs)),
        ):
            if sorted(
                title for name, title, supported in rows if name == label and not supported
            ) != sorted(titles):
                raise ValueError(f"Reconcile v1008 options for {label}.")
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import ec_additional_v1008

    peerless_options = {key.replace("-", " ") for key in ec_additional_v1008.PEERLESS_ENHANCEMENTS}
    peerless_cards = {card.name for card in ec_additional_v1008.PEERLESS_CARDS}
    rapid_cards = {card.name for card in ec_additional_v1008.RAPID_CARDS}
    enhancement_rows = tuple(
        (
            name,
            title,
            supported or (name == "Peerless Bladesmen" and title.lower() in peerless_options),
        )
        for name, title, supported in enhancement_rows
    )
    stratagem_rows = tuple(
        (
            name,
            title,
            supported
            or (name == "Peerless Bladesmen" and title in peerless_cards)
            or (name == "Rapid Evisceration" and title in rapid_cards),
        )
        for name, title, supported in stratagem_rows
    )
    lines = [
        "",
        "## Semantic Support Snapshot",
        "",
        (
            "Elegant Brutes and Frenzied Host include the opt-in v1008 rules, Enhancements and "
            "Stratagems. Source-only options use the v1008 inventory. Rapid Evisceration's "
            "On to the Next appears as ONTO THE NEXT in the historical import."
        ),
        "",
        "### Detachments",
        "",
        "| Implemented detachment rules | Still needs semantic support |",
        "| --- | --- |",
        (
            f"| {_markdown_line_list(name for name, supported in detachment_rows if supported)} | "
            f"{_markdown_line_list(name for name, supported in detachment_rows if not supported)} |"
        ),
    ]
    lines.extend(_exact_source_rows_snapshot_markdown("Enhancements", enhancement_rows))
    lines.extend(_exact_source_rows_snapshot_markdown("Stratagems", stratagem_rows))
    return lines


def emperors_children_detachment_semantics_needed(detachment_id: str) -> str:
    description = _DETACHMENT_SEMANTICS_NEEDED_BY_ID.get(detachment_id)
    if description is None:
        raise ValueError(
            "Unsupported Emperor's Children detachment is missing an IR-semantics-needed "
            "description."
        )
    return description


def emperors_children_datasheet_support_markdown(
    *,
    review_rows: tuple[tuple[str, str, str, str | None], ...],
    generated_support_datasheet_ids: frozenset[str],
) -> list[str]:
    review_by_id = {row[0]: row for row in review_rows}
    expected_by_id = {row.datasheet_id: row for row in _DATASHEET_REVIEW_ROWS}
    if review_by_id.keys() != expected_by_id.keys():
        raise ValueError(
            "Emperor's Children datasheet semantic review must cover every manifest row exactly."
        )
    if generated_support_datasheet_ids != frozenset(
        {
            "000004077",
            "000004078",
            "000004079",
            "000004080",
            "000004081",
            "000004083",
            "000004084",
            "000004085",
            "000004086",
            "000004088",
            "000004089",
            "000004090",
            "000004091",
            "000004208",
        }
    ):
        raise ValueError(
            "Emperor's Children generated support-row inventory changed; review the custom "
            "datasheet evidence before regenerating documentation."
        )
    for datasheet_id, (_, datasheet_name, _, _) in review_by_id.items():
        if datasheet_name != expected_by_id[datasheet_id].datasheet:
            raise ValueError(
                "Emperor's Children datasheet semantic review name drifted from the manifest."
            )

    lines: list[str] = []
    for group, intro in _DATASHEET_GROUP_INTROS.items():
        lines.extend(
            (
                f"### {group}",
                "",
                (
                    f"{intro} `All consumed` means every known non-core datasheet or wargear "
                    "ability is consumed by an engine runtime host. `IR parsed; host needed` "
                    "means the exact text compiles to structured IR but at least one semantic "
                    "lacks a phase or query consumer. `Unsupported IR` means at least one exact "
                    "ability has blocking parser diagnostics. `Bridge/catalog blocked` means "
                    "source normalization or generated catalog evidence prevents a safe "
                    "playability claim."
                ),
                "",
                (
                    "| Datasheet | Source basis | IR coverage | Supported semantics | "
                    "IR semantics still needed | Bridge / catalog blockers |"
                ),
                "| --- | --- | --- | --- | --- | --- |",
            )
        )
        for row in sorted(
            (review_row for review_row in _DATASHEET_REVIEW_ROWS if review_row.group == group),
            key=lambda review_row: (review_row.datasheet.lower(), review_row.datasheet_id),
        ):
            _, _, treatment, pdf_page_reference = review_by_id[row.datasheet_id]
            lines.append(
                "| "
                + " | ".join(
                    (
                        f"{_markdown_text(row.datasheet)} (`{row.datasheet_id}`)",
                        _markdown_text(
                            _datasheet_source_basis(
                                treatment=treatment,
                                pdf_page_reference=pdf_page_reference,
                            )
                        ),
                        _markdown_text(row.ir_coverage),
                        _markdown_text(row.supported_semantics),
                        _markdown_text(row.semantics_needed),
                        _markdown_text(row.catalog_blockers),
                    )
                )
                + " |"
            )
        lines.append("")
    return lines[:-1]


def _datasheet_source_basis(*, treatment: str, pdf_page_reference: str | None) -> str:
    if treatment == "complete_pdf":
        expected = "Complete Datasheet, physical PDF pages 7-8"
        if pdf_page_reference != expected:
            raise ValueError("Emperor's Children complete datasheet page reference drifted.")
        return "PDF pages 7-8; supersedes the pinned predecessor row."
    if treatment == "rules_update":
        expected = "Rules Updates, physical PDF page 9"
        if pdf_page_reference != expected:
            raise ValueError("Emperor's Children Rules Update page reference drifted.")
        return "Pinned predecessor row plus PDF Rules Updates, physical page 9."
    if treatment == "unchanged_predecessor":
        if pdf_page_reference is not None:
            raise ValueError("Unchanged Emperor's Children rows must not cite a PDF page.")
        return "Pinned predecessor row; not reprinted or updated in the PDF."
    raise ValueError(f"Unsupported Emperor's Children datasheet source treatment {treatment!r}.")


def _exact_source_rows_snapshot_markdown(
    title: str,
    rows: tuple[tuple[str, str, bool], ...],
) -> list[str]:
    lines = [
        "",
        f"### {title}",
        "",
        "| Detachment | Runtime supported / executable | Still source-only / blocked |",
        "| --- | --- | --- |",
    ]
    for detachment_name in sorted({row[0] for row in rows}):
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(detachment_name),
                    _markdown_line_list(
                        sorted(
                            rule_name
                            for row_detachment, rule_name, supported in rows
                            if row_detachment == detachment_name and supported
                        )
                    ),
                    _markdown_line_list(
                        sorted(
                            rule_name
                            for row_detachment, rule_name, supported in rows
                            if row_detachment == detachment_name and not supported
                        )
                    ),
                )
            )
            + " |"
        )
    return lines


def _markdown_line_list(values: Iterable[str]) -> str:
    rendered = tuple(_markdown_text(value) for value in values)
    return "<br>".join(rendered) if rendered else "None"


def _markdown_text(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")
