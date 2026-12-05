# Chaos Daemons: detailed faction audit

[Readable guide](../guides/chaos-daemons.md) · [Roadmap and field gates](../../FACTION_RULES_REMEDIATION_ROADMAP.md)

Observed on 5 September 2026. This evidence index records source presence and historical implementation candidates; it does not certify current execution. The main guide is the normal starting point. Expand only the detachment or unit being worked on.

`E` = baseline report classifies the row as executable; `Source` = recorded without that classification; `Missing` = no matching row. These are separate from the source labels shown below; discrepancies require F-EVID-01 review. Each status still needs source-ID, current wording, lifecycle, and replay verification. All unit field gates remain open until the evidence required in the roadmap is recorded.

## Army-rule inventory

[40k.app army rules](https://www.40k.app/factions/chaos-daemons/army-rules)

The Shadow of Chaos; DAEMONIC MANIFESTATION; DAEMONIC TERROR; Daemonic Pact.

## Detachment inventories

<a id="detachment-blood-legion"></a>
<details><summary>Blood Legion — 4 Enhancements, 6 Stratagems</summary>

[Current detachment](https://www.40k.app/factions/chaos-daemons/detachments/blood-legion) · 2 DP · Purge the Foe

Rule headings: Murdercall; Blood Tainted.

Open gates: F03 rule semantics, force-disposition eligibility, DP validation, bearer restrictions, CP timing, targets, durations, decisions, and replay.

| Kind | Name | Cost | Baseline execution | Source label | Behavior / next work |
| --- | --- | --- | --- | --- | --- |
| Enhancement / Upgrade | Brazenmaw | 15 pts | E | source_only | Review exact source effect; revalidate baseline execution |
| Enhancement / Upgrade | Fury’s Cage | 20 pts | E | engine_consumed | Review hit modifiers, wound modifiers; revalidate baseline execution |
| Enhancement / Upgrade | Gateway Unto Damnation | 10 pts | E | source_only | Review exact source effect; revalidate baseline execution |
| Enhancement / Upgrade | Slaughterthirst (Aura) | 25 pts | E | source_only | Review exact source effect; revalidate baseline execution |
| Stratagem | Wrath Undeniable | 1 CP | Source | source_only | Current execution: `executable_generic_ir` (July faction pack, p. 124). The selected-as-target Fight window grants an eligible Khorne Daemon unit a phase-long 4+ melee-casualty Fight-on-Death effect under core 05.04.05. |
| Stratagem | Gore-hungry Onslaught | 1 CP | Source | source_only | Current execution: `executable_generic_ir` (June and July faction packs, p. 124). A friendly Legiones Daemonica Khorne rules unit (including an attached formation) can move through terrain, including on nonlevel paths, for the rest of its own Movement or Charge phase. Use before selection or after a settled Advance or Charge roll, before proposing movement. No MOBILE or FLY keyword, endpoint, model-collision, or distance override is granted. |
| Stratagem | Skulls Beget Blood | 1 CP | Source | source_only | Current generic RuleIR offers a visible, unengaged enemy within 8 inches of a qualifying friendly unit during its Shooting phase. Six D6 cause one mortal wound per 4+. |
| Stratagem | Blood Begets Skulls | 1 CP | Source | source_only | Current generic RuleIR grants one eligible unselected unit permission to charge after Advancing until phase end. |
| Stratagem | Fool’s Flight | 2 CP | Source | source_only | Still blocked (July faction pack, p. 124): needs a reactive Charge during the opponent’s Movement phase. The just-moved enemy sets the 6-inch eligibility check; the Charge target pool is any enemy that Fell Back that phase within the applicable maximum. |
| Stratagem | Sheathed In Brass | 1 CP | Source | source_only | Current generic RuleIR applies the phase-long 3+ armour Save to one eligible unit selected as a target. |

Observation SHA-256: `ce63ef3711d6eb08ef9e568fdf44f004d491c4d22aeba92b28c96acbd6f784e4`.

</details>

<a id="detachment-cavalcade-of-chaos"></a>
<details><summary>Cavalcade of Chaos — 2 Enhancements, 3 Stratagems</summary>

[Current detachment](https://www.40k.app/factions/chaos-daemons/detachments/cavalcade-of-chaos) · 1 DP · Disruption

Rule headings: Unholy Avalanche.

Open gates: F03 rule semantics, force-disposition eligibility, DP validation, bearer restrictions, CP timing, targets, durations, decisions, and replay.

| Kind | Name | Cost | Baseline execution | Source label | Behavior / next work |
| --- | --- | --- | --- | --- | --- |
| Enhancement / Upgrade | Apocalyptic Steeds (Upgrade) | 10 pts | E | source_only | Review exact source effect; revalidate baseline execution |
| Enhancement / Upgrade | Soul-shattering Charge (Upgrade) | 10 pts | E | source_only | Review movement; revalidate baseline execution |
| Stratagem | From Beyond the Veil | 2 CP | E | engine_consumed | Grants the eligible Strategic Reserves unit an ingress move at Movement end |
| Stratagem | Inescapable Manifestations | 1 CP | E | engine_consumed | Review movement; revalidate baseline execution |
| Stratagem | Warp-riders | 1 CP | E | engine_consumed | Review movement; revalidate baseline execution |

The September 30 Chaos Daemons Faction Pack identifies itself as v1.2. Its page 120 reprint and first-page erratum set From Beyond the Veil to 2 CP. The Movement-end window, MOUNTED and LEGIONES DAEMONICA restrictions, and Strategic Reserves ingress still use the existing generic ingress handler. The retained 40k.app update index dates snapshot v995 to October 16, 2026. The October 14, 2026 MFM v1.6 supplies roster points and Detachment Points. [September Chaos Daemons Faction Pack](https://assets.warhammer-community.com/eng_30-09_wh40k_faction_pack_chaos_daemons-e67vyzvv3x-mownb49uc3.pdf)

The `chaos_daemons_v995_catalog_correction_2026_12` source package applies the reviewed September Stratagem metadata to versioned Cavalcade and Monster Mash catalog views. Verify the generated correction with `uv run python tools/generate_chaos_daemons_v995_stratagem_correction.py --check`.

Observation SHA-256: `2f89565967d16c504f6237420bb194584853ed323a774e86cd871efbe6feb394`.

</details>

<a id="detachment-daemonic-incursion"></a>
<details><summary>Daemonic Incursion — 4 Enhancements, 6 Stratagems</summary>

[Current detachment](https://www.40k.app/factions/chaos-daemons/detachments/daemonic-incursion) · 3 DP · Take and Hold

Rule headings: Warp Rifts.

Open gates: F03 rule semantics, force-disposition eligibility, DP validation, bearer restrictions, CP timing, targets, durations, decisions, and replay.

| Kind | Name | Cost | Baseline execution | Source label | Behavior / next work |
| --- | --- | --- | --- | --- | --- |
| Enhancement / Upgrade | A’rgath, The King of Blades | 20 pts | E | engine_consumed | Review Strength changes; revalidate baseline execution |
| Enhancement / Upgrade | Soulstealer | 15 pts | E | engine_consumed | Review exact source effect; revalidate baseline execution |
| Enhancement / Upgrade | The Endless Gift | 30 pts | E | engine_consumed | Review wound prevention; revalidate baseline execution |
| Enhancement / Upgrade | The Everstave | 25 pts | E | engine_consumed | Review Strength changes; revalidate baseline execution |
| Stratagem | Corrupt Realspace | 1 CP | E | engine_consumed | Review exact source effect; revalidate baseline execution |
| Stratagem | Draught of Terror | 1 CP | E | engine_consumed | Review rerolls, AP changes, Leadership / Battle-shock, wound modifiers; revalidate baseline execution |
| Stratagem | Warp Surge | 1 CP | E | engine_consumed | Review exact source effect; revalidate baseline execution |
| Stratagem | Denizens of the Warp | 1 CP | E | engine_consumed | Review reserves / setup, movement; revalidate baseline execution |
| Stratagem | The Realm of Chaos | 1 CP | E | engine_consumed | Review reserves / setup, movement; revalidate baseline execution |
| Stratagem | Daemonic Invulnerability | 1 CP | E | engine_consumed | Review rerolls, invulnerable saves; revalidate baseline execution |

Observation SHA-256: `227329bb66243f495d9f861b51165ad3ead3c552ba83a6a8089f2fbf57ebf851`.

</details>

<a id="detachment-legion-of-excess"></a>
<details><summary>Legion of Excess — 4 Enhancements, 6 Stratagems</summary>

[Current detachment](https://www.40k.app/factions/chaos-daemons/detachments/legion-of-excess) · 2 DP · Priority Assets

Rule headings: Beguiling Aura; Seductive Gambit.

Open gates: F03 rule semantics, force-disposition eligibility, DP validation, bearer restrictions, CP timing, targets, durations, decisions, and replay.

| Kind | Name | Cost | Baseline execution | Source label | Behavior / next work |
| --- | --- | --- | --- | --- | --- |
| Enhancement / Upgrade | Avatar of Perfection | 15 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Enhancement / Upgrade | Dreaming Crown (Aura) | 30 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Enhancement / Upgrade | False Majesty (Aura) | 30 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Enhancement / Upgrade | Soul Glutton | 10 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Thieves of Pain | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Archagonists | 2 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Sensory Excruciation | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Phantasmal Longing | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Cavalcade of Blades | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Overwhelming Excess | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |

Observation SHA-256: `1702e16b6070f96cacc83783ab5e01d653811cc4cae3869e00cab07536d594cb`.

</details>

<a id="detachment-lords-of-the-warp"></a>
<details><summary>Lords of the Warp — 1 Enhancements, 4 Stratagems</summary>

[Current detachment](https://www.40k.app/factions/chaos-daemons/detachments/lords-of-the-warp) · 1 DP · Take and Hold

Rule headings: Loci of Power.

Open gates: F03 rule semantics, force-disposition eligibility, DP validation, bearer restrictions, CP timing, targets, durations, decisions, and replay.

| Kind | Name | Cost | Baseline execution | Source label | Behavior / next work |
| --- | --- | --- | --- | --- | --- |
| Enhancement / Upgrade | Swollen with Power (Upgrade) | 10 pts | E | source_only | Review exact source effect; revalidate baseline execution |
| Stratagem | Carnival of Excess | 1 CP | E | engine_consumed | Review exact source effect; revalidate baseline execution |
| Stratagem | Call to Murder | 1 CP | E | engine_consumed | Review movement; revalidate baseline execution |
| Stratagem | skirling magicks | 1 CP | E | engine_consumed | Review ability grants; revalidate baseline execution |
| Stratagem | Bilious Blessing | 1 CP | E | engine_consumed | Review exact source effect; revalidate baseline execution |

Observation SHA-256: `730c1eb78e9c8bd6f02075fd694a0951744704ddd2591a49f9d0d4f9a24dd559`.

</details>

<a id="detachment-plague-legion"></a>
<details><summary>Plague Legion — 4 Enhancements, 6 Stratagems</summary>

[Current detachment](https://www.40k.app/factions/chaos-daemons/detachments/plague-legion) · 2 DP · Take and Hold

Rule headings: Melancholic Miasma.

Open gates: F03 rule semantics, force-disposition eligibility, DP validation, bearer restrictions, CP timing, targets, durations, decisions, and replay.

| Kind | Name | Cost | Baseline execution | Source label | Behavior / next work |
| --- | --- | --- | --- | --- | --- |
| Enhancement / Upgrade | Cankerblight (Aura) | 15 pts | Missing | No row | Pin exact source, map semantics, add lifecycle consumer and regression |
| Enhancement / Upgrade | Droning Shroud (Aura) | 35 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Enhancement / Upgrade | Font of Spores (Aura) | 20 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Enhancement / Upgrade | Maggot Maws | 15 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Seeping Virulence | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Fever Visions | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Foetid Resurgence | 2 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Rot and Renewal | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Murkshadows | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Plague of Woes | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |

Observation SHA-256: `73b53557461ebd6e74a304d071ba19b1e0226882e0bc651f7ca047a5ce40e775`.

</details>

<a id="detachment-scintillating-legion"></a>
<details><summary>Scintillating Legion — 4 Enhancements, 6 Stratagems</summary>

[Current detachment](https://www.40k.app/factions/chaos-daemons/detachments/scintillating-legion) · 2 DP · Priority Assets

Rule headings: Fates In Flux.

Open gates: F03 rule semantics, force-disposition eligibility, DP validation, bearer restrictions, CP timing, targets, durations, decisions, and replay.

| Kind | Name | Cost | Baseline execution | Source label | Behavior / next work |
| --- | --- | --- | --- | --- | --- |
| Enhancement / Upgrade | Improbable Shield (Aura) | 30 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Enhancement / Upgrade | Inescapable Eye | 15 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Enhancement / Upgrade | Infernal Puppeteer | 20 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Enhancement / Upgrade | Neverblade | 25 pts | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Impossible Eclipse | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Pyrogenesis | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Flickering Reality | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Fateborne Nightmares | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Ficklefire | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |
| Stratagem | Delirium Unmade | 1 CP | Source | source_only | Implement exact timing, eligibility, choice and effect through F03 |

Observation SHA-256: `1531cff31f5677f93e8f2b20ebad5501cd83ba93add86e57457f540247b9c2a6`.

</details>

<a id="detachment-shadow-legion"></a>
<details><summary>Shadow Legion — 4 Enhancements, 6 Stratagems</summary>

[Current detachment](https://www.40k.app/factions/chaos-daemons/detachments/shadow-legion) · 2 DP · Purge the Foe

Rule headings: Thralls of the First Prince; Keywords; First Prince of Chaos.

Open gates: F03 rule semantics, force-disposition eligibility, DP validation, bearer restrictions, CP timing, targets, durations, decisions, and replay.

| Kind | Name | Cost | Baseline execution | Source label | Behavior / next work |
| --- | --- | --- | --- | --- | --- |
| Enhancement / Upgrade | Fade to Darkness | 30 pts | E | engine_consumed | Review reserves / setup, movement; revalidate baseline execution |
| Enhancement / Upgrade | Leaping Shadows | 25 pts | E | engine_consumed | Review ability grants; revalidate baseline execution |
| Enhancement / Upgrade | Malice Made Manifest | 25 pts | E | engine_consumed | Review exact source effect; revalidate baseline execution |
| Enhancement / Upgrade | Mantle of Gloom (Aura) | 20 pts | E | engine_consumed | Review objective control; revalidate baseline execution |
| Stratagem | Spiteful Demise | 1 CP | E | engine_consumed | Review exact source effect; revalidate baseline execution |
| Stratagem | Channelled Wrath | 1 CP | E | engine_consumed | Review AP changes; revalidate baseline execution |
| Stratagem | Death Denied | 1 CP | E | engine_consumed | Review exact source effect; revalidate baseline execution |
| Stratagem | Encroaching Darkness | 1 CP | E | engine_consumed | Review ability grants; revalidate baseline execution |
| Stratagem | Shade Path | 2 CP | E | engine_consumed | Review Leadership / Battle-shock; revalidate baseline execution |
| Stratagem | Binding Shadow | 1 CP | E | engine_consumed | Review reserves / setup, movement; revalidate baseline execution |

Observation SHA-256: `ea876304ab89342cf2f30e80245d8b40152924365b0d406a0e8ab6e33122d05a`.

</details>

<a id="detachment-warptide"></a>
<details><summary>Warptide — 2 Enhancements, 3 Stratagems</summary>

[Current detachment](https://www.40k.app/factions/chaos-daemons/detachments/warptide) · 1 DP · Reconnaissance

Rule headings: shudderblink.

Open gates: F03 rule semantics, force-disposition eligibility, DP validation, bearer restrictions, CP timing, targets, durations, decisions, and replay.

| Kind | Name | Cost | Baseline execution | Source label | Behavior / next work |
| --- | --- | --- | --- | --- | --- |
| Enhancement / Upgrade | Bane-forged Weapons (Upgrade) | 15 pts | E | source_only | Review Strength changes; revalidate baseline execution |
| Enhancement / Upgrade | Soul-hungry Slaughterers (Upgrade) | 10 pts | E | engine_consumed | Review CP interactions; revalidate baseline execution |
| Stratagem | Soulseeing | 1 CP | E | engine_consumed | Review exact source effect; revalidate baseline execution |
| Stratagem | Incorporeal Entities | 1 CP | E | engine_consumed | Review Strength changes, wound modifiers; revalidate baseline execution |
| Stratagem | Daemonic Infestation | 1 CP | E | engine_consumed | Review exact source effect; revalidate baseline execution |

Observation SHA-256: `df5925cb9f0afbde365f768e6b936a29349b143fa5f089745eb4885c6a1a7967`.

</details>

## Datasheet field audits

The following blocks cover the source URLs owned by this faction view. Borrowed entries in the readable guide link to their owning audit; they are not duplicated here.

<a id="unit-beasts-of-nurgle"></a>
<details><summary>Beasts of Nurgle — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/beasts-of-nurgle) · Audit key: `U:chaos-daemons:beasts-of-nurgle`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 80 pts; 2 models 150 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 75 pts; 2 models: 140 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1-2 Beasts of Nurgle | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Beast of Nurgle: 6" / 9 / 6+ / 7 / 7+ / 3 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Putrid appendages | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 60mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Beast; Beasts of Nurgle; Chaos; Daemon; Nurgle | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Horticulous Slimux | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise 1; Deep Strike; Scouts 6" | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Grotesque Regeneration | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `a80eb95b70d1c43cd175f6b3c5efb3801d0d597b4fbdaf5252805d7d3b1fea92`.

</details>

<a id="unit-belakor"></a>
<details><summary>Be’lakor — Components evidenced; recheck</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/belakor) · Audit key: `U:chaos-daemons:belakor`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 390 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 390 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Be’lakor – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Be’lakor: 12" / 11 / 3+ / 20 / 6+ / 5 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Betraying Shades (witchfire); ➤ Betraying Shades (focused witchfire) | F05: every profile characteristic, keyword and copy |
| Melee profiles | ➤ The Blade of Shadows (strike); ➤ The Blade of Shadows (sweep) | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 100mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: Full | F06: accepted measurement, volume and variant provenance |
| Keywords | Be’lakor; Chaos; Character; Daemon; Epic Hero; Fly; Monster; Psyker | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D6; Deep Strike; Stealth | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | The Dark Master; Shadow Form Abilities; Wreathed in Shadows (Aura, Psychic); Pall of Despair (Aura, Psychic); Shadow Lord (Aura, Psychic) | F07: complete clauses, decisions, state, and replay |
| Additional sections | supreme commander; damaged: 1-7 wounds remaining | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

Historical component row: `chaos-daemons/000001148`. Catalog: **Full**; wargear: **Full**; weapon keywords: **Full**; datasheet abilities: **Full**; faction interactions: **Partial**. These are baseline report fields, not current-source approvals.

[Generated evidence](../chaos-daemons.md#datasheet-component-coverage).

Baseline engine-consumed ability rows: Deadly Demise; Deep Strike; Stealth; Pall of Despair (Aura, Psychic); SUPREME COMMANDER; Shadow Form; Shadow Lord (Aura, Psychic); The Dark Master (Aura); Wreathed in Shadows (Aura, Psychic); The Shadow of Chaos.
Other baseline ability rows: None shown.

Observation SHA-256: `e9a27fa0eab29b5baafd303ebfb1328c9eeb51e96e3d582b806b682ae0802ceb`.

</details>

<a id="unit-bloodcrushers"></a>
<details><summary>Bloodcrushers — Components evidenced; recheck</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/bloodcrushers) · Audit key: `U:chaos-daemons:bloodcrushers`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 3 models 95 pts; 6 models 200 pts; 3rd+ in your army + 40 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 3 models: 95 pts; 6 models: 190 pts; 3 models: 115 pts; 6 models: 210 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Bloodhunter; 2-5 Bloodcrushers | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Bloodcrusher: 10" / 7 / 3+ / 4 / 7+ / 2; Bloodhunter: 10" / 7 / 3+ / 4 / 7+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Hellblade; Juggernaut’s bladed horn | F05: every profile characteristic, keyword and copy |
| Equipment abilities | Daemonic Icon; Instrument of Chaos | F05/F07: equipment ownership and each effect |
| Equipment options | 2 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 90 x 52.5mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: Full | F06: accepted measurement, volume and variant provenance |
| Keywords | Bloodcrushers; Chaos; Daemon; Khorne; Mounted | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Skullmaster | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Brass Stampede | F07: complete clauses, decisions, state, and replay |
| Additional sections | wargear | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

Historical component row: `chaos-daemons/000001115`. Catalog: **Full**; wargear: **Full**; weapon keywords: **Full**; datasheet abilities: **Full**; faction interactions: **Partial**. These are baseline report fields, not current-source approvals.

[Generated evidence](../chaos-daemons.md#datasheet-component-coverage).

Baseline engine-consumed ability rows: Deep Strike; Brass Stampede; The Shadow of Chaos; Daemonic Icon; Instrument of Chaos.
Other baseline ability rows: None shown.

Observation SHA-256: `8adeb76e8fb8b9634e5961c1f1a654d95f5f73cf71270d1abe8e409f07fb5f62`.

</details>

<a id="unit-bloodletters"></a>
<details><summary>Bloodletters — Components evidenced; recheck</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/bloodletters) · Audit key: `U:chaos-daemons:bloodletters`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 10 models 110 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 10 models: 110 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Bloodreaper; 9 Bloodletters | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Bloodreaper: 8" / 4 / 7+ / 1 / 7+ / 2; Bloodletter: 8" / 4 / 7+ / 1 / 7+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Hellblade | F05: every profile characteristic, keyword and copy |
| Equipment abilities | Daemonic Icon; Instrument of Chaos | F05/F07: equipment ownership and each effect |
| Equipment options | 2 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 32mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: Full | F06: accepted measurement, volume and variant provenance |
| Keywords | Battleline; Bloodletters; Chaos; Daemon; Infantry; Khorne | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Skulltaker; Bloodmaster | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Bane of Cowards | F07: complete clauses, decisions, state, and replay |
| Additional sections | wargear | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

Historical component row: `chaos-daemons/000001114`. Catalog: **Full**; wargear: **Full**; weapon keywords: **None**; datasheet abilities: **Full**; faction interactions: **Partial**. These are baseline report fields, not current-source approvals.

[Generated evidence](../chaos-daemons.md#datasheet-component-coverage).

Baseline engine-consumed ability rows: Deep Strike; Bane of Cowards; The Shadow of Chaos; Daemonic Icon; Instrument of Chaos.
Other baseline ability rows: None shown.

Observation SHA-256: `bdf89c1f1ee2eab0b4effba78be5c9af6ed560ede91f0e0581fbe7ca3467bf4d`.

</details>

<a id="unit-bloodmaster"></a>
<details><summary>Bloodmaster — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/bloodmaster) · Audit key: `U:chaos-daemons:bloodmaster`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 65 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 65 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Bloodmaster | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Bloodmaster: 8" / 4 / 5+ / 4 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Blade of blood | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 40mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Bloodmaster; Chaos; Character; Daemon; Infantry; Khorne | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Bloodletters | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Bloodmaster; A Gory Path | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `e1a553744fb6d8e205cfd92756dc73f01f16b600fba59de038884bf3262b1b48`.

</details>

<a id="unit-bloodthirster"></a>
<details><summary>Bloodthirster — Blocked at baseline</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/bloodthirster) · Audit key: `U:chaos-daemons:bloodthirster`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 320 pts; 3rd+ in your army + 15 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 320 pts; 1 model: 335 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Bloodthirster | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Bloodthirster: 12" / 11 / 3+ / 18 / 6+ / 5 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Bloodflail; Hellfire breath; Lash of Khorne | F05: every profile characteristic, keyword and copy |
| Melee profiles | ➤ Axe of Khorne (strike); ➤ Axe of Khorne (sweep); ➤ Great axe of Khorne (strike); ➤ Great axe of Khorne (sweep) | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 1 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 120 x 92mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: Blocked | F06: accepted measurement, volume and variant provenance |
| Keywords | Bloodthirster; Chaos; Character; Daemon; Fly; Khorne; Monster | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D6; Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Daemon Lord of Khorne; Greater Daemon of Khorne; Relentless Carnage | F07: complete clauses, decisions, state, and replay |
| Additional sections | damaged: 1-6 wounds remaining | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

Historical component row: `chaos-daemons/000002582`. Catalog: **Full**; wargear: **Full**; weapon keywords: **Full**; datasheet abilities: **Blocked**; faction interactions: **Partial**. These are baseline report fields, not current-source approvals.

[Generated evidence](../chaos-daemons.md#datasheet-component-coverage).

Baseline engine-consumed ability rows: Deadly Demise; Deep Strike; Daemon Lord of Khorne (Aura); Greater Daemon of Khorne (Aura); Relentless Carnage; The Shadow of Chaos.
Other baseline ability rows: None shown.

Observation SHA-256: `c2a5f633f5a89c03102f0c8424322962edacb15580bc4507625af3ae8ad2b63a`.

</details>

<a id="unit-blue-horrors"></a>
<details><summary>Blue Horrors — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/blue-horrors) · Audit key: `U:chaos-daemons:blue-horrors`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 10 models 125 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 10 models: 125 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 10 Blue Horrors | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Blue Horror: 6" / 3 / 7+ / 1 / 8+ / 1; Brimstone Horror: 6" / 3 / 7+ / 1 / 8+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Coruscating blue flames; Coruscating yellow flames | F05: every profile characteristic, keyword and copy |
| Melee profiles | Blue claws; Yellow claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 25mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Battleline; Blue; Brimstone; Chaos; Daemon; Horrors; Infantry; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Fluxmaster; Changecaster | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Infiltrators | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Split; Sullen Malevolence; Exploding Horrors | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `882d58064e4b6f89bfb88fc7739675039e7dc14bff0335ccd42f1bdb3afe5ddb`.

</details>

<a id="unit-burning-chariot"></a>
<details><summary>Burning Chariot — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/burning-chariot) · Audit key: `U:chaos-daemons:burning-chariot`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 115 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 115 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Burning Chariot | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Burning Chariot: 12" / 8 / 7+ / 9 / 7+ / 3 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Fire of Tzeentch (blue fire); ➤ Fire of Tzeentch (pink fire) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Flamer mouths; Screamer bites | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 120 x 92mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Burning Chariot; Chaos; Daemon; Fly; Mounted; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Eldritch Flames | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `4fc9796749962381793ce630d652351f15d27aed2a72aaa7e86b4a3afec4e9e5`.

</details>

<a id="unit-changecaster"></a>
<details><summary>Changecaster — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/changecaster) · Audit key: `U:chaos-daemons:changecaster`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 60 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 60 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Changecaster | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Changecaster: 6" / 3 / 6+ / 3 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Arcane Fireball (witchfire); ➤ Arcane Fireball (focused witchfire) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Herald combat weapon | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 32mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Changecaster; Chaos; Character; Daemon; Infantry; Psyker; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Blue Horrors; Pink Horrors | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Changecaster; Storm of Mutating Sorcery | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `6953576fde1ac91c408c6192aede3f3a47b1d015ae12b53e9ee44a6c7c2cb28a`.

</details>

<a id="unit-contorted-epitome"></a>
<details><summary>Contorted Epitome — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/contorted-epitome) · Audit key: `U:chaos-daemons:contorted-epitome`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 115 pts; 3rd+ in your army + 10 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 100 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Contorted Epitome | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Contorted Epitome: 9" / 6 / 5+ / 8 / 7+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Coiled tentacles; Ravaging claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 75 x 42mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Contorted Epitome; Infantry; Psyker; Slaanesh | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Daemonettes | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader; Fights First | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Swallow Energy; Horrible Fascination | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `3f63a719a4c57e4291e905ce3c89c5f1ed5050644029e4185840f9d51249db28`.

</details>

<a id="unit-daemon-prince-of-chaos"></a>
<details><summary>Daemon Prince of Chaos — Components evidenced; recheck</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/daemon-prince-of-chaos) · Audit key: `U:chaos-daemons:daemon-prince-of-chaos`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 165 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 165 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Daemon Prince of Chaos | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Daemon Prince of Chaos: 8" / 10 / 2+ / 10 / 6+ / 3 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Infernal cannon | F05: every profile characteristic, keyword and copy |
| Melee profiles | ➤ Hellforged weapons (strike); ➤ Hellforged weapons (sweep) | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 60mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: Full | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Daemon Prince of Chaos; Monster | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D3; Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Daemonic Lord; Prince of Darkness; Unholy Vigour | F07: complete clauses, decisions, state, and replay |
| Additional sections | daemonic allegiance | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

Historical component row: `chaos-daemons/000001149`. Catalog: **Full**; wargear: **Full**; weapon keywords: **None**; datasheet abilities: **Full**; faction interactions: **Partial**. These are baseline report fields, not current-source approvals.

[Generated evidence](../chaos-daemons.md#datasheet-component-coverage).

Baseline engine-consumed ability rows: Deadly Demise; Deep Strike; DAEMONIC ALLEGIANCE; Daemon Prince of Khorne; Daemon Prince of Nurgle; Daemon Prince of Slaanesh; Daemon Prince of Tzeentch; Daemonic Lord; Prince of Darkness (Aura); Unholy Vigour; The Shadow of Chaos.
Other baseline ability rows: None shown.

Observation SHA-256: `4b012ff828ccb701f11de6c232c57170c05fcc56113f5326f7dde60b25b96856`.

</details>

<a id="unit-daemon-prince-of-chaos-with-wings"></a>
<details><summary>Daemon Prince of Chaos with Wings — Components evidenced; recheck</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/daemon-prince-of-chaos-with-wings) · Audit key: `U:chaos-daemons:daemon-prince-of-chaos-with-wings`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 190 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 190 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Daemon Prince of Chaos with Wings | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Daemon Prince of Chaos with Wings: 12" / 9 / 2+ / 10 / 6+ / 3 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Infernal cannon | F05: every profile characteristic, keyword and copy |
| Melee profiles | ➤ Hellforged weapons (strike); ➤ Hellforged weapons (sweep) | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 60mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: Full | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Daemon Prince of Chaos with Wings; Fly; Monster | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D3; Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Malefic Destruction; Harbinger of Death | F07: complete clauses, decisions, state, and replay |
| Additional sections | daemonic allegiance | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

Historical component row: `chaos-daemons/000002758`. Catalog: **Full**; wargear: **Full**; weapon keywords: **None**; datasheet abilities: **Full**; faction interactions: **Partial**. These are baseline report fields, not current-source approvals.

[Generated evidence](../chaos-daemons.md#datasheet-component-coverage).

Baseline engine-consumed ability rows: Deadly Demise; Deep Strike; DAEMONIC ALLEGIANCE; Daemon Prince of Khorne; Daemon Prince of Nurgle; Daemon Prince of Slaanesh; Daemon Prince of Tzeentch; Harbinger of Death; Malefic Destruction; The Shadow of Chaos.
Other baseline ability rows: None shown.

Observation SHA-256: `ff4bc53edc7d94401890817baaa3f8347cc2b3be25e7572c4a00970c9ce448f7`.

</details>

<a id="unit-daemonettes"></a>
<details><summary>Daemonettes — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/daemonettes) · Audit key: `U:chaos-daemons:daemonettes`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 10 models 100 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 10 models: 90 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Alluress; 9 Daemonettes | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Daemonette: 9" / 3 / 7+ / 1 / 7+ / 2; Alluress: 9" / 3 / 7+ / 1 / 7+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Slashing claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | Daemonic Icon; Instrument of Chaos | F05/F07: equipment ownership and each effect |
| Equipment options | 2 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 25mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Battleline; Chaos; Daemon; Daemonettes; Infantry; Slaanesh | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Infernal Enrapturess; Syll’Esske; Contorted Epitome; Tranceweaver | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Fights First | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Horrifying Beauty | F07: complete clauses, decisions, state, and replay |
| Additional sections | wargear | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `cbde214e632db4538e3aa212cc0d16efe65fdbd85c417934377af96515dbd100`.

</details>

<a id="unit-epidemius"></a>
<details><summary>Epidemius — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/epidemius) · Audit key: `U:chaos-daemons:epidemius`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 80 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 80 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Epidemius – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Epidemius: 5" / 5 / 6+ / 8 / 7+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Balesword and Nurgling attendants | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 60mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Epidemius; Infantry; Nurgle | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Plaguebearers | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Blessed by the Plague God; Tally of Pestilence | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `4a82ed1d2622c430b5622dcfc293bcde13275e62dfdd49be6ad33424f3fe0f90`.

</details>

<a id="unit-exalted-flamer"></a>
<details><summary>Exalted Flamer — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/exalted-flamer) · Audit key: `U:chaos-daemons:exalted-flamer`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 65 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 65 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Exalted Flamer | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Exalted Flamer: 9" / 4 / 7+ / 6 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Fire of Tzeentch (blue fire); ➤ Fire of Tzeentch (pink fire) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Flamer mouths | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 75 x 42mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Exalted Flamer; Fly; Infantry; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Flamers | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Blazing Warpfire; Flames of Change | F07: complete clauses, decisions, state, and replay |
| Additional sections | manifestation of destruction | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `308d9f118fc19c43b13c23197448e2ff3df94ea7270a2385ccb912ba3f781eb9`.

</details>

<a id="unit-fateskimmer"></a>
<details><summary>Fateskimmer — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/fateskimmer) · Audit key: `U:chaos-daemons:fateskimmer`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 95 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 95 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Fateskimmer | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Fateskimmer: 12" / 7 / 6+ / 9 / 7+ / 3 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Arcane Fireball (witchfire); ➤ Arcane Fireball (focused witchfire) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Herald combat weapon; Screamer bites | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 120 x 92 mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Fateskimmer; Fly; Mounted; Psyker; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Screamers | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Fateskimmer; Rider of the Immaterial Winds | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `7c4255cc1a893582ac0abbd52fd53c4641c6440db76b19f3b0f9a9c61d6fe634`.

</details>

<a id="unit-feculent-gnarlmaw"></a>
<details><summary>Feculent Gnarlmaw — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/feculent-gnarlmaw) · Audit key: `U:chaos-daemons:feculent-gnarlmaw`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 100 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 100 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Feculent Gnarlmaw | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Feculent Gnarlmaw: - / 9 / 4+ / 9 / 7+ / 0 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | None shown | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | Hull | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Daemon; Feculent Gnarlmaw; Fortification; Frame; Nurgle | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Infiltrators | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Shroud of Flies; Diseased Cover; Fortification | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `1c5b070fa9c4d561556b13c6d1f5bf0b9cd6173fdc028a16f79fd7d39bad22a7`.

