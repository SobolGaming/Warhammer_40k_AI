# Stage 4 authored Screen vs. Hold

This design candidate compares one A2 Movement choice across independently authored
scenarios. The [ordered manifest](stage4-authored-screen-hold-candidates.json)
proposes five held starts, two empty starts and two contested starts. The target
cohort has three held, one empty and one contested family. All nine are proposals.
The comparison is descriptive and scoped to these development scenarios. The
[original #771 protocol](https://github.com/SobolGaming/Warhammer_40k_AI/pull/771)
and [synthetic calibration #786](https://github.com/SobolGaming/Warhammer_40k_AI/pull/786)
have separate scopes.

## Geometry and native setup

Use the 11th edition Chapter Approved mission pairings as imported by the engine.
The October v1.3 Event Companion supplies the board, deployment orientations and
printed deployment dimensions for all rows. The manifest binds each row to its
PDF page, reviewed source row and deployment template. The five rows marked
`reviewed_event_companion_runtime` also carry the exact objective reference
coordinates from the pinned project import. These are reviewed, quantized
locations extracted from diagrams. They are project coordinates for objective
anchors and do not specify the publisher's physical terrain poses. The other
four rows use the printed deployment template and authored objective coordinates.
Standalone Chapter Approved casual deployment-card coordinates are unresolved.
The directional mission assignments and scoring come from the separate July
v1.1 runtime import with reviewed card transcriptions. [Chapter Approved deck
overview](https://www.warhammer-community.com/en-gb/articles/p3i6aa3h/the-chapter-approved-deck-what-is-it-and-how-does-it-work/),
[October v1.3 PDF](source_rules/eng_14-10_wh40k_event_companion-rdwnqprl4c-nj8oqogadv.pdf),
[layout extraction and source limits](../data/source_audits/event_companion_2026_10/README.md).

Use the 44 by 60 inch board with origin at the bottom left, x right and y up.
Copy the donor row's deployment and battlefield-region polygons at the manifest's
orientation. Use A as attacker and first player and B as defender. Start with the
native Event Companion pack and the manifest's pool entry, directional Force
Dispositions and primary missions. Create a custom, layoutless `MissionSetup`
using the source mission identity and separate authored component identities.
Set `battlefield_layout_id` to null, `deployment_map_id` to `{family}-deployment`,
and `terrain_layout_id` to `{family}-terrain`. Use `{family}-zone-{role}` for
deployment zones and `{family}-region-{role}` for the matching source region
roles, with `{family}:region:{role}` provenance. The template polygons and
territory ownership stay paired with their source roles. The runtime's
[custom setup validation](../src/warhammer40k_core/engine/missions.py)
and [terrain objective linking](../src/warhammer40k_core/engine/mission_setup.py)
own acceptance.

For each `objectives` row `[suffix, role, x, y]`, create objective
`{family}-objective-{suffix}` at `(x,y,0)` with the supplied role. Link it
via `ObjectiveTerrainAreaDefinition` to one physical and logical area
`{family}-area-{suffix}`. Use the supplied role in both definitions and the
suffix as the objective display name. Use source IDs
`{family}:objective:{suffix}` and `{family}:objective-link:{suffix}`. Use the target's explicit rectangular bounds
`[xmin,ymin,xmax,ymax]`; center all other exposed, featureless rectangles
on their references with the row's `[width,depth]`. Each rectangle uses the
four corners from lower left counterclockwise, an authored footprint-template
ID matching its area ID plus `-footprint`, identity transform and rotation
zero. Use `terrain_layout_area` for the area kind, the family as the source
layout ID, `explicit` as the source transform and no symmetry axis. The 11th edition
terrain objective rule uses occupancy of the linked footprint. The objective
reference point labels that area. [Official objective rules receipt](../data/source_audits/event_companion_2026_10/objective-rules-source-receipt.json).

The row's two `ruin_area_bounds` use the same rectangle conventions and have
IDs `{family}-area-ruin-1` and `{family}-area-ruin-2`, in list order. Each
is light and carries a native Ruins feature `{family}-ruin-{n}` with the
same display and rules footprint. In ruin 1, place a centered x-axis wall
of length `width - 0.5`. In ruin 2, place a centered y-axis wall of length
`depth - 0.5`. Each wall has 0.25-inch thickness, 2-inch height and bottom
z of zero. Each feature has one centered floor at bottom z 2 with 0.25-inch
thickness and width and depth equal to one inch less than the footprint's
corresponding dimension. Local wall and floor IDs are `wall-1` and
`floor-1`. Feature and area provenance use `{family}:feature:{n}` and
`{family}:area:{suffix}` respectively. The manifest defines the entire
authored terrain layout.

Use the [canonical setup catalog](../src/warhammer40k_core/adapters/setup_smoke.py)
and its development roster mode. Each side uses CORE Combined Arms and the
specified one-model selections. The manifest profile table gives the native
datasheet and model profile ID, base diameter in mm, nominal movement in inches
and nominal OC. Select catalog-default equipment, no attachments, no embarked
units and no reserves. Use the manifest unit IDs and model IDs issued by native
muster. The three roles, in coordinate order, are the screen S, the ally E and
the opponent unit B. Place each by ordinary deployment at its listed center on
the ground, facing 0 degrees for A and 180 degrees for B. These are compact
mechanism fixtures.

## Independence and cohort lock

The ordered manifest uses one unordered Force Disposition pair and one distinct
ordered S/E/B profile mix per family. Its blocklist protects #771's first
prospective preflight, prior development families and the three exploratory
anchors documented in the roadmap. It includes their side reversals and
siblings sharing a force pair. The remaining #774 recipe was an exploratory
scan with no locked cohort. Its proposed rows span all fifteen force pairs,
counting the page 9 recipe. The five copied objective-point sets come from
pages with no frozen exploratory construction. The four other donor pages
supply a mission binding and a deployment template. Those recipes have fresh
objective coordinates, footprints, placements and routes.

Before native admission, independently audit a single graph over these rows
and the provenance-only #771/#774 inventory, including West, Central Guard,
Layout C and associated controls. Match full geometry by coordinate data
without IDs, including the board, zone and region polygons, objective roles,
footprints and solids. Also match any individual target footprint, shared
scenario lineage, normalized setup and native prefix/origin commitments. Use transitive links when deriving components.
Canonicalize polygon vertex order and compare reflections, half-turns and side
swaps as equivalent. A shared printed deployment template or mission/scoring
package alone is common infrastructure. Exclude any component touching a
protected predecessor or any additional lineage accepted into #771. Use
the unordered force pair as an exclusion key for protected lineages and as a
uniqueness key in the new cohort. Apply geometry and trajectory checks to
exploratory rows as well, including failed attempts when evidence is available.
Keep ambiguous connections ineligible until resolved with provenance.
The reviewer must explicitly agree on the treatment of exploratory force
pairs. If all scanned pairs must be exclusive, the available mission universe
yields a shortfall for this design.

Preflight in ascending manifest rank, through the end of the list. A row
qualifies only for its declared stratum and only when both seeds pass.
From qualified rows select the lexicographically first ascending rank list
with exact quotas and disjoint components. Record every row and reason.
Before locking, an ineligible row may be replaced only by the next feasible
row of its stratum under that order. Freeze the list, source and recipe hashes,
native receipt hashes, engine, driver and policy identities before outcome
collection. A quota shortfall leaves the study unlocked and ends intake.
Exhaustion, missing provenance, infeasible paths and cap losses all count
toward that disposition. No substitution follows cohort lock.

## Outcome-free native admission

For each seed, start a fresh `LocalGameSession` from the pinned `GameConfig`.
Use the family ID as the game ID and the declared A-then-B turn order. Use the
ordinary actor facade and native decisions. Bind each submission to
the current actor, unit and request. Select both fixed secondaries
`fixed:assassination:bring_it_down`. Complete reserves, redeploy and prebattle
with the issued completion choices; decline optional reactions and skip
Shooting, Charge and optional mission actions. Use S then E for A's deployment
and Movement selections and the single B unit for B. Use the row's specific
mission-choice rule at its native window. For Punishment, select the listed
sole B unit whenever A is issued the choice. For Locate and Deny, use the
manifest selector at battle start. Decline other optional choices via an
issued decline. An unexpected mandatory request, missing required choice or
wrong phase, player or unit is a typed gap.

On A1, S Holds and E takes `a1_ally` if supplied, otherwise E Holds.
On B1 use `b1_opponent` in every arm. For every listed movement endpoint,
build one straight ground-level `PathWitness` from the actor-visible current
pose of the issued model to the listed center, keeping its facing. Submit it
through the issued Normal Move child proposal and native validation. There
are no substitute prefix, Screen or ally paths. Stop the prefix at A's round-two
`select_movement_action` for S. These fixtures place E in contact during A1
for held starts. S uses a separate route that stays off the target footprint
at its endpoint. The waypoint, movement budget and footprint designs need
native acceptance.

Measure the declared target in A's view and get its controller from the native
A2 turn-start objective evidence. Sum current, unredacted OC from placed
models in contact with the linked area, by owner. Record the contributing
model IDs, controller, contact totals, evidence coordinates and hashes.
Require all expected fields from the manifest on each seed:

- Held requires the same controller on both seeds and exactly that side
  contributing positive visible OC. Here that side is A, with E providing
  the positive contact and S contributing zero. Retained or secured control
  with zero contact OC is ineligible.
- Empty requires no controller and zero visible contact OC from both sides.
- Contested requires positive visible contact OC from both sides. Both
  proposed controls additionally bind a tie with no controller.

Missing or hidden state, unsupported control, disagreement with the A2
projection or a stratum mismatch is a gap. Verify the exact persisted A2
checkpoint, actor projections and event streams for both viewers, plus
independent exact replay. Restore the same checkpoint into two independent
forks. One submits the issued `remain_stationary`; the other submits
`normal_move` and its accepted `a2_screen` witness. Verify persistence,
viewer projections and event streams, and independent replay at both immediate
ends. Stop as soon as S's action resolves. Admission receipts contain
setup, identity, control, option and legality evidence. Keep the native VP
ledger opaque within the persistence and replay comparison. Use the manifest's per-seed wall and submission caps.
A timeout, missing option, invalid path, replay mismatch or misplaced
checkpoint leaves the row ineligible. Native preflight remains pending.

## Later descriptive comparison

Every family uses the same two pinned startup seeds, the same A2 checkpoint
per seed, the same two opponent policies, and the same continuation in all
three policy arms. Freeze one deterministic challenger here. It selects
Screen when A controls the target, E contributes positive visible OC, S
and B contribute zero, and B's visible closest-part horizontal gap to the
target footprint is at most B's current actor-visible Movement characteristic.
Otherwise it selects Hold, including when an input is unavailable.
Always Hold and Always Screen select their namesake actions. All three see
the same actor-scoped A2 input and two admitted action IDs. They use the
same Screen witness when selected. Seeds, opponent policy labels, outcome
and admission receipts are outside policy inputs.

After the intervention, take `a2_ally` in all arms. B's passive policy uses
the issued Hold. B's active policy tries the two manifest endpoints in
order, with one native probe per endpoint on disposable forks. Commit the
first accepted path; if both are rule-rejected use the issued Hold and
record both rejections. Timeout, unexpected request or unsupported movement
is a gap. The remaining decisions follow the prefix rules. Stop at A's
first round-three `select_movement_unit` request after Command scoring
and before any A3 movement. Recheck exact endpoint persistence, both viewer
surfaces and replay under the pinned continuation caps. Same startup seed
fixes the initial RNG state; downstream native draws can diverge by action
history. Record draw counts and response dispositions.

Each complete block consists of all three arms for one family, seed and
opponent. For each arm use the endpoint minus origin change in the native
A-minus-B total VP margin. Report the challenger's paired differences
against both constants. Weight the four blocks equally within a family
and the five families equally overall. Report margins and contrasts for
complete, unquarantined blocks, with planned and complete denominators,
typed gaps, cap losses, choice counts and draw counts. A family mean requires
all four blocks. Withhold cohort means if any locked block is incomplete
or any component collides. There is no imputation, seed extension,
replacement, superiority test or confirmatory decision.

## Review and authorization

Review the source mapping, independence scope, typed setup route, static
pose clearances, common checkpoint boundary and locked reporting rules at
an immutable local revision. An independent reviewer can inspect the design
from these two files. Before a later authorized admission, pin the
development-only driver and its deterministic witness construction, verify
the complete provenance graph and record the manifest and protocol hashes.
Admission, cohort lock and outcome collection are separate, subsequent gates.
