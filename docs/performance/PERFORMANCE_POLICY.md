# Rules-engine performance policy

Policy ID: `rules-engine-performance-v3`, owner-approved tiered workflow,
2026-10-01. This version supersedes inherited requirements to refresh every
historical head report whenever the global runtime ID or a shared fixture hash
changes. It does not turn any previously failed measurement into a pass.

## Historical PR591 prototype comparison exception (October 2026)

For the finite Core + Faction cutover against exact base
5f509724da25a2f6ded0c2739a8e7c84bdf59c91, the owner explicitly approved
comparison_disposition: deferred and the 260 exact comparison/preservation quality
cases recorded in data/source_audits/ci64_provenance_v1/test-cutover.json.
Fresh comparative reports and their historical qualification are not merge
prerequisites for this cutover. Existing reports remain historical; deferred or
unrun checks are not passes. This exception does not certify a speedup.
Actual-base assessment, every changed-owner mapping, live current source/index
and dependency identity, real serial smoke and independently fresh postflight,
static checks, all 4,886 selected gameplay cases, full-package branch coverage
at 64%, and absolute timing gates remain required. Restore coverage to 85% as
documented in the cutover record. Other bases and ordinary assessments retain
the existing comparison policy.

The separately approved final complete covered run for this cutover is the
required GitHub CI run, rather than a duplicate local full run. Focused local
regressions and static checks remain required; the full selected gameplay suite
and unchanged 64% full-package branch-coverage gate must pass in CI.

## Retired diagnostic entry points

On 5 November 2026 the owner authorized removing these obsolete standalone helpers
after checking current callers, dynamic imports, CI and the operation registry:

- `scripts/probe_order80_normal_move.py`
- `scripts/probe_order81_revival.py`
- `scripts/probe_order83_revival_anchors.py`
- `scripts/check_rapid_ingress_performance.py`
- `scripts/check_stratagem_cost_performance.py`
- `scripts/check_disembark_eligibility_performance.py`
- `scripts/benchmark_order92_melee.py`

Only these seven removals supersede the earlier helper-retention requirements in
this policy, `AGENTS.md` and `docs/SEQUENTIAL_REMEDIATION_REVIEW_POLICY.md`. The
three probes expect pre-repair defects; the three checkers inspect historical
reports; the melee diagnostic is outside the current registered workload families.
None is a current CI entry point or an executable dependency of a retained caller.
Their source remains available at pre-retirement revision
`ca7195e7f6421b79fb994cf9103a68d5e7cb83c7` with `git show <revision>:<path>`.

The checker commands in the retained Order 35, 37 and 38 READMEs describe historical
reproduction and are no longer current-checkout commands. Their original evidence,
inventories, outcomes and budgets remain byte-exact. Historical input verification
continues to resolve its existing pinned Git bytes; it does not require these
seven files in the current checkout. Use the current assessment and serial smoke
command below for current delivery, together with all required live semantic,
work-count and cache controls. No benchmark family, test, budget, compatibility
anchor or coverage requirement is retired by this cleanup.

`scripts/probe_order32_visibility.py` remains because
`docs/performance/order32/algebraic_reference.py` imports its `contexts` helper.
This retention does not certify the historical probe on a new runtime or host.

## Temporary covered-workload limits

The owner’s 12 December 2026 amendment temporarily sets behavioral approval to
2,100 seconds inclusive and termination strictly above 2,400 seconds. Revisit this
after World Eaters and Emperor’s Children faction closure (Q7/Q9). See
`../SEQUENTIAL_REMEDIATION_REVIEW_POLICY.md` for scope, diagnostic grace and preserved
gates. This changes neither the serial performance smoke nor historical evidence.

## Required evidence tiers

