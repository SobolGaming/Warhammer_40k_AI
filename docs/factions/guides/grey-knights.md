# Grey Knights: support and roadmap

[All factions](../../FACTION_SUPPORT.md) · [Roadmap](../../FACTION_RULES_REMEDIATION_ROADMAP.md) · [Detailed audit](../audit/grey-knights.md)

Snapshot: 5 September 2026, 40k.app current view (latest published App-data version 946). Repository baseline: `52673fa1`.

## What can I use?

### December v1008 weapon grants

The [weapon grant matrix](../../ABILITY_SUPPORT_MATRIX_V2.md#december-weapon-grants) covers selected-unit windows. Owner tests use priced stock rosters and provisional geometry. Inherited entries have routing checks only.

| Detachment | Stratagem | CP | Window | Evidence |
| --- | --- | ---: | --- | --- |
| Argent Assault | A THREAT ENDED | 1 | Fight phase | Stock session |
| Immaterial Interdiction | BLADES FROM THE BEYOND | 1 | Fight phase | Stock session |

Blades from the Beyond requires an Interceptor Squad that completed a charge move this turn.

### December v1008 reactive Normal moves

[Movement evidence](../../ABILITY_SUPPORT_MATRIX_V2.md#december-reactive-normal-moves) covers these 1 CP responses. Inherited views share the owner’s canonical card.

| Detachment | Stratagem | Up to | Local evidence | Canonical ID |
| --- | --- | --- | --- | --- |
| immaterial-interdiction | RESPONSIVE DISPLACEMENT | D3+3″ | Stock | `v1008:grey-knights:immaterial-interdiction:62514f8bfec7f2bab7f87637d03ca21346faa8c56f2e2dd0c6ac152b9cecc594` |

The current listing contains **25 in-scope datasheet references** and **9 detachment references**. 0 listed units have matching historical component-report rows. Shared source URLs are counted once in the audit, even when several faction views list them.

**Current full-game support is not certified.** Fieldability requires a legal selected roster, current points and equipment, accepted model geometry, and successful engine validation. Playability additionally requires every selected rule to execute; replay verification is a separate gate. A source page or a loaded module does not establish these properties.

Repository matches below are reconciliation candidates. `E` means the baseline report classifies a source row as executable; `Source` means recorded without that classification; `Missing` means no matching row. `E` can coexist with partial or source-only labels in other reports (F-EVID-01). **All require current-source verification.** Exact source-ID reconciliation is F01; matching names do not transfer runtime support.

## Army rules

**Current headings:** Gate of Infinity.

Gate of Infinity handles repositioning through reserves and setup permissions. Audit each timing and arrival restriction.

[Current army rules](https://www.40k.app/factions/grey-knights/army-rules)

| Existing army-rule record | Baseline evidence | Current work |
| --- | --- | --- |
| Gate of Infinity | E; source label: engine_consumed | Compare every current clause; F02 |

## Latest changes to reconcile

- [Version 931 changes](https://www.40k.app/931/factions/grey-knights/updates): 16 linked changed items before support-scope filtering; use the detailed audit for the in-scope comparison.

## Detachments

DP is a detachment budget, separate from unit/Enhancement points and Stratagem CP. Rule names, force disposition, and complete Enhancement/Stratagem inventories are in the linked audit.

| Detachment | DP / force disposition | Rule headings | Baseline rule | Enh. / Strat. |
| --- | --- | --- | --- | --- |
| [Argent Assault](../audit/grey-knights.md#detachment-argent-assault) | 1 DP · Priority Assets | Dauntless Champions | Source | 2 / 3 |
| [Augurium Task Force](../audit/grey-knights.md#detachment-augurium-task-force) | 2 DP · Reconnaissance | Prescient Redeployment | Source | 4 / 6 |
| [Banishers](../audit/grey-knights.md#detachment-banishers) | 2 DP · Disruption | Channelled Force | Source | 4 / 6 |
| [Brotherhood Strike](../audit/grey-knights.md#detachment-brotherhood-strike) | 2 DP · Purge the Foe | Fury of Titan | Source | 4 / 6 |
| [Fires of Purgation](../audit/grey-knights.md#detachment-fires-of-purgation) | 1 DP · Disruption | Searing Soulflame | Source | 2 / 3 |
| [Hallowed Conclave](../audit/grey-knights.md#detachment-hallowed-conclave) | 2 DP · Take and Hold | Duty Before All | Source | 4 / 6 |
| [Immaterial Interdiction](../audit/grey-knights.md#detachment-immaterial-interdiction) | 1 DP · Reconnaissance | Echojump | Source | 2 / 3 |
| [Sanctic Spearhead](../audit/grey-knights.md#detachment-sanctic-spearhead) | 2 DP · Priority Assets | Mailed Fist | Source | 4 / 6 |
| [Warpbane Task Force](../audit/grey-knights.md#detachment-warpbane-task-force) | 3 DP · Take and Hold | Hallowed Ground | Source | 4 / 6 |

## Datasheets and points

Costs below retain all displayed model-count tiers, repeat-unit surcharges, and equipment costs. They are an observed reference, not an engine pricing certificate. Open a unit audit for wargear, composition, bases, keywords, Leadership/Support, and abilities.

| Datasheet | Current costs | Repository component evidence |
| --- | --- | --- |
| [Brother-Captain](../audit/grey-knights.md#unit-brother-captain) | 1 model 95 pts | No component row |
| [Brotherhood Champion](../audit/grey-knights.md#unit-brotherhood-champion) | 1 model 70 pts | No component row |
| [Brotherhood Chaplain](../audit/grey-knights.md#unit-brotherhood-chaplain) | 1 model 65 pts | No component row |
| [Brotherhood Librarian](../audit/grey-knights.md#unit-brotherhood-librarian) | 1 model 90 pts; 2nd+ in your army + 10 pts | No component row |
| [Brotherhood Techmarine](../audit/grey-knights.md#unit-brotherhood-techmarine) | 1 model 70 pts | No component row |
| [Brotherhood Terminator Squad](../audit/grey-knights.md#unit-brotherhood-terminator-squad) | 4 models 140 pts; 5 models 175 pts; 8 models 300 pts; 10 models 360 pts; Psycannon + 5 pts | No component row |
| [Castellan Crowe](../audit/grey-knights.md#unit-castellan-crowe) | 1 model 100 pts | No component row |
| [Grand Master](../audit/grey-knights.md#unit-grand-master) | 1 model 95 pts | No component row |
| [Grand Master in Nemesis Dreadknight](../audit/grey-knights.md#unit-grand-master-in-nemesis-dreadknight) | 1 model 200 pts; 3rd+ in your army + 15 pts; Heavy psycannon + 15 pts; Sublimator + 15 pts | No component row |
| [Grand Master Voldus](../audit/grey-knights.md#unit-grand-master-voldus) | 1 model 125 pts | No component row |
| [Interceptor Squad](../audit/grey-knights.md#unit-interceptor-squad) | 5 models 125 pts; 10 models 250 pts; 3rd+ in your army + 10 pts | No component row |
| [Land Raider](../audit/grey-knights.md#unit-land-raider) | 1 model 220 pts; 3rd+ in your army + 20 pts | No component row |
| [Land Raider Crusader](../audit/grey-knights.md#unit-land-raider-crusader) | 1 model 220 pts; 3rd+ in your army + 20 pts | No component row |
| [Land Raider Redeemer](../audit/grey-knights.md#unit-land-raider-redeemer) | 1 model 260 pts; 3rd+ in your army + 20 pts | No component row |
| [Nemesis Dreadknight](../audit/grey-knights.md#unit-nemesis-dreadknight) | 1 model 195 pts; 3rd+ in your army + 15 pts; Heavy psycannon + 15 pts | No component row |
| [Paladin Squad](../audit/grey-knights.md#unit-paladin-squad) | 4 models 170 pts; 5 models 215 pts; 8 models 360 pts; 10 models 460 pts; 3rd+ in your army + 40 pts; Psycannon + 5 pts | No component row |
| [Purgation Squad](../audit/grey-knights.md#unit-purgation-squad) | 5 models 105 pts; 10 models 210 pts; 3rd+ in your army + 10 pts; Psycannon + 5 pts | No component row |
| [Purifier Squad](../audit/grey-knights.md#unit-purifier-squad) | 5 models 130 pts; 10 models 260 pts; 3rd+ in your army + 10 pts | No component row |
| [Razorback](../audit/grey-knights.md#unit-razorback) | 1 model 75 pts; 4th+ in your army + 10 pts | No component row |
| [Rhino](../audit/grey-knights.md#unit-rhino) | 1 model 70 pts; 4th+ in your army + 10 pts | No component row |
| [Stormhawk Interceptor](../audit/grey-knights.md#unit-stormhawk-interceptor) | 1 model 160 pts | No component row |
| [Stormraven Gunship](../audit/grey-knights.md#unit-stormraven-gunship) | 1 model 280 pts; 2nd+ in your army + 20 pts | No component row |
| [Stormtalon Gunship](../audit/grey-knights.md#unit-stormtalon-gunship) | 1 model 170 pts | No component row |
| [Strike Squad](../audit/grey-knights.md#unit-strike-squad) | 5 models 115 pts; 10 models 230 pts | No component row |
| [Venerable Dreadnought](../audit/grey-knights.md#unit-venerable-dreadnought) | 1 model 130 pts; 3rd+ in your army + 10 pts | No component row |

## Work remaining

1. **F00–F01:** retain approved source evidence, resolve scope and source IDs, and reconcile all updates since the July baseline.
2. **F02–F03:** certify army rules and implement the listed missing detachment rules, Enhancements, Upgrades, and Stratagems through generic services where possible.
3. **F04–F07:** reconcile every unit’s costs, composition, profiles, equipment options, geometry, keywords, attachments, and Core/Unit abilities. Each linked unit audit is an explicit open checklist.
4. **F08–F09:** exercise legal and invalid rosters through the shared adapter decision path, viewer projections, restore, replay, and full-game scenarios.

## Evidence

- [Detailed current-source inventory](../audit/grey-knights.md)
- [Source observation register](../../FACTION_AUDIT_SOURCES.md)
- [Generated historical evidence](../grey-knights.md)
- [Status definitions and acceptance checklist](../../FACTION_RULES_REMEDIATION_ROADMAP.md#status-and-acceptance-gates)
