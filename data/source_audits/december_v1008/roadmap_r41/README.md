# December v1008 implementation schedule

**Linked pull requests**  1 completed · 22 started · 19 outstanding

**Including private work**  1 completed · 25 started · 16 outstanding

**R4.1 governs package order.** Use [status.json](status.json) for delivery status and [packages.json](packages.json) for package membership, owners and dependencies. The [prior index](../roadmap_v1/manifest.json) retains the original 74 batch IDs for source and test traceability.

Each package can span multiple pull requests. A merged change may cover part of several packages. The public column counts linked PRs. The overall column also counts private tests. Private work gives no merged or support credit. “Completed” requires verified merged coverage of every assigned group. “Outstanding” means no verified package-specific work has been linked yet.

The schedule assigns 441 groups to 42 packages. The four groups in H1, H2 and H3 stay on hold. View endpoints are conditional. Use [order.csv](order.csv) for dependencies and [views.csv](views.csv) for faction endpoints. The historical #900 and #898 sequence is superseded. Development may proceed while main CI is pending. All applicable review, qualification and merge requirements remain in force. See [contributor instructions](../../../../AGENTS.md), the [performance policy](../../../../docs/performance/PERFORMANCE_POLICY.md) and [CI workflow](../../../../.github/workflows/ci.yml). #900 and #903 give context only. #898 remains a predecessor outside the 42 proposals.

