# Fractured Fronts v2 Stage 4 feasibility

The prospective Screen/Hold study completed all 32 locked pairs and all 64
exact in-run arm replays, with zero post-lock exclusions. The frozen
challenger chose Hold 20 times and Screen 12 times. Its mean VP
difference was 0.00 against each constant policy.
Both players gained the same VP in the Hold and Screen arms of **every**
matched pair. These results describe eight authored pickup layouts at the
registered local horizon.

## Intake and execution

The [v2 protocol](stage4-pickup-layout-protocol.md) defines the registered
Fractured Fronts release, preflight, cohort lock and paired comparison.
The [compact receipt](stage4-fractured-fronts-v2-receipt.json) binds the
registered inputs, sealed cohort and final result. It records the dispositions
in source order and identifies the engine, scorer and response rules used.
The older October study retains its own registration and intake receipts.

Outcome-free intake started at 16:04:36 UTC on 30 November 2026. Of 40
origin attempts across 20 boards, 34 seeds were eligible and 17 families qualified.
Ash Weir hit the 180-second seed wall cap at both seeds. Broken Relay and
Spindle Arch each returned two `native_path_rejected` dispositions. The
frozen rule locked eight disjoint families with distinct unordered Force
Disposition pairings, comprising three empty, three held and two contested
origins. Nine qualifying families remained outside the lock.

The engine was the [#799 merge](https://github.com/SobolGaming/Warhammer_40k_AI/pull/799)
at `978b41c9c4789e2591a95c0219a4fc6d8bad338d`. The exact scorer was
`07eff948eb243d8c8d42962056664f888765e02e` with tree
`d14d27ff5c6e6d1e0e35dda87d7903d2323daecb`. Scoring used the original
two seeds and two opponent responses. It forked both arms at S's A2 Movement
offer, excluded the issued Advance, and applied the same E follow-through rule
in both arms. Every selected Screen path passed its first native probe. All
64 arms passed strict restore, both scoped views and event streams, and exact
in-run replay through A's first A3 Movement unit-selection request after
Command scoring. The continuation overlap check cleared the locked cohort
with zero post-lock exclusions, replacements or incomplete blocks.

## Responses and results

| Response | Complete pairs | Challenger Hold / Screen | B in each arm | B candidates beyond cap | Screen candidates beyond cap |
| --- | ---: | ---: | --- | ---: | ---: |
| Passive | 16/16 | 10 / 6 | 16 issued Holds | 0 | 0 |
| Active | 16/16 | 10 / 6 | 14 preferred Normal Moves, 2 issued Holds | 64 across both arms | 0 |

At Breach Court seed 1, active B's preferred route returned
`enemy_engagement_range_transit_forbidden` and its alternate returned
`enemy_vehicle_monster_transit_forbidden` in both arms. B used issued Hold
in each arm. A held the target with 2 OC to B's 0 and the VP gains were
3–0 in both arms. Seed 2 recorded the same response and score. The fallback
therefore shows zero measured denial in this comparison. No active alternate
committed anywhere in the cohort. Each of the four response × seed strata
contained 16 arms with zero realized native draws at the endpoint and zero
draws added after the origin.

Each row covers four pairs, one for each response × seed combination. The A/B
gains are shared by both arms at both seeds for the indicated response. The
last two columns give the two contrasts in VP, in Always Hold / Always Screen
order.

| Family | Origin | Challenger | Passive A/B gain | Active A/B gain | Family mean | Leave-family-out mean |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Breach Court | Empty | Hold | 3 / 0 | 3 / 0 | 0 / 0 | 0 / 0 |
| Cinder Quay | Held | Screen | 4 / 0 | 4 / 0 | 0 / 0 | 0 / 0 |
| Copper Orchard | Held | Screen | 8 / 0 | 8 / 0 | 0 / 0 | 0 / 0 |
| Dust Crossing | Empty | Hold | 4 / 5 | 4 / 5 | 0 / 0 | 0 / 0 |
| Ferric Basin | Contested | Hold | 0 / 0 | 8 / 0 | 0 / 0 | 0 / 0 |
| Floodmark | Held | Screen | 4 / 0 | 4 / 0 | 0 / 0 | 0 / 0 |
| Glass Spillway | Empty | Hold | 4 / 0 | 4 / 0 | 0 / 0 | 0 / 0 |
| Ossuary Yard | Contested | Hold | 0 / 0 | 4 / 0 | 0 / 0 | 0 / 0 |

Giving each family equal weight yields 0 VP for both contrasts. Each
leave-one-family-out range is [0, 0] VP. The ranges describe sensitivity
to dropping one family and carry no confidence coverage.

The registered feasibility comparison is complete. The roadmap's first
learning experiment still needs useful native candidate and follow-through
coverage for its core cases, eligible trajectories, and the declared
held-out contextual-choice and follow-through evaluation. A superiority
claim requires a separate prospectively designed, independently justified
confirmatory cohort. The evidence here supports the registered pickup
layouts, fixed responses and local VP horizon.