CI determines performance scope using both ends of every rename and the
paths of all additions, modifications and removals between the actual base and
tested checkout. Core, geometry and generic engine changes trigger the required
assessment and serial smoke, including the shared faction runtime
reconstruction in `engine/faction_content/runtime.py`. Unclassified changes and
runtime dependency changes also trigger the gate. The closed exempt paths in
`scripts/performance_scope.py` cover data, faction sources, RuleIR declarations,
AI, tests and CI bookkeeping, plus `FACTION_INTEGRATION.md` and the named offline
catalog and coverage generators. A matching content-pin update for the typed
source registry is included when the loader's code is unchanged. Changes to
Python owners of mandatory sensitive operations in the maintained operation map
require the gate even inside an exempt runtime category or offline generator.
The generated faction manifest can refresh its faction-to-module table
independently of its shared algorithms. Mixed changes always run the gate
when any path requires it. The shard 2 producer and the
`code-quality` aggregate independently verify each skip using the run's checkout,
base and PR head. All required quality and live semantic checks still run on PRs.

```sh
uv run --no-sync python -m scripts.check_performance_policy --base-ref <exact-PR-base-SHA>
```

Run applicable measurements before the complete quality suite, without
coverage, profilers or competing test workers. CI uploads the scope decision
or the original measurement receipt and any failed attempts under `reports/`.
Fixed historical bindings retain their original claims. New data and test-only
changes exercise current typed catalog loaders, content hashes, contract
schemas and live regressions without adding predecessor admissions.

When a hot-path diff needs the external-contract workload, produce a current
comparison with `python -m scripts.measure_vyper_source_binding --base-root
<base-checkout> --head-root <head-checkout> --output <new-evidence-directory>`.
It binds both source inventories and all three generated contract trees per
arm by content, with the same harness, workload and dependencies and the
existing budgets. A new comparison requires no V4 base or scope registration.
The `--scope-base` flag is for replaying a registered historical V4 record.

1. **Historical integrity.** The v3 inventory pins the exact retained reports,
   budgets and migration proofs to revision
   `7f45d87d3094c76beb1be58e0cabb721dec21053`. Their original identities, samples,
   outcomes and numeric-budget checks remain historical claims. Historical input
   assertions resolve hash-checked Git bytes at that revision, with no fallback
   to current files. Keep that ancestor reachable: a shallow clone must fetch
   the required history before validation; missing objects are errors, not
   skipped checks. Mixed quality modules still inspect and execute current
   source for their live semantic/ownership/work/cache assertions.
2. **Current smoke and assessment.** Two real current-runtime cases execute for
   applicable diffs: ten paired candidate/LOS queries in the associated-Woods scene;
   and normal facade Rapid Ingress/Disembark followed by JSON persistence,
   both viewers/event consumers, fork isolation and exact replay. Each fresh
   process has a 60-second limit including imports/setup; the serial workload
   has a 180-second overall limit. The first Windows calibration completed in
   17.73 and 28.74 seconds respectively. These deliberately generous limits
   detect hangs/major slowdowns; they are not old component-budget certification.
3. **Applicable detailed comparisons.** Changes to algorithms/search, cache
   policy, serialization/replay work, hot queries/data structures, measured
   workloads or relevant runtime dependencies require matched detailed evidence
   for the operations actually changed. Use the actual PR base and head,
   identical current workload/fixture bytes and dependency lock, the same
   declared host, original workload sample counts, all hard cases and semantic
   completion checks. Current evidence lives under `docs/performance/current/`;
   never overwrite or repin the original historical comparison to the PR base.
