# Cult of Blood and World Eaters December qualification

This work is provisional on the December tournament profile. It does not qualify a complete detachment. Keep the existing Berzerkers mirror as a separate control.

## Evidence and execution

- The [versioned Cult card](https://www.40k.app/1008/factions/world-eaters/detachments/cult-of-blood) was read during the Queue 7 source review. The review recorded Battleline for both cultist datasheets, three one-use Idol choices, Command duration, 6″/9″ ranges, the 4+ invulnerable save and bearer-only Infiltrators. The card itself is absent from the retained 56 observations. The existing [earlier mirror](../../data/source_snapshots/wahapedia/10th-edition/2026-06-14/json/Detachment_abilities.json) corroborates the +1 values. Recheck the exact card before qualifying these clauses.
- The [December MFM](../../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/december_2026/mfm.json) supplies 2 DP, Priority Assets and the paid Butcher Lord permission for Jakhals and Goremongers. The app grant and MFM permission have separate identities. The bearer-only grant currently requires a single-model bearer unit.
- The [native test](../../tests/factions/world_eaters/integration/test_cult_of_blood_two_rounds.py) uses the December Berzerkers catalog with an explicit Cult overlay. The 485-point mirror includes Angron, ten Jakhals and eight Goremongers. The two attachment variants add a Slaughterbound with Butcher Lord. The 100 mm Angron is a Monster. This fixture supplies no Titanic distance proof.
- The [Prince test](../../tests/factions/world_eaters/unit/test_december_prince.py) authenticates the December [observations](../../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/december_2026/observations.json) and uses the earlier provisional geometry fixture. Lord of Murder and Devastating Assault have scoped catalog execution. In the December overlay, Strategic Commander and Tactical Leader replace Direct the Slaughter. The older generated report describes its predecessor catalog.

## Remaining work

Retain the exact v1008 text and verify bearer restrictions, affected models, timing, costs and limits before adding Brazen Form (25), Chosen of the Blood God (15) and Strategic Slaughter (20). Verify Bloody Vengeance, Drawn to the Slaughter, In the Shadow of Brass Idols, Fail Not the Blood God, Bloodthirsty Horde and Brazen Idol individually. Preserve separate printed distances and aura ranges. Test one-emitter overrides and reserve replacement identity separately from the ordinary Idol state.

The December Berzerkers catalog has no qualified Lord on Juggernaut, Master of Executions or Daemon Prince entry. The Juggernaut card is retained. Aggressive Advance requires led-unit movement and horizontal transit. Crush All Who Stand Before Us requires a choice on selection to fight and separate model and target checks. The Master still needs current card evidence for its rerolls and command-point trigger. Preserve the existing melee rerolls. Further native gaps include the winged Prince, Terminators, Predator Destructor, Helbrute, Heldrake and Lord of Skulls. Land Raider hull and Assault Ramp qualification belong to the separate vehicle work.

On the #845 baseline the native two-round test reaches the first Shooting phase and encounters a primary mission action descriptor mismatch. Keep the test collected. Requalify against the repaired December mission profile, retain exact replay and refresh the capability report before publication.