</details>

<a id="unit-fiends"></a>
<details><summary>Fiends — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/fiends) · Audit key: `U:chaos-daemons:fiends`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 3 models 90 pts; 6 models 190 pts; 3rd+ in your army + 15 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 3 models: 90 pts; 6 models: 180 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Blissbringer; 2-5 Fiends | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Blissbringer: 12" / 5 / 7+ / 4 / 7+ / 2; Fiend: 12" / 5 / 7+ / 4 / 7+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Barbed tail and dissecting claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 75 x 42mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Beast; Chaos; Daemon; Fiends; Slaanesh | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Soporific Musk | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `0ccb5473f1c8951d38e415e3caa9c6c46cfe6461b833091b1c4524bcd0280b64`.

</details>

<a id="unit-flamers"></a>
<details><summary>Flamers — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/flamers) · Audit key: `U:chaos-daemons:flamers`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 3 models 65 pts; 6 models 130 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 3 models: 65 pts; 6 models: 130 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Pyrocaster; 2-5 Flamers | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Flamer: 9" / 4 / 7+ / 3 / 7+ / 1; Pyrocaster: 9" / 4 / 7+ / 3 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Flickering flames | F05: every profile characteristic, keyword and copy |
| Melee profiles | Flamer mouths | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 32mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Daemon; Flamers; Fly; Infantry; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Exalted Flamer | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Bounding Leaps | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `a7b08801639805afd2cd21a705facedfa0c4220fcb97d525755d5c8d08514989`.

