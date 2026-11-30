# Stage 4 prospective pickup-layout protocol v2

Status: Fractured Fronts v2 is registered for a bounded development study.
Board authorship, input publication, candidate preflight, cohort lock and scoring
are separate steps.

The [October study](AI_IMPLEMENTATION_PLAN.md#first-prospective-movement-policy-comparison)
keeps its registered page scope, original schema and historical receipts. This
successor changes the target population to independently authored 11th-edition
pickup-game layouts with linked terrain objectives. A result describes that
population, the specified local scoring horizon and the frozen opponents. It
cannot certify the Event Companion, terminal match strength or learning value.

## Authoring handoff

Give independent authors only the [standalone submission brief](stage4-pickup-board-author-v1.md).
The verifier pins its LF-normalized SHA-256 to
'de906a181a262aea6d69314d3d5051c67ecf1005538b65959a87c2185f1841a2'.
Keep this protocol, case design and study results with the intake team.
Review the immutable source, its exact geometry and independent authorship
before registration.

The publisher describes original terrain arrangements for casual games and
distinguishes its pickup maps from the prescribed event layouts. Core Rules
14.01–14.02 supply the terrain objective linkage and control semantics.
[Games Workshop terrain guidance](https://www.warhammer-community.com/en-gb/articles/xlppkx5s/new40k-take-cover-with-updated-terrain-rules/)
· [Games Workshop mission-deck guidance](https://www.warhammer-community.com/en-gb/articles/p3i6aa3h/the-chapter-approved-deck-what-is-it-and-how-does-it-work/)

## Immutable registration

The module 'warhammer40k_core.rules.stage4_pickup_layouts' reads the bundled
'stage4_pickup_layout_registry.json' index. It binds each release ID to the SHA-256
of 'stage4_pickup_layout_<release-id>.json'. Release files declare schema
'stage4-pickup-layout-release-v2', release ID, author, source reference,
ruleset profile 'core-v2-phase14a-ca2026-27', scoring source import SHA-256 and
ordered records. Each record has 'record_id', 'dispositions', 'primary_missions'
and canonical 'BattlefieldLayoutDefinition.to_payload()' geometry.

A record identity is (release SHA-256, record ID). Register with a stable
'stage4-pickup-layout:<release-id>:<record-id>' layout/source ID. Use that
ID for its terrain template and append ':deployment' for its deployment map.
Namespace record-specific geometry sources under the layout ID. Keep stock
template and preset references on their existing source identities. A changed
release is a new release with a new ID; the old registry entry remains available
for its replays. The runtime compiles only the matchups represented by the data,
with matching layouts for both directions and a pool entry per actual layout.
Use the registered pack ID and pool in the normal MissionSetup constructor.
Explicit linked-profile config validation and the replay source package digest
bind gameplay to that exact import.

### Fractured Fronts source scope

OpenAI Codex authored the original Fractured Fronts pickup geometry and handed
it off locally on 2026-11-30. Its sealed v2 release contains 20 boards and uses
the pinned July 2026 Event Companion v1.1 import for the ordered Primary
assignments and scoring rules. The import SHA-256 is
'4832f73e470caa4d0906fef06af3f05f53b00a68bbfdbb3d2c639eec6e323fb0'.
The deployment and territory polygons, objective locations
and scenery placements come from the author. The stock terrain components
retain their source identities. The source scope covers original pickup
geometry and the pinned July missions. Exact event-diagram reproduction
and exact publisher pickup Deployment-card placement fall outside that scope.
Twelve boards use one central objective where the corresponding event diagrams
use two. The central footprints on Lantern Verge and Ossuary Yard miss the
board midpoint. The audit verified the directional scoring and placement
predicates in the pinned mission source and available previews. The complete
pickup Deployment cards were unavailable to the audit.

- Registered v2 SHA-256
  'de2e62eaab0de58933bed5ab262b34653139d81c5a121a96fd55ceb3354906ee'.
- Sealed v1 parent SHA-256
  'caa1cdf7db580260ebb1eddbeaee679ad97586d63f7c398395aa18b8b3181710'.
- v2 author validation note SHA-256
  '090304b345ae140c7dbae3f01282ebdb1e55376c92a31111ec19eed94e1de8e4'.

The correction changes ten corner labels on five boards and updates the
release-derived identifiers. Geometry, scoring assignments, placements,
objectives and links are identical. Both seals represent one source lineage.

## Before any attempt

Freeze one recipe and predetermined target per release record in source order.
A recipe records the exact setup, S/E/B roster, both startup seeds, legal native
action/witness filters, E follow-through rule, other decisions, opponent paths,
horizon, wall and submission caps. Freeze the engine build, dependency lock,
candidate generator, challenger implementation and response rules alongside
the recipe digests. The player-facing challenger gets only the active actor
observation and issued two-option menu. All preregistered input bytes and
publication timestamps are independently verified before preflight.

The plan schema 'stage4-pickup-intake-plan-v2' binds 'release_sha256',
'historical_sha256', 'challenger_sha256', 'author_brief_sha256' and 'recipes'. In each recipe row
bind 'record_id', 'recipe_sha256', 'target_objective_id', 'scenario_lineage',
'geometry_families' and 'geometry_sha256'. Each digest names the immutable
full recipe, not a substitute summary. The historical JSON is an ordered
list of namespace/value bindings from #787's pinned archival inventory and
all intervening development/control families. Before freezing its digest,
review it against the full archived inputs and retain all relevant prior
recipes, target-relative geometry and prefix commitments, including failed
and unselected setups. The verifier adds the maintained development bindings
and checks the whole-board and linked-target neighborhoods against every
registered October diagram.

The static audit excludes shared provenance or geometry with history and
connected siblings. It compares complete footprint inventories at
eight decimal places under axis reflection and half-turn, independent of
identifiers. The linked target and neighboring terrain areas within 12 inches are compared
target-relative under mirror and quarter-turn at 0.01 inch. A stock footprint
without neighboring areas does not identify an area neighborhood. The verifier
also compares the physical rules footprints of native terrain features within
12 inches of any linked target area using #787's target-relative neighborhood
comparison. Either neighborhood match can exclude a record independently.
Stock pieces can recur in distinct arrangements.
The frozen lineage and geometry bindings also record relevant deployment,
objective and route ancestry. Keep all variants, side swaps, repeated seeds
and related setups in one component. Any unresolved lineage is removed
before committing the plan.

### Freeze inputs for the native preflight

Publish these exact artifacts and their digests before authorizing an attempt.

- The v2 intake plan, the complete historical inventory and the challenger
  artifact. The plan names the SHA-256 of each actual native recipe in release
  order. Save each recipe as '<record_id>.json' in the recipe directory.
- The fixed continuation rules covering E's follow-through and both B
  responses, route filters, other choices and the boundary. Freeze the rules
  as an artifact and pin its raw SHA-256. Preflight authenticates those bytes.
- The 'stage4-pickup-preflight-freeze-v2' object with 'plan_sha256',
  'engine_build_id', 'uv_lock_sha256', 'runner_sha256',
  'response_rules_sha256', 'seeds', 'responses', 'horizon' and 'caps'.
  Compute 'runner_sha256' with '_runner_digest()' from
  'scripts.stage4_pickup_preflight'. It binds the actual runner inputs,
  including the path generator entry and the immediate action rules.
  The caps object supplies 'prefix_submissions_per_seed',
  'immediate_submissions_per_fork' (2), 'wall_seconds_per_seed',
  'continuation_submissions_per_arm' and 'wall_seconds_per_pair'.
  Supply the reviewed freeze digest out of band with the plan, release and
  historical digests.

Each 'stage4-pickup-native-recipe-v2' object has 'record_id', 'row', 'game'
and 'config_sha256'. The row supplies the source layout ID as 'family',
'attacker_player_id', 'force_dispositions_a_b', 'profiles_s_e_b',
'deployment_s_e_b', 'a1_ally', 'b1_opponent', 'target_objective_id',
'proposed_origin', 'expected_a2_controller', 'expected_a2_contact_oc_a_b',
'primary_mission_choices' and 'screen_filter'. Null denotes an omitted
prefix move. Each declared Primary choice supplies 'actor_id', 'choice_kind',
'window' and 'selected_target_ids'. Use 'start_battle' for Locate and Deny
setup or 'command' with the exact 'battle_round' for Punishment.
The Screen filter supplies 'direction', 'route_cosine_min' and
'native_probe_cap', which must be one or two. It probes actor-visible
generated Normal Move proposals in the frozen directional-filter order and
commits the first native accept. The game object supplies 'profiles' (pairs
of 'symbol' and 'native_sheet_profile'), 'turn_order' (A then B) and
'fixed_secondaries' ('fixed:assassination:bring_it_down'). The config digest
map binds each exact seed to the payload digest
of the complete native 'GameConfig'.

## Outcome-free preflight and lock

Use ordinary native setup and actor-issued choices from the same source
checkpoint. Stop after the immediate S action, before post-choice scoring.
Verify both Hold and Screen and their strict replay, and record the
actor-visible origin classification on both seeds. Freeze and use the exact
two original seeds from SHA-256 of UTF-8
'stage4-movement-comparison-v1/1' and 'stage4-movement-comparison-v1/2'
in that order.

A sealed 'stage4-pickup-intake-receipt-v2' names the 'plan_sha256' and lists
one 'records' row per source record. Every row carries the frozen recipe
digest and both seed dispositions in order. Each attempt reports 'seed',
'status', 'origin', 'commitments' and 'reason'. An eligible attempt uses
'held', 'empty' or 'contested' and carries checkpoint, decision prefix and
event prefix SHA-256. Keep each exact native origin checkpoint in an
operator-only directory under its checkpoint SHA-256 as '<sha256>.json'.
The verifier binds the public label to the private native startup seed and
checks the registered source and committed checkpoint and prefixes. Raw
checkpoints stay outside the receipt, lock output and repository.

An ineligible attempt has no origin classification and retains any
authenticated commitments it reached. Use only the following reason codes:

- 'origin_type_ineligible', 'origin_oc_or_controller_mismatch', and
  'wrong_origin_contributors' for verified origin eligibility failures.
- 'issued_hold_or_screen_missing' when either native action is absent.
  'screen_filter_empty' when zero generated proposals pass the Screen
  filter. 'native_path_rejected' when the native engine rejects a frozen
  prefix route or every Screen proposal tried within the frozen cap.
- 'prefix_submission_cap' and 'seed_wall_cap' when the frozen cap is reached.

A static exclusion uses 'static_overlap' and has no played history. Preserve
both seed dispositions for every record. Identity, provenance, strict restore
or replay failures, unknown failures, and malformed or unclassified rows block
the entire lock. The verifier accepts no outcome fields.

Require eight disjoint components across eight distinct unordered Force
Disposition pairings. Held has positive visible contact OC and control on
one side. E is the sole positive contributor for A-held origins, and B is
the sole positive contributor for B-held origins. Empty has no visible
contact OC and no controller. Contested has positive visible contact OC
from E and B. Require agreement across
seeds and at least two families in each category. Order by immutable record
ID and select the lexicographically first eligible eight. Retain all
exclusions and attempts. A native checkpoint identity reused across eligible
attempts blocks the entire lock, even when its receipt seed label changes.
Remaining shared checkpoint, decision or event commitments discovered after
preflight quarantine every connected record.
If intake falls short, record the gap and keep every outcome sealed. Once
locked, there are no replacements, new seeds, or outcome-dependent stops.

Run the static verifier before attempting a candidate, then pass the sealed
receipt once readiness and provenance are independently verified. Both
commands bind the reviewed digests out of band. Before any scored continuation,
independently freeze the verifier's complete lock output, including its source,
plan, author brief and canonical receipt digests and selected record IDs.

~~~sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_pickup_protocol \
  --release-sha256 "$release_sha" --plan "$plan" --plan-sha256 "$plan_sha" \
  --historical "$historical" --historical-sha256 "$historical_sha"
# Add --receipt "$receipt" --private-origins "$private_origins" to validate and lock.
~~~

Once the freeze has independent approval, the native entry point rehashes
every recipe, the challenger, response rules, build and other frozen inputs
before the first prefix. Provide an existing operator-only directory outside
the checkout. The command emits the receipt and v2 lock decision together,
with the freeze digest, only after their validation.

~~~sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_pickup_preflight \
  --release-sha256 "$release_sha" --freeze "$freeze" --freeze-sha256 "$freeze_sha" \
  --plan "$plan" --plan-sha256 "$plan_sha" \
  --historical "$historical" --historical-sha256 "$historical_sha" \
  --challenger "$challenger" --response-rules "$response_rules" \
  --recipes "$recipes" --private-origins "$private_origins"
~~~

## Frozen comparison

At A2 S's issued Movement action, compare Hold and Screen from the same
restored checkpoint and freeze the challenger choice before any continuation.
The Screen arm uses the first native-accepted generated path under the
original frozen filter and live cap. E follows through identically in both
arms. B uses the original passive issued Hold and the separately frozen
active preferred-route, alternate-route, then issued Hold rule. Use the
same B policy in both arms of a block. Decline optional reactions and skip
Shooting and Charge. Retain typed failures and native realized chance.

Stop both arms at A's first A3 Movement unit offer, after Command scoring
and before A3 movement. Eight families times two responses times two seeds
give 32 matched blocks and 64 native continuations. Bind the horizon to
strict restore, both scoped views and event streams, and independent
event replay. Apply the frozen challenger decision to the two endpoints and
compare its change in native A-minus-B VP against **both** Always Hold and
Always Screen. Weight seed/response blocks equally within each family and
weight families equally. Report complete pair counts, choices, cap losses,
conditional response behavior and family sensitivity as in #771. Require
every locked block and the continuation overlap recheck before pooled
summaries. A separate, prospectively designed confirmatory cohort is
required for a superiority claim.

The excluded registry control runs ordinary native setup, linked movement,
strict restoration and independent replay using renamed Page 9 geometry.
It is used only for infrastructure validation. Run the opt-in checks with:

~~~sh
PYTHONPATH=src:. uv run --no-sync python -B -m pytest -q --no-cov \
  -p no:cacheprovider scripts/stage4_pickup_layout_checks.py
~~~
