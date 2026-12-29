# AGENTS.md — CORE V2 Rules

## Purpose

This repository is a strict bottom-up reconstruction of the Warhammer 40,000 engine.

The legacy repo is a reference, replay corpus, and source of known bug classes. Do not copy legacy files wholesale. Port only small, reviewed concepts after writing strict CORE V2 tests.

CORE V2 exists to avoid the legacy repo's failures: broad exception swallowing, permissive fallbacks, partial stubs masking missing fields, local-only fixes, ambiguous model ownership, scattered rule-text parsing, and divergent UI/headless/network paths.

## Session rule

Before coding or reviewing, read this file, `README.md`, `pyproject.toml`, and relevant tests.

If a request conflicts with this file, stop and ask.

## Project workflow

Use this file for durable repository policy. Treat prior plans, handoffs and
issue comments as historical context. Stop routine polling and posting on
#854. Keep private settings and current assignments out of repository policy.

- Develop by cross-faction mechanics. Map known consumers by trigger, timing
  and effect (T1-T6). Test ordering, eligibility, stacking, interruption and
  expiry together. Reuse shared behavior and native tests. Verify each faction
  and variant separately. Respect the AI build order and player visibility.
- On startup or resume, check applicable instructions, base and saved work.
  Brief active workers directly. At the next safe checkpoint, map unfinished
  work to its owner, mechanic, shared functions, dependencies and missing
  tests. Preserve patches, evidence and frozen candidates. Do not restart,
  rebase or invalidate work solely to adopt a new plan.
- Parallelize independent changes. Assign one writer per shared change and
  one integrator for shared outputs. Review incrementally. Combine compatible
  work without fixed PR sizes. Run cheap checks before freezing inputs.
  Preserve all scope, review and CI requirements below.

## Local disk and post-merge cleanup

Use dedicated per-job scratch directories with recorded owners. Check free
space before large jobs. After every merge, the coordinator tracks cleanup
on each host, including Windows and WSL separately. Revisit pending items
on resume. Confirm required post-merge verification, the merged PR head
and the actual merge result, including squashes, before retiring worktrees.

Start with a read-only inventory and dry run. Verify ownership, later commits,
dependent branches, active jobs, locks, tracked edits, untracked and ignored
files, patches and unique evidence. Recheck exact paths before removal.
Within existing authority, remove confirmed disposable job outputs and
clean, inactive linked worktrees only when all unique work is preserved.
Retire branches only when proven obsolete and authorized. Never force,
bulk-clean a parent, follow links into other projects or delete user files,
shared caches, the main checkout or required evidence. Keep uncertain items.

Record free space before and after, removals, retained items and reasons in
the local handoff. Mark unreachable hosts pending. Keep local cleanup
independent of CI gates.

## Pull request publishing

When a user says "create a new PR", treat that as a requirement and authorization
to complete the remote publishing workflow: create or select the scoped branch,
commit the intended changes, push the branch to the configured repository remote,
and create the pull request in that repository. A local branch or commit alone does
not satisfy the request. If remote publication is blocked, report the blocker rather
than presenting local-only work as a created PR.

## Scope and execution discipline

Use any approved coding agent or model at Standard (1x) speed.

Correctness remains fail-closed. These rules control the order and scope of work;
they never justify weakening an invariant, omitting required behavior, or skipping a
required final gate.

- Before implementing cross-cutting engine behavior, trace the authoritative
  end-to-end path: source data and decisions, identity and state ownership,
  validation and mutation, downstream events/replay/adapters, and generated
  artifacts. Identify the owning abstraction before coding.
- Define the smallest complete change that restores or implements the required
  invariant. A bug-class search must distinguish additional instances of that
  invariant from optional adjacent hardening.
- If the required solution is materially broader than the apparent request, pause
  before broadening it. State the violated invariant, the newly discovered scope,
  and why a local fix would be invalid; re-plan with the user when the expansion
  would materially change the requested work.
- Perform a scope, architecture, and diff audit before expensive aggregate gates.
  If a focused request has spread across adjacent subsystems or grown
  disproportionately, re-evaluate the design and extract work that is not required
  for the requested invariant into a follow-up.
- Use focused local regressions while iterating and before opening a draft. GitHub
  runs the complete covered behavioral suite and coverage gate on the ready PR.
  Revalidate applicable evidence after a head or base change.
- Cover the changed branches and invariant directly. Do not add broad unrelated
  tests solely to move the repository-wide coverage percentage.