| ID | Package | Public | Overall | Merged work | Open work | Depends on | Evidence and limits |
|---|---|---|---|---|---|---|---|
| P01 | Roster projection and legal stock controls | completed | completed | #901, #905, #907 | — | — | #901 December price and profile bindings for the tested stock subset. #905 Cultist Firebrand points and Command target fixtures. #907 G1, G9 and G13 cover 608 projections, 62 drafts and 12 conditional price reviews. Across all five groups, 807 direct price and card links plus one linked pilot cover 808 routes. G5 verifies 19 physical component cases with 136 valid and 13 invalid selections. G8 verifies 107 sheets in 56 legal rosters. This closes the roster prerequisites only. Playable kits, equipment effects and combat remain with their owning packages. Private price projection covers 808 routes across groups 1, 5, 8, 9 and 13. Of these, 807 have a direct price record and Sir Hekhtur is linked to Canis Rex. The owner-approved next printed size within each copy bracket passed 50 intermediate cases and 34 rejection controls. Full roster and equipment coverage remains unverified. |
| P02 | Factory geometry after physical allocation | outstanding | started | — | — | — | Private Neophyte allocation and deployment replay. Mixed crew geometry and Boyz variant authority remain open. |
| P03 | FRAME footprints and fitted kit variants | started | started | #901 | — | P02 | #901 Fitted hull and raised-part geometry checks for selected profiles. Variant contours and unverified component shapes still need evidence. |
| P04 | Multi-body placement and pose authority | started | started | #901 | — | P03 | #901 One physical pair must satisfy both FRAME coherency limits. Independent Guardian crew identity and placement remain open. |
| P05 | Loadout quotas and bearer ownership | started | started | #901 | — | P01, P02, P03, P04, H1, H2 | #901 Collective exchange, special weapon limits and bearer checks. |
| P06 | Formation, leader and recipient legality | started | started | #901, #904 | — | P01, P02, P03, P04, P05, H1 | #901 Mandatory Support and optional Leader checks, including duplicate exclusions. #904 Formation offers bind the Leader and bodyguard. |
| P07 | Daemon candidate reconciliation and bearer timing | started | started | #901, #904 | — | P01, P05, P06 | #901 Physical bearer, attack group and Frenzy timing. #904 Barrage and Fascination ordering. |
| P08 | Daemon shadow, fortification and replacement | started | started | #901 | — | P01, P03, P04, P05, P06, P07 | #901 Horror split placement and Gnarlmaw crossing. Skull Altar placement remains conditional. |
| P09 | Attack rerolls and allowed faces | started | started | #901, #904, #905, #906 | — | P01, P02, P03, P05, P06, H1, H2 | #901 Attached sources and conditional attack rerolls. #904 Selected detachment predicates and permitted faces. #905 Group 185 covers Command target Hit rerolls and physical attacker eligibility for Renegade Warband and Veterans of the Long War. These two owner records leave group coverage open. #906 Physical prey and quarry identity and optional replacement. Of 688 owners, 394 are prerequisites, 207 verification and 87 implementation candidates. Private replay evidence links 79 of those 87, including negative controls. No package completion credit. Eight unlinked candidates include three FRAME routes, Harpooned, doctrine state, mixed Hidden eligibility and weapon identity. |
| P10 | Critical thresholds and hit generation | outstanding | started | — | — | P01, P02, P03, P04, P05, P06, P07, P09, H1, H2 | Private Contorted Epitome claws witness exercised Devastating Wounds. |
| P11 | Target filters, precision and visibility | started | started | #904 | — | P01, P02, P03, P04, P05, P06, P10, H1, H2 | #904 Lone Operative range and flying base boundary. |
| P12 | Attack profile and bearer grants | outstanding | outstanding | — | — | P01, P02, P03, P05, P06, P10, H1, H2 | No verified package-specific work linked. |
| P13 | Weapon eligibility and firing modes | outstanding | started | — | — | P01, P02, P03, P04, P05, P06, P07, P11, P12, H1, H2 | Private Hellflayer and Tormentbringer pistol group and bearer checks. |
| P14 | Attack counts and variable characteristics | started | started | #901 | — | P01, P02, P03, P04, P05, P06, P13, H1, H2 | #901 Primary and Extra Attacks aura scope. |
| P15 | Saves, allocation and damage prevention | started | started | #901, #904 | — | P01, P02, P03, P05, P06, P10, P11, H1 | #901 Damage scope, surviving recipient and attached source checks. #904 Invulnerable save reroll eligibility after target selection. |
| P16 | Destruction, mortal pools and thresholds | started | started | #905 | — | P01, P02, P03, P04, P05, P06, P07, P15, H1 | #905 Physical casualty completion and starting membership for scoring. Private DAMAGED 6 boundary checks for Battlewagon, Kill Rig, Hunta Rig and Gunwagon. |
| P17 | Recovery, first death and replacement | started | started | #898 | — | P01, P02, P03, P05, P06, P08, P16 | #898 Earlier phase-end return and placement work. Recheck residual requirements. |
| P18 | Setup, deep strike and reserve returns | started | started | #901, #904 | — | P01, P02, P03, P04, P05, P06, P07, H1 | #901 Chariot reserve placement and expiry. #904 Attached Deep Strike and Strategic Reserves restrictions. |
| P19 | Movement permissions, paths and escape | started | started | #901 | — | P01, P02, P03, P05, P06, P18, H1 | #901 Attached moves and path-dependent escape checks. |
| P20 | Reactive movement and shooting windows | started | started | #904 | — | P01, P02, P03, P05, P06, P11, P19, H1 | #904 Reactive shooting range prefilter and declaration controls. |
| P21 | Transport, firing deck and discharge | started | started | #901 | — | P01, P03, P04, P05, P06, P18, P19, H1 | #901 Source-specific passenger slot accounting. |
| P22 | Charges, rerolls and interrupts | started | started | #906 | — | P01, P02, P03, P05, P06, P19 | #906 Selected detachment, bearer and charge reroll checks. |
| P23 | Fight order and delayed removal | started | started | #904 | — | P01, P02, P03, P05, P06, P17, P22, H1 | #904 Engaged formation and Fights First activation. |
| P24 | CP economy, command grants and limits | started | started | #898 | — | P01, P02, P03, P05, P06, H1 | #898 Original discount decision and payment history. Strategic Commander authority remains open. |
| P25 | Leadership, aura and shock expiry | started | started | #898 | — | P01, P03, P05, P06, P07, P24, H1, H2 | #898 Battle-shock blocks the pledge while its bearer is alive. |
| P26 | Action eligibility and objective retention | outstanding | outstanding | — | — | P01, P02, P03, P05, P06, P25, H1 | No verified package-specific work linked. |
| P27 | Tracked states, activation and faction interactions | started | started | #906 | — | P01, P02, P03, P05, P06, P08, P12, P24 | #906 Tracked enemy choice, replacement and expired mark history. |
| P28 | Daemon allied pacts and divergent legions | outstanding | outstanding | — | — | P01, P05, P08, P27, H1 | No verified package-specific work linked. |
| P29 | Blessings, Thrill Seekers and attack order | outstanding | outstanding | — | — | P01, P03, P05, P06, P23, P24 | No verified package-specific work linked. |
| P30 | Dark Pacts and icon ownership | outstanding | outstanding | — | — | P01, P03, P05, P06, P09, P25 | No verified package-specific work linked. |
| P31 | Contagions and Cabal thresholds | outstanding | outstanding | — | — | P01, P03, P04, P05, P06, P15, P25 | No verified package-specific work linked. |
| P32 | Aeldari tokens and Drukhari expenditure | outstanding | outstanding | — | — | P01, P02, P03, P05, P06, P10, P12, P15, P16, P19, P24, P25, P27 | No verified package-specific work linked. |
| P33 | Marine doctrine and chapter inheritance | outstanding | outstanding | — | — | P01, P02, P03, P04, P05, P06, P27, H1 | Command selection, doctrine precedence and expiry need linked evidence. |
| P34 | Divergent chapter eligibility and leaders | outstanding | outstanding | — | — | P01, P05, P33 | No verified package-specific work linked. |
| P35 | Ork surge and damage thresholds | outstanding | outstanding | — | — | P01, P02, P03, P04, P05, P06, P16, P22, P27 | Stompa Riled Up source conflict remains open. |
| P36 | Shield hosts and teleport permissions | outstanding | outstanding | — | — | P01, P03, P05, P06, P18, P23 | No verified package-specific work linked. |
| P37 | Faith and allied army slots | outstanding | outstanding | — | — | P01, P02, P03, P05, P06, P24, H1 | No verified package-specific work linked. |
| P38 | Orders and Doctrina recipients | outstanding | outstanding | — | — | P01, P02, P03, P05, P06, P24 | No verified package-specific work linked. |
| P39 | Super-heavy walkers and Knight bondsman links | outstanding | outstanding | — | — | P01, P03, P05, P06, P19, P25, P35 | No verified package-specific work linked. |
| P40 | Synapse, Ambush and replacement | outstanding | outstanding | — | — | P01, P02, P03, P05, P06, P17, P18, H1 | No verified package-specific work linked. |
| P41 | Necron restoration and allocation | outstanding | outstanding | — | — | P01, P03, P05, P06, P17 | No verified package-specific work linked. |
| P42 | Guided fire and efficiency | started | started | #906 | — | P01, P02, P03, P05, P06, P11, P24, H1 | #906 Prioritised Efficiency target identity and Geomantic Hunters use limits. |