</details>

<a id="unit-flesh-hounds"></a>
<details><summary>Flesh Hounds — Components evidenced; recheck</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/flesh-hounds) · Audit key: `U:chaos-daemons:flesh-hounds`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 5 models 75 pts; 10 models 150 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 5 models: 75 pts; 10 models: 150 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Gore Hound; 4-9 Flesh Hounds | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Flesh Hound: 12" / 4 / 7+ / 2 / 7+ / 1; Gore Hound: 12" / 4 / 7+ / 2 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Burning roar | F05: every profile characteristic, keyword and copy |
| Melee profiles | Gore-drenched fangs | F05: every profile characteristic, keyword and copy |
| Equipment abilities | Collar of Khorne | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 60 x 35.5mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: Full | F06: accepted measurement, volume and variant provenance |
| Keywords | Beast; Chaos; Daemon; Flesh Hounds; Khorne | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Karanak | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Hunters from the Warp | F07: complete clauses, decisions, state, and replay |
| Additional sections | wargear | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

Historical component row: `chaos-daemons/000001112`. Catalog: **Full**; wargear: **Full**; weapon keywords: **Full**; datasheet abilities: **Full**; faction interactions: **Partial**. These are baseline report fields, not current-source approvals.

[Generated evidence](../chaos-daemons.md#datasheet-component-coverage).

Baseline engine-consumed ability rows: Deep Strike; Hunters from the Warp; The Shadow of Chaos; Collar of Khorne.
Other baseline ability rows: None shown.

Observation SHA-256: `5e88b4b7605399e8c5241e705bbae13b8db471c087e19cb360ead399bb4c8b69`.

</details>

<a id="unit-fluxmaster"></a>
<details><summary>Fluxmaster — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/fluxmaster) · Audit key: `U:chaos-daemons:fluxmaster`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 70 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 70 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Fluxmaster | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Fluxmaster: 12" / 4 / 6+ / 4 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Arcane Fireball (witchfire); ➤ Arcane Fireball (focused witchfire) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Herald combat weapon | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | Large Flying Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Fluxmaster; Fly; Mounted; Psyker; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Blue Horrors; Pink Horrors | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Fluxmaster; Altered Reality | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `001dc92c7b612a240ba8de1ee4575ede676ff9947bb414705bd8da0eb2483374`.