- Before the first push, inspect the active CI workflow and relevant generator
  documentation. Run applicable base-ref checks, generated-artifact checks,
  contract-client checks, conformance scenarios, and package smokes locally, and
  commit required generated artifacts when runtime identity changes.

## Build order

Build bottom-up:

1. governance and quality gates
2. deterministic RNG and dice
3. attributes and modifiers
4. rule text normalization
5. wargear and weapon profiles
6. model geometry
7. units and attached units
8. 2.5D visibility and pathing
9. battlefield and objectives
10. decision system
11. movement
12. shooting
13. charge/fight
14. deployment/reserves/transports
15. adapters: headless, UI, network
16. AI/rankers/training

Do not add AI/ranker/training logic before the deterministic rules core, decision records, replay, and movement/shooting/fight slices are trustworthy.

## Non-negotiable invariants

- Engine core is fail-fast.
- No broad exception handling.
- No silent fallback behavior.
- No backwards-compatibility shims unless explicitly approved.
- No player choice outside `DecisionRequest` / `DecisionResult`.
- UI, headless, network, replay, and tests must use the same engine decision path.
- Engine alone mutates authoritative game state.
- Movement/charge/pile-in/consolidate/disembark/reserves/reactive movement require `PathWitness` or typed invalid result.
- Endpoint-only movement validation is invalid except for explicit teleport/set-up placement.
- Raw rule text is normalized once at the data boundary.
- Generated content is committed as versioned data artifacts (JSON) plus
  typed fail-fast loaders, not as Python modules. Generators emit data;
  loaders validate eagerly and preserve package hashes and provenance.
- Forge World, Crusade, Boarding Action/Boarding Actions, Kill Team, Legends,
  and Warhammer Legends content is out of CORE V2 support scope. Do not ingest,
  scaffold, document, or expose it as supported engine or catalog content unless
  this file is explicitly changed first.
- Runtime engine code consumes structured descriptors, not ad hoc string parsing.
- Reusable rule semantics use source-backed RuleIR, generic semantic handlers,
  or approved runtime hooks before named handlers.
- Named runtime handlers are deliberate exceptions for bespoke resources, state
  machines, setup/mission integration, or phase orchestration that cannot be
  expressed through existing generic surfaces without polluting them.
- Runtime code must not gate behavior on rule or ability display names, normalized rule-text tokens, or locally re-normalized keyword strings. Behavior gates use stable source rule IDs, descriptor IDs, or canonical keyword tokens carried by the catalog.
- Load-support status and semantic-execution status are distinct recorded fields for all runtime content. No manifest, coverage report, or documentation may present a placeholder or load-only module as implemented gameplay support.
- Physical battlefield operations use explicit model-group APIs.
- Attached units are first-class rules units.
- Entity IDs, action IDs, event IDs, and replay payloads are deterministic and serializable.
- Decision records must not contain Python object reprs or memory addresses.
- Unsupported rule paths raise explicit domain errors or return typed unsupported/invalid results.

## 11th Edition secondary reference lookup

- Agents may use 39k PRO as a secondary faction, detachment, and datasheet
  reference for Warhammer 40,000 11th Edition only.
- Build lookups through
  `warhammer40k_core.rules.external_reference_lookup.build_thirty_nine_k_pro_reference_lookup`
  or `uv run python tools/lookup_39k_reference.py <faction|detachment|datasheet> <name>`.
  Datasheets use `https://39k.pro/search?q=<url-encoded-name>`, factions use the
  site's faction navigation, and detachments require `--parent-faction-url`
  before following that faction page's detachment navigation.
- Verify an observed complete result URL with `--reference-url` before recording
  it. Verification requires HTTPS, the exact `39k.pro` host, a canonical
  `/faction/<id>`, `/detachment/<id>`, or `/datasheet/<id>` path, and a path kind
  matching the requested reference kind.
- 39k PRO identifiers are provider-local reference IDs. They must not replace
  stable source rule IDs, descriptor IDs, catalog IDs, package hashes, or
  official provenance.
- 39k PRO is not official source evidence and must not be the sole basis for
  generated catalog data or runtime semantics. Continue to cite and preserve
  official GW source artifacts, hashes, and provenance. Do not ingest or expose
  out-of-scope content found through the site.

## Exception and fallback policy

Forbidden by default:

- bare `except`
- `except Exception`
- `except BaseException`
- unparenthesized multi-exception handlers such as `except A, B:`
- `except ...: pass`
- catching an error and returning `None`, `True`, `False`, or a default value to keep going
- catching a typed domain error and returning an empty, False, or None default to keep going. Where absence is a legal domain state (Strategic Reserves, embarked cargo, destroyed units), use an explicit presence-query API on the owning state object; exceptions are not control flow.
- using `getattr(obj, "required_field", default)` to tolerate incomplete domain objects

Allowed exception handling must catch a specific exception, preserve context, and either re-raise a typed domain error or return a typed invalid/unsupported result.

If a test object lacks a required field, fix the fixture. Do not weaken production code.

## Test policy

### Performance is part of delivery correctness

Order 32 exception: on 2026-09-08 the owner explicitly deferred further efficiency
work and provisional component performance gates until complete head-to-head
headless games can be measured. Preserve diagnostic results and correctness/cache
invariants; do not claim deferred budgets passed. See the versioned policy below.
The owner subsequently approved narrowly scoped exact-solver repairs necessary
to finish ordinary gameplay tests and CI. Broader efficiency work remains
deferred; an unresolved calculation must never become an invented rules answer.

The standing headless targets are an arithmetic mean below 60 seconds per
complete game and no measured game above 300 seconds within the versioned
supported workload and declared reference hardware. Correct rules, deterministic
execution, and the shared interactive/headless authority remain mandatory.
Finite benchmark results do not establish a universal worst-case bound.

Changes to hot paths, algorithms, data structures, caches, or gameplay
orchestration require an appropriate performance assessment. Profiling,
benchmarking, and optimization of the current rules-engine slice are authorized
now; this does not authorize premature AI/training or unrelated optimization.
Follow `docs/performance/PERFORMANCE_POLICY.md` (`rules-engine-performance-v3`).
CI classifies the complete checkout diff against the actual base. Hot-path or
unclassified changes require an exact-base, diff-bound assessment, applicable
matched comparisons, and the 180-second serial current-runtime smoke. Data,
RuleIR, faction-pack, AI and test-only changes receive an explicit scope receipt.
All lanes still validate current semantics, source provenance, work and caches.
Keep historical measurements and their original integrity bindings.
Report incomplete component, gameplay-slice, and full-game evidence separately.
An unresolved computation or timeout must never become a visibility/rules answer.

Stubs are allowed only for pure functions and must be marked `stubbed`.

Covered behavioral CI approval temporarily requires successful completion within
45 minutes (2,700 seconds inclusive). Timing alone must not terminate a workload
until elapsed time exceeds 50 minutes (3,000 seconds). Preserve complete results
for late passing workloads but fail approval; preserve available partial diagnostics on termination.
The controller includes source history, index construction, mirror, parallel tests
and test reporting. A longer outer safety guard is cleanup grace, not approval.
Keep sixteen shards, existing tests, the 72% branch floor, mirror 120-second bound,
serial smoke 180-second bound and quality 600-second limits unchanged.
The owner approved this temporary timing policy on 15 December 2026. Revisit it
after World Eaters and Emperor’s Children faction closure (Q7/Q9). The covered
step allows 52 minutes for cleanup/reporting, and the job allows 55 minutes for
setup and diagnostic uploads; neither outer guard is an approval allowance.

Before opening a draft, record focused regression, type, static and applicable
performance results for the committed diff. Faction-content, RuleIR/catalog and
AI PRs use one implementation pass with the checks below and full hosted CI.
Changes to `src/warhammer40k_core/geometry/`, `src/warhammer40k_core/core/`,
`src/warhammer40k_core/engine/lifecycle.py`, or adapter security or redaction
contracts require independent coding review and a separate parent audit,
including mixed diffs. Keep the PR draft during iteration and any required
coding review. Bring the next PR onto the current base before marking it ready,
and run one full ready PR at a time. Before merge, require all applicable reviews
and GitHub checks for the exact final head and base. GitHub runs the complete
suite once with coverage in sixteen behavioral shards and enforces combined
full-package branch coverage of at least 72%.
The complete local covered profile remains available for scheduling evidence and
diagnosis. See `docs/SEQUENTIAL_REMEDIATION_REVIEW_POLICY.md`.

