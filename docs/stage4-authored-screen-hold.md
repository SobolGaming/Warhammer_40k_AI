# Stage 4 Screen vs. Hold on registered layouts

This design candidate proposes seven ordinary setups on existing Event Companion
battlefields. Four propose held starts across four distinct Force Disposition
matchups, two propose empty starts and one proposes a contested start. The
[ordered manifest](stage4-authored-screen-hold-candidates.json) fixes the layouts,
poses and routes. The target cohort has three held, one empty and one contested
family. This is a descriptive development study. The [original #771 protocol](https://github.com/SobolGaming/Warhammer_40k_AI/pull/771) is separate.

## Supported setup and source

Use `MissionSetup.from_mission_pack` with
`warhammer_event_companion_2026_07_mission_pack()`, the manifest's pool entry
and terrain layout, A as attacker, B as defender, and its directional Force
Dispositions. Require the resulting battlefield ID, deployment ID, edges,
primary assignments, target ID, center and links to match the manifest.
The constructor resolves the registered battlefield from its components.
The engine verifies the full result against the canonical layout at game
configuration. Keep all footprints, features, objective links, deployment
zones and regions exactly as imported. The authored variables are the units,
deployment placements and subsequent decisions.

This route uses the existing source-pack import and setup entry points.
A layoutless `MissionSetup` with terrain areas or linked objectives is
rejected. A registered ID requires its exact canonical source geometry.
The earlier custom-terrain design is superseded. [Native constructor and
identity validation](../src/warhammer40k_core/engine/mission_setup.py),
[mission source validation](../src/warhammer40k_core/engine/missions.py),
[existing Stage 4 setup route](../scripts/stage4_layout_intake.py).

The October v1.3 Event Companion supplies the exact imported board geometry,
with the reviewed runtime projections of objective locations. The July v1.1
runtime import supplies directional missions and scoring. The manifest pins
both hashes and identifies the exact terrain-area members for each target.
The published diagrams and their runtime interpretation remain distinct.
Standalone Chapter Approved casual deployment-card coordinates are unresolved.
[October v1.3 PDF](source_rules/eng_14-10_wh40k_event_companion-rdwnqprl4c-nj8oqogadv.pdf),
[geometry source audit](../data/source_audits/event_companion_2026_10/README.md).

Fix the native `GameConfig` off `canonical_setup_prebattle_smoke_config` with
the manifest family as `game_id`, the current seed as `private_rng_seed`, the
canonical mission setup, and its native CORE Combined Arms catalog and
development roster mode (allow_legacy_non_strict_rosters). Replace the muster selections with the specified
one-model units in S/E/B role order and use an empty reserve-points tuple.
Bind the army IDs, player IDs, Force Dispositions and turn order as listed.
Use catalog-default equipment and the issued model IDs. Use ordinary
unattached, unembarked, on-board deployment only. Coordinates are board
inches with origin bottom left, x right, y up, z zero. A faces 0 degrees
and B faces 180 degrees. The role names are S for the screen, E for the
ally, and B for the opposing unit. [Existing setup catalog](../src/warhammer40k_core/adapters/setup_smoke.py).

## Historical overlap and locked selection

The manifest reserves all 38 registered pages known from the #771 development,
#774 exploratory and follow-up inventories. It includes every concrete
exploratory recipe whether it passed, failed, was capped or went unselected.
The recovered follow-up archive covers pages 10 and 11 and binds both
native seed prefixes for each. The [archive commit](https://github.com/SobolGaming/Warhammer_40k_AI/commit/c850b7faca391901137c526b96673205c8cb876f),
tree, canonical plan hash, and outcome-free batch receipt hash are pinned.
The checker authenticates all three raw inputs before parsing the receipt.
It retains every verified checkpoint, decision and event prefix, even if a
later menu probe failed or the row was unselected. The original West,
Central Guard, Layout C and associated controls are covered by protected
geometry and their previously published prefix commitments. The archive
and original recipe also bind the declared poses for attempts that stopped
before A2. The archive contains native prefix commitments and the frozen
recipes. Relative checks use those recipes and their possible A2 endpoints.
Any newly recovered historical attempt requires a fresh inventory review.
[First recipe](stage4-layout-intake-recipe.json),
[exploratory batch](stage4-layout-batch-recipe.json).

The static audit excludes a match in any of the following geometry or prefix
projections, against history and between candidates.

- Absolute board footprints and complete linked target footprints are compared
  under both reflections and their half-turn. Every objective footprint on
  a protected page is checked.
- Local geometry is centered on the linked footprint bounds and compared
  under reflections and quarter-turns at 0.01-inch precision. It includes
  the physical feature footprints within 12 inches of the target. Distant
  differences cannot hide a carried-over local layout.
- Absolute deployment pose sets and target-relative deployment and A2 pose
  sets are matched independently of role and unit IDs. For an archived
  directional R1 move, compare every possible fixed-generation endpoint
  matching the frozen direction and proposal lengths. Keeping all such
  endpoints is conservative and covers partial and failed probes.
- At intake, compare the three verified native prefix commitments again.
  Any collision quarantines all affected candidates, including when the
  other owner stopped on a cap or failed admission. If a worker reaches a
  verified origin before timing out, its early commitment is preserved.
  Missing or drifting archive bindings block the run.

Record Force Dispositions, deployment template, and donor source as provenance.
The held quota requires three distinct unordered pairs for matchup coverage.
A coverage control may share a pair with a held row.

The absolute footprint serialization uses an array of `[exterior, holes]`
pairs. Remove the polygon's closing vertex, round Python binary64 coordinates
to eight decimal places, and choose the lexicographically least cyclic ring
start across both windings. Sort holes within each polygon and sort polygons
within each board or linked footprint. For each permitted board transform,
construct that full array and take the smallest array. Hash compact UTF-8
JSON with Python float spellings, no added whitespace and no newline.
The static audit recomputes the two manifest footprint digests for every row.

For a 10-by-6 board with one rectangle at (2,1), (4,1), (4,2), (2,2) and no
holes, the exact bytes and their SHA-256 are

```text
[[[[2.0,1.0],[2.0,2.0],[4.0,2.0],[4.0,1.0]],[]]]
df166fbb8c1b3c5216dd58ff168335abcfdd72daa9c8cb28951b463069378c79
```

Attempt every row in ascending rank after the design and driver are pinned.
Require the declared stratum and a pass at both seeds. Lock the first
lexicographically ordered in-quota rank list across disjoint families.
Replacements come from the same stratum before lock, using that same
selection rule. There is one contested candidate. A first-seed failure
on page 22 stops its intake before the second seed.
Failure on either seed, or any other quota shortfall, leaves the cohort unlocked.
Record each exclusion and reason. Freeze the plan, selected recipes,
driver and engine revisions, and provenance-only native receipts before
outcome collection. The locked cohort has zero replacements.

## Outcome-free admission

Use the development-only [driver](../scripts/stage4_native_preflight.py)
over `LocalGameSession` and ordinary actor-scoped submissions. The manifest
pins the exact config payload for all fourteen family-seed entries, the
engine build and the LF-normalized dependency lock. The static audit verifies
these inputs and emits the plan and driver hashes. Use the manifest startup seeds, caps, actors,
paths and choices without substitutions. The existing [intake helper](../scripts/stage4_layout_intake.py) shows the native submission and replay
surfaces. Its first-page recipe, path selector and evaluator are outside
this driver.

1. Deploy by the issued `submit_deployment_placement` requests, choosing
   S then E for A and the single opponent for B. Bind every proposal to
   the current request, actor and model IDs. Select the same fixed
   secondaries for both sides. Use issued choices to finish reserves,
   formations, redeploy and prebattle. Decline optional reactions and
   actions, and skip Shooting and Charge. Use the declared Punishment
   selection for page 28 at the two frozen A1 and A2 Command windows.
2. During A1, S uses the issued Hold and E takes `a1_ally` when supplied.
   Otherwise E Holds. During B1 use `b1_opponent`. All listed moves use
   the issued Normal Move and its typed child request. Construct one
   straight ground-level `PathWitness` from the exact current pose to the
   specified endpoint, preserving facing. Native validation owns acceptance.
   Use the prescribed S-first order at A2 and stop at S's
   `select_movement_action` request.
3. Get the target controller from A's actor-visible native A2 turn-start
   objective evidence. Sum current, unredacted OC per side from models in
   contact with the complete linked footprint in A's view. Require the
   manifest's controller, OC and exact placed model poses on both seeds. A held start requires the
   same controller at both checkpoints, positive contact OC from that
   side alone, and positive contact from E. Secured control with zero
   physical OC fails. Empty requires zero OC on both sides and no controller.
   Contested requires positive OC on both sides, here with a tied total of
   two and no controller.
4. Verify exact round-trip persistence, both scoped projections and event
   streams, and independent replay of the A2 checkpoint. Restore exactly
   that checkpoint into independent Hold and Screen forks. Hold submits
   the issued `remain_stationary`. Screen submits the issued
   `normal_move` and the exact `a2_screen` witness. Verify both immediate
   endpoints and their replays. Stop each fork at the resolved S action,
   before other activations and any post-choice scoring window.

Treat missing or hidden eligibility evidence, a wrong prefix actor or phase,
an unexpected mandatory request, and a native rule rejection as typed seed
ineligibility. Preparation, authorization, checkpoint, replay and isolation
integrity failures block the entire batch before cohort selection. The
supervisor accepts a seed-local wall timeout only after the worker reports
preparation bound to the reviewed audit hash. Unknown worker failures and
unverified worker output block the batch. Only genuine seed ineligibility
can advance a reserve. The solved geometry and route lengths are static
design evidence. The manifest expects E to reach the target
in A1 on each held row and S to take a separate route off that target.
Native legality remains to be demonstrated. Keep any automatically
produced prefix VP opaque inside sealed persistence and replay comparison.
Admission receipts carry provenance, visible controller and OC, poses,
witness hashes and replay commitments only.

## Paired descriptive evaluation

Every block uses one family, one pinned seed, one opponent policy and the
same verified A2 checkpoint for all three arms. The arms are Always Hold,
Always Screen and the deterministic challenger. The challenger selects
Screen only when A controls the target, E contributes positive visible OC,
S and B contribute zero, and B's visible closest-part horizontal distance
to the linked terrain is within B's visible current Movement characteristic.
It selects Hold otherwise, including when an input is unavailable.
All three policies see the same A2 actor view and two action IDs, and use
the same admitted Screen witness when chosen. Seed, opponent policy and
downstream events are outside the policy inputs.

In every arm E takes the prescribed `a2_ally` Normal Move. Passive B uses
the issued Hold. Active B tries the fixed preferred and alternate
`b2_active_paths` in order. Use one disposable native probe per endpoint
from the matching request, submit the first accepted path, and use the
issued Hold when both are rule-rejected. Unsupported, unexpected or
incomplete probes are gaps. Keep other decisions as in the prefix.
Stop at A3's first `select_movement_unit` request after Command scoring,
before A3 movement. Verify exact replay and scoped evidence at the common
horizon. Record native draw counts, which may differ between continuations.

Use the change in native A-minus-B total VP from origin to endpoint.
Compute challenger-minus-Hold and challenger-minus-Screen within each
complete block. Give each family its four equally weighted seed-by-opponent
blocks and give the five complete families equal weight. Report planned and
complete block counts, policy choices, response dispositions, gaps and cap
losses. A family mean needs all four blocks. An incomplete or quarantined
block withholds cohort means. Report paired contrasts only for complete,
unquarantined blocks, with denominators. The protocol carries no
confirmatory or superiority decision.

## Local review entry points

Run from the repository root with `src` and the root on `PYTHONPATH`. Point
`--archive-dir` to the directory containing the recovered files below.
The audit computes hashes and compares source and config data without
starting a session.

- `stage4-layout-prospective-recipe.json`
- `stage4-layout-prospective-provenance.json`
- `stage4-reserve-run-52239190889/batch.stdout.json`

```sh
python -B -m scripts.stage4_native_preflight audit --archive-dir <archive-dir>
python -B -m pytest -qs --no-cov -p no:cacheprovider scripts/stage4_native_preflight_checks.py
```

The opt-in checks use synthetic inputs and one page 9 noncandidate game.
The future authorized command is `run-local --archive-dir <archive-dir>
--audit-sha256 <reviewed-audit-sha256>` on the same driver module.
The supervisor isolates each seed in its own process, applies the per-seed
wall cap, and emits an admission receipt, an intake shortfall, or a batch block.
The command is gated by the reviewed audit hash. A provisional cohort
receipt is available for review before any later study lock.