</details>

<a id="unit-great-unclean-one"></a>
<details><summary>Great Unclean One — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/great-unclean-one) · Audit key: `U:chaos-daemons:great-unclean-one`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 265 pts; 3rd+ in your army + 15 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 265 pts; 1 model: 280 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Great Unclean One | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Great Unclean One: 7" / 12 / 5+ / 20 / 6+ / 5 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Plague flail; Putrid vomit | F05: every profile characteristic, keyword and copy |
| Melee profiles | Bileblade; ➤ Bilesword (strike); ➤ Bilesword (sweep); Doomsday bell | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 2 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 130mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Great Unclean One; Monster; Nurgle; Psyker | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D6; Deep Strike; Feel No Pain 6+ | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Greater Daemon of Nurgle; Daemon Lord of Nurgle; Nurgle’s Rot | F07: complete clauses, decisions, state, and replay |
| Additional sections | damaged: 1-7 wounds remaining | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `ef9fb69666e55d75fb8f9c56e2c3365a303d304fcff54d7fbc1b191d24cfa0de`.

</details>

<a id="unit-hellflayers"></a>
<details><summary>Hellflayers — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/hellflayers) · Audit key: `U:chaos-daemons:hellflayers`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 80 pts; 2 models 160 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 80 pts; 2 models: 160 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1-2 Hellflayers | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Hellflayer: 14" / 6 / 5+ / 7 / 7+ / 3 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Lashes of torment (ranged) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Lashes of torment (melee); Seeker tongues; Slashing claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 120 x 92mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Daemon; Hellflayers; Mounted; Slaanesh | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Tormentbringer | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Cutting Down the Foe | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `b91d342633277372120bf1628e78a44e5269fcf5350b11e87a643fddb02df495`.