Behavioral test files and nodes are discovered from the current checkout's
approved test roots. Before opening a draft, run
`uv run --no-sync python scripts/build_test_shards.py --check --shard-count 16`.
CI collects and assigns each node exactly once. Timing hints are refreshed by
the weekly scheduled job. New nodes use the default 2.5-second planning weight.
The current suite, quarantine and approved legacy retirements remain enforced.
Keep retained admission records for historical verification.

Engine behavior tests must use real domain objects or canonical fixtures. This includes movement, shooting, charge, fight, deployment, transports, attached units, damage allocation, replay, decision dispatch, UI routing, and network serialization.

Tests must not replace `lifecycle.decision_controller` directly. Tests must not import from other `test_*.py` modules; shared setup used across test modules lives in named shared helpers. Each major phase family must have facade-driven coverage through `AdapterGameSession` / `LocalGameSession` submissions and viewer-scoped projections or event deltas.

Every bug fix must:

1. name the violated invariant;
2. search for the same bug class elsewhere;
3. replace duplicated local logic with shared code when possible;
4. add a regression test;
5. add a static/code-quality audit when feasible.

Do not fix only the observed call site.

## Unit/model semantics

Do not introduce ambiguous `unit.models` semantics.

Use explicit terminology:

- `unit.own_models`: models physically owned by one unit object
- `unit_group.all_models()`: all models in the attached rules unit
- `unit_group.alive_models()`: alive models in the attached rules unit

Physical operations must use group-aware APIs when rules operate on an attached unit as a whole.

Physical operations include movement, coherency, engagement range, line of sight, range, objective control, damage allocation, event logging, replay payloads, pathing, collision, and visibility.

## Decision/replay policy

Every player choice follows:

DecisionRequest -> DecisionResult -> validation -> engine mutation

UI, network, headless, AI, and replay may choose decisions differently, but they must not use different validation or mutation paths.

Replay and determinism are core features. Same code, seed, config, and inputs must produce the same logical result. It is acceptable for CORE V2 to differ from the legacy repo.

Every `*_DECISION_TYPE` constant defined in `engine/` must be registered in the engine decision dispatch registry or appear in the documented nested-decision allowlist in `docs/ADAPTER_DECISION_CONTRACT.md`. Orphan decision types fail the quality gate. New decision types register their validator and applier in the same PR that defines the constant.

## Adapter decision contract policy

All new player-facing choices must use the Phase 11D adapter decision contract in `docs/ADAPTER_DECISION_CONTRACT.md`.

A player-facing choice must be one of:

- a finite engine-enumerated `DecisionRequest` option selected through `FiniteOptionSubmission -> DecisionResult`; or
- a parameterized proposal request submitted through `ParameterizedSubmission -> DecisionResult`.

Adapters, UI, CLI, network clients, headless AI, replay, and tests must not bypass `GameLifecycle.submit_decision(...)`, `DecisionController`, `DecisionRecord`, `EventRecord`, proposal validation, or engine-owned mutation.

Finite decisions must expose deterministic option IDs and JSON-safe option payloads on the pending `DecisionRequest`. Adapters must select one pending option ID. Adapters must not invent option IDs or mutate state from option payloads.

Parameterized decisions must define or reuse typed proposal payloads with replay-safe source context. They must validate stale, drifted, malformed, schema-invalid, or wrong-context submissions before queue pop when required by the adapter contract. They must return typed invalid diagnostics and must not mutate authoritative state unless engine-owned validators accept the proposal.

Rule-invalid but well-formed proposals may be recorded as rejected attempts only when the adapter contract explicitly allows that behavior and a fresh pending proposal request is emitted for retry.

Any new decision type, finite option family, proposal kind, adapter-visible payload shape, or viewer-visibility behavior must update `docs/ADAPTER_DECISION_CONTRACT.md` in the same PR, or the PR must explicitly justify why the existing contract already covers it.

Hidden or secret pending decisions, proposal requests, decision records, domain events, projections, and adapter event deltas must remain viewer-scoped. They must not leak hidden opponent information through payloads, metadata, counts, option lists, event details, or derived fields.

Hidden-information redaction logic must live in exactly one shared adapters module; projection, event-stream, and server code must consume it rather than defining local hidden-type sets. HTTP responses, status summaries, error payloads, and all other transport-level metadata are adapter-visible payloads and must be viewer-scoped exactly like projections and event deltas.

Tests for new decision work must cover valid submission, stale/drift/malformed invalid submission, replay/payload round-trip, deterministic JSON-safe records, and viewer-scoped projection/event redaction when visibility can differ by viewer.

