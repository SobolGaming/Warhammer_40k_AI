# Cult of Blood and World Eaters December qualification

The December Berzerkers and Vehicle Zerkers catalogs offer Cult of Blood. Select it when building a Priority Assets roster. The two unmodified 1,990-point lists keep their original detachments.

## Evidence

The [Cult of Blood card, version 1008](https://www.40k.app/1008/factions/world-eaters/detachments/cult-of-blood) was first inspected on 13 December 2026. The [separate 14 December capture](../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/december_2026/we-cult.json) retains the full page and operative text. The original 56-page observation set is unchanged. The [December MFM v1.7](../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/december_2026/mfm.json) supplies prices, disposition and Butcher Lord bodyguard permissions. The [GW World Eaters Faction Pack v1.4, page 7](https://assets.warhammer-community.com/eng_09-12_warhammer_40000_faction_pack_world_eaters-skqu1nmdkm-0cafykrggh.pdf) corroborates the Infiltrators update.

## Roster and Command choices

The detachment costs 2 DP and uses Priority Assets. Jakhals and Goremongers gain Battleline. At the beginning of its Command phase the army may choose one unused Idol until its next Command phase. Each choice is available once per battle. Friendly World Eaters Monsters project the aura 6 inches and Titanic units project it 9 inches. Infinite Rage adds 1 to Hit and Wound rolls, Burning Wrath adds 1 inch to Move and 1 to Advance and Charge rolls, and Blessed Blood grants a 4+ invulnerable save. Each affects the two cultist units above.

| Enhancement | Points | Effect and evidence boundary |
| --- | ---: | --- |
| Brazen Form | 25 | A Monster bearer gains 1 Toughness and Feel No Pain 5+. The physical grant requires one bearer model. |
| Butcher Lord | 10 | An Infantry bearer gains Infiltrators. The separate paid MFM permission allows leading either cultist datasheet. |
| Chosen of the Blood God | 15 | A Monster bearer adds 3 inches to its Aura abilities. Only the Idol aura path is exercised here. Printed stratagem distances stay fixed. |
| Strategic Slaughter | 20 | After both armies deploy, a World Eaters bearer permits up to three cultist redeployments in total, including Strategic Reserves irrespective of the number already there. The shared setup grant checks for a deployed or embarked source. |

## Stratagems

| Card | CP | Trigger and result |
| --- | ---: | --- |
| Bloody Vengeance | 1 | When an enemy unit destroys a friendly World Eaters Monster or Titanic unit, cultists can reroll hits against the identified killer for the battle. |
| Drawn to the Slaughter | 2 | Replace just-destroyed Jakhals with a new identical full-strength unit in Strategic Reserves. Attached Characters do not return. |
| In the Shadow of Brass Idols | 1 | After enemy target selection in the opposing Shooting phase or either Fight phase, grant targeted cultists Feel No Pain 6+ for the phase, improved to 5+ within the printed Monster or Titanic distances. |
| Bloodthirsty Horde | 1 | An engaged cultist unit yet to fight can use a 3-inch model-to-enemy distance this Fight phase. The target must also be engaged with that unit. |
| Fail Not the Blood God | 1 | Outside the printed Monster and Titanic distances, the unit must reroll Hit rolls of 1 this Fight phase. Inside either distance it can reroll any Hit roll instead. |
| Brazen Idol | 2 | Once per battle in the friendly Command phase, override one World Eaters Monster or Titanic emitter until the next friendly Command phase. A spent Idol is allowed. |

## Activation boundary

The [ordinary catalog tests](../tests/factions/world_eaters/integration/test_cult_of_blood_two_rounds.py) check both December catalogs through `current_tournament_muster`. The loader authenticates the separate page through the source registry. The detachment records both the MFM row and the App page. With Cult selected, the runtime index contains exactly six Cult cards per player, each with its own v1008 source ID, CP cost and handler. The numbered historical records stay separate.

The [two-round test](../tests/factions/world_eaters/integration/test_cult_of_blood_two_rounds.py) takes stationary and decline choices outside the Idol selections. The [mechanics tests](../tests/factions/world_eaters/unit/test_cult_mechanics.py) separately exercise paid decisions and state changes with controlled trigger contexts. Live combat across two rounds with every paid reaction remains unqualified.

The [shooting test](../tests/factions/world_eaters/integration/test_cult_shadow.py) uses Khârn's standard plasma pistol against eight infiltrating Goremongers. Only the targeted unit receives the In the Shadow of Brass Idols option. The test rejects a different target before payment, spends 1 CP and checks the 6+ protection for both attack damage and mortal wounds. It verifies the public receipt for each player and the effect's expiry by the Charge phase, then restores and replays the game. It does not establish a successful prevention roll or the improved 5+ in live shooting.

The [Fight tests](../tests/factions/world_eaters/integration/test_cult_shadow.py) move Khârn into charge range on Priority Assets layout 1. The defending Goremongers have 1 CP. Declining the opening cards leaves Shadow available after Khârn declares his attacks. Spending that CP on Horde instead makes an otherwise ineligible third-rank model able to attack. Spending it on Fail instead requires the out-of-range Hit reroll on a 1. Both opening cards expire at phase end. The tests restore the opening decision and replay each paid branch.

The [destruction tests](../tests/factions/world_eaters/integration/test_cult_destruction.py) use Priority Assets layout 3. An enemy Angron charges the Jakhals or the opposing Angron, then declares a sweep or strike respectively. Both defenders use CP earned during play. The tests branch at the last casualty, reject the wrong target and check the cost and both public views. Drawn places ten fresh Jakhals in Strategic Reserves. Vengeance records the attacking Angron as the killer. A separate mechanics test checks the subsequent reroll permission against that killer and an unrelated target.

The attached replacement control uses the same native setup with Butcher Lord. It isolates Shooting, provides test CP and issues rule-caused casualties through the Section 19 producer. The frozen formation completes only on the last casualty. The paid option targets the original Jakhal bodyguard and preserves the formation event. A standalone replacement retains Battleline and its MFM valuation while shedding attached role evidence. The restore checks bind its inventory and reserve entry to the original decision, spend and handler event.

## Checks and gaps

The destruction tests restore the decision before payment and the save after paying for either card. For Drawn, the preceding Charge checkpoint excludes the replacements. The Fight checkpoint includes all ten in Strategic Reserves. The test restores again after consolidation, checks exact replay and rejects forged inventories even with recomputed checkpoint hashes. Creation between boundaries in the same phase, chained replacements and later variant gameplay remain unqualified. The collected round-two Ingress case keeps the ten new models out of the first Command snapshot. They enter Strategic Reserves on the paid handler event and receive battlefield poses on arrival. The post-arrival save restores and replays exactly. A future candidate inventory, rejected handler, orphan placement result and missing transition all fail validation.

The [Maulerfiend test](../tests/factions/world_eaters/integration/test_december_maulerfiend.py) uses a 140-point Maulerfiend with two magma cutters in place of lasher tendrils. On Priority Assets layout 3, the cutters fire before the charge against Angron. At 16 of 16 wounds neither bonus applies. At 9 or 8 wounds The Scent of Blood adds 1 to the charge and Savage Exaltation adds 1 to melee Hit rolls. Neither state qualifies for the Wound bonus. Six controlled cases use the engine's damage events to set earlier wounds before selecting the charger. At 7 of 16 wounds on Angron the charge bonus is +2 at 8.999 and exactly 9 inches and absent at 9.001 inches. With 5 wounds left on the Maulerfiend, its fists receive +1 to Hit and +1 to Wound. At 4 and 1 wounds, the damaged profile cancels the Hit bonus while the Wound bonus remains. These cases exercise native decisions after fixture damage. Exact replay evidence covers the three cutter games. The catalog descriptions match the retained v1008 card. The compiled IDs date from July. The charge text differs in list formatting, capitalization and hyphenation. The test checks the conditions and effects of both clauses of each rule. The contact pose uses the packaged footprint and does not establish a physical measurement.

The [Forgefiend cases](../tests/factions/world_eaters/integration/test_december_forgefiend.py) check Furious Onslaught against both December catalogs and the retained v1008 text. The 150-point default has two distinct Hades autocannons and jaws. The 165-point alternate has three ectoplasma cannons and claws. A normal declaration at exactly 18 inches offers an optional Hit reroll. Accepting it survives restore and exact replay. In controlled targeting cases for each loadout, engaging the nearer infantry makes it ineligible and allows the farther target at 18 inches. At 18.001 inches the permission is absent. The damaged profile affects the Hit modifier independently. The controlled placements and wounds are separate from the replay.

The [Goremongers case](../tests/factions/world_eaters/integration/test_december_goremongers.py) compares the standard and Blood Harpoon musters at 70 points. One harpoon replaces one chainblade. The September Loping Speed binding matches the retained December wording after normalizing inch marks. On Priority Assets layout 1 an enemy Normal move ends just inside 8 inches. The optional reaction names the completed move and uses the recorded D6 result as its limit. Restoring the pending choice and declining leaves the unit in place. Taking the full rolled Normal move survives save, restore and exact replay. Separate controlled placements exercise exactly 8 inches, 8.001 inches and Engagement Range. The registered hook also rejects the wrong active player and the Shooting phase.

The [December Chaos Terminators card](https://www.40k.app/1008/factions/world-eaters/units/chaos-terminators) gives Bloody Fury a closest-eligible-target shooting condition and a charge declaration that commits the unit to ending engaged with the closest charge target. Neither December roster catalog contains sheet `000002629`. The development catalog's `000002629:bloody-fury` has no compiled rule. The 18-inch Forgefiend condition and a charge rule anchored to an engaged friendly unit each have different eligibility requirements. Qualification still needs the declared target choice to survive movement validation and replay.

The [Titanic range test](../tests/factions/world_eaters/integration/test_cult_paid.py) uses a provisional 7.5 by 5 inch Lord of Skulls footprint. The Idol and printed Stratagem distance checks both include Jakhals at 8.999 inches and exclude Goremongers at 9.001 inches. These distances exercise the selected estimate. They do not certify a physical kit measurement.

The [native mirror](../tests/factions/world_eaters/integration/test_cult_of_blood_two_rounds.py) uses Angron, ten Jakhals and eight Goremongers for 485 points per player. Butcher Lord variants attach a Slaughterbound. The [paid Command test](../tests/factions/world_eaters/integration/test_cult_paid.py) deploys Goremongers forward, rejects an opponent’s emitter, spends 2 CP on Brazen Idol and checks both player views and replay. The [Strategic Slaughter test](../tests/factions/world_eaters/integration/test_cult_redeploy.py) sends three units per side to Strategic Reserves after deployment, leaving a fourth eligible cultist unit on the board. The test supplies reserve valuations from each muster request.

The [Prince effects test](../tests/factions/world_eaters/unit/test_december_prince.py) checks Lord of Murder and Devastating Assault. The December bindings retire Direct the Slaughter and grant Strategic Commander and Tactical Leader. The [bearer test](../tests/factions/world_eaters/integration/test_cult_prince.py) uses those bindings, a provisional test sculpt and the December 180-point foot Prince. It checks Brazen Form and Chosen eligibility, Epic Hero rejection and restoration of the Toughness grant. The [ordinary December profile tests](../tests/factions/world_eaters/unit/test_december_native_profiles.py) cover the foot and winged Princes and the Lord on Juggernaut in the Berzerkers catalog.

The Chosen bearer chooses Infinite Rage in the opening Command phase. The deployed Jakhals receive the aura beyond 6 inches while they remain outside the printed Stratagem distance. Lord of Murder grants conditional Lone Operative. It supplies no second Aura to test.

The first collected run after integrating [#847](https://github.com/SobolGaming/Warhammer_40k_AI/pull/847) passed at `469ec3bca` on Priority Assets layout 1. The test checks four Fight phase completions, two Command choices per player, exclusion of spent Idols and expiration before the next selection. The persistence payload survived a save and restore unchanged. Replay reproduced the final event-log hash. The prior first-Shooting descriptor error on #845 did not recur.

## December roster boundaries

`current_tournament_muster` accepts the reviewed World Eaters exports `berzerkers` and `vehicle-zerkers`. Each totals 1,990 points. The catalogs contain 15 and 9 native datasheets respectively, with 18 distinct sheets between them. Both offer Berzerker Warband and Cult of Blood. Berzerkers also offers Vessels of Wrath and Vehicle Zerkers offers Brazen Engines. Inclusion in one catalog does not certify other rosters or all of a unit's rules.

The [native review candidate](../data/source_audits/world_eaters_2026_12/world-eaters-wave2-v1008.json) retains seven further v1008 datasheets and three detachments. The [inventory checks](../tests/factions/world_eaters/unit/test_december_world_eaters_inventory.py) compare those pages with December MFM v1.7 and the two catalogs. Neither roster offers Butchers of Khorne, Goretrack Onslaught or Possessed Slaughterband. The remaining native sheets are Master of Executions, Chaos Spawn, Chaos Terminators, both Chaos Predators, Helbrute and Heldrake. [December Event Companion v1.4, page 93](https://assets.warhammer-community.com/eng_09-12_warhammer40k_event_companion-nhuujbdwr1-bkjc4crzf4.pdf#page=93) lists both Predators as Hull without specifying dimensions. The [supplied estimates](../data/source_audits/world_eaters_2026_12/geometry.json) establish provisional heights only.

### Khorne Daemonkin and Blood Legions

The [Blood Legions review candidate](../data/source_audits/world_eaters_2026_12/blood-legions-v1008.json) preserves Pact of Blood, [Khorne Daemonkin](https://www.40k.app/1008/factions/blood-legions/detachments/khorne-daemonkin) and all five allied pages. The app places them under Blood Legions. The December MFM prices them under World Eaters. Pact of Blood precludes choosing Blood Legions as the army faction by default. The two exercise exports retain their original catalogs. The seven Blood Legions observations are registered as a separate package. The native review candidate remains outside the registry.

For the muster candidate, call `mfm_2026_12.roster_catalog(name, detachment_id="khorne-daemonkin")` with `berzerkers` or `vehicle-zerkers`. The [supplement](../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_daemonkin_v1008.py) has a distinct catalog ID. It carries the five allied sheets and Disciple of Khorne. The vehicle base also needs the mounted Lord and the two missing native bodyguard sheets referenced by his Leader record, Eightbound and Exalted Eightbound. All three come from the pinned Berzerkers catalog. No new exercise export is registered. The [access binding](../src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/daemonkin.py) checks the exact detachment and member definitions during roster validation. No Blood Legions model can be the Warlord.

| Allied unit | Historical World Eaters ID | Chaos Daemons comparison ID | December allied points | Official base (mm) |
| --- | --- | --- | --- | --- |
| Skarbrand | `000004104` | `000001105` | 315 | 100 |
| Bloodthirster | `000004105` | `000002582` | 310, then 325 from the third | 120 × 92 oval |
| Bloodletters | `000004106` | `000001114` | 90 for 10 | 32 |
| Bloodcrushers | `000004107` | `000001115` | 95 for 3 or 190 for 6, plus 20 from the third | 90 × 52.5 oval |
| Flesh Hounds | `000004108` | `000001112` | 75 for 5 or 150 for 10 | 60 × 35.5 oval |

The [source and muster checks](../tests/factions/world_eaters/unit/test_december_blood_legions_sources.py) distinguish both sets of IDs. Allied Bloodletters have OC 1, while native Daemons have OC 2. The allied Lash of Khorne has nine attacks and the native Lash has six. The allied auras target Blood Legions. Neither December Daemons export supplies a Flesh Hounds sheet. A matching name can resolve a price before the faction check rejects a Daemons selection.

The [ordinary loader tests](../tests/factions/world_eaters/unit/test_december_blood_legions_catalog.py) use both bases and the default registry. The [earlier synthetic tests](../tests/factions/world_eaters/unit/test_daemonkin_admission_prototype.py) retain their separate checks for missing and mismatched access. A 105-point Lord on Juggernaut with the 15-point Disciple of Khorne still contributes 120 points to the army. Only that conversion is excluded from the native allied subtotal. At Strike Force, 995 allied points pass and 1,005 exceed the cap. The paid Leader permission covers Bloodcrushers and Flesh Hounds. This candidate covers muster only. Deployment, the Disciple Deep Strike grant and allied gameplay still require independent proof.

### Blood Tithe execution gaps

The [retained detachment observation](../data/source_audits/world_eaters_2026_12/blood-legions-v1008.json) was captured at `2026-12-16T11:33:10.986Z` from the versioned 40k.app route. Its [update feed](https://www.40k.app/1008/factions/updates) identifies data version 1008, released 10 December 2026. The [source checks](../tests/factions/world_eaters/unit/test_december_blood_legions_sources.py) bind both the capture SHA-256 `b0b5e9cd004ed9168f6e8a6784db93d21f744ffe0ae4df0a6eb4d7213870e254` and operative-text SHA-256 `e3dc4df1c2a04dfef082e2a29676332d609d72d75bdc8aa120416de62d2f1c24`. The December faction supplement provides no Blood Tithe rule body.

An enemy rules unit's destruction needs an attributable World Eaters or Blood Legions source from the army earning the point. The ordinary gain requires one D6 roll per qualifying destruction, with one point on 3+. Blade of Endless Bloodshed replaces that roll for the bearer's unit's melee kills. Blood-forged Armour grants a separate point on the bearer's destruction. A failed roll must still consume its occurrence. An attached component's departure alone does not complete the starting rules unit.

The optional spend occurs at the start of the Command phase, including the opponent's. One of the four benefits costs 2, 3, 4 or 5 points and lasts through the battle. A Worthy Skull costs 1 CP and has a separate Fight phase window just after the friendly World Eaters or Blood Legions unit actually fought. It requires a Character or Monster model destroyed by that activation's attacks, awards D3 points and permits an immediate optional spend. The unit's selection alone does not establish that condition. Shared timing, ledger reconciliation, save and restore, both player views and exact replay remain unqualified for Blood Tithe.

| Benefit | BTP | Applies until the end of the battle |
| --- | ---: | --- |
| Enraged Abjuration | 2 | Friendly Blood Legions and World Eaters models gain Feel No Pain 5+ against Psychic Attacks and mortal wounds. |
| Daemonic Rage | 3 | Friendly Blood Legions melee weapons gain Lance. |
| Boon of Blood | 4 | Friendly Blood Legions units gain a 4+ invulnerable save. |
| Might of Khorne | 5 | Friendly Blood Legions units gain Blessings of Khorne. |

Ledger authentication is a separate blocker. The earlier probe accepted duplicate credits and inconsistent balances in the ledger alone, and an inconsistent opening balance before the first decision request established replay origin. A future implementation needs independently authenticated opening state, destruction occurrence, owner, cause and rule lineage. A source ID can recur. An accepted spend must record the payment and benefit together. A decline, invalid request or insufficient balance must leave both the ledger and RNG unchanged. No starting grant is inferred from this card.