</details>

<a id="unit-horticulous-slimux"></a>
<details><summary>Horticulous Slimux — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/horticulous-slimux) · Audit key: `U:chaos-daemons:horticulous-slimux`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 120 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 120 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Horticulous Slimux – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Horticulous Slimux: 6" / 10 / 3+ / 10 / 7+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Acidic maw; Lopping shears | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 105 x 70mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Horticulous Slimux; Mounted; Nurgle | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Beasts of Nurgle | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Beast Handler; Seed the Garden of Nurgle | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `d42c0b32bc89100c78c6943b6d41ed419d08b0a7438c53d62e22cfeb85c5f0a0`.

</details>

<a id="unit-infernal-enrapturess"></a>
<details><summary>Infernal Enrapturess — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/infernal-enrapturess) · Audit key: `U:chaos-daemons:infernal-enrapturess`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 60 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 60 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Infernal Enrapturess | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Infernal Enrapturess: 9" / 3 / 7+ / 3 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Heartstring lyre (cacophonous melody); ➤ Heartstring lyre (euphonic blast) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Ravaging claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 60 x 35.5mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Infantry; Infernal Enrapturess; Slaanesh | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Daemonettes | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader; Fights First | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Harmonic Alignment; Discordant Disruption | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `7b954f5331254b27f8862a452a5e4a13b16fe39d59254fcefa9d671faa53929b`.

</details>

<a id="unit-kairos-fateweaver"></a>
<details><summary>Kairos Fateweaver — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/kairos-fateweaver) · Audit key: `U:chaos-daemons:kairos-fateweaver`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 305 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 305 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Kairos Fateweaver – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Kairos Fateweaver: 12" / 10 / 6+ / 20 / 6+ / 5 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Infernal Gateway (witchfire); ➤ Infernal Gateway (focused witchfire) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Staff of Tomorrow | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 100mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Fly; Kairos Fateweaver; Monster; Psyker; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D6; Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Greater Daemon of Tzeentch; One Head Looks Forward; One Head Looks Back | F07: complete clauses, decisions, state, and replay |
| Additional sections | damaged: 1-7 wounds remaining | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `2770333fa61d71a60ff209181b425e3af210fc2d6c263864403867f4093d81b1`.

</details>

<a id="unit-karanak"></a>
<details><summary>Karanak — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/karanak) · Audit key: `U:chaos-daemons:karanak`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 70 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 70 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Karanak – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Karanak: 12" / 4 / 7+ / 5 / 7+ / 3 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Scalding roar | F05: every profile characteristic, keyword and copy |
| Melee profiles | Soul-rending fangs | F05: every profile characteristic, keyword and copy |
| Equipment abilities | Brass Collar of Bloody Vengeance | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 75 x 42mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Beast; Chaos; Character; Daemon; Epic Hero; Karanak; Khorne | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Flesh Hounds | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Pack Leader; Prey of the Blood God | F07: complete clauses, decisions, state, and replay |
| Additional sections | wargear | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `10d57475e4b810fc6e8f71f24f6b0158cbf7e9d22a45cdd18723267ec1de97ee`.

</details>

<a id="unit-keeper-of-secrets"></a>
<details><summary>Keeper of Secrets — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/keeper-of-secrets) · Audit key: `U:chaos-daemons:keeper-of-secrets`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 265 pts; 3rd+ in your army + 15 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 255 pts; 1 model: 270 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Keeper of Secrets | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Keeper of Secrets: 14" / 10 / 5+ / 18 / 6+ / 5 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Living whip; ➤ Phantasmagoria (witchfire); ➤ Phantasmagoria (focused witchfire) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Ritual knife; Snapping claws; Witstealer sword | F05: every profile characteristic, keyword and copy |
| Equipment abilities | Shining Aegis | F05/F07: equipment ownership and each effect |
| Equipment options | 1 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 100mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Keeper of Secrets; Monster; Psyker; Slaanesh | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D6; Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Greater Daemon of Slaanesh; Daemon Lord of Slaanesh; Mesmerising Form | F07: complete clauses, decisions, state, and replay |
| Additional sections | wargear; damaged: 1-6 wounds remaining | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `a85eb03d7d7f365efde27442f6092460eab9b7f327702ec01177ab62a1e0cc6e`.

</details>

<a id="unit-lord-of-change"></a>
<details><summary>Lord of Change — Blocked at baseline</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/lord-of-change) · Audit key: `U:chaos-daemons:lord-of-change`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 320 pts; 3rd+ in your army + 20 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 320 pts; 1 model: 340 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Lord of Change | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Lord of Change: 12" / 10 / 6+ / 18 / 6+ / 5 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Bolt of Change (witchfire); ➤ Bolt of Change (focused witchfire); Rod of sorcery | F05: every profile characteristic, keyword and copy |
| Melee profiles | Baleful sword; Staff of Tzeentch | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 1 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 100mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: Blocked | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Fly; Lord of Change; Monster; Psyker; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D6; Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Greater Daemon of Tzeentch; Daemon Lord of Tzeentch; Master of Magicks | F07: complete clauses, decisions, state, and replay |
| Additional sections | damaged: 1-7 wounds remaining | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