## RuleIR, runtime hook, and named-handler policy

Named handlers are acceptable only when they represent genuinely bespoke game
subsystems. They are not acceptable when they are content-specific wiring for
reusable semantics.

Use source-backed RuleIR, generic semantic handlers, or approved runtime hooks
when a rule can be expressed as:

- source ownership, phase/window, target, or keyword checks;
- finite decision options or parameterized proposals;
- ability grants, persisting effects, rerolls, modifiers, target restrictions,
  or Objective Control adjustments;
- movement, placement, reserve, reactive-movement, or phase-boundary hooks;
- deterministic event, replay, audit, and source-context payloads.

Keep or add a named handler only when the rule owns at least one of these:

- bespoke army-level resource accounting;
- a multi-step faction state machine or unique cross-phase memory model;
- special setup, mission, army-construction, or non-local orchestration;
- engine-level state that does not fit an existing generic runtime surface;
- semantics that would require faction-specific escape hatches inside generic
  lifecycle modules.

Faction army rules may remain named orchestrators when they own unique faction
concepts, but reusable sub-effects must route through existing generic IR,
runtime modifier, Stratagem, decision, movement, objective-control, or ability
services. Do not duplicate local mutation for a sub-effect already supported by
an engine-owned generic service.

Detachment rules, Enhancements, Upgrades, and Stratagems are generic-first.
Implement them through RuleIR, ability records, Stratagem records, runtime
modifier bindings, and approved hook bindings unless the PR documents the
bespoke subsystem that requires a named handler. Group these migrations by
semantic hook family, not by display name alone.

New generic hook families are allowed only when a real source-backed rule in the
same PR needs them. They must be typed, source-ID-linked, lifecycle/bundle
loaded, consumed by the engine owner of the mutation, and covered by at least
one real consumer-path regression. Do not prebuild speculative generic
registries.

Generic lifecycle modules and runtime hook dispatch must stay content-neutral.
Do not branch on faction, detachment, Enhancement, Stratagem, rule display name,
or source-text tokens in generic lifecycle code. Content-specific builders must
sit behind source-linked provider or registry entries.

Every new named handler must include:

1. a documented justification using the bespoke-subsystem rubric above;
2. generated source/execution IDs and deterministic handler IDs;
3. lifecycle-loading coverage without manual handler injection;
4. replay/audit payload coverage for state-changing behavior;
5. unsupported/invalid diagnostic coverage where semantics are partial;
6. handler identity drift coverage;
7. named-handler budget/classification updates, or proof the current approved
   budget already covers the handler.

If a generic registry defaults module starts accumulating source-specific
builders, split those builders into source/provider modules and compose them
into the default registry. Do not let a defaults module become a new
named-handler sink.

## Architecture boundaries

Dependency direction:

- `core` may import pure `geometry` primitives/helpers; it must not import
  `rules`, `engine`, or `adapters`
- `geometry` must not import `rules`, `engine`, `adapters`, or `interfaces`;
  pure computational geometry modules must not import `core`
- `rules` may import `core` and descriptors, not adapters
- `engine` may import `core`, `geometry`, and `rules`
- `adapters` may import `engine`; engine must not import adapters
- `profiling` and `interfaces` may import `engine`; no package under `src/warhammer40k_core` may import `profiling` or `interfaces`
- `rules` must not import `engine` or `adapters`
- every package under `src/warhammer40k_core` must be covered by an import-linter contract; adding a package without a contract fails the quality gate

Enforce this with import-linter and code-quality tests.

### Module size policy

New modules must stay under 1,500 lines (generated faction-content modules
keep their existing 2,000-line cap). Files above the budget are frozen to
their current responsibilities: extract before extending. The budget is
enforced by a code-quality test with a legacy allowlist that may only shrink;
adding a file to the allowlist is forbidden.

## Legacy migration rule

No wholesale legacy file copies.

Allowed process:

1. identify behavior to preserve;
2. write strict CORE V2 tests first;
3. identify the invariant involved;
4. port the smallest necessary algorithm or data transform;
5. remove fallback behavior;
6. replace duck typing with typed domain objects;
7. add serialization/replay coverage if game state is affected.

Legacy code containing broad exceptions, fallback behavior, ambiguous model access, or runtime string parsing must be rewritten.

## PR591 prototype comparison exception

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

