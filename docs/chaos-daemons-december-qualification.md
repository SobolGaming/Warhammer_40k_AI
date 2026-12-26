# Chaos Daemons December qualification

These tests cover December roster components and defensive rules on ordinary army
lists. See [faction support](factions/chaos-daemons.md) for the current totals.
A source record or a successful muster alone does not qualify a rule.

## Scope of the release tests

| Area | Verified here | Remaining boundary |
| --- | --- | --- |
| December sources | The 12-observation package, Gnarlmaw, Beasts of Nurgle and Pink Horrors each resolve to their registered catalog hash. Swapped, altered and downgraded inputs are rejected. | The review covers these exact captures only. No new rule for removing advertisements or joining source spans is introduced. |
| Ordinary rosters | Monster Mash and Cavalcade Shadow Bloodthirster retain their catalog IDs and geometry. Both use the same expanded inventory. Berzerkers continues to use its own retained catalog. | Additional catalog entries do not prove a full game. Model heights and the numeric Large Flying Base dimensions remain simulation estimates. |
| Daemon Prince of Chaos on foot | The tests check allegiance selection, modifiers, movement, cannon attack counts, wound thresholds and the Daemonic Lord distance and keyword control. Eligible scenarios include exact replay. | Declining Unholy Vigour in a fixture does not establish activation, consumption or expiry. Out-of-phase attacks remain separate. |
| Fluxmaster | The tests compare attached and nearby Blue and Pink Horrors, check Stealth and the melee Hit penalty through a Precision kill, and verify expiry when the attack finishes. Altered Reality applies only to the Fluxmaster’s own Hit, Wound or save die. Restore and replay preserve its use across turns and allow a fresh use next round. | These checks apply to the v1008 profile. July package selection remains separate. |
| Horror leaders | Both December catalogs match the MFM Leader allowances for the Changecaster and Fluxmaster. Both can lead Pink or Blue Horrors. The Changecaster’s ranged Sustained Hits grant requires an attachment. Tests reject duplicate leaders and ineligible pairs. | A bodyguard save cannot spend the Fluxmaster’s Altered Reality. |
| Pink Horrors | Separate Icon and Instrument bearers grant Leadership 6+ and +1 to Charge rolls respectively. Split replacements keep the surviving leader and receive neither item. | The replacement Blue Horrors’ Fight ability needs separate verification. |

## Focused attack and return controls

- Both Slaughter and Carnage modes gain two attacks at seven wounds. Healing
  Skarbrand to eight removes the bonus. Bellow of Endless Fury is unaffected. The custom
  combat fixture permits non-strict rosters and starts replay after the
  recorded damage or healing.
- Putrid Appendages and focused Infernal Gaze have Devastating Wounds in
  both catalogs. The ordinary gaze provides the negative control. The
  Sorcerer tests resume allocation into attached Beasts and replay the
  remaining attacks, including Hazardous resolution where applicable.
- Syll’Esske returns at the original pose when legal. The Fight replay
  rejects an engaged position, an unsupported height and a clear but
  unnecessarily distant position before accepting the nearest legal return.
  The Shooting replay checks the owning player and first-death limit.

## Reproduction

Run the modules below with the locked environment and the generated build identity.
The Fight helper passes the mission's actual terrain into the battlefield constructor.
The roster checks use ordinary mustering. The focused combat fixtures above
exercise the printed profiles independently of full-list legality.

```sh
uv run --no-sync pytest --no-cov \
  tests/factions/chaos_daemons/unit/test_december_source_packages.py \
  tests/factions/chaos_daemons/integration/test_december_prince_allegiance.py \
  tests/factions/chaos_daemons/integration/test_horror_leaders_v1008.py \
  tests/factions/chaos_daemons/integration/test_pink_stock_v1008.py \
  tests/factions/chaos_daemons/integration/test_daemonettes_december.py \
  tests/factions/chaos_daemons/integration/test_fluxmaster_unit_defences.py \
  tests/factions/chaos_daemons/integration/test_devastating_profiles_v1008.py \
  tests/factions/chaos_daemons/integration/test_skarbrand_damaged_v1008.py \
  tests/factions/chaos_daemons/integration/test_syllesske_v1008.py \
  tests/rules/rules24/unit/test_return_placement_proof.py
```

## Follow-up work

Exploding Horrors requires separate Fight and casualty checks.