Historical component row: `chaos-daemons/000001120`. Catalog: **Full**; wargear: **Full**; weapon keywords: **Full**; datasheet abilities: **Blocked**; faction interactions: **Partial**. These are baseline report fields, not current-source approvals.

[Generated evidence](../chaos-daemons.md#datasheet-component-coverage).

Baseline engine-consumed ability rows: Deadly Demise; Deep Strike; Daemon Lord of Tzeentch (Aura); Greater Daemon of Tzeentch (Aura); Master of Magicks (Psychic); The Shadow of Chaos.
Other baseline ability rows: None shown.

Observation SHA-256: `389c02f0cfa5bb2454d54353a700c7b04f236f1df955e47a1b70deed0062dc3a`.

</details>

<a id="unit-nurglings"></a>
<details><summary>Nurglings — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/nurglings) · Audit key: `U:chaos-daemons:nurglings`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 3 models 45 pts; 6 models 90 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 3 models: 45 pts; 6 models: 90 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 3-6 Nurgling Swarms | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Nurgling Swarm: 5" / 3 / 7+ / 4 / 8+ / 0 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Diseased claws and teeth | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 40mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Battleline; Chaos; Daemon; Nurgle; Nurglings; Swarm | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Infiltrators | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Mischief Makers | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `52239586a18c1e142fb8780b063b3c066f23ae72ba7abd60a9f3f2a71f6fdbe8`.

</details>

<a id="unit-pink-horrors"></a>
<details><summary>Pink Horrors — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/pink-horrors) · Audit key: `U:chaos-daemons:pink-horrors`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 10 models 150 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 10 models: 150 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 10 Pink Horrors | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Pink Horror: 6" / 3 / 7+ / 1 / 7+ / 2; Brimstone Horror: 6" / 3 / 7+ / 1 / 8+ / 1; Blue Horror: 6" / 3 / 7+ / 1 / 8+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Coruscating pink flames (Coruscating Pink Flames); Coruscating yellow flames; Coruscating blue flames | F05: every profile characteristic, keyword and copy |
| Melee profiles | Pink claws; Yellow claws; Blue claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | Daemonic Icon; Instrument of Chaos | F05/F07: equipment ownership and each effect |
| Equipment options | 2 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 32mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Battleline; Blue; Brimstone; Chaos; Daemon; Horrors; Infantry; Pink; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Fluxmaster; Changecaster | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Split | F07: complete clauses, decisions, state, and replay |
| Additional sections | wargear; horrors are pink. horrors are blue. where once there was one, now there are two. | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `aa462d24c90bde984847b0cabf1c6a98b212f5032d4f494f4a576bc455fb7fd1`.

</details>

<a id="unit-plague-drones"></a>
<details><summary>Plague Drones — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/plague-drones) · Audit key: `U:chaos-daemons:plague-drones`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 3 models 110 pts; 6 models 220 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 3 models: 110 pts; 6 models: 220 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Plaguebringer; 2-5 Plague Drones | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Plaguebringer: 10" / 8 / 6+ / 5 / 7+ / 2; Plague Drone: 10" / 8 / 6+ / 5 / 7+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Death’s heads | F05: every profile characteristic, keyword and copy |
| Melee profiles | Foul mouthparts; Plaguesword | F05: every profile characteristic, keyword and copy |
| Equipment abilities | Daemonic Icon; Instrument of Chaos | F05/F07: equipment ownership and each effect |
| Equipment options | 2 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | Large Flying Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Daemon; Fly; Mounted; Nurgle; Plague Drones | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Death’s Heads | F07: complete clauses, decisions, state, and replay |
| Additional sections | wargear | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `4f87bf00b3978aee50466a7246513b6049b73f530572c09c1a9815a6b97787ba`.

</details>

<a id="unit-plaguebearers"></a>
<details><summary>Plaguebearers — Blocked at baseline</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/plaguebearers) · Audit key: `U:chaos-daemons:plaguebearers`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 10 models 115 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 10 models: 115 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Plagueridden; 9 Plaguebearers | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Plaguebearer: 5" / 5 / 7+ / 2 / 7+ / 2; Plagueridden: 5" / 5 / 7+ / 2 / 7+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Plaguesword | F05: every profile characteristic, keyword and copy |
| Equipment abilities | Daemonic Icon; Instrument of Chaos | F05/F07: equipment ownership and each effect |
| Equipment options | 2 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 32mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: Blocked | F06: accepted measurement, volume and variant provenance |
| Keywords | Battleline; Chaos; Daemon; Infantry; Nurgle; Plaguebearers | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Poxbringer; Spoilpox Scrivener; Epidemius; Sloppity Bilepiper | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Infected Outbreak | F07: complete clauses, decisions, state, and replay |
| Additional sections | wargear | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

Historical component row: `chaos-daemons/000001132`. Catalog: **Full**; wargear: **Full**; weapon keywords: **Full**; datasheet abilities: **Blocked**; faction interactions: **Partial**. These are baseline report fields, not current-source approvals.

[Generated evidence](../chaos-daemons.md#datasheet-component-coverage).

Baseline engine-consumed ability rows: Deep Strike; Infected Outbreak; The Shadow of Chaos; Daemonic Icon; Instrument of Chaos.
Other baseline ability rows: None shown.

Observation SHA-256: `b71e33ac681244747eda7ff0ca6fcd147d9948f31f32b290662ed7253cc3bddd`.

</details>

<a id="unit-poxbringer"></a>
<details><summary>Poxbringer — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/poxbringer) · Audit key: `U:chaos-daemons:poxbringer`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 60 pts; 3rd+ in your army + 10 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 55 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Poxbringer | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Poxbringer: 5" / 5 / 7+ / 5 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Foul balesword | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 32mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Infantry; Nurgle; Poxbringer; Psyker | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Plaguebearers | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Feel No Pain 5+; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | None shown | F02/F07: correct faction source and eligibility |
| Unit abilities | Poxbringer; Feculent Despair | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `ad68161dd6337164e4353d796d27b1dc610d2011daac74fbc8f7ee4e1e66495f`.

</details>

<a id="unit-rendmaster-on-blood-throne"></a>
<details><summary>Rendmaster on Blood Throne — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/rendmaster-on-blood-throne) · Audit key: `U:chaos-daemons:rendmaster-on-blood-throne`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 160 pts; 3rd+ in your army + 20 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 150 pts; 1 model: 170 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Rendmaster on Blood Throne | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Rendmaster on Blood Throne: 8" / 9 / 4+ / 9 / 7+ / 3 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Attendants’ hellblades; Blade of blood | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 120 x 92mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Khorne; Mounted; Rendmaster on Blood Throne | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Blood Throne; Champion Slayer | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `9c71d89aeb1b0c77af29a82a08eb48a53dc9e1b1a2d2f4417852b7577fbc370d`.

</details>

<a id="unit-rotigus"></a>
<details><summary>Rotigus — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/rotigus) · Audit key: `U:chaos-daemons:rotigus`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 280 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 280 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Rotigus – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Rotigus: 7" / 12 / 5+ / 22 / 6+ / 5 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Streams of brackish filth | F05: every profile characteristic, keyword and copy |
| Melee profiles | ➤ Gnarlrod (strike); ➤ Gnarlrod (sweep) | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 130mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Monster; Nurgle; Psyker; Rotigus | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D6; Deep Strike; Feel No Pain 6+ | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Greater Daemon of Nurgle; Virulent Blessing; Deluge of Nurgle | F07: complete clauses, decisions, state, and replay |
| Additional sections | damaged: 1-7 wounds remaining | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `76703e7394af8a77407086f75051312da38f15d65e3cd8a64a555733c94be468`.

</details>

<a id="unit-screamers"></a>
<details><summary>Screamers — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/screamers) · Audit key: `U:chaos-daemons:screamers`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 3 models 80 pts; 6 models 160 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 3 models: 80 pts; 6 models: 160 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 3-6 Screamers | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Screamer: 14" / 4 / 6+ / 3 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Lamprey bite | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | Small Flying Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Beast; Chaos; Daemon; Fly; Screamers; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: Led by | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Fateskimmer | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Slashing Dive | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `56da4af9130f02e41bb9f07f151f33a5f01428be913fa70bd769e985eeaf797d`.

</details>

<a id="unit-seekers"></a>
<details><summary>Seekers — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/seekers) · Audit key: `U:chaos-daemons:seekers`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 5 models 85 pts; 10 models 155 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 5 models: 80 pts; 10 models: 155 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Heartseeker; 4-9 Seekers | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Heartseeker: 14" / 4 / 7+ / 2 / 7+ / 1; Seeker: 14" / 4 / 7+ / 2 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Lashing tongue; Slashing claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | Daemonic Icon; Instrument of Chaos | F05/F07: equipment ownership and each effect |
| Equipment options | 2 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 60 x 35.5mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Daemon; Mounted; Seekers; Slaanesh | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Scouts 9" | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Unholy Speed | F07: complete clauses, decisions, state, and replay |
| Additional sections | wargear | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `53f6013f201888233564cb1399d01163443ab1a01623ea65cfe3a04d80ffa7b1`.

