## At a glance

Blessings of Khorne has faction runtime support. **Supported** means the listed rule executes in the stated scope. **Partial** means some behavior executes or has provisional proof. **Missing** means current execution is unverified, including rules recorded only in source.

**This is not a full-game support claim.** Roster legality, geometry, mission scoring, and replay certification are separate Phase 17O capabilities. Query the selected game's `capability_manifest` for its actual coverage.

## Source

Warhammer 40,000 11th Edition. The [September World Eaters Faction Pack v1.3](https://assets.warhammer-community.com/eng_30-09_wh40k_faction_pack_world_eaters-rxxj1fzeoh-kfx1cectxb.pdf) takes precedence for reprints and amended rules. The [October 2026 Munitorum Field Manual v1.6](../../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/mfm_2026_10/artifacts/factions/world-eaters.json) supplies points, Detachment Points, and the current Enhancement and Upgrade inventory.

## July 22, 2026 Source Status

<!-- july-source-package -->

The [July Faction Pack](../../data/raw/faction_packs/eng_22-07_warhammer_40,000_faction_pack_world_eaters-5g8k1b5jg0-3ttsio6riy.pdf) is the source-review baseline. Its retained inventories supply names where September did not reprint them.

## Faction Pack Review

September reprints Brazen Engines, Butchers of Khorne, Vessels of Wrath, and the Defiler. The [v995 source audit](audit/berzerkers-v995.md) links the exact official and predecessor sources used for the Berzerkers selection. The [detachment archives](audit/world-eaters.md#detachment-inventories) and [Khorne Daemonkin archive](audit/blood-legions.md#detachment-khorne-daemonkin) retain the historical inventories and open evidence.

### Unit Datasheet Source Treatments

The [July source review manifest](../../data/source_manifests/faction_pack_datasheet_review_v1.json) records the 30 reviewed World Eaters datasheets, their source treatments, and exclusions. September corrections govern changed fields and the October manual governs points.

## Semantic Support Snapshot

The [Berzerkers v995 roster](../../data/army_lists/berzerkers.json) is a 1,985-point Strike Force with Purge the Foe, Berzerker Warband and Vessels of Wrath (2 + 1 Detachment Points). Native setup covers 15 selections, 57 models and three Leader attachments. Khârn and ten Berzerkers start in the Rhino. Lord Invocatus and the Slaughterbound lead the other two formations, and Angron is Warlord.

The development catalog uses provisional heights and a provisional Rhino hull. A five-round mirrored run on Meatgrinder layout 1 completed and replayed at 0–0 with no enemy models destroyed. Focused tests cover positive scoring and individual rules separately. The export selects no Enhancements. The development catalog admits Berzerker's Wrath, Blood Offering, Frenzied Resilience, Hack and Slash, Apoplectic Frenzy, and Skulls for the Skull Throne! for Berzerker Warband, and Aspire to Infamy, Punish the Craven, and Scorn the Witch for Vessels of Wrath. The [development audit](audit/berzerkers-v995.md) records the loadouts, tests and limits.

### Detachments

The status here covers each detachment rule. The separate Enhancement and Stratagem tables show the scope of optional rules.

<!-- detachments -->

### Detachment rules

<!-- detachment-rules -->

### Enhancements

Includes the 26 Enhancements and unit Upgrades listed in the October manual.

Battle-lust costs 20 points. The living World Eaters bearer's unit can reroll
both Charge dice once. While Unbridled Bloodlust is active for the army,
Battle-lust adds 1 after any reroll, alongside the Blessing's own +1 and subject
to the Core Charge cap of 12 inches.
[40k.app v995 detachment wording](https://www.40k.app/factions/world-eaters/detachments/berzerker-warband)

Berzerker Glaive costs 35 points and adds 1 Attack and 1 Damage to the bearer’s
melee weapons that lack Extra Attacks. Helm of Brazen Ire costs 30 points and
subtracts 1 from the Damage characteristic of attacks allocated to the bearer.
[40k.app v995 detachment wording](https://www.40k.app/factions/world-eaters/detachments/berzerker-warband)

Favoured of Khorne costs 20 points. A bearer on the battlefield can reroll up to
two dice from the round-start, Skulls for the Skull Throne!, and Adamantine
Avalanche pools in the same round. When Angron's Blood God's Favour applies,
the owner chooses which optional effect resolves first. Each die can be
rerolled only once within its own pool. Icon of Khorne Bloodshed adds dice to
the next pool. At round start, each qualifying Khorne Lord of Skulls adds one
Idol of Blessed Blood die. Favoured can select either kind of extra die.
The full stock Lord of Skulls datasheet musters with provisional hull geometry.
The tested gameplay covers Idol of Blessed Blood and Deadly Demise D6+2.
Super-heavy War Engine movement remains unverified.
[Berzerker Warband](https://www.40k.app/factions/world-eaters/detachments/berzerker-warband), [Core Concepts](https://www.40k.app/rules/01-core-concepts), [Khorne Lord of Skulls](https://www.40k.app/factions/world-eaters/units/khorne-lord-of-skulls)

Vessels of Wrath has focused development coverage for Archslaughterer (30 points)
and Gateways to Glory (10 points). Archslaughterer offers one optional use per
army in its own Command phase. The attached Slaughterbound fixture verifies
all six Blessings and expiry at the start of its army’s next turn. Gateways to
Glory grants the bearer MOBILE and adds 1 to its Charge rolls. Both Prince
variants share the source DAEMON PRINCE and WORLD EATERS keywords. The tests
use separate legal rosters and provisional Prince heights. The September Vessels
inventory has no remaining unimplemented detachment rule, Enhancement, or
Stratagem in this scope. Prince datasheet coverage is tracked separately.

<!-- enhancements -->

### Stratagems

Includes 39 named Stratagems across the current inventories. The Berzerkers v995 tests verify Punish the Craven for 1 CP when an enemy engaged with Lord Invocatus’s attached Berzerkers selects Fall Back in its Movement phase. The enemy must use Desperate Escape. The tests cover an attached enemy, the −1 hazard modifier for an already Battle-shocked unit, and the Battle-shock test after an unshocked unit completes its move. [Punish the Craven evidence](audit/berzerkers-v995.md#punish-the-craven)

Goaded to Fury is supported in a separate Brazen Engines development roster with a native Forgefiend. After an enemy unit finishes shooting in its Shooting phase, the 1 CP option can target a surviving, unengaged, non-Titanic Daemon Vehicle that it targeted. The hit and casualty results do not gate the option. The effect uses the shared optional D6 Surge path. [September pack, p. 2](https://assets.warhammer-community.com/eng_30-09_wh40k_faction_pack_world_eaters-rxxj1fzeoh-kfx1cectxb.pdf#page=2), [40k.app indexed detachment](https://www.40k.app/factions/world-eaters/detachments/brazen-engines)

Frenzied Resilience costs 2 CP in Fight and protects one targeted World Eaters rules unit. The stock v995 fixture verifies one canonical choice per declared target, Damage reduction from the triggering attack onward, and expiry at Fight end. [Native Fight evidence](audit/berzerkers-v995.md#frenzied-resilience-in-the-landed-fight-engine)

Blood Offering costs 1 CP in either player's turn after a friendly World Eaters unit is destroyed. Its player can secure one objective the unit was in range of at destruction and that player controlled at the preceding phase end. Native tests cover attacks, Hazardous, Desperate Escape, and terrain objectives. The objective stays secured until the opponent has strictly greater OC at a phase end. [v995 source and coverage](audit/berzerkers-v995.md#pending-optional-stratagems)

Skulls for the Skull Throne! costs 1 CP in either Fight phase after a friendly World Eaters unit destroys a Character or Monster model. For attacks, the choice follows the entire attack sequence. The destroying unit is the target. The separate Blessings roll can add one Blessing through the end of the round, alongside active Blessings. [Native timing and replay evidence](audit/berzerkers-v995.md#skulls-for-the-skull-throne)

<!-- stratagems -->

### Unit Datasheets

Provisional native execution covers selected v995 loadouts. Partial means some catalog components or named mechanics have execution evidence. Missing means no execution is verified for the listed datasheet rules. Catalog eligibility is detailed below.

<!-- unit-datasheets -->

## Detachment Rule Support

The focused World Eaters cases cover Relentless Rage, Adamantine Avalanche, and Wrath of Khorne in development. [Native Fight evidence](audit/berzerkers-v995.md#detachment-and-fight-follow-up)

<!-- detachment-support -->

## Datasheet Source Review

### Source scope, provenance, and exclusions

The review covers 25 World Eaters datasheets and five retained Khorne daemon rows. The [July manifest](../../data/source_manifests/faction_pack_datasheet_review_v1.json) records the source treatments and [October points](../../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/mfm_2026_10/artifacts/factions/world-eaters.json) retain all five daemon names. Check the selected catalog and detachment for muster eligibility.

## Secondary-reference Audit

The [40k.app source register](../FACTION_AUDIT_SOURCES.md) records the retained mirror observations. Andrzej identified the submitted 40k.app Berzerker Warband card set as v995. Its Berzerker's Wrath card provides the timing and 1 CP cost, and September independently confirms the target and effect. Direct retrieval of the v995 detachment archive remains unverified. [Source and implementation gaps](audit/berzerkers-v995.md#pending-optional-stratagems)

## Datasheet component coverage

### World Eaters

The source basis column records the July treatment. The native cases use the selected development loadouts and the September amendments. Outside that catalog, a named shared mechanic or generated component gives evidence for that mechanic. See the [v995 source-to-runtime cross-check](audit/berzerkers-v995.md#source-to-runtime-cross-check), [historical datasheet field audits](audit/world-eaters.md#datasheet-field-audits), and [Maulerfiend cross-faction comparison](../ABILITY_SUPPORT_MATRIX_V2.md#maulerfiend-cross-faction-support) for the underlying detail.

<!-- datasheet-support -->

### Khorne

These five source rows name **Pact of Blood**. Shared mechanics are listed where the retained World Eaters ability has execution evidence. The [Chaos Daemons catalog](chaos-daemons.md#khorne) carries its own source bindings, including a separate Relentless Carnage handler, and uses The Shadow of Chaos. Skarbrand's and Bloodthirster's retained auras target Blood Legions.

Khorne Daemonkin muster and Pact of Blood remain open for all five. September's Disciple of Khorne replaces the bearer's World Eaters faction keyword with Blood Legions. The separate Daemonic Pact ally path expects a qualifying base faction and Legiones Daemonica units. The v995 catalog has only the World Eaters faction keyword. [Khorne Daemonkin source audit](audit/blood-legions.md#detachment-khorne-daemonkin)

<!-- khorne-support -->

## Cross-source Semantic Equivalence

A `blocked_structured_semantics` label means this audit cannot transfer that rule through shared RuleIR. A source-local named runtime consumer can still provide execution evidence for its own source ID. [Repository-wide semantic audit](../CROSS_SOURCE_SEMANTIC_EQUIVALENCE.md)