## Pull request evidence

- [#898](https://github.com/SobolGaming/Warhammer_40k_AI/pull/898) Fix shared roll ownership, return placement and Stratagem history for December gameplay (merged, [8a020094fad3](https://github.com/SobolGaming/Warhammer_40k_AI/commit/8a020094fad3ade1626bac792018a48c40438baf))
- [#900](https://github.com/SobolGaming/Warhammer_40k_AI/pull/900) Index December v1008 datasheet and detachment work by shared mechanic (merged, [e56b8498fa4a](https://github.com/SobolGaming/Warhammer_40k_AI/commit/e56b8498fa4a4aaa7a0da5c488c8656d07dda15b))
- [#901](https://github.com/SobolGaming/Warhammer_40k_AI/pull/901) Preserve roster and model ownership through combat, casualties and replay (merged, [d9aabc4b0c0a](https://github.com/SobolGaming/Warhammer_40k_AI/commit/d9aabc4b0c0a7ad7c8c6686e5acc8ca9e353357f))
- [#903](https://github.com/SobolGaming/Warhammer_40k_AI/pull/903) Reuse verified Tacoma source facts within one contract generation (merged, [116aa3de5970](https://github.com/SobolGaming/Warhammer_40k_AI/commit/116aa3de59702819db38375489c2048f1c4425c0))
- [#904](https://github.com/SobolGaming/Warhammer_40k_AI/pull/904) Preserve printed AP, physical reroll eligibility and pending decisions through restore (merged, [58057e67a92a](https://github.com/SobolGaming/Warhammer_40k_AI/commit/58057e67a92ae35313250534c4e951d1dea08a98))
- [#905](https://github.com/SobolGaming/Warhammer_40k_AI/pull/905) Validate paid rerolls on restore and align Command targets and casualty scoring (merged, [275cd2ffc4c1](https://github.com/SobolGaming/Warhammer_40k_AI/commit/275cd2ffc4c140373a54a3c5062a9801fdf471a0))
- [#906](https://github.com/SobolGaming/Warhammer_40k_AI/pull/906) Bind tracked targets and reroll grants to their physical owners (merged, [8d5a6121c6cb](https://github.com/SobolGaming/Warhammer_40k_AI/commit/8d5a6121c6cb6ff67b4bc838da7d70504572dd85))
- [#907](https://github.com/SobolGaming/Warhammer_40k_AI/pull/907) Track R4.1 package delivery and bind December roster prices to legal unit sizes (merged, [8834d83c665b](https://github.com/SobolGaming/Warhammer_40k_AI/commit/8834d83c665ba8acaa4485b904aa0359a45f4d6b))

## Keeping status current

Update [status.json](status.json) in each roadmap PR. Record the exact head, merge commit when available, affected package, implementation scope and proof paths. Refresh earlier open PRs against landed history. Keep missing stock, source and independent verification explicit. Record completion only after the merged changes and verification cover every group in the package. Keep this table in release order. Derive its public column from linked PRs and its overall column from those PRs plus the private receipts. List merged and open numbers separately. A completion record must cite merged PRs linked to that package, their verified group IDs covering its full group set, and the verification reference. Refresh the totals and commit the index and status together.
