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
Pages 10 and 11 are covered by the November 27 follow-up reported at
`c850b7f`. Its full revision and native prefixes were unavailable for this
design, so both exact layouts and all of their target footprints are
protected. The original West, Central Guard, Layout C and associated
controls stay in the historical inventory. Keep any additional documented
historical attempt in that inventory, including alternate releases,
materially different setups on the same page and failed prefixes.
[First recipe](stage4-layout-intake-recipe.json),
[exploratory batch](stage4-layout-batch-recipe.json).

Check overlap against that inventory and across the candidate pool before
admission, and check it again with the native prefix and checkpoint evidence
before cohort lock. A material geometry **or** decision-prefix match excludes
the connected family. Use transitive links across planned, failed, incomplete
and passed attempts. Apply all of the following:

- Compare actual terrain placements and the complete linked target footprint,
  using a geometry key independent of source labels. Canonicalize whole-board
  reflections, half-turns, side swaps, ring start and orientation, and renamed
  entity IDs. The board key uses all terrain-area polygons, and the target key
  uses every polygon in the linked logical area. These keys normalize
  coordinates to eight decimals and then hash sorted, compact UTF-8 JSON.
  The target key is compared to every objective footprint on every protected
  registered page.
- Also compare the decision-relevant local geometry including the target
  footprint, deployment approach and physical terrain the fixed routes can
  encounter. Align relative geometry as well as board coordinates.
  A reused approach-and-target configuration still collides when distant
  pieces, cosmetic coordinates or names differ. Review near matches
  explicitly. Exact canonical-layout payload hashes pin identity and do not
  replace spatial comparisons.
- Compare the setup and decision prefix through the corresponding cutoff.
  Use normalized roles, source model profiles, deployed poses, ordered
  nontrivial actions and their typed payloads and paths, plus the origin state
  when available. Apply the same reflections, role and side swaps, and remove
  incidental request, game, unit and event IDs from the comparison. Compare
  on the prefix actually available for a failed attempt. Common menu or
  completion tokens alone are insufficient without the corresponding material
  state, placements or movement. Use native request, decision, event and
  persistence commitments as additional evidence. An unresolved possible
  collision keeps the affected component ineligible.

Record the Force Dispositions, deployment template and donor source for
every row. Sharing any of them alone neither establishes separation nor
constitutes a material match. Require three distinct unordered Force
Disposition pairs among the locked held rows for matchup coverage. Coverage
controls may share a pair with a held row. Before review, the seven proposed
boards and target footprints were compared against all 38 known October
boards and their linked objectives. That static check found distinct
geometry keys. The complete archival and native prefix checks remain gates
for later work.

Attempt every row in ascending rank after the design and driver are pinned.
Require the declared stratum and a pass at both seeds. Lock the first
lexicographically ordered in-quota rank list across disjoint families.
Replacements come from the same stratum before lock, using that same
selection rule. There is one contested candidate. Failure of that candidate,
or any other quota shortfall, leaves the cohort unlocked and ends intake.
Record each exclusion and reason. Freeze the plan, selected recipes,
driver and engine revisions, and provenance-only native receipts before
outcome collection. The locked cohort has zero replacements.

## Outcome-free admission

Use a small development-only driver over `LocalGameSession` and ordinary
actor-scoped submissions. Pin its revision and its exact config payload
hash for each family and seed. Verify the ruleset, dependency lock, source
and catalog identities. Use the manifest startup seeds, caps, actors,
paths and choices without substitutions. The existing [intake helper](../scripts/stage4_layout_intake.py) shows the native submission and replay
surfaces. Its first-page recipe, path selector and evaluator are outside
this driver.

1. Deploy by the issued `submit_deployment_placement` requests, choosing
   S then E for A and the single opponent for B. Bind every proposal to
   the current request, actor and model IDs. Select the same fixed
   secondaries for both sides. Use issued choices to finish reserves,
   formations, redeploy and prebattle. Decline optional reactions and
   actions, and skip Shooting and Charge. Use the declared Punishment
   selection for page 28 whenever requested at the named window.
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
   manifest's controller and OC on both seeds. A held start requires the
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

Treat missing or hidden evidence, a wrong actor or phase, an unexpected
mandatory request, cap expiry, an invalid path, and a replay or identity
mismatch as typed ineligibility. The solved geometry and route lengths
are static design evidence. The manifest expects E to reach the target
in A1 on each held row and S to take a separate route off that target.
Native legality remains to be demonstrated. Keep any automatically
produced prefix VP opaque inside sealed persistence and replay comparison.
Admission receipts carry provenance, visible controller and OC, action
and replay evidence only.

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

Independent review can inspect this revision's native constructor route,
source hashes, static route clearances, historical overlap scope and fixed
design rules. A later authorized admission still requires the small driver
and a complete provenance comparison. A shortfall stops the path to
descriptive outcomes at intake.