</details>

<a id="unit-shalaxi-helbane"></a>
<details><summary>Shalaxi Helbane — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/shalaxi-helbane) · Audit key: `U:chaos-daemons:shalaxi-helbane`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 315 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 315 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Shalaxi Helbane – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Shalaxi Helbane: 14" / 10 / 3+ / 20 / 6+ / 5 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Lash of Slaanesh; ➤ Pavane of Slaanesh (witchfire); ➤ Pavane of Slaanesh (focused witchfire) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Snapping claws; Soulpiercer | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 100mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Monster; Psyker; Shalaxi Helbane; Slaanesh | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D6; Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Greater Daemon of Slaanesh; No Prey Can Evade; Monarch of the Hunt | F07: complete clauses, decisions, state, and replay |
| Additional sections | damaged: 1-7 wounds remaining | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `137cc6545ae23b37b2d6485ceef14d4d34ab3088df858152a0fad0c3dc28b61e`.

</details>

<a id="unit-skarbrand"></a>
<details><summary>Skarbrand — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/skarbrand) · Audit key: `U:chaos-daemons:skarbrand`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 315 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 315 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Skarbrand – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Skarbrand: 10" / 11 / 3+ / 20 / 6+ / 5 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Bellow of endless fury | F05: every profile characteristic, keyword and copy |
| Melee profiles | ➤ Slaughter and Carnage (strike); ➤ Slaughter and Carnage (sweep) | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 100mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Khorne; Monster; Skarbrand | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D6; Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Greater Daemon of Khorne; Rage Embodied; Murderlust | F07: complete clauses, decisions, state, and replay |
| Additional sections | damaged: 1-7 wounds remaining | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `2cb8f61120ab65c8e3e9b1896a16e9108027c222a384241431931dd5cedbcb17`.

</details>

<a id="unit-skull-altar"></a>
<details><summary>Skull Altar — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/skull-altar) · Audit key: `U:chaos-daemons:skull-altar`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 105 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 105 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Skull Altar | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Skull Altar: - / 12 / 3+ / 10 / 7+ / 0 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | None shown | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | Hull | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Daemon; Fortification; Frame; Khorne; Skull Altar | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Infiltrators | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Shadow of Khorne; Cover; Fortification | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `ff7227108713057f40fc36066f5585df4fa58d35d5bc56b45f3bb42b8c98023e`.

</details>

<a id="unit-skull-cannon"></a>
<details><summary>Skull Cannon — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/skull-cannon) · Audit key: `U:chaos-daemons:skull-cannon`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 100 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 90 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Skull Cannon | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Skull Cannon: 8" / 9 / 4+ / 9 / 7+ / 3 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Skull cannon | F05: every profile characteristic, keyword and copy |
| Melee profiles | Attendants’ hellblades; Biting maw | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 120 x 92mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Daemon; Khorne; Mounted; Skull Cannon | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Skulls of the Fallen | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `45195531b7b97b76bf2ddbe2cb4ef4f4f2e692324601816d8a376ddb47804388`.

</details>

<a id="unit-skullmaster"></a>
<details><summary>Skullmaster — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/skullmaster) · Audit key: `U:chaos-daemons:skullmaster`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 85 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 85 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Skullmaster | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Skullmaster: 10" / 7 / 3+ / 6 / 7+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Blade of blood; Juggernaut’s bladed horn | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 90 x 52.5mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Khorne; Mounted; Skullmaster | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Bloodcrushers | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Skullmaster’s Fury; Devastating Charge | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `49500007cb1ac00a6f8e0073fca4c9671bf7caf1cff67980f3a44c2f8e98db38`.

</details>

<a id="unit-skulltaker"></a>
<details><summary>Skulltaker — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/skulltaker) · Audit key: `U:chaos-daemons:skulltaker`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 85 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 85 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Skulltaker – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Skulltaker: 8" / 4 / 4+ / 5 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | The Slayer Sword | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 40mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Infantry; Khorne; Skulltaker | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Bloodletters | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Lord of Decapitations; Skulls for Khorne | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `879b5e7d86527d2bac795cd01f2dadcd6104810352baa79d8dd4fe8f2e84227e`.

</details>

<a id="unit-sloppity-bilepiper"></a>
<details><summary>Sloppity Bilepiper — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/sloppity-bilepiper) · Audit key: `U:chaos-daemons:sloppity-bilepiper`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 55 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 55 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Sloppity Bilepiper | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Sloppity Bilepiper: 5" / 5 / 7+ / 5 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Marotter | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 32mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Infantry; Nurgle; Sloppity Bilepiper | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Plaguebearers | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Jolly Gutpipes; Disease of Mirth | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `c2500e1599d1ef6ad0c1a25d6d7c354a8631fe6fe36922c8f9fa4420cc683934`.

</details>

<a id="unit-soul-grinder"></a>
<details><summary>Soul Grinder — Components evidenced; recheck</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/soul-grinder) · Audit key: `U:chaos-daemons:soul-grinder`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 180 pts; 3rd+ in your army + 15 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 180 pts; 1 model: 195 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Soul Grinder | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Soul Grinder: 8" / 11 / 3+ / 14 / 7+ / 5 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Harvester cannon; Phlegm bombardment; Scream of despair; Torrent of burning blood; Warp gaze | F05: every profile characteristic, keyword and copy |
| Melee profiles | Iron claw; Warpclaw; Warpsword | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 1 visible list entries; option section present | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 160mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: Full | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Daemon; Soul Grinder; Vehicle; Walker | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deadly Demise D3; Deep Strike | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Scuttling Walker | F07: complete clauses, decisions, state, and replay |
| Additional sections | daemonic allegiance; damaged: 1-5 wounds remaining | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

Historical component row: `chaos-daemons/000001151`. Catalog: **Full**; wargear: **Full**; weapon keywords: **Full**; datasheet abilities: **Full**; faction interactions: **Partial**. These are baseline report fields, not current-source approvals.

[Generated evidence](../chaos-daemons.md#datasheet-component-coverage).

Baseline engine-consumed ability rows: Deadly Demise; Deep Strike; DAEMONIC ALLEGIANCE; Scuttling Walker; The Shadow of Chaos.
Other baseline ability rows: None shown.

Observation SHA-256: `a1e5c6d4920c8b22956ba2a48e33ce6fe03f4fbedb049552c1cc84c3c6884478`.

</details>

<a id="unit-spoilpox-scrivener"></a>
<details><summary>Spoilpox Scrivener — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/spoilpox-scrivener) · Audit key: `U:chaos-daemons:spoilpox-scrivener`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 60 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 60 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Spoilpox Scrivener | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Spoilpox Scrivener: 5" / 5 / 7+ / 5 / 6+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Disgusting sneezes | F05: every profile characteristic, keyword and copy |
| Melee profiles | Plaguesword and distended maw | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 40mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Infantry; Nurgle; Spoilpox Scrivener | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Plaguebearers | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Keep Counting!; Meet Your Quota! | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `c2488db3af5ec42642b5ba3a56aaf578861a0fd07f9412bea623d9309490fca9`.

</details>

<a id="unit-syllesske"></a>
<details><summary>Syll’Esske — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/syllesske) · Audit key: `U:chaos-daemons:syllesske`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 120 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 120 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Syll’Esske – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Syll’Esske: 9" / 6 / 6+ / 9 / 6+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Cacophonic choir (witchfire); ➤ Cacophonic choir (focused witchfire); Scourging whip (Ranged) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Axe of Dominion; Scourging whip (Melee) | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 50mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Monster; Psyker; Slaanesh; Syll’Esske | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Daemonettes | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Prince of Slaanesh; Delightful Agonies | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `8d811527b0e9d547dd3810b352e5d54324656821a5a35e660a8ca9dc1c6fb933`.

</details>

<a id="unit-the-blue-scribes"></a>
<details><summary>The Blue Scribes — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/the-blue-scribes) · Audit key: `U:chaos-daemons:the-blue-scribes`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 75 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 75 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 The Blue Scribes – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | The Blue Scribes: 12" / 4 / 6+ / 6 / 8+ / 2 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Sharp quills | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | Large Flying Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Fly; Mounted; The Blue Scribes; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Lone Operative | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | P’tarix’s Sorcerous Syphon; Xirat’p’s Sorcerous Barrages | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `8694adc1042ff02f5528a45a151f09e88c82c9b2a0f0d60494dad635cced5bab`.

</details>

<a id="unit-the-changeling"></a>
<details><summary>The Changeling — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/the-changeling) · Audit key: `U:chaos-daemons:the-changeling`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 105 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 105 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 The Changeling – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | The Changeling: 6" / 3 / 7+ / 5 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | ➤ Infernal Flames (witchfire); ➤ Infernal Flames (focused witchfire) | F05: every profile characteristic, keyword and copy |
| Melee profiles | The Trickster’s Staff | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 40mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Infantry; Psyker; The Changeling; Tzeentch | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Lone Operative; Stealth | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Formless Horror; Mischief and Confusion | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `21a406ee255b3c8f4d226b83c54554999d0742168c9c290275a09fa226ed694b`.