For this same PR591 cutover, the owner separately approved focused local
regressions and static checks followed by the required complete covered GitHub
run. The cutover required all 4,886 selected cases and 64% full-package branch
coverage in CI.

## Required local checks before opening a draft

Record the validation commands, observed outcomes and exact head and base.
Use a clean committed candidate for the base-bound checks.
The performance command below applies the CI scope classifier and writes either
the skip receipt or the applicable serial smoke and diff-bound assessment.

For faction-content, RuleIR/catalog and AI PRs, run the following local checks
in one final validation pass after edits. Select the focused pytest targets
for the changed behavior and run them with `--no-cov`.

```sh
uv run ruff check src tests scripts tools ci
uv run ruff format --check src tests scripts tools ci
uv run mypy src tests
uv run pyright
uv run lint-imports
```

Run both base-bound performance scope and shard inventory checks before opening a draft.

```sh
uv run --no-sync python -m scripts.check_performance_policy --base-ref <exact-PR-base-SHA>
uv run --no-sync python scripts/build_test_shards.py --check --shard-count 16
```

For other PRs, run Ruff check and format check against `.`, both type checkers,
import lint, affected regressions and `uv run pre-commit run --all-files`.

If a command cannot be run, say so. Do not claim it passed.

## Stop and ask

Stop before coding if the change would:

- add fallback behavior;
- require broad exception handling;
- use stubs in engine integration tests;
- change architecture boundaries;
- copy legacy code wholesale;
- make UI/headless/network paths diverge;
- use endpoint-only movement validation;
- add support, scaffold rows, generated docs, or catalog/runtime exposure for
  Forge World, Crusade, Boarding Action/Boarding Actions, Kill Team, Legends,
  or Warhammer Legends content;
- add a named handler for reusable semantics that fit RuleIR, a generic
  semantic handler, or an approved runtime hook;
- add a named handler without documented bespoke-subsystem justification and
  named-handler budget/classification treatment;
- add faction-, detachment-, Enhancement-, Stratagem-, display-name-, or
  source-text-token branching to generic lifecycle modules or runtime hook
  dispatch;
- add speculative generic hook families not required by real source-backed
  rules in the same PR;
- add or change a player-facing decision, finite option family, proposal kind, or adapter-visible payload without updating or confirming `docs/ADAPTER_DECISION_CONTRACT.md`;
- weaken a CORE V2 invariant.

Agents should prefer review, tests, audit scripts, small typed modules, and migration plans over large production-code changes.

On 29 October 2026, the owner separately approved deferring the exact 103
historical-preservation controls in addition to the prior 157 comparison controls.
The 260-case list remains finite and code-pinned. These include adversarial checks
of retained historical helpers; they are not passing results. Keep helper code,
active production and preflight/postflight validators, 1,848 active quality checks
and all 4,886 selected gameplay cases. No additional omission is authorized.

## Documentation maintenance

Keep current setup/play instructions, contracts, source policies, support limits
and required contributor guidance. Update these maintained references when work
lands. Put completed implementation plans, per-PR validation journals and bug-fix
narratives in issues/PRs, not new tracked files or archive directories. Do not
remove machine-consumed evidence, source data, compatibility anchors or live
regression requirements merely because they are historical. Their retirement
requires updating the owning checks and preserving current semantic requirements.

The owner's 5 November 2026 bounded scripts cleanup supersedes helper retention
only for the seven obsolete diagnostics named in
`docs/performance/PERFORMANCE_POLICY.md#retired-diagnostic-entry-points`.
Preserve the Order 32 probe's retained reference consumer, all historical evidence
and inventories, current benchmarks, semantic controls, budgets and delivery gates.

On 17 November 2026, the owner authorized retiring the superseded ~483 MB
`ci/test_shards/` historical calibration/compatibility chain and its 12
live-blob shard-admission quality modules in favor of clean LPT sharding over
`ci/test_shards/durations.json`, single-pass `quality_runner.py` execution, a
dedicated `ci-preflight` workflow job, and adaptive
`${{ vars.CI_LINUX_RUNNER || 'ubuntu-24.04' }}` runner support. The retired
calibration artifacts remain preserved in Git history at revision
`9747b9b0873b4f442d3cd81f72280b24810d952c`. The owner approved sixteen behavioral shards on 29 December 2026. Keep all sixteen shards,
all selected behavioral cases, the 72% full-package branch-coverage floor, the
120-second bounded mirror runner, the 180-second serial smoke, and the
600-second quality limits unchanged.
