## At a glance

Blessings of Khorne has faction runtime support. The v995 development roster and the faction-wide catalog evidence below cover different selections. `Implemented / executable` denotes runtime evidence. `Partial` denotes a remaining interaction gap, and `Source-only` identifies a recorded rule without execution evidence.

**This is not a full-game support claim.** Roster legality, geometry, mission scoring, and replay certification are separate Phase 17O capabilities. Query the selected game's `capability_manifest` for its actual coverage.

## Source

Warhammer 40,000 11th Edition. The Berzerkers development catalog uses the [September World Eaters Faction Pack v1.3](https://assets.warhammer-community.com/eng_30-09_wh40k_faction_pack_world_eaters-rxxj1fzeoh-kfx1cectxb.pdf) for reviewed amendments and the [October 2026 Munitorum Field Manual v1.6](../../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/mfm_2026_10/artifacts/factions/world-eaters.json) for points. The September rules package is `gw-11e-world-eaters-faction-pack-2026-09-v1.3`, PDF SHA-256 `93e29f1b166d2a06fafa37a543890e56ae59c712b73b5a1e26f0a1c1ecf6a8e9`.

## July 22, 2026 Source Status

<!-- july-source-package -->

The [July Faction Pack](../../data/raw/faction_packs/eng_22-07_warhammer_40,000_faction_pack_world_eaters-5g8k1b5jg0-3ttsio6riy.pdf) is the baseline for the [faction-pack source review](../../data/source_manifests/faction_pack_datasheet_review_v1.json). The September pack supersedes it where the rules changed.

## Faction Pack Review

The September pack gives the current text for Brazen Engines, Butchers of Khorne, and Vessels of Wrath, reprints the Defiler, and supplies the amendments used for the Berzerkers selection. The [detailed v995 audit](audit/berzerkers-v995.md) records which fields still use the pinned predecessor, where the approved 40k.app mirror corroborates them, and which clauses still need version-matched evidence.

## Semantic Support Snapshot

The [Berzerkers v995 roster](../../data/army_lists/berzerkers.json) is a 1,985-point Strike Force with Purge the Foe and Berzerker Warband plus Vessels of Wrath (2 + 1 Detachment Points). Strict mustering and native setup cover 15 selections, 57 models, and three Leader attachments. Khârn and ten Berzerkers start embarked in the Chaos Rhino. Lord Invocatus leads the second Berzerker unit, the Slaughterbound leads the first Exalted Eightbound unit, and Angron is Warlord.

The development catalog uses provisional heights and a provisional Rhino hull. Focused tests exercise roster setup and selected rules through the native session. A five-round mirrored run on Meatgrinder layout 1 completed and replayed, with a 0–0 score and no enemy models destroyed. Positive scoring and several rules have separate focused evidence. See the [development audit](audit/berzerkers-v995.md) for the scope of each proof.

### Enhancements and Stratagems

The export selects no Enhancements. Of the two detachments’ Stratagems, the exact development catalog admits only **Aspire to Infamy**, with focused paid Fight and replay evidence. **Frenzied Resilience** has provisional runtime proof and remains outside that catalog. See the [eight withheld Stratagems](audit/berzerkers-v995.md#pending-optional-stratagems) for their evidence and remaining work.

## Detachment Rule Support

For the v995 selection, Berzerker Warband's Relentless Rage adds one Attack to eligible melee profiles, including without a Charge. Vessels of Wrath's Wrath of Khorne offers Cleave 1 or improved AP to eligible non-Epic Character models. The focused cases cover the Slaughterbound, its bodyguard, and the Angron return interaction.

The table summarizes the faction-wide runtime records. Enhancement and Upgrade counts use the October Munitorum Field Manual. Stratagem counts use the exact source inventory and the September reprints for Brazen Engines, Butchers of Khorne, and Vessels of Wrath. The v995 development catalog has its own admission scope described above.

<!-- detachment-support -->

## Datasheet Source Review

The [July source review manifest](../../data/source_manifests/faction_pack_datasheet_review_v1.json) keeps the row-level source treatments and exclusions. The [October points record](../../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/mfm_2026_10/artifacts/factions/world-eaters.json) includes the five Khorne daemon names below. Points records and predecessor IDs identify source rows. The catalog and the selected detachment still determine which units can muster.

## Secondary-reference Audit

The [40k.app source register](../FACTION_AUDIT_SOURCES.md) records the retained mirror observations. Direct v995 detachment retrieval remains unverified. The [September pack](https://assets.warhammer-community.com/eng_30-09_wh40k_faction_pack_world_eaters-rxxj1fzeoh-kfx1cectxb.pdf) supplies the confirmed Vessels of Wrath Stratagems and the changed target and effect for Berzerker's Wrath. The missing trigger and cost for Berzerker's Wrath and other provisional Warband clauses still need version-matched evidence.

## Datasheet component coverage

### World Eaters

The tables include each datasheet reviewed for the July source baseline. Catalog components come from the generated coverage rows for each exact World Eaters source ID. A missing component record leaves the source row visible. The exact source column reports semantic audit stages for each World Eaters datasheet ID. The v995 column reports selected mechanics demonstrated with development geometry. It can cover a different source revision from the semantic audit. See the [v995 source-to-runtime cross-check](audit/berzerkers-v995.md#source-to-runtime-cross-check) for the eleven selected datasheets, their exact loadouts, and remaining limits.

`engine_consumed` identifies a recorded host, `generic_ir_executable` identifies compiled RuleIR, and `blocked_structured_semantics` identifies an unresolved RuleIR path.

<!-- datasheet-support -->

### Exact catalog ability evidence

<!-- local-ability-support -->

### Maulerfiend Cross-faction Support

The [Maulerfiend comparison](../ABILITY_SUPPORT_MATRIX_V2.md#maulerfiend-cross-faction-support) records the shared weapon-copy mechanics and distinct catalog variants `world-eaters:000002639`, `chaos-space-marines:000000968`, `emperors-children:000004091`, and `thousand-sons:000001029`. Death Guard has no current Maulerfiend row, so no synthetic support row is emitted.

### Khorne

These are the five retained World Eaters Khorne daemon source rows. [Chaos Daemons](chaos-daemons.md#khorne) has its own catalog IDs and roster evidence. A shared consumer establishes support for the named mechanic. These five units are outside the Berzerkers development catalog. The catalog column reports exact World Eaters component evidence. World Eaters muster and Khorne Daemonkin lifecycle admission remain unverified. The retained World Eaters records name **Pact of Blood** in place of **The Shadow of Chaos**. Pact of Blood and Khorne Daemonkin eligibility require their own source reconciliation and muster tests. The September pack changes Disciple of Khorne to replace its bearer's World Eaters faction keyword with Blood Legions. The engine’s separate Daemonic Pact ally path expects a qualifying base-faction keyword and Legiones Daemonica units. The v995 World Eaters catalog has only the World Eaters faction keyword.

The retained Skarbrand and Bloodthirster auras target Blood Legions. The separate Chaos Daemons Relentless Carnage handler has its own source ID.

<!-- khorne-support -->

## Cross-source Semantic Equivalence

The [repository-wide audit](../CROSS_SOURCE_SEMANTIC_EQUIVALENCE.md) lists the exact comparisons. A `blocked_structured_semantics` label means this audit cannot transfer that rule through shared RuleIR. A source-local named runtime consumer can still provide execution evidence for its own source ID.