</details>

<a id="unit-the-masque-of-slaanesh"></a>
<details><summary>The Masque of Slaanesh — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/the-masque-of-slaanesh) · Audit key: `U:chaos-daemons:the-masque-of-slaanesh`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 95 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 95 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 The Masque of Slaanesh – EPIC HERO | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | The Masque of Slaanesh: 9" / 3 / 7+ / 4 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Serrated claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 32mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Epic Hero; Fly; Infantry; Slaanesh; The Masque of Slaanesh | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: None shown; attachment sections: None shown | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | None shown | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Fights First; Lone Operative | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | The Eternal Dance; Dazzling Acrobatics | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `6822a41f49458b0a1c8a717f63bc4875e390b11d6998c9cbea7ff5fb6785fd91`.

</details>

<a id="unit-tormentbringer"></a>
<details><summary>Tormentbringer — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/tormentbringer) · Audit key: `U:chaos-daemons:tormentbringer`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 135 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 135 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Tormentbringer | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Tormentbringer: 14" / 6 / 5+ / 12 / 7+ / 3 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | Lashes of torment (ranged) | F05: every profile characteristic, keyword and copy |
| Melee profiles | Lashes of torment (melee); Seeker tongues; Slashing claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 120 x 92mm Oval Base | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Mounted; Psyker; Slaanesh; Tormentbringer on Exalted Seeker Chariot | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Hellflayers | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Tormentbringer; Hysterical Frenzy | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `3d84e38c042f59bfa6d1772298128218b95193a5f5fd089cd1f486484f73b907`.

</details>

<a id="unit-tranceweaver"></a>
<details><summary>Tranceweaver — No component row</summary>

[Current datasheet](https://www.40k.app/factions/chaos-daemons/units/tranceweaver) · Audit key: `U:chaos-daemons:tranceweaver`

| Field | Observed source / baseline evidence | Open gate |
| --- | --- | --- |
| Points | 1 model 60 pts | F04: all sizes, repeat-unit taxes, equipment and inclusion rules |
| July points reference | 1 model: 60 pts | F01/F04: reconcile current costs; no automatic identity transfer |
| Composition | 1 Tranceweaver | F04: counts, model roles, mixed profiles and legal choices |
| Characteristics: M / T / SV / W / LD / OC | Tranceweaver: 9" / 3 / 7+ / 3 / 7+ / 1 | F04/F07: reconcile every profile, including Leadership |
| Ranged profiles | None shown | F05: every profile characteristic, keyword and copy |
| Melee profiles | Ravaging claws | F05: every profile characteristic, keyword and copy |
| Equipment abilities | None shown | F05/F07: equipment ownership and each effect |
| Equipment options | 0 visible list entries; no option section shown | F05: cardinality, replacement combinations, default loadout, per-model ownership |
| Base / hull | 32mm | F06: verify each model variant and source units |
| Model height | No height field shown by this App datasheet; historical geometry status: No component row | F06: accepted measurement, volume and variant provenance |
| Keywords | Chaos; Character; Daemon; Infantry; Psyker; Slaanesh; Tranceweaver | F07: canonical model/unit/faction tokens and destruction effects |
| Leadership / Support | Core markers: Leader; attachment sections: Leads | F04/F07: LD profile value, slots, recipient restrictions, attach/detach lifecycle |
| Attachment recipients | Daemonettes | F07: validate exact eligible IDs and exceptions |
| Core abilities | Deep Strike; Leader; Fights First | F07: descriptor plus runtime consumer for each instance |
| Faction abilities | The Shadow of Chaos | F02/F07: correct faction source and eligibility |
| Unit abilities | Tranceweaver; Symphony of Pain | F07: complete clauses, decisions, state, and replay |
| Additional sections | None shown | F04–F07: transport, damaged profiles, orders and bespoke restrictions as present |

No matching datasheet component row exists in the generated report. This does not prove the absence of every reusable engine primitive; it means this unit lacks that evidence bundle. Bind and test its exact source before claiming fieldability.

Observation SHA-256: `8d1645f38000e6be9c0b3bc20f75ddb14693f6776f9eb7bf3860fa2c3d03e6f8`.

</details>

## Update reconciliation

Changed-item lists can include out-of-scope entries. The table below includes only current in-scope datasheet URLs and current detachment URLs. Removed items require the separate retirement review in F01; absence here never means an old item is valid.

| Version | Current source item | Observed change summary |
| --- | --- | --- |
| 931 | [Be’lakor](https://www.40k.app/931/factions/chaos-daemons/units/belakor/updates) | Rules Updated |
| 931 | [Horticulous Slimux](https://www.40k.app/931/factions/chaos-daemons/units/horticulous-slimux/updates) | Rules Updated |
| 931 | [Kairos Fateweaver](https://www.40k.app/931/factions/chaos-daemons/units/kairos-fateweaver/updates) | Rules Updated |
| 931 | [Rotigus](https://www.40k.app/931/factions/chaos-daemons/units/rotigus/updates) | Rules Updated |
| 931 | [Shalaxi Helbane](https://www.40k.app/931/factions/chaos-daemons/units/shalaxi-helbane/updates) | Rules Updated |
| 931 | [Skarbrand](https://www.40k.app/931/factions/chaos-daemons/units/skarbrand/updates) | Rules Updated |
| 931 | [Bloodthirster](https://www.40k.app/931/factions/chaos-daemons/units/bloodthirster/updates) | Rules Updated |
| 931 | [Contorted Epitome](https://www.40k.app/931/factions/chaos-daemons/units/contorted-epitome/updates) | 1 model; 100 pts → 115 pts; New unit tax · 3rd+ in your army; +10 pts |
| 931 | [Daemon Prince of Chaos](https://www.40k.app/931/factions/chaos-daemons/units/daemon-prince-of-chaos/updates) | Rules Updated |
| 931 | [Daemon Prince of Chaos with Wings](https://www.40k.app/931/factions/chaos-daemons/units/daemon-prince-of-chaos-with-wings/updates) | Rules Updated |
| 931 | [Great Unclean One](https://www.40k.app/931/factions/chaos-daemons/units/great-unclean-one/updates) | Rules Updated |
| 931 | [Keeper of Secrets](https://www.40k.app/931/factions/chaos-daemons/units/keeper-of-secrets/updates) | Rules Updated; 1 model; 255 pts → 265 pts |
| 931 | [Lord of Change](https://www.40k.app/931/factions/chaos-daemons/units/lord-of-change/updates) | Rules Updated |
| 931 | [Poxbringer](https://www.40k.app/931/factions/chaos-daemons/units/poxbringer/updates) | 1 model; 55 pts → 60 pts; New unit tax · 3rd+ in your army; +10 pts |
| 931 | [Rendmaster on Blood Throne](https://www.40k.app/931/factions/chaos-daemons/units/rendmaster-on-blood-throne/updates) | 1 model; 150 pts → 160 pts |
| 931 | [Daemonettes](https://www.40k.app/931/factions/chaos-daemons/units/daemonettes/updates) | 10 models; 90 pts → 100 pts |
| 931 | [Bloodcrushers](https://www.40k.app/931/factions/chaos-daemons/units/bloodcrushers/updates) | 6 models; 190 pts → 200 pts; 3rd+ in your army; +20 pts → +40 pts |
| 931 | [Seekers](https://www.40k.app/931/factions/chaos-daemons/units/seekers/updates) | 5 models; 80 pts → 85 pts |
| 931 | [Skull Cannon](https://www.40k.app/931/factions/chaos-daemons/units/skull-cannon/updates) | 1 model; 90 pts → 100 pts |
| 931 | [Beasts of Nurgle](https://www.40k.app/931/factions/chaos-daemons/units/beasts-of-nurgle/updates) | Rules Updated; 1 model; 75 pts → 80 pts; 2 models; 140 pts → 150 pts |
| 931 | [Fiends](https://www.40k.app/931/factions/chaos-daemons/units/fiends/updates) | 6 models; 180 pts → 190 pts; New unit tax · 3rd+ in your army; +15 pts |
| 931 | [Soul Grinder](https://www.40k.app/931/factions/chaos-daemons/units/soul-grinder/updates) | Rules Updated |

## Source observation fingerprints

| Page | Observed UTC | Main-text SHA-256 |
| --- | --- | --- |
| [40k.app chaos-daemons](https://www.40k.app/factions/chaos-daemons) | 2026-09-05T20:37:13.443Z | `a3c558f9d0d225bd3552aeddb3c9e570d3a5867d08dda5c1209e01db475a64c3` |
| [40k.app army-rules](https://www.40k.app/factions/chaos-daemons/army-rules) | 2026-09-05T20:37:57.895Z | `70d084d16ba36e406284650c2cda447e77c458f60f7a40aebacbd28ca9e030f2` |
| [40k.app detachments](https://www.40k.app/factions/chaos-daemons/detachments) | 2026-09-05T20:37:58.194Z | `83008d8c232174aa35c69e63ce8d681d58448055dffc27bdaf54b396cd8b464c` |
