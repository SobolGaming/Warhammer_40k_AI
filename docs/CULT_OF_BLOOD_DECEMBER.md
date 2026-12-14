# Cult of Blood and World Eaters December qualification

This is a scoped December overlay. Keep the Berzerkers mirror as a separate control.

## Evidence

The [Cult of Blood card, version 1008](https://www.40k.app/1008/factions/world-eaters/detachments/cult-of-blood) was inspected directly on 13 December 2026. The card is outside the retained December observation set. The [source module](../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/world_eaters_cult_of_blood_v1008.py) keys rules to this version. The [December MFM](../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/december_2026/mfm.json) supplies prices, disposition and Butcher Lord bodyguard permissions. The [GW December World Eaters Faction Pack v1.4, page 7](https://assets.warhammer-community.com/eng_09-12_warhammer_40000_faction_pack_world_eaters-skqu1nmdkm-0cafykrggh.pdf) corroborates the Infiltrators update.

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
| Fail Not the Blood God | 1 | A cultist unit rerolls Hit rolls of 1 this Fight phase, or any Hit rolls within the printed Monster or Titanic distances. |
| Brazen Idol | 2 | Once per battle in the friendly Command phase, override one World Eaters Monster or Titanic emitter until the next friendly Command phase. A spent Idol is allowed. |

## Activation boundary

The December test fixture explicitly calls `with_cult_of_blood` on the Berzerkers catalog and selects the detachment in both muster requests. The ordinary catalog loader is unchanged. The generated ability support matrix reflects registered contributions. It does not establish default catalog activation. The v1008 contribution uses card IDs separate from the retained numbered activation records. A check of `build_runtime_content_bundle(config_for_cult())` at `469ec3bca` found exactly six Cult cards per player. Their IDs, source IDs and costs matched the overlay and every card had a registered handler. This check covers the selected mirror only. Reconcile the retained activation records and refresh generated coverage before advertising default catalog support.

The [two-round test](../tests/factions/world_eaters/integration/test_cult_of_blood_two_rounds.py) takes stationary and decline choices outside the Idol selections. The [mechanics tests](../tests/factions/world_eaters/unit/test_cult_mechanics.py) separately exercise paid decisions and state changes with controlled trigger contexts. Live combat across two rounds with every paid reaction remains unqualified.

The attached replacement control uses the same native setup with Butcher Lord. It isolates Shooting, provides test CP and issues rule-caused casualties through the Section 19 producer. The frozen formation completes only on the last casualty. The paid option targets the original Jakhal bodyguard and preserves the formation event. A standalone replacement retains Battleline and its MFM valuation while shedding attached role evidence. The restore checks bind its inventory and reserve entry to the original decision, spend and handler event.

## Checks and gaps

The [native mirror](../tests/factions/world_eaters/integration/test_cult_of_blood_two_rounds.py) uses the December Berzerkers catalog with a Cult overlay. Each 485-point force includes Angron, ten Jakhals and eight Goremongers. Attachment variants add a Slaughterbound with Butcher Lord. The [focused mechanics tests](../tests/factions/world_eaters/unit/test_cult_mechanics.py) clone a native opening, supply test CP and isolate timing and placement. Monster effect fixtures use Angron outside roster validation. They do not establish legal Epic Hero enhancement assignments, a native non-Epic Monster roster, another datasheet aura or Titanic geometry. Shadow checks distance at activation. The redeploy test covers permission and shared quota, leaving full reserve deployment for integration.

The [Prince test](../tests/factions/world_eaters/unit/test_december_prince.py) authenticates the [December observations](../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/december_2026/observations.json) with provisional geometry. Lord of Murder and Devastating Assault have scoped catalog execution. Strategic Commander and Tactical Leader replace Direct the Slaughter in the December overlay. The older generated report describes its predecessor catalog.

The closed December roster lacks qualified entries for the foot Prince, Lord on Juggernaut and Master of Executions. The retained Juggernaut card requires led-unit movement and horizontal transit for Aggressive Advance and an optional selection-to-fight effect for Crush All Who Stand Before Us. The Master needs current card and geometry evidence for its rerolls and command-point trigger. Further gaps include the winged Prince, Terminators, Predator Destructor, Helbrute, Heldrake and Lord of Skulls. Land Raider hull and Assault Ramp qualification remain separate.

The first collected run after integrating [#847](https://github.com/SobolGaming/Warhammer_40k_AI/pull/847) passed at `469ec3bca` on Priority Assets layout 1. The test checks four Fight phase completions, two Command choices per player, exclusion of spent Idols and expiration before the next selection. The persistence payload survived a save and restore unchanged. Replay reproduced the final event-log hash. The prior first-Shooting descriptor error on #845 did not recur.