4. **Milestones.** A rules-complete milestone requires comprehensive applicable
   component comparisons and supported complete-game profiling. The initial
   operation map contains ten representative existing drivers; milestone review
   must extend it for every newly supported operation. An unavailable legal
   complete-game driver or missing complete-game evidence is incomplete, not a
   passing substitute. Full-game goals remain mean below 60 seconds and no
   measured game above 300 seconds on declared reference hardware.
   The [full-game registry](#cavalcade-setup-to-terminal-workload) now has a
   provisional Cavalcade mirror. Milestone review still requires independent
   qualification of the driver and workload, complete-game measurements on
   declared reference hardware, and support for the milestone's claimed scope.

## Objective applicability and review

The assessment binds an explicit reachable base, actual changed paths and their
before/after hashes, changed Python owner AST hashes, current runtime identity,
and the versioned operation map. Every changed input has a row. Unknown paths,
owners, categories or operations; omitted changed owners; stale hashes; missing
selected evidence; and unrecognized fields are errors. The one fixed assessment
path is excluded from its own content digest to avoid recursion; its schema,
base, map, exact change coverage and obligations are still validated. No other
changed input is excluded from the assessment. Comparison records bind measured
runtime/workload inputs rather than a future self-referential commit hash; the
current CI receipt records the actual checkout and PR head separately.

CI supplies the exact PR base, merge-group base or push-before SHA. The command
requires `--base-ref`; it never guesses `HEAD^`, silently accepts missing history,
or reuses a stale committed assessment. A GitHub merge checkout is recorded as
such and must contain the declared PR head; the assessment describes its actual
effective input changes against the supplied base.

Rows classify changed owner operations, not all consumers of a global build ID.
Ordinary source-backed rule branches/validation/lifetime changes include the
source obligation and an explicit unchanged-work explanation. They require the
smoke and relevant live semantic/work controls; a file's mere participation in
orchestration does not select all historical families. Critical algorithm,
cache, serializer and hot-query selectors cannot be downgraded by prose. An
unlisted owner requires a reviewed map addition. A recognized neighbor in the
same file cannot cover an unrecognized changed owner.

Dependency assessments state the packages' actual roles and effects. Runtime
libraries select relevant comparisons; development-only tool changes do not
automatically select every engine family. The exact lock diff remains bound and
reviewed. The checker verifies the declared coverage/triggers/evidence; independent
exact-head review must judge semantic classification and dependency-role accuracy.
There is no skip/exempt flag or environment-variable bypass.

### Order108 source-backed terrain semantics

The owner's subsequent-order direction in
`docs/SEQUENTIAL_REMEDIATION_REVIEW_POLICY.md` makes the serial current-runtime
smoke the default for bounded rule repairs. Detailed comparisons apply to
deliberate performance changes or a demonstrated serious regression. Order108
changes terrain predicates to implement the reviewed source obligations; it is
not a performance optimization or a claim of full-game certification.

`policy-v3/order108-rule-semantics.json` authenticates the complete before/after
file hashes and changed owner AST hashes for this repair, against exact base
`eebdaa2ccadef14b6115aea7caea3cb1c89eb564`. Only an exact matching `rule_semantics`
row uses smoke instead of the detailed families otherwise selected by
`geometry-search` and `visibility-query`. Those operations remain mandatory and
sensitive in the operation map. A different base, path, file, owner, hash or
category retains the original detailed-comparison requirement. Other sensitive
operations, including cache policy, receive no exception.

Every assessment row, source/unchanged-work explanation, current runtime binding,
serial smoke and live semantic/work/cache check remains required. Historical
measurements and the separate Order103 numerical recognition remain unchanged.
Future orders cannot inherit this exact-base authentication; assess their own
scope under the owner's direction and carry that maintenance into the handoff.

### Private RNG boundary applicability

`private-rng-smoke-scope.json` authenticates the complete changed files and owners
against base `2b640ffca912f72d74e3b08cec0c0c4b12ce776a`. Under the standing bounded
rule-repair policy, only its exact seed-source substitutions, deterministic fixture
inputs, measurement configuration injection and derived schema identity use smoke
in place of unrelated detailed families. Mandatory registrations, historical
evidence and every live semantic/work/cache check remain required. Base, file,
owner, hash or category drift restores the original selectors. Cache and
serialization operations receive no exemption.

Serializer reconstruction retains all six original checkpoints/operations and
seven samples through `measure_private_rng_reconstruction.py`. Both arms load the
same explicit configuration bytes through their native loaders: the baseline
ignores the new private seed field and the current runtime consumes it. No dice
are rolled in this workload. The original driver and historical measurements
remain unchanged. Tactical keyed-HMAC draws and occurrence sequencing have their
own matched native-operation workload, with single-card, two-card and full-deck
cases. This new family has no prior historical timing report; its driver reference
identifies workload provenance only. Neither workload establishes full-game
coverage or performance.

### Single owner-approved Order103 failure

On 2026-10-02 at 11:20:34 UTC the owner approved delivery recognition of
exactly one already-measured failure: Order103 `dice_sustained/shooting/true`
mean 2.481014919979498 seconds against the unchanged 2.262186475022463-second
limit. The recorded approval is `policy-v3/order103-owner-exception.json`.
The original five base/head samples, exact base/runtime/host/workload and
input identities remain immutable. The result is an **owner-approved failure**,
never a numerical pass. Its maximum and all other inequalities remain required.

Enforcement recognizes only the fixed approval and complete original comparison
fingerprint. A changed, missing, unused or unrelated recognition fails closed.
`policy-v3/order103-exception-applicability.json` separately authenticates the
four exact policy/checker/quality input changes needed to implement recognition;
the measured inventory and digest are retained. No engine, workload, fixture or
lock change can inherit those samples. Live smoke always binds the complete
current input inventory and reports approved failures explicitly. This approval
creates no general exception, threshold change, optimization authorization or
waiver of correctness, reviews, CI, smoke or aggregate gates.

## Current-change budgets and historical qualification

### Fresh source-token measurements after manifest reuse

`tool-input-roles-v2` is limited to the existing
`external_contract_source_reuse` family at actual PR base
`22a12094cfe3839d8fe8c5296ec0a7e7d32abade`. Its explicit specification is
`policy-v3/source-token-input-roles-v2.json.txt`. The source-token builder/index
and runtime manifest builder are treatment; the engine identity and eight
enumerated contract outputs have distinct per-side byte commitments. Every other
runtime, source, fixture, dependency and copied-contract byte must still match.
The specification cannot supply arbitrary exclusions. Independent Git/current
inventories authenticate the measured revision and identical external harness;
evidence-only descendants must preserve every selected measured byte.

Fresh evidence retains the original orphan-write/independent-check case,
three samples per arm, unchanged relative budget, serial execution and real
generator/checker assertions. It additionally records all three complete
generated contract trees for each arm. Their membership and raw hashes must
equal that arm's independently bound contract inputs; missing files, stripped
identity fields and cross-arm substitutions fail. Side-specific generated
identity changes still require independent semantic review.

The v1 specification, report and provenance applicability remain immutable
historical records. V2 does not invoke their historical-input bridge or accept
the old measured revision as fresh evidence. Original v1 quality assertions
use the complete hash-authenticated `40a7275` historical fixture; new v2
controls inspect current admission. Neither changes historical failure status,
the runtime smoke requirement, final correctness gates or full-pipeline target.

### D02 original Save-step ordering

D02 applies the standing bounded rule-repair smoke default to the shared Save
owner. `policy-v3/d02-rule-semantics.json` pins the exact base, file and changed
owner hashes for its existing sensitive gathered-step operation. Original Save
rolls precede reroll choices; dice quantities/specs, journal reuse, physical
allocation and low-to-high damage retain their existing owners. This is not a
performance optimization. Different bases, owners, hashes or performance
categories cannot use this recognition. All original mappings, budgets, live
checks, serial smoke and independent exact-head reviews remain required.

S25's completed assessment and operation map are retained byte-exact under
`policy-v3/s25-final-history/`, with hash-checked historical test fixtures. Its
original assertions still validate that S25 record; D02's current assessment
is separately bound to its own base. No historical measurement is refreshed.

### S25 identical applicable weapon gathering

The standing bounded rule-repair default applies to S25's source-backed
cross-bearer gathering and Hit-before-Wound correction. This changes rule
equivalence and preserves individual physical weapons, attacks, dice occurrences,
source ownership and native continuation. It is not deliberate performance work.

`policy-v3/s25-rule-semantics.json` binds the exact base, complete before/after
file hashes and changed owner AST hashes for the thirteen affected paths with
existing sensitive operation mappings. Only those exact `rule_semantics` rows
use the required serial current-runtime smoke instead of detailed comparisons.
Original mappings, families, historical measurements, limits and live semantic,
work and cache checks remain intact. Newly encountered owners receive explicit
path/owner mappings; an unmapped owner still fails. Base, file or owner drift,
performance categories and cache changes cannot inherit this classification.
Both independent reviewers must assess its exact applicability. No component
budget, provider-wide, Core-completion or full-game certification is claimed.

Order126's bounded sequential-occupancy source repair follows the owner's
subsequent-order smoke default. `policy-v3/order126-rule-semantics.json` binds
the sole sensitive geometry row to exact base
`ab79049bbd52b8da7291d1e37f742c3d49c6afb9`, complete file hashes and changed
owner AST hashes. Preserving submitted `PathWitness` order changes the source
rule semantics, without optimizing path search, caches or serialization algorithms.
Only that exact `rule_semantics` row selects smoke for `geometry-search`;
other inputs retain the existing detailed-family selection. The shared engine
occupancy owner, live correctness/work checks and full quiet smoke remain required.
No historical performance refresh or full-game certification is claimed.

`current-change-relative-v1` is a new versioned engineering envelope: arithmetic
mean at most `1.25 * matched_base_mean + 0.05 s`, and observed maximum at most
`1.5 * matched_base_maximum + 0.10 s`. The multiplicative allowance tolerates
ordinary host/process variability, while additive floors avoid overreacting to
very short operations. Retained same-host exact-main/V963 diagnostic mean ratios
were approximately 0.985–1.009 for the long revival/setup cases; this envelope is
deliberately wider. This limited evidence motivates a conservative regression
screen, not a statistical confidence bound or a proof of full-game speed.
Semantic outcomes, sample counts, work/cache limits and the separate hang smoke
remain mandatory. A family's explicitly declared stricter profile must be used;
an unknown profile fails until its versioned enforcement is implemented/reviewed.

Old host-specific absolute component ceilings remain checks on their original
historical records. They are superseded as automatic current-host readiness
criteria by the tiers above. The 62 Windows V963 refresh measurements and 14
failed inequalities, also reproduced on exact main, remain retained failures in
the separately isolated V963 evidence. They are not policy-PR passing evidence.
Record pre-existing/environment-specific failures explicitly in new comparisons;
never discard samples or silently alter baseline, host, workload or threshold.

New detailed records bind both measured runtimes, the exact PR-base runtime,
actual current lock and driver hashes, and the complete shared measurement
fixture/script inventory digest. Matching two stale hashes is insufficient.
Retain raw measurements and preparation qualification, including any reviewed
fixture migration. Timing values remain outside authoritative state and replay.

The earlier guidance below remains applicable subject to the explicit v3 tier
and historical/current separation above. Historical per-order README refresh
instructions describe their earlier policy version; they do not override v3.

## Order 32 owner-directed deferral

Later in the same task on 2026-09-08, the owner explicitly chose to use the
correct continuous/planar formula and defer efficiency work until a complete
head-to-head headless game can be measured. This supersedes Order 32's proposed
component timing thresholds, comparative timing certification, and performance
CI gate as publication/merge-readiness prerequisites. It does not change their
measured results into passes or establish full-game performance certification.
The 60-second mean / 300-second observed maximum full-game objectives remain
recorded for that future assessment. No training system or new game driver is
authorized by this deferral.

Keep the baseline, difficult scenarios, timeouts, and reproducible diagnostic
command. Correctness, complete validation, shared engine authority, deterministic
records, bounded caches and stale-result rejection remain required now. The
general policy below remains the standing guidance for subsequent assessment;
apply this explicit deferral to Order 32.

The owner subsequently approved narrowly scoped exact-solver repairs needed to
complete ordinary gameplay tests and CI. This permits mathematically justified
termination proofs for the observed stalls; it does not resume broader efficiency
work or allow timeouts to become invented visibility answers.

Performance is part of delivery correctness. The supported full-game workload
must achieve an arithmetic mean **below 60 seconds**, with **no measured game
above 300 seconds** on declared reference hardware. Retain incomplete games,
timeouts, and threshold violations as failures. A finite sample cannot prove a
universal worst-case bound. Semantic correctness and deterministic replay remain
separate mandatory gates; interactive and headless execution share authority.

Assess changes to hot paths, algorithms, data structures, caches, and gameplay
orchestration. Extend the existing benchmark/profiling infrastructure; choose
optimizations from measured evidence. Current rules-engine profiling and
optimization are authorized independently of later AI/training work.

Before changing an implementation, version the benchmark workload and measure
the base. Repeat identical base/head measurements on the same machine and
dependency lock. Record CPU model/allocation, memory, OS, interpreter and library
versions, roster/model counts, terrain shapes/complexity, seeds, decision policy,
concurrency, setup/preparation/query timing boundaries, and script/config hashes.
Until production hardware is selected, label the available host provisional.
Run timing samples without coverage, profiler/debug instrumentation, or competing
test workers. Profile work counts and memory separately. Report sample count,
mean, median, percentiles, maximum, completion rate and declared throughput.

Commit numeric component/slice budgets and regression thresholds, with the
measurement variability and workload rationale that selected them. Tie component
budgets to observed calls per phase/game and the 60-second objective; label
extrapolations as estimates. An incorrect base is a cost comparison, never a
correctness oracle. Do not silently change thresholds or discard hard scenarios.

Every affected PR needs a fast meaningful CI gate based on stable work metrics
and/or calibrated timing comparisons, plus a reproducible fuller command and
machine-readable results. Include the fast gate in an appropriate required
aggregate. Missing or skipped evidence is incomplete. A PR with an unmet required
budget is not ready for merge. Independent review assesses performance as well
as semantics; report correctness, performance and CI status separately.

Caches must be bounded and cover all geometry, presence, keyword, terrain and
rules-policy inputs. Demonstrate cached/uncached agreement, invalidation after
movement, casualty, retained-presence cleanup and restoration, and isolation
across independent games. Timing/profiling values stay outside deterministic
authoritative state and replay records. Timeouts and unresolved calculations
must not invent rules answers or bypass validation.

Inspect supported headless capability before claiming full-game certification.
Reuse a legal existing driver or recorded workload. Measure per-game initialization
through normal completion, including legal-action generation, policy decisions,
engine execution and normal replay/log output; report worker startup separately.
Separate policy/search and engine costs without removing either from end-to-end
totals. If complete games are not supported, deliver component/slice gates and
record full-game certification and its missing prerequisites as outstanding.

Order 32 preimplementation evidence and remaining acceptance obligations are in
`ORDER_32_VISIBILITY_REVIEW.md` and `order32/`. A diagnostic baseline or prototype
is not a passing delivery gate.

On 29 October 2026, the owner separately approved deferring the exact 103
historical-preservation controls in addition to the prior 157 comparison controls.
The 260-case list remains finite and code-pinned. These include adversarial checks
of retained historical helpers; they are not passing results. Keep helper code,
active production and preflight/postflight validators, 1,848 active quality checks
and all 4,886 selected gameplay cases. No additional omission is authorized.

The current `native-player-boundary-v2` matched workload measures player
projection, visible event export, metadata, finite command submission, full strict
server restoration and retained cursor requests on identical native config bytes.
It includes the actual public roster projection; this replaces the current
projection owner's earlier indirect roster/source-reuse family selection. Retained
historical reports and their original applicability are unchanged. The seven
samples per case use the existing relative budget and record native outcomes;
the older base's hidden-choice behavior is a cost comparison, not a privacy oracle.
This is component evidence and does not certify complete games.

The v2 workload retains all six original cases and adds a projection whose native
configuration uses ordinal-like unit identifiers. Both runtimes decode identical
transformed bytes; the shared fixture transform also drives the real sorted-JSON
restore regression. The extra case verifies model key/identifier joins and the
emitted public geometry commitment, exercising identity translation and its
conditional hash reconstruction. Original v1 diagnostics retain their original
meaning and are not reclassified as completed timing reports.

## Cavalcade setup-to-terminal workload

The [full-game registry](policy-v3/operation-map.json) includes
`cavalcade-v995-setup-to-complete-v1`. The fixture pins both legal 2,000-point
Cavalcade v995 rosters, 78 models, Purge the Foe Layout 1, a fixed seed and the
recorded decisions of one played game. The native in-process driver constructs
the existing mirror setup and submits each finite choice or parameterized
proposal through `LocalGameSession`. The engine resolves automatic choices and
runs all five phases for both players in all five rounds. The trace includes
witnessed moves, a charge, melee and scoring. Three historically rejected
movement proposals exercise the ordinary rule diagnostics and their retries.
Player B's 8–0 score and the 3,105 events identify this exact trace.

Run on a quiet native Linux host with the locked environment and a clean checkout.
Use a fresh output directory and pass the exact base SHA as `PR_BASE`.

```sh
uv run --no-sync python -B -m scripts.measure_cavalcade_full_game \
  measure ../cavalcade-measurement --base "$PR_BASE" --samples 1
uv run --no-sync python -B -m scripts.measure_cavalcade_full_game \
  verify ../cavalcade-measurement/sample-001/checkpoint.json ../cavalcade-verification
```

The game clock starts before the mirror session is constructed and stops at
`game_completed`. The runner records startup separately and leaves checkpoint
export and verification outside that clock. Each sample runs in a fresh process.
The report records all attempts, including any failure or timeout. Use at least
three serial samples when assessing the existing mean and observed maximum
targets. The separate verification reopens the terminal session and uses the
setup-origin replay, exact event and lifecycle hashes, both player projections
and both viewer event streams.

The `cavalcade-authority-comparison` family uses one matched sample per revision
for the Battle-shock ledger lookup and read-only authority checks. It applies
the existing relative PR comparison budget and binds the actual registered fixture
digest. Full-game throughput qualification
still requires at least three serial samples and its existing absolute targets.

This registration supports an operator-run in-process baseline for the roadmap.
Transport, inference and search measurements have their own later scope.
The standard serial CI smoke and required coverage and quality gates still apply.

### Exact-revision Cavalcade comparison

Use `scripts/compare_cavalcade_full_game.py measure` when both revisions
register this comparator. Supply both clean checkout roots, an independently
established expected `runtime_content_audit` digest for each exact revision,
and a fresh output directory. The native lifecycle at the registered setup
is one source of the expected audit. Retain the pins before timing with
their source evidence.

Both arms execute the registered v1 fixture and driver with the same bytes.
The v1 `measure` and `verify` commands use the original exact workload
expectations. The comparison authenticates the audit in the current
lifecycle, the two replay-origin copies, and the serialized psychic history
origin when present. It verifies each unmodified checkpoint envelope and
raw event-log hash. The base event log must also match the registered fixture.

Each revision loads its own native move-completion rule registry. Every
`move_rule_candidates_observed` record must carry that revision's full
ordered registry. The registry can add hooks while preserving all earlier
IDs and their order. Cross-revision comparison substitutes an empty hook list
only for observations with no participants. It compares the exact remaining
event payload, trigger identity, stable event ID and order, including the
full records for non-empty observations. Every other checkpoint field,
terminal result, decision, RNG value, viewer projection and viewer event
stream is checked. The unmodified content, lifecycle and event-log hashes
remain authenticated per revision.

The public persistence owner natively restores and replays both full raw
checkpoints, including the registry and audit, before the comparison can
qualify. The game clock excludes evidence export and native verification.

Retain the two raw checkpoints, viewer evidence, sample receipts, and native
verification outputs. For the normal performance report, add `terminal_comparison` to each arm.
Its `comparator_sha256` comes from that arm's `sample.json`, `expected`
comes from that arm's pre-run pin in `expected-arms.json`, and `verified`
is the full `verification.json` receipt. The gate verifies the comparator bytes on both revisions,
the exact base and measured head inputs, the pinned audits, and both
native verification receipts before applying the existing sample count
and relative budget. Base revisions that predate the registration continue
to use the historical evidence routes.
