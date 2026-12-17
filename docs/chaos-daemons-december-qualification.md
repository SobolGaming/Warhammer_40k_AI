# Chaos Daemons December qualification

This change adds December roster components and checks two defensive rules on ordinary
army lists. [Faction support](factions/chaos-daemons.md) stays at 39 of 53 datasheets
and 8 of 9 detachments supported. The other 14 datasheets and one detachment remain
partial. A source record or a successful muster alone does not qualify a rule.

## Scope of the release tests

| Area | Verified here | Remaining boundary |
| --- | --- | --- |
| December sources | The 12-observation package, Gnarlmaw, Beasts of Nurgle and Pink Horrors each resolve to their registered catalog hash. Swapped, altered and downgraded inputs are rejected. | The review covers these exact captures only. No new rule for removing advertisements or joining source spans is introduced. |
| Ordinary rosters | Monster Mash and Cavalcade Shadow Bloodthirster retain their catalog IDs and existing profiles and geometry. Both use the same expanded inventory. Berzerkers continues to use its own retained catalog. | Additional catalog entries do not prove a full game. Model heights and the numeric Large Flying Base dimensions remain simulation estimates. |
| Daemon Prince of Chaos on foot | The tests check allegiance selection, modifiers, movement, cannon attack counts, wound thresholds and the Daemonic Lord distance and keyword control. Eligible scenarios include exact replay. | Declining Unholy Vigour in a fixture does not establish activation, consumption or expiry. Out-of-phase attacks remain separate. |
| Fluxmaster | The tests compare attached and nearby Blue Horrors, check the melee hit modifier and verify one ranged cover adjustment through Stealth. The staged scenarios include restore and replay. | Expiry after the bearer dies still needs a complete attack sequence with authenticated turn history. July package selection remains separate. |

## Reproduction

Run the three modules below with the locked environment and the generated build identity.
The Fight helper passes the mission's actual terrain into the battlefield constructor.
The tests use normal roster checks and no captured game saves.

```sh
uv run --no-sync pytest --no-cov \
  tests/factions/chaos_daemons/unit/test_december_source_packages.py \
  tests/factions/chaos_daemons/integration/test_december_prince_allegiance.py \
  tests/factions/chaos_daemons/integration/test_fluxmaster_unit_defences.py
```

## Follow-up work

The Pink source remains authenticated. Its December stock profile and leader links
are deferred with the replacement models. Split, terminal handoff
and Exploding Horrors need separate history and placement checks. Epidemius's Tally
case still depends on its matching handler and restoration roster fixture. The
Syll’Esske gathered attack, Changeling targeting and restore work, Hellflayers
source admission and Great Unclean One height remain outside this change.
