# CORE V2 AI implementation and learning plan

This is the maintained forward plan for the Phase 19 AI work and its Phase 20 qualification dependencies. It supersedes the November 5 chat proposal's mandatory hierarchy and implementation ordering where stated below. It is not a claim that the planned interfaces, experiments or playing strength already exist.

## Scope and evidence baseline

The original planning revision was documentation only. Later implementation is tracked in the current evidence below and the maintained AI interface. Publishing the original plan did not authorize its implementation stages.

Inspected local branch: `codex/pr2-strict-player-ai`, commit `b2d6fef219dca22d482fe29937914fbdf1415240`. It was clean before this work. GitHub main was independently read as `fc9cd82f4c2f557b4597cd8edffb343404825dea`; both commits have source tree `2dea72d3a12ff0e9225865ae48f153cfd89c145c`. They are different commits with identical tracked contents, not interchangeable provenance IDs. The original documentation was isolated on local branch `docs/ai-plan-20261107`. For publication, the branch is based on the verified main commit. That original revision changed this plan, links/status qualifications in `AI_POLICY_INTERFACE.md` and the required exact-base performance assessment. It left runtime and policy settings unchanged.

Read this plan with [AGENTS.md](../AGENTS.md), [architecture](../ARCHITECTURE_V2.md), [AI interface](AI_POLICY_INTERFACE.md), [adapter decision contract](ADAPTER_DECISION_CONTRACT.md), [performance policy](performance/PERFORMANCE_POLICY.md), [Core roadmap](CORE_RULES_REMEDIATION_ROADMAP.md) and [faction roadmap](FACTION_RULES_REMEDIATION_ROADMAP.md). Their binding rules are preserved. Historical roadmap headlines do not override later scoped implementation evidence or establish certification.

### Verified findings and unresolved claims

| Topic | Verified current evidence | Consequence / remaining uncertainty |
|---|---|---|
| Strict player controller | `ai/player_policy.py`, `ai/runner.py`, and `AI_POLICY_INTERFACE.md` supply detached player snapshots, exact routes, bound choices and explicit failures. | PR2 foundation exists. It is not autonomous battle play, search, training or a full-game opponent. Earlier claims that this boundary still needed initial construction are historical. |
| Finite candidates | `ai/finite_candidates.py` captures immutable ordered option payloads and hashes bound to the actor, request and observation; active regressions are in `tests/infrastructure/adapters/test_finite_candidates.py`. | Finite choices return the existing bound `PolicyAction` and use ordinary engine commits/replay. The independent finite training companion now checks row/mask/selection integrity. The opt-in semantic observation companion pins the existing finite option-count feature with typed units, scalar dimensions and actor-view scope. The finite accepted-transition companion now reproduces ordinary submissions and binds contiguous checkpoint links from a trusted slice origin. The independent episode/target companion now reproduces ordinary origin reachability, checks a contiguous finite slice and strict sources, and admits engine-verified terminal labels or explicitly missing nonterminal targets. The bounded `command-point-balance-v1` local calculator now recomputes endpoint CP with exact accepted-record horizons. The bounded deployment-placement accepted-transition companion now uses ordinary viewer submission reproduction, and mixed finite/proposal episodes share origin/continuity admission and exact-horizon CP evidence. The bounded accepted deployment singleton now binds its actor-view proposal to the full training row and verified transition, and named/admitted targets support exact mixed-episode joins. A separate actor-only deployment generator now produces bounded whole-formation XY translations, deduplicates them and records raw budgets; an operator validator uses a fresh ordinary viewer-submission fork per candidate, with explicit validation/accepted caps, rejection diagnostics and typed exhaustion. A separate validated-set training link now binds the complete generated set and validation receipt, the validated-prefix row mask, an accepted selected slot and the exact reproduced transition/checkpoint; named/admitted targets reuse mixed-episode checks. A separate accepted-only ranking boundary now passes detached actor context and accepted payloads to a caller-supplied scorer, rejects inexact/nonfinite scores, resolves ties by generated order and rechecks the live checkpoint. Its v2 operator receipt now binds typed RANKER provenance, declared deterministic behavior, actor-visible parameters actually supplied to the scorer, current build and live configuration. A separate ranked-row companion joins the complete ranking to identical validation, selected accepted transition, choice seed and full row provenance; checkpoint/rejection evidence stays outside scorer arguments. The separate deployment model-origin registry now encodes candidate model count, unweighted XYZ centroid and XYZ span from detached actor proposals, with pinned dimensions, inch units, world frame and aggregation semantics. Only numeric values enter model inputs; opaque references stay in binding fields. Its exact ranked-training companion checks the selected accepted candidate and the complete row feature values/provenance. Focused controls execute a geometry-based selection through ordinary commit/save/load/replay and preserve hidden-work/private-RNG isolation. The operator-only experiment companion now binds that complete choice/encoder evidence to a verified mixed episode and exact accepted transition with strict source/config/reward/current-build joins; it retains producer-recorded seeds/budgets without inventing whole-run enforcement or artifact authentication. A separate runner/dataset companion now verifies supplied run boundaries and complete attempt accounting, joins accepted deployment experiments and exact targets, and excludes failed-run rows while retaining their denominators. Other parameterized families, tactical/learned rankers, broader local calculators/semantic features and full dataset qualification remain open. |
| Decisions | `GameLifecycle.decision_dispatch_contracts` in `engine/lifecycle.py`: 88 registered contracts, 75 finite and 13 parameterized. `DecisionRequest.decision_type` is a validated string, not a DecisionType enum. `contracts/schemas/proposal-payload.schema.json` has 12 proposal shapes. | Counts have different denominators. The documented nested weapon-ability choice is not a registered top-level contract; see `tests/code_quality/test_ws6_decision_dispatch_registry.py`. Recompute inventory at implementation time. Registry size is not a reachable-policy coverage result. |
| Training contracts | `ai/policy_contracts.py` defines TrainingFeature, TrainingRow, PolicyProvenance and four PolicyArtifactKind roles. `tests/unit/test_phase19_policy_contracts.py` is a historical, explicitly inactive/quarantined module; active bounded ranking/provenance and mixed-episode controls are in `tests/infrastructure/adapters/test_deployment_candidates.py` and `test_training_admission.py`. | Contracts exist; no verified populated training dataset or human replay corpus was found. A role enum does not prescribe four separate neural networks. |
| Replay vs planning | `LocalGameSession.fork()` and persistence in `adapters/local_session.py` preserve authoritative lifecycle/RNG state. Contract 46 keeps private seed and draw authority out of player views. | Exact replay is useful and trusted. Forking alone is not information-safe planning or independent future dice. |
| Full-game driver | The [performance registry](performance/PERFORMANCE_POLICY.md#cavalcade-setup-to-terminal-workload) lists `cavalcade-v995-setup-to-complete-v1` for provisional native in-process profiling. | The `rules_complete` milestone requires independent workload qualification and measurements on declared reference hardware. Full-game training throughput remains open. |
| Daemons | `docs/factions/chaos-daemons.md` and `AI_POLICY_INTERFACE.md`: exact v995 roster, nine units/39 models per side, seven provisional height records; ordinary native setup/prefix and the separate round-four paired approach retain actual equipment and full paths. | Common and both endpoints pass exact persistence/replay; independent E visibility remains incomplete. B charge-target eligibility and E range/LOS are bounded audits, not an accepted charge/attack, useful screen, FULL_GAME_SUPPORTED or a ready sacrifice-learning matchup. Do not hand-edit generated faction guides. |
| Core/faction completion | Core roadmap compliance claim requires all relevant implementation orders, S-MIRRORS, PFINAL and a fresh 25-category audit. Faction roadmap Gate 0 is PFINAL; L6 fieldable, L7 full-game/replay, L8 comprehensive certification differ. | No blanket certification is inferred from merged PRs, test totals or loaded rows. Scoped canonical experiments still need trustworthy mechanics; this plan neither bypasses faction gates nor adds a universal two-certified-faction learning prerequisite. |
| Phase identifiers | Architecture retains grouped 19A-19F and 20A-20D rows; contracts explicitly anchor training/provenance to 19E. 17N and 18M-B+ retain relevant mission/conformance work. | Individual 19A/B/C/D/F and 20B/C assignments are not verified from the maintained map. Use grouped IDs and named work packages below, not invented renumbering. Core remediation P19B is unrelated to product Phase 19B. |
| Corpora and fixtures | Replay tests, canonical scoring/charge helpers and conformance examples exist; references below. | Some helpers construct state directly. They are reference fixtures, not automatically valid training checkpoints, complete golden corpora or human demonstrations. Provenance/admission must be established for each selected experiment. |

### Historical performance evidence, not current training throughput

[Issue 590](performance/issue590.md) and `performance/issue590-http.json` are historical, bounded HTTP measurements against base `5657bf5f127466edeecf3259e0a53e29f6a9a352`. Conditions: Windows 11 Pro, Threadripper 3970X, CPython 3.14.5, locked dependencies, noneditable candidate wheel, reference server without SQLite/persistence. Post-setup requests were warm; OS caches were not cleared.

- Inventory rejection: six samples, median 1.932 s, range 1.675-2.310 s; historical prior median 24.019 s.
- Complete long-distance rejection: four samples, 10.461-11.720 s; original attempts were censored at 30 s.
- Corrected legal one-inch movement: two samples, 7.585 and 7.670 s; original attempt timed out.
- Exact accepted-command duplicate: 0.029-0.038 s.

Do not multiply these into a game runtime, infer a completed-baseline speedup from censored timeouts, or combine them with separate native WSL component samples. The historical 64% coverage figure is not current policy.

The standing full-game product requirements remain arithmetic mean below 60 s and no measured game above 300 s on the versioned supported workload and reference hardware. They are neither achieved nor waived. Order 32 deferred its provisional component certification and broader efficiency work pending measurable complete games; deferred evidence is not passing evidence. Current exact-slice profiling and justified repairs remain governed by the performance policy. This plan does not turn the 60-second requirement into an aspiration or a prerequisite for every schema discussion.

## 1. Authority, routing and outcomes

CORE V2 alone owns legality, rules execution, state mutation, dice, scoring and authoritative replay. AI consumes permitted observations and ordinary requests; it returns ordinary bound finite/proposal results. The engine validates and commits. No policy directly updates state or substitutes a learned rules model for legality.

Retain exact actor + decision type + stage + setup step/battle phase + proposal-kind routing. Missing or ambiguous routes, unsupported required semantics, malformed/non-finite model output, incompatible artifacts, stale bindings and invalid committed actions stop with typed diagnostics. No implicit pass, random action, first-legal action or alternative-policy recovery.

An explicitly selected diagnostic/heuristic opponent is a named experiment configuration, not failure recovery. A search may finish its declared budget and return its best evaluated validated candidate when that is its stated algorithm. An empty valid set, failed required evaluation or contract violation is a typed failure, not an emergency switch. The current runner's rejected committed-action behavior is unchanged.

Distinguish episode states:
- **Terminal:** engine-declared ordinary result; initial utility is win 1, draw 0.5, loss 0 from the stated player's perspective.
- **Truncated:** declared experiment/horizon limit before terminal; no fabricated win/loss label. Bootstrap only under a declared justified estimator; retain truncation and uncertainty.
- **Aborted:** infrastructure, budget/watchdog or integrity failure; report and exclude from ordinary outcome targets, not from attempted-game denominators.
- **Unsupported:** required mechanic/route unavailable; quarantine the trajectory for outcome learning and report the capability gap.

Use undiscounted finite-game utility initially. Do not apply 0.99 (or another conventional gamma) once per atomic request. If an alternative time scale is tested, define whether elapsed turns, phases or physical time determines discounting and why. Actor, active turn and value perspective are separate fields; reactions and allocation mean actors do not alternate at every transition. VP margin, future scoring, resource preservation and calibrated combat predictions are auxiliary targets, not replacements for winning. Their weights are experiments.

## 2. Candidate and observation contracts

### Candidate lifecycle

Finite choices select current engine-emitted option IDs. Parameterized choices require a bounded variable-size candidate set, not a fixed global action dictionary. Inventory each supported family using the adapter contract, including deployment/setup poses, movement/charge/fight/reactive paths, attack target/weapon allocations and nested proposal contexts. Do not confuse request families with wire shape counts.

The finite set contract now preserves engine-emitted options and exact view bindings; see [the AI interface](AI_POLICY_INTERFACE.md#finite-candidate-contract). The broader planned trusted candidate service returns:
- opaque candidate ID; actor/request/view binding; state/observation version and relevant rules/config identity;
- full typed ordinary payload, target/entity links, model poses/paths/witnesses required by that family;
- generator version/config/seed, proposal ordering, validation result/diagnostic and cost;
- candidate-set identity, ordered candidates and any ranking-only descriptors.

Opaque references link models, units, targets and records. Their arbitrary values are not learned semantic features. A viewer binding is not permission to expose authoritative hidden revisions.

Keep four stages explicit:
1. **Internal generation and validation:** propose on an isolated trusted validation surface. Reuse exact engine validators with required authority, not duplicated approximate legality. No queue pop, RNG consumption, events, attempt records or other mutation on the live session. Isolated simulation may consume its declared independent planning RNG when required; it never consumes live future chance. The bounded deployment companion now uses a fresh ordinary session fork per proposal and verifies the live checkpoint is unchanged. A generic non-mutating bulk validation API remains proposed work, not an existing facade method.
2. **Selection:** rank only engine-validated candidates for the current binding. The bounded deployment ranker now receives only detached actor context and accepted payloads in generated order; exact finite scores, first-generated tie resolution and pre/post checkpoint checks yield an ordinary bound action. Full-set/validation hashes and reproducibility evidence remain operator-only. This supplies no tactical or learned ranker. Rejected proposals may train legality/proposal objectives with their diagnostics, not executed-transition rewards.
3. **Commit:** submit the selected ordinary payload through the existing player-scoped adapter; revalidate current binding and legality. Unexpected rejection remains an explicit runner failure.
4. **Protocol retry:** only where the actual adapter lifecycle explicitly records a well-formed rule-invalid attempt and emits a fresh request. Follow the family-specific contract and new bindings. Internal rejected proposals do not imply a new live request, and protocol retry is not policy fallback.

Initial experimental ceilings, to be tuned with measurements: 64 raw placement proposals, 32 raw movement proposals, 16 validated candidates per choice, and a recorded geometry-work limit appropriate to the solver. Zero protocol retries in the strict first learning experiment. Broader retry-capable consumers require explicit design and tests; do not restore the earlier blanket eight-live-attempt proposal. Exhaustion reports typed candidate-generation/validation-budget/empty-set errors plus attempted counts, never "no legal action exists" without an engine proof.

Track validity yield, diversity by meaningful geometry/target outcome, reference-alternative coverage, generation/validation cost and ranking quality separately. A screen/preserve/coordinated benchmark fails candidate coverage before any learner is scored if its useful alternatives are absent. Include intentional stationary/decline candidates only when legal and deliberately generated.

### Permitted observation

Use capability and rule semantics: effective profiles/modifiers, weapons, canonical keywords, supported ability operators, resource constraints, temporary effects/expiry, physical model and terrain geometry, attached-unit membership, wounds/presence, objective control and relevant visible action history. Do not learn faction/datasheet names or arbitrary IDs as a shortcut. Structured categorical vocabularies and units are versioned.

Include both players' public primary/secondary scoring semantics: conditions, progress, caps, scoring player, timing, active objectives and remaining opportunities. Mission IDs supplement, never replace, those semantics. The policy-facing projection does not yet establish a complete structured scoring-feature contract; audit existing `GameViewPayload` fields and add only narrowly justified permitted features in future implementation.

Audit visibility per phase and pinned mission pack. The supplied requirement describes Event Companion v1.3 active Tactical cards as face-up and unrevealed deck order as hidden. Current runtime public-card behavior is verified in `GameState.public_secondary_mission_card_states`, `public_tactical_secondary_draws`, and `SecondaryMissionCardState.to_public_payload`; `GameState.to_public_payload` removes private RNG and tactical draw authority. However, `data/source_audits/event_companion_2026_10/README.md` authenticates October layout pages 8-53 only and explicitly leaves July mission/scoring transcriptions under their historical ownership. The October mission-sequence wording comparison is therefore still open; do not claim that layout pin verified it. Qualify this source check before any October-specific visibility certification. Pregame selections and reserve/embarkation assignments remain private until their specified reveal. Public rosters and revealed model positions are not automatically secret because a rule says Hidden or blocks line of sight. Preserve exact game-rule visibility without inventing fog-of-war coordinates.

Maintain decisions on both sides of chance boundaries, including `select_charge_targets` after the Charge roll and before Charge Move, as documented in `DECISION_SUBMISSION_CATALOG.md`. Preserve the distinction between pre-roll information and realized dice; do not attach future outcomes to earlier actor inputs. Verify noninterference by varying hidden-only opponent work and engine future RNG while holding permitted history fixed.

## 3. Trusted simulation and reproducibility

Exact replay forks preserve original authority to reproduce recorded events. Planning simulations are a separate engine-owned service. A new fork token is not isolation: `core/rng.py::RandomSource.fork(token)` retains the seed/draw count while adding a history token; changed derived draws alone prove neither hidden-state isolation nor independence from live authority.

Before search, specify and test:
- input: acting viewer, permitted observation/history and a trusted immutable source checkpoint handle, never raw checkpoint bytes supplied to the policy;
- reconstruction: preserve all public facts and already revealed chance; sample only genuinely unknown deck order or unresolved private choices consistent with rules and observed history;
- independent branch chance: use a separate planning master seed and deterministic branch-path/sample indices. Never derive it from wall-clock time, live future dice, private engine seed, global hidden counters or incidental traversal scheduling;
- isolation: no shared mutable model, request, RNG, cache, event or policy state with live play or siblings; simulation uses the same authoritative rules path;
- outputs: viewer-scoped simulated observations, typed outcomes/costs, no hidden source state leakage;
- replayability: pin engine/source/config, observation encoder/vocabularies, candidate generator, model artifact, search algorithm, work budget, opponent model, branch seed derivation, arithmetic and tie-breaking. Record selected action and candidate-set identities.

For public-information canonical fixtures that do not require hidden hypotheses, a scoped simulation boundary suffices; a general hidden-state constructor is not a prerequisite. Search requiring hidden information cannot proceed until its relevant consistency sampler is qualified. A privileged critic is optional and separately declared for offline training, with distinct actor/critic schemas, storage and leakage tests. It supplies no privileged features to deployed actor or live search.

Use engine-derived analytical combat probabilities when correct and cheaper. Preserve stochastic successor sampling where casualties, thresholds, effects and future choices are nonlinear; a fractional average state is not an ordinary legal successor.

## 4. Learning, provenance and compatibility

### Learner and data strategy

Start with a compact shared entity/candidate encoder, a policy ranking head (and finite-choice head where needed), plus value/auxiliary heads. A small MLP/set encoder is the first size baseline; attention/graphs, persistent goal tokens and learned hierarchy require measured gains. Preserve the existing external route/role interfaces regardless of shared parameters.

Bootstrap only from verified canonical trajectories, explicitly configured heuristic policies and small exact-engine branch comparisons. The existing setup recipe is useful regression data but not demonstrations of tactical skill. No human corpus is assumed. V1 offers hypotheses and algorithms only under AGENTS' tests-first, smallest-reviewed-concept migration process; its old outcomes are not V2 labels.

Initial experiment is staged: offline supervised candidate/reference-value learning, then a bounded online comparison if simulator cost permits. Compare a simple imitation/ranking baseline, value-based or other off-policy reuse where coverage/behavior metadata supports it, and PPO only as a possible on-policy baseline. Decide after pilot throughput and data audit. Unsupported off-policy correction cannot be invented for old deterministic logs. Learning curves report outcome/reference-regret versus accepted transitions, attempted episodes and CPU/GPU-hours, not just epochs.

Proposed research ceiling, not a purchase or hardware allocation: a first profiling/admission pilot capped at 8 CPU-hours; a first learning sweep capped at 64 CPU-hours plus 8 GPU-hours if an available device is explicitly selected. Record actual machine and memory. Stop at the first exhausted budget and report partial evidence, not success. Before substantial full-game self-play, propose a measured costed budget including simulation, candidate rejection, search, inference, training, evaluation, storage and contention. No minimum million-game count or numerical feasibility gap is assumed.

### Schema gap analysis

The remaining extensions below are proposals. Keep existing schema/version semantics and strict loaders until a separately authorized migration. The finite candidate, training-link and named-target contracts are independently versioned; none migrates `TrainingRow`.

| Need | Existing support | Smallest justified extension / rejection rule |
|---|---|---|
| Semantic features and references | TrainingFeature retains its original schema. The independent finite semantic registry/observation and exact row companion in `ai/semantic_features.py` now pin the existing option count: integer, count units, scalar dimensions, actor-view scope and no categorical vocabulary. Only numeric registered values enter `model_inputs`; references remain linkage. The independent `ai/deployment_geometry_features.py` registry supplies proposed model count, unweighted world XYZ origin centroid and axis spans (not physical base/hull bounds), and a separate exact selected-ranked-row geometry join without changing TrainingRow v1. | Broader unit/weapon/physical-geometry/scoring features, categorical vocabularies and dataset source/build admission remain open. This partial geometric representation does not complete selected-workload features or references. Unknown required features/operators fail explicitly. Actor-view information is not automatically public to opponents; preserve adapter disclosure. |
| Candidate linkage | TrainingRow stores legal-action mask and chosen_action_id. The finite candidate set supplies ordered payloads, hashes and actor/request/view binding. `FiniteTrainingCandidateLink` binds the full row hash to that snapshot and checks its complete legal mask and chosen slot. | The separate finite accepted-transition verifier reproduces engine acceptance and checkpoint continuity; candidate integrity alone still does not certify execution. The separate accepted deployment singleton binds its full row and verified accepted action. A distinct bounded deployment translation set and operator fork-validation receipt now capture alternatives and count budgets without changing that singleton row schema. A separate validated-set link now binds the full search evidence, validated-prefix mask and selected accepted slot to the exact transition checkpoint and named/admitted target. Unvalidated candidates have no row mask slot. The separate ranking receipt now selects an accepted action with exact scores, deterministic ties and checkpoint rechecks; the existing link accepts that action without a schema change. The separate ranked-row companion now binds the complete v2 ranking/configuration and exact row provenance to that link. Broader parameterized candidates, tactical/learned ranking and dataset eligibility remain explicit follow-ups. |
| Temporal trajectory | `FiniteAcceptedTransition` reproduces finite engine acceptance, exact before/after checkpoints and actor views, authoritative joins, position metadata and contiguous predecessor hashes. Its accepted-record index starts at an explicit trusted slice origin and includes automatic selections. | The independent episode companion now replays ordinary startup/prefix reachability, checks contiguous finite evidence and classifies terminal or explicitly declared nonterminal boundaries. The bounded deployment-placement companion and mixed episode admission now share these invariants and the endpoint CP calculator. Accepted deployment singleton candidates now have exact row and named/admitted target linkage in mixed episodes. Separate bounded deployment translation generation/validation now exists; the separate multi-candidate link now joins its selected accepted slot to mixed-episode targets; the separate accepted-only ranking boundary can now supply that selected action; add other proposal families, tactical/learned rankers, chance-boundary semantics and complete dataset admission; these bounded receipts are not workload or dataset certification. |
| Targets | The original scalar target_value and reward_profile_version remain unchanged. `ai/training_targets.py` adds strict, independently versioned named declarations and exact finite row linkage: meaning, perspective, horizon, episode end, missingness, units, producer/evidence and reward version. | The independent admission companion now checks actual engine terminal outcomes, exact accepted-record horizons, fixed producers and strict source/reward compatibility. Missing nonterminal targets remain excluded from learning. The verified `command-point-balance-v1` local calculator admits exact endpoint CP balances for terminal/truncated finite slices, measured from the linked transition start and including accepted automatic selections. Unknown calculators, unavailable interior endpoints and early-terminal/overrun horizons fail closed. Accepted deployment row targets now use the same verified terminal and exact-horizon CP calculations in mixed episodes, with missing targets excluded and actor/perspective kept distinct. Broader references and dataset eligibility remain open; no old scalar is repurposed. |
| Behavior and search | The bounded deployment v2 ranking now requires typed RANKER provenance, a deterministic-given-inputs marker and canonical actor-visible parameters supplied to the callback. Its separate ranked-row companion joins exact selected behavior and row provenance; existing receipts retain candidate budgets, choice seed and tie-break. The runner now retains a versioned operator manifest of declared registration/configuration, policy seed and cooperative limits, plus actual route attempts, failure stages and status-qualified submission outcomes. | Stochastic distributions/log-probabilities where required, authenticated model artifacts, hard cancellation and broader dataset qualification remain open. The bounded runner admission now checks complete supplied attempt ledgers against replayed checkpoint/count/context/seed evidence and an optional accepted-prefix episode; deployment dataset admission joins exact experiment/target/registered-ranking evidence and retains failed-run denominators with excluded rows. The separate bounded experiment companion now joins this actual choice evidence to its selected-row encoder and reachable accepted episode. Deterministic scores are not probabilities; declared artifact identity does not authenticate code or weights. Debug metadata is not a validated contract for required learner inputs. |
| Reproducibility / information | PolicyProvenance binds catalog packages/hash, ruleset identity/descriptor, engine version and reward version. Bounded deployment ranking now checks these strictly against the live run, binds the current verified build and live config hash in operator-only v2 evidence, and joins complete row provenance through a separate companion. | The bounded `DeploymentExperimentProvenance` now joins the complete ranked choice, actual generator/validation budgets and choice seed, selected-row model-origin encoder, accepted transition and verified mixed episode under strict config/source/reward/current-build checks. Its content hash covers one accepted choice; ranker identity/behavior and episode stop reasons retain their declaration limits. The bounded runner now retains its exact declared manifest/limits and actual attempted-choice ledger, including unsupported routes and recorded rejections; a separate operator admission now joins these to replayed run boundaries and accepted-prefix episodes. Bounded deployment dataset admission retains all supplied runs and outcomes, joins exact experiment/target/registration commitments and excludes every failed-run row from learning. Producer declarations remain unauthenticated; omitted runs and report-less crashes are outside its denominator. The separate operator-only `DeploymentDatasetSplit` now binds every supplied run occurrence and all its rows to train/validation/test, keeping conservative verified-startup trajectories and declared trajectory IDs, scenario families and geometry groups within one partition. It preserves duplicate occurrences and excluded/zero-row failures with reconciled partition accounting; group labels remain declared and unverified, not authenticated geometry equivalence. The separate bounded deployment workload manifest now joins complete split receipts to exact configuration/route declarations, pinned semantic/reference definitions and actor/operator information access. Broader workload qualification, hard watchdogs, additional encoder/vocab versions and authenticated weights remain open. See the selected Stage 1 reconciliation below. Preserve strict provenance joins and explicit versioned migration; v1 ranking evidence is not silently rewritten as v2. |
| Artifact roles | GENERAL, COMMANDER, RANKER, EVALUATION_FUNCTION exist. | Retain roles and link one shared model artifact to multiple declared interfaces if appropriate. Renaming enums is not needed simply to share weights. |

Migration is explicit, source-to-target versioned and preserves original bytes/metadata. Old rows stay readable by their matching runtime or an audited converter; unexpressible data is rejected/quarantined, not filled with invented features, behavior probabilities or targets. Rejected proposals have a separate diagnostic/proposal-training record and no fake committed transition.

### Patch adaptation by semantic impact

Use structured changes to choose tests, not to certify reuse automatically:
- points: roster legality, budgets, target recalibration and matchup distribution;
- numeric profiles: affected combat/movement/threshold semantics and value calibration;
- keywords: structured eligibility, interactions and observation vocabulary;
- existing mechanic composition: affected interaction/replay fixtures and representation coverage;
- new semantic operator: source/engine implementation and representation work before actor deployment;
- new decision type/proposal: exact routing, generation, schema and conformance work.

For each patch separately decide: weight initialization; old-policy evaluation under new rules; eligibility of historical transitions/labels; re-simulation or explicit migration; deployment. Reuse weights is not reuse labels. Old transitions with changed legality or rewards must be regenerated or excluded. Re-simulation may diverge and creates new labelled data linked to, not overwriting, the original.

Version operator schemas and categorical vocabularies. A novel identifier entirely composed of supported semantics should be representable; unknown required mechanics fail explicitly. Budget source/engine work separately from model adaptation. Do not assume most patches need new engine operators. Broader faction claims remain subject to the faction roadmap.

## 5. Dependency-ordered delivery roadmap

Stage labels below are work-package names within existing phases, not new product-phase IDs. Individual mappings beyond verified 19E are deliberately not invented. Implementation stages require explicit authorization; the original planning revision authorized none.

| Order / existing ownership | Entry | Work and exit evidence |
|---|---|---|
| Contract and evidence audit: 19A-19F, specifically 19E data/provenance; 18D/18M-B+ for changed adapter contracts | Current source/tree, AGENTS and relevant authority paths read | Close the gap analysis for the selected workload; explicit actor/candidate/target/provenance schemas and negatives; no runtime behavior claim. Contracts/documentation can proceed without a full-game driver or universal hidden-state constructor. |
| Scoped workload admission and measurement: 19A-19F; existing core owners | Trustworthy selected rules, ordinary decision/replay path and disclosed fixture limitations | Pin exact canonical fixture, required mechanic/route inventory, source/geometry/scoring and any legacy roster exception; derive actual reachable trace; measure component costs and candidate coverage. Missing support returns to existing remediation owner. |
| Action capability: 19A-19F and 18M-B+ | Accepted fixture inventory and candidate contract | Extend deployment, movement, ranged, charge/fight and reaction choices incrementally through ordinary requests. Prove generated alternatives, legal commits, replay and redaction. Preserve already-landed PR1/PR2 scope rather than rebuild it. |
| First learning experiment: 19A-19F + 19E | Relevant candidate coverage, trusted fixture mechanics, eligible trajectories and bounded compute | Execute the screen/preserve/timing/cooperation experiment below. No two-faction or full-game throughput prerequisite for this bounded experiment. No broad playing-strength claim. |
| Scoped search comparison: 19A-19F | Qualified independent-randomness/isolation boundary for the information actually used, useful candidates and measured branch cost | Compare policy-only and bounded search at stated work budgets. General hidden-state sampling only if needed. Report quality-cost tradeoff; no fixed one-to-two-request horizon rule. |
| Ordinary terminal workload: 17N, 18M-B+, 20A within 20A-20D | All required mechanics/routes/mission branches ready for chosen roster and ordinary continuation | Setup-to-terminal trace with meaningful movement/combat/scoring, exact replay, typed failures, viewer safety and versioned workload registration. Setup smoke is insufficient. Broader faction certification still follows PFINAL/Gate0/FM requirements. |
| Throughput/sample-efficiency decision: 19A-19F; performance policy; 20A-20D | Registered supported full games with honest completion denominators | Representative in-process/transport/search/inference measurements, resource budget and projected cost ranges based on measured distributions. Preserve 60s/300s requirements; explicitly report unmet/deferred targets. Decide whether to optimize, narrow research or scale. |
| Substantial full-game learning/evaluation: 19A-19F + 19E; Phase20 qualification | Measured throughput, stated compute budget, eligible outcomes/data and selected-workload support | Frozen baselines/checkpoints, paired evaluations, learning curves and robust failure accounting. Expand roster/mission/geometry claims only as their gates and held-out evidence close. |
| Patch/league/hierarchy expansion: 19A-19F and 20A-20D | Qualified baseline, semantic-change matrix and reproducible comparison | Test shared-policy vs search vs added hierarchy separately; validate update pathways and broader matchups. 20D/release claims require their existing explicit certification evidence, not a new AI score threshold. |

This replaces the old sequence's "learning only after every full-game stage" with supported local experiments, and brings measurement earlier. It does not relax AGENTS' requirement for trustworthy deterministic core, decision records, replay and movement/shooting/fight slices before AI/training. Full-faction implementation remains governed by Gate 0; unsupported fixture mechanics are not bypassed.

### Cavalcade setup-to-terminal workload

The performance workload registry records the versioned
[`cavalcade-v995-setup-to-complete-v1`](performance/PERFORMANCE_POLICY.md#cavalcade-setup-to-terminal-workload)
for provisional native in-process measurements. This fixed Cavalcade mirror
covers ordinary setup, all five rounds, and terminal scoring.

### Selected Stage 1 contract audit and endpoint

The selected workload for this slice is **bounded setup/deployment contract
evidence**, pinned by `DeploymentWorkloadContract` to each supplied exact
configuration and route inventory. Canonical controls use the ordinary setup
fixtures in `tests/shared/ai_training_admission_helpers.py` and
`canonical_setup_prebattle_smoke_config`, including a compact configuration
that reaches terminal after deployment. That terminal boundary validates
plumbing, not a played battle or the delayed-tradeoff experiment. Exact fixture
configurations, source/build identities and origins are committed through the
receipts; a friendly workload name never substitutes for them.

The Stage 1 exit above is a contract/evidence audit: close the selected workload
gap analysis with explicit actor/candidate/target/provenance schemas and negative
controls, without claiming runtime workload qualification. Reconcile merged
evidence and the current scoped addition as follows:

| Required for this selected contract | Owning evidence and negative boundary | Disposition |
|---|---|---|
| Actor and candidate binding | Detached exact routes, finite candidates, bounded deployment generation/validation/ranking; wrong actor, stale binding, unsupported proposal, rejected commit and hidden-work isolation controls | Existing contracts; preserve ordinary engine acceptance and private information boundaries. |
| Required semantic features | Finite option count; deployment model count, unweighted XYZ centroid and XYZ span with exact units/dimensions/frame/provenance; malformed values, unknown definitions and selected-row drift rejected | Existing bounded registries, now pinned by the workload manifest. Physical footprint, weapons, terrain and tactical scoring encoders are not requirements of this origin-summary workload. |
| Target/reference meaning | Named/admitted target and exact endpoint CP calculator; wrong perspective/source/horizon/producer/value rejected; missing failed-episode labels excluded | Existing bounded reference, now required by the workload join; other legitimate reference definitions fail this selected workload instead of inheriting CP meaning. |
| Provenance, complete supplied attempts and split | Current source/config/build, ranked experiment/encoder/episode joins, runner admission, all failure denominators and conservative trajectory/group partitions | Existing receipts retained in full; no omitted-run or report-less-crash completeness claim. |
| Selected workload and information-access reference | Exact configuration set, declared/observed/unobserved route inventory, semantic/reference identities and fixed actor/operator access; incompatible declarations and changed closed payloads rejected | Added in this slice. Operator receipts remain outside actor/scorer arguments; declarations do not authenticate callbacks or prove exhaustive reachability. |

No additional semantic feature or local-reference calculator is required by
this explicitly bounded contract. [PR651](https://github.com/SobolGaming/Warhammer_40k_AI/pull/651)
merged as `0ef1e9ec005566726efb1fb17873f78677b762eb` after passing exact-head
independent review, the parent audit and required delivery gates, including PR
and main CI. The reconciled evidence closes Stage 1 only for this explicitly
bounded setup/deployment contract. This does not close a different workload's
Stage 1 audit. Selecting the proposed screen/preserve workload would require a
new scoped audit of its actual physical, scoring and reference semantics.

Stage 2 separately owns canonical workload admission, the reachable mechanic and
route trace, measured component costs and useful candidate/reference-alternative
coverage. Those are required before claiming that stage complete; they are not
retroactive missing Stage 1 schema requirements. Optional/future work here includes
other proposal families, new tactical features/references, authenticated weights,
hard watchdogs and information-safe search. The Stage 1 contract itself executes no Stage 2
measurement, gameplay extension, ranker learning or training. The first separate
Stage 2 slice below admits one canonical prefix; the remaining stage obligations
retain their separate qualification requirements.

### First Stage 2 canonical prefix admission

`ai.canonical_deployment` now freezes exactly one setup/deployment fixture and
recipe, documented with its full configuration hash and source/geometry/scoring
exceptions in [the canonical admission interface](AI_POLICY_INTERFACE.md#frozen-canonical-deployment-admission).
The ordinary runner accepts eleven decisions over seven exact routes, deploying
four units/14 models and stopping before the first redeploy choice. Admission
compares a supplied session to fresh ordinary reproduction and strict startup,
JSON persistence and replay. The receipt retains the actual ordered accepted
trace, required versus observed routes, pending endpoint and explicit unexercised
continuations. No synthetic checkpoint is treated as engine-generated.

This is scoped fixture/prefix admission, subject to required exact-head delivery
gates, not completion of Stage 2. Its synthetic Core roster, legacy geometry,
July mission/scoring identity and October layout geometry retain their disclosed
limits. The fixed recipe supplies no training dataset, scoring target or full-game
evidence.

### Bounded Stage 2 candidate/reference measurement

The separate `CanonicalDeploymentCoverage` operator report now reconstructs
all eleven exact prefix states and validates alternatives on independent ordinary
viewer-submission forks. It measures eighteen current finite options across seven
occurrences (all accepted), and a thirteen-offset placement generator across four
occurrences (forty-six accepted of fifty-two). The independently fixed reference
list uses zero, ±1/±2-inch axis translations and one far invalid probe per placement.
Thirty-two of forty reference probes are engine-accepted and now all thirty-two
are generated and accepted. The eight invalid references remain outside the legal
denominator. The predecessor five-offset default missed thirteen accepted
second-ring translations; adding ±2-inch X/Y proposals addresses that demonstrated
class while preserving the original ordered five-candidate prefix and
raw/accepted ceilings.
The coverage interface qualifies every missing direction's geometry and the
terrain, prior-model overlap and edge/zone rejections. These are distinct feasible
wider spatial alternatives; their tactical usefulness remains unmeasured.
Canonical recipe choices
remain positive controls. Closed report reproduction, endpoint rejection and a
nonrecipe accepted placement's persistence/exact replay have focused controls.

These are distinct feasible finite/geometry alternatives, not tactical-value
references. The [coverage interface](AI_POLICY_INTERFACE.md#canonical-candidate-and-reference-alternative-coverage)
defines exact denominators, per-occurrence results, limits and operator-only
evidence. This closes the demonstrated second-cardinal-ring coverage gap; it does
not qualify exhaustive legal placement, the proposed
screen/preserve experiment, ranking quality, redeploy/Scouts, battle or full-game
learning. Original admission and workload/training contracts remain unchanged.

### Bounded Stage 2 component-cost measurement

The standalone `scripts/measure_canonical_deployment_costs.py` measures complete
`CanonicalDeploymentCoverage.measure` and closed `from_payload` reproduction
first, using the frozen canonical endpoint and current authoritative report.
A separate
prepared component pass calls the existing startup, prefix/admission, candidate,
fresh-fork validation, persistence and replay owners; it checks its candidate sets
and validation receipts against the complete report. No timing field enters an
actor view, authoritative state, replay, admission or coverage report. The
[operator procedure](performance/CANONICAL_DEPLOYMENT_COSTS.md) defines exact
timing boundaries, evidence, repetition/cache semantics and hard campaign limits.

These costs qualify only the disclosed frozen setup/deployment fixture and
provisional measurement environment. They neither certify the serial performance
gate nor establish a full-game throughput, tactical-quality or learning result.
Stage 2 remains open for broader useful reference qualification. The retained
five- and nine-offset campaigns are historical; current thirteen-offset measurements retain
their own runtime/workload identities. Further generator expansion or tactical
reference work needs a separately scoped decision and fresh coverage measurement.
The separately pinned order/diagonal suite below broadens feasibility evidence.

### Broader Stage 2 deployment reference suite

The separate `DeploymentReferenceSuite` freezes three ordinary deployment
orders on the same canonical configuration before measuring any outcome. Player
B's scouts remain first; player A uses Deep Strike/scouts/vehicle,
vehicle/scouts/Deep Strike, or scouts/Deep Strike/vehicle. All recipes retain the
same exact formation origins, secondary/reserve choices, source exceptions and
before-redeploy endpoint. The independently declared ten-offset reference list
contains zero, the four two-inch cardinal translations, four one-inch XY
diagonals, and one far invalid control. It is not derived from generated or
accepted candidates.

The suite measures actual occupied-prefix constraints and diagonal geometry
through the shared ordinary submission, fresh-fork and strict replay owners.
Its definition hash, complete accepted traces, per-occurrence candidate/reference
receipts, rejection diagnostics and source/build identities are operator-only.
The [suite interface](AI_POLICY_INTERFACE.md#deployment-order-and-diagonal-reference-suite)
records measured coverage and the precise scope; the existing serial cost
harness's `--reference-suite` mode records complete measurement/reload and
per-case prepared component costs.

The version-two suite accepts 54/54 finite choices and 138/156 generated placements;
it covers all 93 legal placement references, including the 42 previously missed diagonals, with
27 invalid reference probes excluded. All three cases have equal totals, but
scout/Deep Strike order swaps which two-inch Y translation fails friendly
occupancy. The shared generator appends `(1,1), (-1,1), (1,-1), (-1,-1)`
after its original nine offsets, preserving every smaller-budget prefix. The suite
versions its generated budget while retaining the exact reference geometry and
orders. Historical version-one evidence remains unchanged. Three fixed orders in one synthetic fixture are not
representative sampling, tactical usefulness, continuous placement coverage or
Stage 2 completion. Ranking, screen/preserve/follow-through references and
broader workload qualification remain open. No dataset or learning eligibility
changes.

### First reachable preservation prefix

The separate `PreserveScenarioAdmission` extends the unchanged canonical
deployment recipe through ordinary viewer submissions: both players decline
redeploy and Scouts, then player A selects S and Remains Stationary. Seventeen
accepted decisions cover thirteen exact routes and end at the next first-round
Movement unit selection. S is `army-alpha:scout-redeploy-unit`; the separate E
candidate is `army-alpha:deep-strike-unit`, and the opponent candidate is
`army-beta:scout-redeploy-unit`. These are declared design roles, not demonstrated
screening, exploitation or threat reachability.

The pinned definition/configuration, complete accepted trace, engine-enumerated
finite candidates, consumed S activation, unchanged battlefield placement,
automatic Command boundary, strict JSON persistence and exact replay qualify one
reachable preservation **feasibility** prefix. The operator receipt reconciles
required/observed prefix routes separately from missing tactical mechanics and
minimum continuation route obligations. Declining redeploy/Scouts does not
exercise either movement mechanic. The canonical synthetic roster, legacy
geometry, July mission/October layout and fixed public test-seed limits persist.

Useful-reference qualification returns `scoped_gap`, with no target and no
learning eligibility. A witnessed screen/exposure alternative, actual opponent
threat and attack continuation, E follow-through, and matched later scoring or
attack outcomes with a declared horizon remain unmeasured. Missing evidence is
not an engine-unsupported verdict. No tactical advantage, screen/preserve pair,
candidate continuation coverage, component-cost qualification or Stage 2
completion follows from selecting a legal Remain Stationary option. The
[preservation admission interface](AI_POLICY_INTERFACE.md#reachable-preservation-prefix-admission)
defines this boundary; no ranker, learner or training schema is added.

### First witnessed Normal Move alternative

The separate `NormalMoveScenarioAdmission` branches from the preservation
fixture's exact fifteen-decision checkpoint before selecting S. It reuses the
ordinary eleven-decision deployment and four redeploy/Scouts declines, then
selects S, selects Normal Move, and submits a `PathWitness` translating all five
models one inch in negative X with unchanged height and facing. Eighteen accepted
decisions cover fourteen routes and stop at the next Movement unit choice.

The closed operator receipt retains the pinned definition/configuration,
common-prefix checkpoint commitment, complete accepted trace, actual witness and
engine activation evidence, required/observed routes and mechanics, current
source/build identity and strict JSON persistence/exact replay. The original
preservation definition and receipt are unchanged. The existing `normal_move`
adapter family owns validation and mutation; no engine mechanic or training
schema is added.

This demonstrates one legal movement alternative. It does not demonstrate
screening, exposure, tactical value, opponent threat or attacks, E follow-through,
or later comparative outcomes. Those requirements remain `scoped_gap`, with no
reference target or learning eligibility. Missing evidence is not an
engine-unsupported verdict. Candidate continuation coverage, component costs,
broader qualification and Stage 2 completion remain open. See the
[movement admission interface](AI_POLICY_INTERFACE.md#witnessed-normal-move-prefix-admission).

### Paired E movement and first opposing shot probe

`FollowthroughPairAdmission` continues the unchanged stationary and Normal Move
prefixes through five ordinary player-A decisions each. E moves all three models
one inch in negative X using full straight-line `PathWitness` paths; the remaining
vehicle stays stationary. The two traces end after 22 and 23 accepted records at
player B's end-of-Movement Fire Overwatch target-binding request. Ordinary
startup and exact replay verify both branches; their first fifteen records are
identical, under the same configuration, build and seed. This is a matched
movement continuation, not E exploiting an opposing response.

The operator receipt independently forks each endpoint and submits the nominated
B unit as the Overwatch shooter through the existing viewer proposal path.
The engine returns `fire_overwatch_no_legal_shooting_declaration`, with the entire
checkpoint, records and events unchanged. The offered reaction window therefore
does not establish an executable shot. This negative evidence applies to one
shooter at this exact window; it does not establish general threat unreachability
or unsupported shooting mechanics. A control declines the reaction through the
ordinary proposal path and reaches player A's Shooting unit selection.

The [paired interface](AI_POLICY_INTERFACE.md#paired-followthrough-and-opposing-shot-probe)
retains the synthetic roster, provisional geometry, mission/layout and public-seed
limitations. `scoped_gap`, a null target and no learning eligibility remain.
An ordinary approach or a separately admitted geometry that enables a real enemy
attack must precede the opponent-response/E-benefit comparison. Screening,
attack resolution, E's benefit after that response, declared-horizon outcomes,
timing/cooperation controls, useful candidate coverage and scenario costs remain
open. The unchanged original admissions keep their narrower meanings; Stage 2
is not complete.

Canonical coverage receipt loading now rejects totals that contradict its own
row counts through shared pure aggregation before repeating engine work. Every
internally consistent receipt still requires complete fresh reproduction and
exact equality; coordinated false rows/totals remain rejected. This bounded
operator-boundary optimization preserves the original full coverage regression
and adds a separate real reproduction control. It does not qualify Stage 2,
scenario costs or hosted timing; matched actual-base evidence is recorded
separately from final CI approval.

### Opposing shooter diagnosis and one reachable attack

The separate `OpposingShooterQualification` compares both original 22/23-record
endpoints to fresh ordinary reproduction. Shared shooter eligibility, complete
equipped weapon profiles, per-model target candidates and independent living-model
range/visibility queries explain the negative Overwatch result: B is eligible,
all A targets are outside its rifles' 24-inch range, and E is visible at both
endpoints. Range-short-circuited candidate payloads are not negative LOS evidence.

A fixed stationary-branch continuation now supplies one ordinary opposing attack
witness. B approaches via three fully witnessed Normal Moves, then uses model
`:003`'s rifle against E in round-three Normal shooting. A Remains Stationary,
skips shooting and declines reactions; both players decline their Command
Re-Rolls, and A selects E model `:001` at the damage-allocation request. The 65-record
endpoint includes two engine-generated target/group selections. The immutable
operator report retains accepted records, observation commitments, actual attack
events and current source/build-bound startup/persistence/replay evidence, leaving
both original supplied checkpoints unchanged. The report supports JSON export,
not serialized-evidence admission or a learning consumer.

This closes one attack-feasibility gap, not the paired opponent-response/E-benefit
experiment. The historical FollowthroughPairAdmission remains unchanged. Tactical
screening/exposure, comparative outcomes, timing/cooperation controls, useful
candidate coverage and scenario costs remain open, with the inherited synthetic
roster/geometry/mission/points/seed limitations. Stage 2 remains incomplete,
`reference_target` remains null and learning remains excluded. See the
[qualification interface](AI_POLICY_INTERFACE.md#opposing-shooter-qualification).

### Matched opposing attack at a common local horizon

`MatchedAttackComparison` now extends both exact followthrough endpoints with the
unchanged opposing-shooter approach and attack recipe. Fresh ordinary reproduction
rejects configuration, endpoint and record-count drift before continuation, and
leaves both caller sessions unchanged. The stationary and moved branches reach
65 and 66 accepted records respectively, at the same round-four player-A Movement
unit-selection boundary. Both final prefixes retain verified ordinary startup,
strict persistence and exact replay evidence in a separate export-only report.

The report compares actual semantic choices and movement paths across branches,
including six A Remain Stationary choices, five skipped Shooting phases, six
declined movement reaction windows, four B hit/wound Command Re-Roll declines,
one A armour-save Command Re-Roll decline and the same E model allocation. B
approaches in rounds one through three and attacks with the same rifle in round
three. Before/attack/final boundaries and the full accepted traces expose those
cooperation and timing controls; they do not constitute adversarial or alternative
timing policies.

E has identical positions and three surviving models with two wounds each in both
branches before and after the attack. The measured wound loss and matched outcome
differences are zero. This closes one bounded matched-response/horizon evidence
gap, without demonstrating screening, exposure or a useful E benefit. Alternative
timing/cooperation policies, useful candidate coverage and scenario costs remain
open. Historical followthrough and single-branch qualification definitions,
implementations and tests retain their meanings. The inherited synthetic fixture
exceptions, `scoped_gap`, null target, learning exclusion and incomplete Stage 2
status remain. See the [comparison interface](AI_POLICY_INTERFACE.md#matched-opposing-attack-comparison).

### Bounded E attack and no-follow-through control

A bounded operator experiment starts at the unchanged matched comparison's exact
65/66-record round-four player-A Movement endpoints. A stationary E attempt
reaches no shooting declaration with its equipped 18-inch drop carbine. That
negative opportunity is retained before the attack experiment; it is not an
attack loss or evidence that E can never attack.

The revised continuation is declared before resolving any E attack: all three E
models make the same six-inch negative-Y Normal Move with full straight-line
`PathWitness` paths and unchanged height/facing. S and the vehicle Remain
Stationary, and B declines the movement reaction. The follow-through arm uses E
model `:001`'s equipped drop carbine in round-four Normal shooting against B's
unit; the control completes A's Shooting phase without an attack after the same
movement. All Command Re-Rolls are declined; B allocates to the first living model
offered by the engine. The stopping boundary is round-four player-B Movement's
`select_movement_unit`, before B moves. Outcomes are E/B wounds, living models,
positions, actual attack events and the victory-point ledgers at that horizon.
The original public fixture seed is fixed, with no seed search or outcome filter.

Both E attacks are legal and complete. All four final prefixes pass ordinary
startup, strict persistence and exact replay at the declared horizon:

| Historical S branch | E follow-through records | Omission records | B wounds lost, attack / omission |
|---|---:|---:|---:|
| Stationary | 85 | 74 | 1 / 0 |
| Normal Move | 87 | 75 | 0 / 0 |

E retains three living models and six wounds in every arm; B retains five models,
with nine wounds in the stationary follow-through arm and ten in the other three.
All E models finish six inches in negative Y, with matched poses across the arms;
B's poses are unchanged. A remains at zero VP and B goes from three to seven VP
in every arm, so the attack-versus-omission VP difference is zero. Each attack arm
adds one completed attack sequence; omission adds none. Wound and living-model
differences include the moved branch's zero result and the stationary branch's
one B wound loss. The historical branches have different starting RNG states
despite the common configured seed. Their damage difference cannot be attributed
to S or described as screening benefit; each omission control starts from its
own unchanged matched endpoint.

This is an operator experiment outside the packaged runtime and admission APIs.
Its retained harness and raw reports remain separate from the historical
admissions. The [operator evidence contract](AI_POLICY_INTERFACE.md#bounded-e-attack-operator-evidence)
keeps startup, persistence, replay and visibility checks, explicit incomplete
results and the inherited fixture limits. Screening, adversarial timing and
cooperation, useful candidate coverage, scenario costs, held-out outcomes,
Stage 2 completion and learning remain unqualified. `scoped_gap`, a null reference
target and learning exclusion remain mandatory.

### Rule-grounded edge-column access contrast

A separate operator experiment, `stage2-edge-column-access-v4`, keeps
`canonical_deployment_config()` and its original seed unchanged. It changes only
the ordinary deployment proposals for S and B: five-model columns at X=1 inch,
with Y=45+1.8i for S and Y=3+1.8i for B, for i=0 through 4. E and the vehicle
retain their canonical placements. The eleven setup choices and four
redeploy/prebattle declines reach a common fifteen-record checkpoint. These
placements do not change or extend any historical canonical admission.

The screen arm moves S six inches in negative Y in each of A's first three
Movement phases; preservation leaves S stationary. E and the vehicle remain
stationary. B moves six inches in positive Y in rounds one and two. Both sides
skip Shooting, complete offered Charge phases without charging and decline
offered movement/Heroic Intervention reactions. All moves use full straight-line
`PathWitness` paths from observed poses, front models first in the direction of
travel, with unchanged height and facing. At round-three B Movement, independent
forks attempt the same six-inch and two-inch positive-Y paths. The main arms
instead attempt the same one-inch response and stop before A's subsequent
Movement reaction choice.

The final declaration's byte SHA-256 is
`784db3767e55766ddb1c0c280f8cdf27d91f508711b4cba1ab116e069ab36aec`,
pinned before the first access probe. Earlier attempts are retained: a rear-first
B witness was rejected for friendly endpoint overlap; explicit Charge and Heroic
Intervention requests stopped later harness assumptions before any access probe.
The final recipe reuses the strictly restored ordinary prefix. Source review,
before probing access, retained the originally intended two-inch response as a
probe and declared a one-inch matched response because this fixture uses a
two-inch Engagement Range. An operator assertion expecting a raw source ID in a
viewer capability field also stopped before a decline; correcting it changed no
geometry, seed, authoritative state or declared choice.

The retained source obligations are sequential model movement (03.01),
Engagement Range (03.04), and Normal Move start/end eligibility and distance
(09.05), with the same maintained-mirror provenance limitations as their source
ledgers. This is not a new official-source certification. The shared movement
validator owns every acceptance or typed rejection; a transit diagnostic alone
is not substituted for the retained Normal Move endpoint obligation.

The same six-inch and two-inch B witnesses are accepted in preservation and
rejected against the screen. The screen diagnostics are respectively
`enemy_engagement_range_transit_forbidden` and
`enemy_engagement_range_end_forbidden`. The six-inch endpoint would also
overlap/engage S; the two-inch endpoint has a computed 1.540157-inch opposing
base-edge gap, inside this fixture's two-inch Engagement Range. Thus the access
finding does not depend solely on a transit restriction.

Both one-inch main responses are accepted, reaching the declared round-three B
Movement reaction boundary after 58 screen-arm records and 52 preservation-arm
records. The same B witness ends at Y=16 through 23.2 inches in both arms; its
nearest opposing base-edge gap in the screen arm is 2.540157 inches. All six
complete histories pass ordinary-startup verification, strict persistence, exact
replay and both-viewer persistence equality, including the rejected attempts and
their fresh retry requests. Probes leave their original main checkpoints
unchanged. S and B each retain five models/ten wounds, E three/six, and the
vehicle one/twelve; neither arm loses material. Both VP ledgers remain zero.
Natural RNG-state hashes differ between arms and are retained without replacement;
no matched future-chance schedule or stochastic benefit is inferred. The final
operator execution took 779.33 seconds including repeated startup, restoration
and replay; this is not gameplay throughput or scenario-cost certification.

This qualifies one specific path-access question, not exhaustive route denial,
a useful sacrifice, E follow-through, tactical superiority or an outcome target.
That experiment leaves charges, intervention, detours, alternative timings/opponents
and held-out geometry unmeasured; the bounded response extension below adds one
detour and declaration-eligibility observations. Historical preservation, Normal Move,
followthrough, opposing attack and bounded E-attack evidence retain their
original meanings. The synthetic roster, provisional geometry, mixed mission/
layout, partial points and public seed limitations remain. Operator diagnostics
stay outside actor/scorer inputs, with `scoped_gap`, a null reference target and
no learning eligibility. Stage 2 remains open.

### Bounded opposing responses to the edge-column screen

`stage2-bounded-screen-responses-v1` preserves the edge-column setup, original canonical
configuration/seed and ordinary round-three B Movement origins. Before probing, it declares the
existing six-, two-and one-inch positive-Y controls, one rightward detour and one approach
toward S. The detour moves every B model four inches in positive X, then two inches in positive
Y; the approach moves every B model 1.4 inches in positive Y. All five models use complete
interpolated `PathWitness` legs, descending initial Y, unchanged height/facing and no more than
their native six-inch movement allowance. Each response uses an independent ordinary-session
fork and leaves its origin unchanged. The declaration-byte SHA-256 is
`6ed8aca07220e509948c5d0953d2d9cd06fa9689cbec2ece22ed5c3097ffb16c`.

| Identical B witness in each position | Screen | Preservation |
|---|---|---|
| Six inches forward, retained control | Transit Engagement Range rejection | Accepted |
| Two inches forward, retained control | Endpoint Engagement Range rejection | Accepted |
| One inch forward, retained control | Accepted | Accepted |
| Four inches right, then two forward | Accepted | Accepted |
| 1.4 inches toward S | Accepted | Accepted |

The detour reaches X=5, Y=17 through 24.2 inches; its nearest S base-edge gap is 3.622780 inches
in the screen position. It gains the same Y depth as the rejected two-inch direct path but does
not pass the entire S column. The straight approach reaches X=1, Y=16.4 through 23.6, leaving a
2.140157-inch gap. Both remain outside the retained two-inch Engagement Range; neither is an
engagement or charge move.

The one-inch control, detour and approach continue by declining A's movement reaction, skipping
B's Shooting and observing actual charge-declaration options. Charges and offered Heroic
Intervention windows are then declined. All six continuations stop at round-four A Movement's
`select_movement_unit`, after 62/54 records in screen/preservation. The shared charge owner
reports S within twelve inches in each screen continuation and B is actually offered as a
charging unit. E and the vehicle are out of declaration range. In preservation all three
opposing units are out of range and B is not offered a charge. This qualifies declaration
eligibility only: no Charge roll, target selection, charge-move witness, successful engagement
or Fight is tested.

The detour's turn-end objective observation is retained: B receives three VP after the detour in
both positions for the same new-objective turn-end Primary rule; A remains at zero. The one-inch
control and 1.4-inch approach leave both ledgers at zero in both positions. The paired screen-minus-preservation VP difference is zero for all three responses. These local observations do
not attribute an advantage to S or qualify a useful sacrifice. No model or wound is lost: S/B
retain five models/ten wounds each, E three/six and the vehicle one/twelve. B's response
witnesses and resulting poses match between screen/preservation for every accepted paired
response. Natural RNG hashes remain unmodified and differ between positions; no shared future-chance schedule or stochastic attribution is claimed.

All ten complete response histories retain ordinary-startup verification, strict persistence,
exact replay and both-viewer projection/event round trips, including the two rejected attempts
and their retry requests. An initial operator harness stopped after an accepted one-inch move
and reaction decline because it referenced a nonexistent lifecycle registry attribute. The
correction reads the engine's loaded charge-restriction registry; its failed attempt is retained
and the two already verified controls are reused. The declaration, engine, seed, geometry and
authoritative checkpoints were not changed to obtain a result.

Sequential movement (03.01), Engagement Range (03.04), Normal Move (09.05) and charge-declaration eligibility (11.02) use their retained maintained mirror source ledgers, with no new
official-App certification. Charge-move obligations (11.04) remain unqualified here. The
inherited synthetic roster, provisional geometry, mixed mission/layout, partial points and
public seed limitations remain. This is a finite response set, not exhaustive denial, a best
response or tactical benefit. Historical admissions retain their meanings; useful-reference
status remains `scoped_gap`, the reference target is null, learning is excluded and Stage 2 is
open.

### Bounded natural charge attempt against the edge-column screen

`stage2-bounded-screen-charge-v1` reproduces the unchanged configuration/seed and
ordinary 1.4-inch approach above. The screen arm reaches B's round-three
`select_charging_unit` after 60 records, with S at a 2.140157-inch base-edge gap.
The comparison forks this same checkpoint before choosing B versus completing
Charge. Preservation is a separate no-charge-eligibility control; it does not
invent a declaration when the engine offers none. Declaration-byte SHA-256 is
`61bdb6e681cf0a94e248c3ffd78865a8205ebc10c18dadf5e9bccb7b5848a5dc`.

The declaration fixes declines for optional reactions and rerolls. The ordinary
sequence selects B, rolls physical 2D6, declines the offered Command Re-roll,
selects S alone from the post-roll target request, then reaches the movement
proposal. The natural dice are 6 and 3, giving nine inches without modifiers or
rerolls. The saved 63-record checkpoint is an ordinary reachable post-roll,
selected-target state; it is not a completed Charge Move.

The bounded witness procedure starts with a full 1.640157-inch positive-Y path
for every B model, front to back, leaving a half-inch nearest gap if accepted.
It permits at most six pure native evaluations and replaces only the first
execution-ordered model path with a native preferred-distance or engagement
alternative when available. The first evaluation returns
`charge_reachability_unresolved`: the front model satisfies both endpoint goals,
but preferred-distance queries for the other four models remain unresolved.
An unresolved mandatory query is not an impossibility proof or an exemption.

The operator's second composition incorrectly used `PathWitness.model_ids()`,
the sorted inventory, instead of `model_paths`, the physical execution order.
Its `end_on_model_overlap` results and subsequent accepted optional no-move
history at 65 records are retained as harness diagnostics, not the declared
procedure's result. A corrected fork restores the same 63-record checkpoint,
reuses the completed first evaluation and counts the faulty second call against
the six-call ceiling. Its third evaluation preserves descending-Y order but
does not finish within the original experiment allowance. The diagnostic watchdog stops the process
at its reconstructed original deadline with checkpoint, query input and diagnostics retained.
WSL reset its uptime between processes; the continuing deadline is reconstructed
from the retained first exit receipt and wall time. This is diagnostic timing,
with polling/timestamp uncertainty, not a certified monotonic performance gate.

No corrected charge witness is submitted or accepted. The qualified endpoint
remains the 63-record pending proposal, with no engagement, displacement, Fights
First grant or Fight. The direct-decline branch and preservation control reach
round-four A Movement after 62 and 54 records. The pending charge and both
controls pass ordinary-startup verification, strict persistence, exact replay,
and both-viewer projection/event equality; private RNG seed data is absent from
those views and streams. No authoritative checkpoint or RNG state is patched.
All retain S/B at five models and ten wounds, E at three/six and the vehicle at
one/twelve. The unresolved charge and completed controls are different horizons,
so they do not supply a common-horizon tactical outcome label.

This qualifies roll/target ordering and a persistent pending-charge boundary,
plus the specific witness prerequisites above. It does not establish that a
legal charge is impossible, a best response, a useful screen, sacrifice value,
E benefit, full-game performance or learning eligibility. The retained 03.01,
03.04, 09.05, 11.02 and 11.04 source obligations keep their maintained-mirror
provenance limits; successful 11.04 execution in this experiment remains open.
The inherited synthetic roster, provisional geometry, mixed mission/layout,
partial points and public seed limitations remain. Historical admissions retain
their meanings; `scoped_gap`, null reference target, learning exclusion and open
Stage 2 status are unchanged.

### Charge reachability diagnosis and next optimization boundary

The retained #668 diagnostics reproduce the exact 63-record post-roll/selected-S
checkpoint and corrected third witness. Only model 004 changes using evaluation
one's native alternative; physical execution remains 005, 004, 003, 002, 001.
The saved checkpoint's canonical digest remains
`8b44eb8572d1d8cb433784a062fa22da95c36326b7a0f801cb422d83fbba9c7f`;
the corrected witness digest is
`1eae6ce43b769b61a2875092c0b3aea95fc9c0dedf867448301468af41ea42cc`.
Original completed evaluation one, faulty ordering evaluation two and the
original censored evaluation three retain their meanings and bytes. Their
overall experiment allowance never measured a single query's duration.

The operator-only `profile_charge.py` retained with the local diagnostics accepts
`--inputs`, `--output` and optional `--profile`; run it from the unchanged
repository with locked CPython 3.14.5 and `PYTHONPATH=src`. Inputs are the saved
checkpoint, corrected progress, both earlier candidate records and the pending
replay/result, copied from the retained archive. It reconstructs and compares the
exact witness, restores without patching authority, replays ordinarily, then
calls the native resolver once. A fresh supervisor monotonic clock covers the
whole observation and terminates its owned process group only beyond 1,800
seconds. Thirty-second progress/self-stack records and optional in-process
`cProfile` stay outside engine records and player observations. No elevated
inspection or failed #668 profiler retry occurs.

This single instrumented observation uses the unchanged runtime build, geometry,
seed, nine-inch budget and selected target. Imports take 5.306 seconds, strict
restore 43.770 seconds and separate replay 24.940 seconds. Restore itself also
verifies history; neither preparatory stage is witness-evaluation time. Replay
reproduces 63 decisions and 641 events. The native evaluation starts at elapsed
74.195 seconds. Its searched mandatory queries are individually delimited:

| Model / goal | Instrumented query seconds | Native result |
|---|---:|---|
| 001 preferred distance | 54.454 | `unresolved`, 20 explored nodes |
| 001 engagement | 153.476 | `reachable`, 25 explored nodes |
| 002 preferred distance | at least 260.511 observed | operator-censored; no answer |

After sufficient owner evidence, the operator stops the observation at 544.147
supervisor seconds. Exit 143, no timeout and clean process-group cleanup are
retained. This is an intentional early stop, not execution-limit exhaustion or a
completed witness result. The evaluation has 469.073 observed seconds; remaining
mandatory queries are unmeasured. Completed query answers cannot resolve the
whole witness. No movement is submitted. Saved input bytes remain unchanged;
post-interruption equality of the in-memory session was not measured.

The profile attributes 459.077 inclusive seconds to 24,881 `_validated_witness`
calls. `TerrainPathLegalityContext.validate` accounts for 345.274 inclusive
seconds across 12,227 calls, including 244.579 seconds in 1,733,059 terrain-volume
segment checks. Inclusive times overlap and must not be added. Navigation graph
construction takes only 0.095 seconds for three graphs, with 1,850/1,850/2,230
poses. Progress counters and CPU time continue increasing. Three distinct full
query keys start; two complete and enter the bounded cache with zero hits. This
is observed combinatorial edge/path validation and repeated terrain/sample work,
not evidence of repeated identical full queries or a stalled solver. The graph
owner revalidates complete growing prefixes for outgoing candidates; this code
path identifies repeated work but does not measure an exact duplicate-path rate.

The next focused optimization belongs to `geometry/movement_reachability.py`
and `geometry/pathing.py`, especially terrain validation of search paths. Assess
prepared immutable terrain/footprint data and conservative candidate pruning or
prefix reuse against these same inputs. Preserve full path, physical order,
body/terrain/support/coherency/endpoint obligations, bounded caches and typed
unresolved results; require matched base/head work counts, semantic equivalence,
cache isolation and the existing delivery gates. No runtime fix is established
by this profile, and no budget increase or smaller search replaces legality.

The shared terrain owner now prepares feature volumes once per validation and
extracts sampled model footprints into `geometry/terrain_path_preparation.py`.
Footprints and their actual geometry bounds are prepared lazily once per sample;
strictly separated bounds avoid an intersection call, while touching bounds still
run the original predicate. The object lives only for that complete validation.
Growing prefixes, physical execution order, dense-floor/body/climbing/support and
mandatory endpoint checks, the 128-node search ceiling and full-query cache keys
remain unchanged. New differential, boundary, work-count and context-isolation
controls compare complete results with direct intersections.

On the same provisional Threadripper host and locked CPython 3.14.5, the frozen
first query pair from the unchanged checkpoint/corrected witness has three serial
samples per arm, without coverage, profiling or competing test workers. Only the
geometry/reachability caches named by the retained operator harness are cleared
before each sample; imports, restore and replay are outside query timing.

| Query | Base seconds | Prepared seconds | Base / prepared median | Base / prepared mean |
|---|---|---|---|---|
| 001 preferred | 40.911 / 19.203 / 19.230 | 32.730 / 11.877 / 11.862 | 19.230 / 11.877 | 26.448 / 18.823 |
| 001 engagement | 76.650 / 67.122 / 67.109 | 45.339 / 36.104 / 35.836 | 67.122 / 36.104 | 70.294 / 39.093 |

All preferred results remain unresolved at 20 explored nodes. All engagement
results remain reachable at 25 nodes with the exact same complete witness, which
is revalidated outside timing. Every sample, including the higher first samples,
is retained. Exact saved-checkpoint restoration, ordinary replay of 63 decisions
and 641 events, original physical witness order and post-query checkpoint equality
also hold in both arms. No movement is submitted. These finite component results
leave the remaining mandatory queries, a completed legal charge, tactical benefit,
Stage 2 admission and complete-game throughput unqualified. The task-retained
`measure_saved_queries.py` and `benchmark_pair.py` reproduce these distinct timing
and restore/replay boundaries; the original instrumented profile remains history.

The earlier one-process profile remains instrumented history; the separate
three-sample comparison qualifies only its two measured component improvements.
The legal Charge Move, common horizon and Stage 2 useful-reference qualification
remain open; `scoped_gap`, null target, learning exclusion and
source/roster/provisional geometry/mission/points/public-seed limits persist.
Preserve the original local archives without deleting or uploading them.

### Complete corrected charge-witness evaluation on optimized main

One fresh serial evaluation at main `7a52cc96b156a3a168625a6ad2d9da84af4e47aa`
uses the exact retained 63-record checkpoint and reconstructed descending-Y
005→001 witness, changing only model 004's path to evaluation one's native
alternative. Archive/member hashes authenticate the unchanged inputs. Strict
restore takes 43.448 seconds; separate ordinary replay takes 24.923 seconds and
reproduces all 63 decisions and 641 events. The host is the same provisional
Threadripper 3970X with locked CPython 3.14.5 under WSL2.

The complete resolver returns in 556.705 seconds. Its fresh monotonic supervisor
observes 633.069 seconds for the primary worker, including imports, restore,
replay, evaluation, its witness check and reporting, with exit zero, no timeout
and no remaining child process. The original 1,800-second experiment ceiling is not a
per-query allowance. No coverage, profiler or competing test workers run during
the primary measurement. Named geometry/reachability caches are cleared once at
the evaluation boundary and retain their ordinary behavior between queries.
Endpoint evidence uses canonical model-ID order; the physical witness retains
005→001 execution order throughout.

| Model | Preferred-distance query | Engagement query |
|---|---|---|
| 001 | unresolved; 19.133 s; 20 nodes | reachable; 39.755 s; 25 nodes |
| 002 | unresolved; 73.104 s; 44 nodes | unresolved; 124.709 s; 48 nodes |
| 003 | unresolved; 86.408 s; 52 nodes | unresolved; 134.263 s; 57 nodes |
| 004 | unresolved; 78.874 s; 52 nodes | satisfied; no search |
| 005 | satisfied; no search | satisfied; no search |

All ten per-model obligations have evidence: seven mandatory searches return and
three endpoints already satisfy their obligations. Search time totals 556.246
seconds; measured query bookkeeping adds 0.028 seconds inside the resolver wall
time. Other resolver work and bookkeeping together account for 0.459 seconds.
The seven full-query keys are distinct, with seven misses and zero hits; the
128-node ceiling and all query/endpoint obligations are unchanged. This is one
observation, with no latency distribution or matched speedup claim.

Completion does **not** qualify a legal charge. The resolver returns
`is_valid=false` and `charge_reachability_unresolved`; six searched obligations
remain unresolved. Model 001's reachable alternative is evidence that its supplied
endpoint has an unmet obligation, not a replacement whole-unit charge witness.
Both full-path and terrain checks and coherency pass for the supplied candidate,
but do not override mandatory endpoint checks. Exact live checkpoint equality
holds afterward at 63 records, and no movement is submitted. The returned
alternative's complete path and goal are revalidated outside primary timing;
separate exact-context postflight also checks its full endpoint obligations.

Model 003 engagement is the slowest individual query, followed by model 002
engagement; together they consume 46.5% of resolver wall time. A separate cold-cache
cProfile diagnostic of that exact model-003 query takes 307.836 seconds, preserving
the unresolved result and 57 nodes. The 134.263-second primary observation and this
profile have different cache/instrumentation boundaries: their difference is not
an isolated estimate of profiler overhead, and their samples are not pooled.
Restoration, revalidation and profiling all finish within the original experiment
allowance, at a conservative 1,202.059 seconds from its parent process start.
Two auxiliary postflight attempts fail before profiling: the first compares a
sorted inventory with physical order, and the second compares native tuples with
JSON arrays. Both failed receipts remain failed. The corrected postflight checks
physical `model_paths`, matches all seven exact query hashes and the JSON-normalized
complete resolution, revalidates the alternative's full path/terrain/endpoint
context, and confirms checkpoint equality. It uses recorded search outcomes for
context reconstruction, not another complete timing run.

The profile attributes 301.789 inclusive seconds to 23,248 `_validated_witness`
calls. Of those, 13,108 terrain validations consume 198.344 inclusive seconds;
23,248 ordinary path validations consume 98.108. There are 1,729,628
`footprint_for_terrain` calls (77.223 inclusive seconds) and 1,968,616
`_append_terrain_volume_segment` calls (100.715 inclusive seconds). These inclusive
times overlap and describe the profiled query only. They show substantial fixed
terrain geometry work remaining inside repeated complete-prefix validation,
after the earlier validation-local preparation improvement.

The next bounded experiment should assess query-scoped preparation/reuse of
immutable terrain feature/volume geometry across those validations in the shared
geometry owner. Retain full growing prefixes, physical model order, all endpoint
checks, exact context/cache identity and isolation, the unchanged hard query and
search ceiling, and differential semantic/work evidence. This slice changes no
runtime algorithm and makes no predicted speedup claim. The earlier censored
evaluations and profile retain their original outcomes; they are not replaced by this completion.
Legal charge, tactical benefit, common horizon, Stage 2 and full-game throughput
remain unqualified. No geometry, seed, search budget, endpoint obligation, runtime
or decision contract changes in this measurement slice.

### Immutable terrain geometry reuse

The shared geometry owners now retain only immutable leaf products in three
bounded 4,096-entry LRU caches. Terrain footprints use exact, unrounded horizontal
position, width, depth and rotation; IDs, elevation and height do not affect that
horizontal product. Wall/floor volumes use the complete frozen part definition
and validated feature owner ID, preserving volume type and physical ordering.
Public validation still executes on hits. Changed geometry or owner identity
selects a different key; changed models, paths, traversal permissions, support,
coherency and endpoint obligations are evaluated normally on every call. No
mutable context, legality answer or complete-prefix result is retained.

One fresh matched complete evaluation per arm uses actual base
`9b4b84ba98ce2939fdbb9517bd9b2eff60bbfca2`, the same saved checkpoint/corrected
witness and locked CPython 3.14.5 on the provisional Threadripper/WSL2 host.
The original driver is unchanged; the head launcher also clears the three new
caches at its original evaluation boundary. No profiler, coverage or competing
test workers run during timing. Resolver time is 554.560 seconds at base and
331.298 seconds with reuse, a 40.3% reduction in this single paired
observation. Restore, separate replay and returned-witness checks remain outside
that boundary. No completed valid timing run is repeated to confirm a limit.

| Saved query | Base seconds | Reuse seconds | Identical status / explored nodes |
|---|---|---|---|
| 001 preferred | 19.310 | 15.135 | unresolved; 20 |
| 001 engagement | 39.877 | 23.689 | reachable; 25 |
| 002 preferred | 73.177 | 43.845 | unresolved; 44 |
| 002 engagement | 123.945 | 70.270 | unresolved; 48 |
| 003 preferred | 85.737 | 51.795 | unresolved; 52 |
| 003 engagement | 134.028 | 76.063 | unresolved; 57 |
| 004 preferred | 78.030 | 50.028 | unresolved; 52 |

All seven exact query hashes, complete outcomes and returned witness match both
the fresh base and retained #671 results. The complete resolution, physical order,
candidate path/terrain/coherency checks and all ten endpoint obligations also
match. Ordinary replay reproduces 63 decisions/641 events, the live checkpoint
is unchanged and the reachable alternative passes full path/terrain/endpoint
postflight in its original context. Six searches remain unresolved; the resolver
still returns `charge_reachability_unresolved`. No move is submitted and no legal
charge, tactical benefit, Stage 2 completion or full-game throughput is qualified.
This is one observation per arm, not a latency distribution. Existing source,
geometry, mission, roster, points and public-seed limitations remain.

Four additional controls cover exact key isolation and changed immutable inputs,
validation on hits, bounded eviction and physical ordering; complete-result
differentials also execute the uncached product implementations. The current
behavioral inventory contains 6,300 cases, including eighteen preparation/cache
controls. Fresh actual-base visibility, movement, setup and reconstruction
comparisons retain every prescribed case/sample and historical outcomes.

### Native round-four candidate and response recipe

The separate [native operator recipe](AI_POLICY_INTERFACE.md#native-round-four-decision-point-and-paired-response)
keeps both legal 2,000-point v995 armies and their real weapons. Ordinary approach
moves and explicit mandatory abilities reach a pre-S-action round-four checkpoint;
the first three rejected routes remain in its history. A fourth rejected S path
is retained separately. Preservation and the candidate called screen use separate
forks, with the same B4 Normal Move response and a stop before B4 charge selection.
The actual target-eligibility and independent E range/visibility audits preserve
charge-path, attack and later E-activation gaps. The earlier round-five approach
remains diagnostic evidence because it leaves no later ordinary A Shooting turn.

Common and both endpoints pass exact persistence/replay. Independent E visibility
remains unresolved. These fixed operator helpers do not alter the six-case native serial CI workload, its dependencies,
coverage inventory, budgets or planning evidence. A feasible S move and a B target
option do not establish useful screening, delayed benefit, Stage 2 completion or
learning admission; the scoped gap, null reference target and learning exclusion
remain in force.

The [bounded LOS diagnosis](AI_POLICY_INTERFACE.md#bounded-native-los-diagnosis)
separates checkpoint restoration from the two unchanged E-to-B queries and retains
their original 300-second unresolved receipts. The Boolean engine query requests
a complete visibility witness; its shared scalar owner reaches full-visibility
classification before returning. No missing proof certificate was established to
justify an optimization in this slice. A Boolean-only result would require a
separately designed partial-evidence and cache contract across scalar, composite
and battlefield-clipped geometry, preserving terrain/body occlusion, MONSTER
rules and provisional-height qualifications. The subsequent
[exact Boolean path](AI_POLICY_INTERFACE.md#exact-boolean-only-native-los) now
implements that boundary with separate immutable any-part evidence and bounded
caches, retaining full classification for shooting, cover and detection callers.
The unchanged native queries each return `True` in one fresh serial observation
(1.9644/1.9546 seconds), with restoration measured separately (67.5016/67.5558
seconds). Both lifecycle payloads remain exact. Original unresolved receipts
retain their historical meaning; no cover, shooting, screening benefit, combat
or learning qualification follows from these Boolean answers.

### Bounded A3 preservation and B3 response

The synthetic edge-column fixture shares 45 accepted decisions and 481 events
through A's round-three S movement-action request, historical
`decision-request-000046`. Previous turns, including B2's Charge decline, are
fixed by the admitted history. At this request Preserve selects Remain
Stationary and Spend selects Normal Move with the archived six-inch negative-Y
witness. B then takes the same 1.4-inch positive-Y approach. From each resulting
position, the response either completes Charge or selects B, keeps the natural
roll and attempts the independently frozen charge path if S is offered as a
target. This continuation measures the late B3 window from one shared origin.
A positive early B2 arm and an early-to-late preference reversal remain open.

All arms stop at A's first round-four Shooting unit selection after E has been
consumed. E moves six inches negative Y in every arm and either commits all
three eligible carbines against B or submits the empty declaration from the same
offer. Engaged S uses the archived Desperate Escape path to open E's shot in
the charged Spend history. Unengaged S remains stationary. S's A3 choices,
S's Spend path, the four E movement witnesses and the four pairs of E
declarations account for 15 core branch occurrences. All 15 matched and were
accepted. The six distinct reference contents cover S's Hold and Normal Move
selections, the S Spend witness, the shared E movement witness, and E's focused
volley and empty declaration. The reproducer independently derives each
expected shooting candidate ID from the frozen policy ID, E's unit ID and the
reference declaration rows. It checks the rows and ID against the generated
candidate and records a separate declaration digest. It also records native
acceptance, missing choices and unissued windows. The separately published
+0.75-inch board accepted zero of eight native Retreat probes and remains
outside this denominator.

| S choice | B3 response | A / B VP after E omit or shoot | S models / wounds | B wounds, omit / shoot |
|---|---|---:|---:|---:|
| Preserve | Attempt Charge | 0 / 0 | 5 / 10 | 10 / 10 |
| Spend | Attempt Charge | 0 / 3 | 4 / 8 | 10 / 9 |
| Preserve | Complete Charge | 0 / 0 | 5 / 10 | 10 / 9 |
| Spend | Complete Charge | 0 / 0 | 5 / 10 | 10 / 9 |

B naturally rolls 7 in Preserve and the engine records no reachable target
and no Charge Move. B rolls 11 in Spend, accepts the frozen charge witness and
earns 3 VP for expansion-02. A's Desperate Escape then costs S one model. The
separate E omission controls show where E's volley changes B's wounds. The VP
difference is already present at A4 Movement and persists through the common
horizon. Both branches use the same original seed. Their different natural
rolls limit inference to this exact native continuation and response policy.
The local VP ledger is the payoff. Terminal utility, learning labels and
win-probability estimates remain outside this experiment.

Run the standalone development command from the repository root with sealed
`anchor-checkpoint.json` and `retreat-checkpoint.json` from the ordered
Hold/Retreat archive. The command checks archive SHA-256 and content IDs,
rebuilds the exact common prefix from ordinary setup, and writes native action
and timing ledgers, checkpoints, both actor views and event streams, exact
restore and replay proofs, and the core reference inventory.

```sh
uv run --no-sync python -B -m scripts.stage2_preservation_timing \
  --anchor <archive>/anchor-checkpoint.json \
  --retreat <archive>/retreat-checkpoint.json \
  --output <fresh-receipt-directory>
```

### Bounded B2 versus B3 Charge timing

The [frozen one-seed protocol](stage2/b2-b3-charge-timing-protocol.md)
starts all policies at the exact B2 Charge selection, after 43 accepted
decisions and 423 events. B could declare or complete Charge. The latter
reproduced the 45-decision, 481-event A3 origin from #733. A chooses
Preserve or Spend at the same A3 Movement window. B either attempts B2
and declines B3, declines B2 and attempts B3, or declines both. Each arm
uses the archived B3 approach and the same A4 E move. Shoot and omit fork
the identical E offer in each arm.

B2's nearest S base-edge gap was 9.540157 inches. B naturally rolled
(6 + 4 = 10), kept the roll and received the singleton S target and
ordinary Charge Move request. The bounded actor-visible ground-charge
search produced no certified witness. The protocol submitted the native
Charge Move omission and retained the actual post-roll frontier. This
leaves a landed B2 charge and its possible A3 options unmeasured. B2
consumed two RNG draws before A3. The B2-decline branches consumed zero.

B's +1.4-inch B3 approach ended on X=1 at Y=16.4 through 23.6 inches.
S's first model stood at Y=33 in Preserve and Y=27 in Spend. The approach
resulted in an 8.140157-inch S gap in Preserve
and a 2.140157-inch gap in Spend. The delayed Preserve roll was 3 + 4 and
the engine issued no Charge Move. The delayed Spend roll was 6 + 5 and the
archived witness passed. B held expansion-02 at OC 2 and scored 3 VP
before A4. S later lost one model on Desperate Escape. E's three carbines
had the same legal declaration rows in all six offers. E retained three
models and six wounds in every continuation. B retained five models.

| B policy | A3 S | A / B VP after E omit or shoot | S models / wounds | B wounds, omit / shoot |
|---|---|---:|---:|---:|
| B2 attempt, B3 decline | Preserve | 0 / 0 | 5 / 10 | 10 / 9 |
| B2 attempt, B3 decline | Spend | 0 / 0 | 5 / 10 | 10 / 9 |
| B2 decline, B3 attempt | Preserve | 0 / 0 | 5 / 10 | 10 / 10 |
| B2 decline, B3 attempt | Spend | 0 / 3 | 4 / 8 | 10 / 9 |
| Both decline | Preserve | 0 / 0 | 5 / 10 | 10 / 9 |
| Both decline | Spend | 0 / 0 | 5 / 10 | 10 / 9 |

Preserve and Spend tied on VP under the observed B2 attempt and omission.
Preserve led by three local VP under the delayed policy. E caused no VP
change within any same-offer pair. The geometry, natural charge budgets,
and realized response differ across windows. The experiment supports a
bounded candidate gap at B2 and the table's exact policy outcomes. A
preference reversal from isolated timing remains unresolved.

The standalone operator authenticates the same two archive inputs
specified for the #733 reproducer and writes the native action and timing
ledgers, checkpoints, both views and visible event streams, redaction
checks, reference matches and replay proofs.

```sh
uv run --no-sync python -B -m scripts.stage2_charge_timing \
  --anchor <archive>/anchor-checkpoint.json \
  --retreat <archive>/retreat-checkpoint.json \
  --output <fresh-receipt-directory>
```

The native ledger records 29 accepted matches across the 29 declared
candidate occurrences, representing eight distinct reference contents. The
sealed logs retain actual E declarations and accepted full movement paths.
The engine reached all 12 comparable horizons in 715.7 serial seconds.
All four new early endpoints and the four prefix frontiers passed fresh
strict JSON restore and independent exact replay. Five of the eight
delayed and double-decline endpoints also passed both fresh checks. All
eight matched their #733 exact checkpoint, two-player view and visible
event receipts byte for byte, including the three controls whose fresh
verification was interrupted by the 1,800-second cap. The 34 captured
two-player view and event files omit private seed data. The actor context
checks rejected binding from the non-acting player's view.

The outer watchdog interrupted the final summary write. Accepted candidate
matches, outcome measurements and exact proofs were recovered from the
sealed action, timing, checkpoint and replay files. The B2 bounded search
stop subtype and per-candidate dispositions were unavailable in those files.
The operator now writes progress before replay and after each finished proof.
This changes receipt persistence only. The corrected pre-run boundary check
uses the native request ID while recording the opaque viewer token separately.
The diagnostic stopped before any timing policy ran.

Median wall measurements were 16.7 ms for full Normal Move witness
generation (nine calls), 3.1 ms for E declaration generation (12 calls),
43.8 s for strict restore (14 completed calls), and 28.9 s for independent
ordinary replay (13 completed calls). Median authoritative submission time
was 278 ms for finite and 443 ms for parameterized actions. The logs retain
wall and CPU time by component. These observations cover this bounded
operator workload.

The archive verifier is a separate read-only command. It checks every raw
file against the pinned B2/B3 inventory, authenticates the original #733
run manifest and the #733 review-correction manifest, and checks the
retained strict and ordinary replay proofs against the checkpoint and
view hashes of all eight inherited controls. It emits the recovered
summary only after its bytes match the pinned SHA-256. It exercises no
fresh game, RNG, restore or replay.

```sh
raw="$HOME/Warhammer_40k_AI_worktrees/stage2-b2-b3-timing-20261124-task9/evidence/run-02"
pr733="$HOME/Warhammer_40k_AI_recovery/pr733-closeout-d9185cf5"
retreat="$HOME/stage2-ordered-hold-retreat.67k3Jp/retreat-checkpoint.json"
timeout --signal=TERM --kill-after=3 180 uv run --no-sync python -B \
  -m scripts.verify_stage2_charge_timing_receipts \
  --raw "$raw" --pr733 "$pr733" --retreat "$retreat" > verified-summary.json
sha256sum "$raw/SHA256SUMS" verified-summary.json
```

The raw inventory SHA-256 is
`c90f850529aadc9c03cd57edd1cb916c85955de6301752e3061a8707e7381b83`
and the verified summary SHA-256 is
`1a8df3da22c3139fa687e04ddc296a040298a44f8cdbfdfca936fa46ae9a771d`.
The negative check uses a disposable copy of the inventory and changes
one byte of `actions.jsonl` while leaving its manifest untouched. The
command must fail with exit status 2 and emit no summary.

The revised fresh runner applies one 120-second wall-time deadline to
B2's candidate generation and native validation. The recorded B2
preparation took 0.320 seconds. If a landed B2 Charge presents a Fight
offer that cannot bind to the frozen B3 reference, the runner saves a
typed unmatchable frontier describing the archive and issued rounds.
The archived Fight rows 67 and 68 carry round 3. A new B2 Fight choice
would require a separately declared reference. Watchdog expiry and other
operational blockers propagate through their existing failure path.

The focused operator checks run with
`uv run --no-sync python -B -m pytest -q scripts/tests/test_stage2_charge_timing.py`.

The separately archived +0.75-inch Retreat case accepted zero of eight
native probes. Its coverage is outside the timing matrix. The local VP
comparison leaves useful-reference status at `scoped_gap`, with a null
reference target and learning excluded.

### B3 post-roll finite choice: take targets or decline

This is one finite comparison at Player B's `select_charge_targets`
request `decision-request-000063`, after the natural 6 + 5 roll. It starts
from the archived #735 delayed/Spend B3 prefix, restored on
`ab3a4ac03854964649f74efe5b8cebd528d3e25a`. The shared fork has
62 decisions, 637 events and two draws. The finite generator returned both
engine-issued options; both were natively accepted and neither was invalid.
Taking `charge-targets:0000` reproduced the exact Charge Move anchor. The
next request, `decision-request-000064`, accepted generated witness 1 through
the ordinary viewer submission, then completed the fixed active Fight
response. Declining `decline_charge_targets` submitted no Charge Move; A
declined the one offered Heroic Intervention and no Fight activation ran.

Both continuations stop at the first A4 Movement unit selection after B3
turn-end scoring. The native `unstoppable-force-new-objective-turn-end`
transaction awards B 3 VP for controlling expansion objective 02 on the
take arm. The decline arm leaves that objective uncontrolled and records no
VP transaction. Player A scores 0 in both.

| Continuation | A / B VP | Decisions / events / RNG draws | Objective 02 |
| --- | ---: | ---: | --- |
| Take targets, generated Charge 1, active Fight response | 0 / 3 | 70 / 754 / 2 | B, with 2 OC |
| Decline targets (legal finite control) | 0 / 0 | 64 / 698 / 2 | Uncontrolled |
| Authored clear landed Charge (offline reference only) | 0 / 0 | 70 / 754 / 2 | Uncontrolled |

The [frozen receipt](stage2/b3-post-roll-finite-receipt.json) pins the shared
fork and actor-view hash, option and candidate identities, the take anchor,
and each endpoint's persistence, event and RNG hashes. Strict JSON restore
and independent ordinary replay reproduced both finite arms and the separate
authored reference, including both player views and visible event streams.
The authored clear path is a legal landed Charge, not the finite decline and
not a second generated landed alternative.

The retained finite-control run measured 3.5 ms for finite generation,
124 ms for the decline submission, and 46.1 s for strict restoration of the
archived origin (one wall sample each; decline submit excludes the follow-up).
Parameterized Charge generation stopped at 32 raw witnesses after 16,101
geometry work units. In the active-response campaign, 32 Charge Moves
were accepted; 23 reached 3 VP and nine had an unmatched response offer.
The separate stationary-response control had six accepted Charge Moves,
one scoring 3 VP and five unmatched. No generated landed 0-VP arm qualified.
Unmatched offers are not scored losses. These counts and component costs are
for this bounded fixture, not full-game budgets or evidence of an optimization.

Verify the retained bytes and compare the native ledgers to the pinned summary
with the read-only operator command:

```sh
uv run --no-sync python -B -m scripts.verify_stage2_b3_post_roll_receipts \
  --receipts <source-workstream-receipt-root>
```

The root contains the three evidence directories identified in the receipt's
raw file inventory. It is an external archive; the large checkpoints and
player views are not checked in. The verifier emits the frozen summary only
on a complete match. It authenticates retained restore and replay outputs;
it does not execute a new restore or replay. The evidence qualifies only this
post-roll choice and declared continuation. It does not choose a live action,
make the authored path available as a policy, admit training labels, or
complete the Stage 2 exit.

### B3 objective preservation: the separate natural 5 + 5 fork

The [preservation receipt](stage2/b3-objective-preservation-receipt.json)
records an exact-build rerun on the landed #749 commit. This is not a repeat
of the positive 6 + 5 case above. At B's `decision-request-000061` the fork
matches the frozen checkpoint and both player projections byte for byte:
60 decisions, 624 events, and two natural draws for a 10-inch budget. B004
contributes 2 OC to Expansion Objective 2 before the choice.

The landed generator produced four raw paths with 8,039 geometry work units.
The first rigid path received a native endpoint rejection; the mixed retry
passed and landed through the ordinary viewer route. Two other raw paths
were not probed; no probe timed out. The accepted generated path was not the
historical authored `east-245` reference. The decline arm selects the other
issued finite option and submits no Charge Move.

A declines the issued Heroic Intervention in both arms. Where Fight is
issued, each side takes its sole activation and keeps Fight movement
stationary. Both arms stop at the first A4 Movement unit-selection request,
after native B3 turn-end scoring and before any A4 action.

| Finite continuation | A / B VP | Decisions / events / draws | Expansion Objective 2 |
| --- | ---: | ---: | --- |
| Take targets, newly generated landed Charge | 0 / 0 | 69 / 747 / 2 | Uncontrolled |
| Decline targets | 0 / 3 | 62 / 685 / 2 | B004, 2 OC |

Declining preserves the same `unstoppable-force-new-objective-turn-end`
award observed on the reviewed build. Both arms pass strict JSON round-trip
and independent ordinary replay, with exact RNG, native decisions/events, and
both player views and visible event streams at the seal. Candidate and
endpoint identities match the earlier reviewed observations; the timing
samples are from this rerun, not a throughput or speedup claim.

Verify the pinned external archive without executing gameplay:

```sh
uv run --no-sync python -B -m scripts.verify_stage2_b3_post_roll_receipts \
  --preservation --receipts <exact-merged-native-archive>
```

The receipt separately identifies the reviewed historical authored witness,
the generated proposal, and the native replay outputs. It qualifies only
this frozen fork and response, not the general value of declining a Charge,
a held-out opponent, timing or E cooperation, useful candidate coverage, a
production ranking choice, or training eligibility. Stage 2 remains open.

### Landed B2 charge and A3 action availability

The sealed #735 B2 offer at `decision-request-000047` restored from the same
43-decision, 423-event common prefix. The 10-inch natural roll (6 + 4) was
issued against a 9.540157-inch gap. Four of the five movers were beyond the
old generator's per-model one-inch landing cutoff even with their full move.
The base generator returned zero proposals with a completed search. A
single 9.5-inch straight translation landed through the ordinary native
submission and left two models engaged. The bounded five-model generator
now tries that kind of formation only when a lower bound excludes an all-close
formation. The normal grid, one-candidate alternate route, and native
validation share the existing work and submission limits.

The ordinary B2 Fight continuation reached `decision-request-000055` at
54 decisions and 553 events. S could Remain Stationary or Fall Back by
Ordered Retreat or Desperate Escape. Engagement removed Normal Move, which
the original Spend branch requires. Strict restore and independent replay
reproduced both the landed and A3 frontiers, with two natural draws in both.
The bounded early-charge investigation closes with a typed
`a3_choice_unmatchable` result. The selected fixture cannot supply a matched
Hold/Spend scoring counterfactual for a landed early charge. Existing delayed
controls retain their recorded scope. Stage 2 useful-reference qualification
stays at `scoped_gap`, with a null reference target and learning excluded.

### Bounded B3/A4 action capability on the #761 build

The bounded evidence now includes a fresh rerun at
`3f69eee636f758344a68cedf02cd9a36f62a85b5` (tree
`f98cf1c47fcded6e33be79e4a63e0ba3f6c687d3`). The operator receipt has
SHA-256 `16edaba30b489a95c2606b701d46389ee6d56a871ef6abcadd926ca0440f2d16` and its local raw inventory has SHA-256
`d1c31dab757199240b435a369b6355cca871456e9405c31306d0b398fedea626`. Ten endpoints passed strict JSON restore, both restored
player views and visible event streams, and an independent full replay
with the same event log. The operator kept raw checkpoints and proof
payloads locally.

The pull request description carries the standalone Linux reproducer
with its public synthetic action recipe and exact expected hashes for
all ten endpoints. Save the fenced Python block as
`reproduce_stage3.py` and verify its SHA-256
`d8231fef1d99286f29ff3410ef46147735a14ad77569434dea1b1b887a8777df`. It reconstructs the ordinary prefixes and runs the
actor-owned continuations without any operator-local inputs.

The smallest admitted ordinary setup remains
[`canonical-deployment-v1`](AI_POLICY_INTERFACE.md#frozen-canonical-deployment-admission):
11 accepted submissions before redeploy. The battle run starts ordinarily
with the separately pinned synthetic edge-column configuration
`872634336fca36e03d30d3d4593ee7f857d3398a109c118037d46982e78f53c5`,
using the retained delayed/Spend and delayed/Preserve decisions from #735.
Its synthetic roster and partial points, legacy model volumes, July
mission/scoring and October Layout 3 geometry remain part of the
fixture. The constructed [Normal Move comparison](stage2/normal-move-candidates.md)
and the [provisional Cavalcade full game](performance/PERFORMANCE_POLICY.md#cavalcade-setup-to-terminal-workload)
retain their separate evidence scopes.

At B3 `decision-request-000063`, the reconstructed fork matched the
62-decision, 637-event, two-draw anchor of the
[#747 comparison](stage2/b3-post-roll-finite-receipt.json). The acting
player's finite set again contains taking S and declining. The native
take arm accepts the retained generated Charge witness and its fixed
Fight response. B controls Expansion Objective 2 with 2 OC and scores
3 VP. Declining reaches A4 Movement with the objective uncontrolled and
B at 0 VP. Both endpoint checkpoint payloads and both player projections match
the retained #747 evidence exactly. The Heroic Intervention decline supplies a
decline control. The natural 5 + 5 comparison remains a separate result.

The A4 casualty fork instead follows the retained #735 delayed/Spend
Charge path. After submitting the Desperate Escape path, Player A receives
`select_mortal_wound_model` at `decision-request-000074`. The one saved
decision contains 73 accepted records, 779 events and seven draws, with
checkpoint ID `da468f97539e215838b2d7ff204250a5462ddbd21d2398051ded39c6b216666b`.
Its five finite candidates are the five living models in S. Each was
submitted through the player facade on a separate fork of the same
strictly restored state. Each native destruction event identifies the
selected model. A wrong-viewer submission was rejected with the
checkpoint unchanged. The player views and event streams exclude the
private seed and persistence RNG state. The observer could not bind
the acting player's action.

All five chosen casualties leave four coherent S survivors with eight
wounds. Each continuation uses the same subsequent Movement choices and
the same three-carbine declaration into B. The visible targeting detail
and realized attack sequence vary, while the legal target unit and
declared weapons are identical. All reach A4's first post-E Shooting
unit selection with E at six wounds, B at five surviving models,
7 CP each and A/B VP of 0/3.

| S model removed | Native Desperate Escape Battle-shock | Expansion Objective 2 at A4 Movement end | B wounds after E volley | Decisions / events / draws |
| --- | --- | --- | ---: | --- |
| 001 | 2 + 3, fail | B controls, 2 OC | 9 | 106 / 975 / 27 |
| 002 | 2 + 4, pass | Contested, 2 OC each | 9 | 105 / 974 / 27 |
| 003 | 2 + 1, fail | B controls, 2 OC | 10 | 105 / 969 / 25 |
| 004 | 4 + 2, pass | Contested, 2 OC each | 9 | 102 / 957 / 24 |
| 005 | 1 + 1, fail | B controls, 2 OC | 10 | 111 / 996 / 29 |

S model 001 is the only S contributor on that objective when it
survives. It supplies 2 OC if S passes and 0 when S is Battle-shocked.
The branches retain their natural draws from the shared seed. The
realized Battle-shock, control and damage differences do not establish
an expected payoff or a preferred casualty policy.

The matched #735 E controls also reproduce their original checkpoints
and both viewer/event projections. After removing 001, E shoot versus
omit leaves B at 9 versus 10 wounds. In the Preserve pair both leave B
at 10. A/B VP stays 0/3 in Spend and 0/0 in Preserve. Preserve never
issues the A4 casualty choice. The selected traces stop before later
scoring. Optional reactions are covered only where the recorded action
is exercised, and E and the B3 take offer each have one target unit.
The historical Cavalcade screen arm measured two targets within
declaration range and continued only one.

This accounts for the five issued A4 casualty alternatives in the
selected workload. The finite candidate and ordinary submission owners
already cover this occurrence. These branches do not qualify an
Ordered Retreat comparison, an alternate target policy, a generic CP
policy, learning eligibility or the broader Stage 3 exit. The Stage 2
useful-reference status is still `scoped_gap`.

## 6. First delayed-tradeoff experiment

**Status: proposed, not an existing certified benchmark.** Start from the earliest suitable canonical Core fixture/checkpoint. References: `tests/replay/test_phase18b_replay_runner.py`, `tests/shared/category_migration/primary_boundary_scoring_builders.py`, `tests/shared/category_migration/phase11f_game_end_scoring.py`, and `tests/support/selected_target_charge_fixtures.py`. Use real domain objects and normal engine decisions; do not import test modules into runtime or present a synthetic state alteration as an engine-generated checkpoint.

Admission must reproduce a reachable checkpoint with source/config, accepted decision prefix, current rules identity and exact replay. If a helper uses direct mutations, rebuild its required position through ordinary play or explicitly validate a supported canonical scenario constructor; until then it is design input, not training evidence. No Daemons-specific dependency: select Daemons only after the required screen, movement, charge, attack and scoring mechanics are verified.

Use a screen unit S and a separate exploiter/scorer E against an opponent threat:
1. Screen/sacrifice creates a later scoring or attack opportunity that outweighs immediate material.
2. Matched preservation variant changes value/timing so preserving S is better.
3. Timing variant changes scoring window or opponent reachability while keeping superficial geometry similar.
4. Cooperation variant requires E to follow through; S alone cannot earn the benefit.
5. Held-out geometry, scoring conditions and opponent responses, including declining the apparent bait.

Reference outcomes come from bounded exact-engine enumeration/sampled continuations where tractable, plus review of rules/scoring and uncertainty. Evaluate terminal match utility when a validated terminal continuation exists; otherwise explicitly label the local scoring/reference target and do not relabel it as win probability.

Before learning: verify both useful screen and preserve choices and the necessary E follow-through are generated and engine-valid in every core case. Store reference candidate IDs and outcome confidence. If the generator misses them, fix proposal coverage, not model size.

Proposed pre-registered acceptance:
- zero wrong-actor/hidden-input/invalid-commit/unsupported events in admitted evaluation; all attempts and failures still reported;
- 100% reference-alternative coverage on core hand-reviewed cases; held-out coverage reported separately;
- learner selects screen vs preserve contextually and executes E follow-through, not just a screen-shaped first move;
- beat the declared immediate-material heuristic on held-out paired scenario families, with a 95% interval for the paired benefit excluding zero; report failure to reach statistical resolution as inconclusive;
- report per-variant results, geometry/opponent generalization, candidate budget, decision latency, CPU/GPU cost and learning curve.

Use a proposed initial test design of at least 20 held-out scenario variants per family and 10 paired chance seeds, then a predeclared cap for any extension within the compute ceiling. Split by scenario family/geometry and trajectory, not adjacent rows. Freeze generator, baseline and evaluation set before training. These sample counts are experimental starting points, not a power guarantee or claim of game-wide strength.

### Stage 4 development benchmark

The [compact Stage 4 receipt](stage4-benchmark-receipt.json) freezes two
ordinary-start Core fixtures at #762 (`dd2e259d`). It records setup,
ordered raw-menu fingerprints, selected IDs, validation evidence and exact
checkpoint/event hashes. The local runner reconstructs the histories through
the actor facade and verifies strict restore, both actor views and independent
event replay. The command without a family checks the receipt and prints the
baseline ledger without starting a game.

```sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry --family west
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry --family guard
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry --family west --audit-west
uv run --no-sync pytest -q tests/rules/section09/test_normal_move_candidates.py --no-cov
```

On PowerShell, set `$env:PYTHONPATH = 'src;.'` before the same `uv run`
commands. Each reproduction is local and offline. The cap applies to one
child process for the entire invocation, including the optional west audit.
The observed elapsed times include launcher startup and come from one
successful serial run per mode on Ubuntu WSL2 with Python 3.14.5 and the
locked dependencies.

| Invocation flags | Runner child cap | Observed elapsed |
| --- | ---: | ---: |
| `--family west` | 800 s | 361.7 s |
| `--family west --audit-west` | 1,050 s | 433.4 s |
| `--family guard` | 1,050 s | 419.2 s |

The runner reports a missing offer, rejected committed action, timeout or
unreached boundary as unobserved.

All arms share each fixture's exact round-three S action offer, use the fixed
synthetic seed, omit Shooting and Charge, and decline issued optional reactions.
The three arms are Hold with E follow-through, Screen with the same E
follow-through, and Screen with E omitted. The horizon is A's first A4
Movement offer after Command scoring. Both fixtures preserve material and
consume zero RNG draws. The target is the change from the common origin in
A-minus-B VP at that boundary.

`immediate-material-hold-v1` reads the issued finite Hold and Normal Move
options. Both have zero immediate wound swing, so it selects Hold. The
runner uses that action at the fork, then applies the same E and B rules as in
the Screen arm. The baseline chose the higher-scoring action in one of
these two development cases. That count describes this pair.

| Development group | Hold baseline VP gain (A–B) | Screen + E | Screen, E omitted | Screen minus baseline margin |
| --- | ---: | ---: | ---: | ---: |
| Layout 3 west lane | 0–3 | 5–0 | 0–0 | +8 |
| Layout 2 central guard | 13–0 | 8–3 | 0–3 | −8 |

The west lane was selected as a mechanism demonstration. Before B3 turn-end
scoring, the original operator required E to contribute positive OC at
Expansion 2 in both follow-through arms and zero when omitted. It also
required B to gain OC there only after Hold. The generated S move stays off
every objective and
blocks the B3 diagonal by native Engagement Range transit validation.
B's actor-visible clearance rule takes the diagonal when clear and Holds
otherwise. E alone supplies the OC for A's five VP at Expansion 2. The live
protocol selects one generated path at each Normal Move request and submits
it to the engine. The rejected B diagonal is an isolated diagnostic. The
retrospective audit separately probes the selected ID first, then the first
different raw ID on disposable forks. Across six post-fork requests it
reconstructed 112 raw proposals, probed 12, accepted seven, and left 100
untested at the cap. These seven are retrospective accepts.

Central guard admission used native action coverage and the declared boundary,
regardless of OC or VP outcomes. Its B policy evaluates a southwest Central 2
approach and a northwest lane advance using directional and objective-contact
predicates. It takes a validated Central 2 approach, then a validated
northwest advance, then the issued Hold if neither is viable. There is one
native probe slot per leading route before additional alternatives. Both
tested responses are active. Hold blocks the approach and retains Central 2
at 6–2 OC. Screen blocks the northwest lane and opens the approach, yielding
10–2 OC for B at Central 2. E independently controls Central 1 in both
follow-through arms. The post-fork generator returned 224 raw proposals, with
206 outside the tactical predicates and six untested at the cap. Twelve native
probes yielded seven live policy-visible accepts and five typed rejects.
Staging uses a one-probe cap per move. Divergent requests use a two-probe cap.
Only native-accepted IDs enter the prepared guard policy set. The receipt also
retains the chosen ID that actually committed.

Each menu row records, in order, the raw count, ordered-ID SHA-256, submitted
ID, prepared live policy IDs, rejected ID/reason pairs, cap losses and geometry
exclusions. A null live set means the west protocol submitted directly.
A null submitted ID in a prepared menu means the finite Hold was used.
The optional west audit reconstructs its recorded attempts and cap losses
separately.

Earlier controls retain their scopes. The original Layout 3 edge-column probe
qualified route denial. Its later matched active B4 continuation scored 5–0
in both arms, with an authored A5 ally witness outside the generator.
The Layout 1 Central 2 comparison qualified objective control. S supplied its
own OC and omitting E left total VP unchanged. #752 remains constructed
mechanism precedent. These controls stay outside the two-group baseline.

Before fitting, freeze a family manifest and assign whole groups to
development and held-out partitions. Keep every shared origin, declared
geometry family, branch, omission, timing variant, policy/response, side swap,
repeat and seed variant together, transitively. Keep these two families in
development. Admit held-out families from independent source-backed layouts
and geometry unused in development. Freeze their ordinary startup, matched
controls, live candidate budget, opponent rule, horizon and chance handling
before scoring. Gate admission on actor binding, native action coverage
within the live cap, observed matched horizons and strict replay regardless
of score. Record capped and unsupported occurrences. The existing
[deployment partition contract](AI_POLICY_INTERFACE.md#bounded-deployment-dataset-partitions)
provides the grouping precedent.

The current evidence covers one seed and one response rule per family.
Held-out fixtures, response and seed variation, a matched timing control,
and the linkage from verified tactical rows to targets remain outstanding.
Local VP differences measure the declared horizon. The development benchmark
emits zero training rows.

### West cooperation control

The [West four-arm receipt](stage4-west-cooperation-receipt.json) extends the
known West development family from #763. It shares that family's exact
checkpoint, seed and A4 Movement horizon. Keep all four arms with the
existing West development group. This control provides zero training rows
and adds no independent held-out case.

```sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry --west-cooperation
```

The opt-in worker has a 1,200-second wall limit. Its West-only mode keeps
the archived stem and prepares live actor-bound Normal Move candidates at
the continuation requests. The exact-displacement filter admits the
generated S screen, E follow-through and B diagonal. The S move ends
outside every objective area. Each request allows two native probes on
disposable forks. B takes its diagonal if native validation accepts it
and otherwise uses the issued finite Hold. Both omission controls use
the issued Hold for E. All four arms must pass native preflight before
any endpoint is evaluated. Failure leaves the interaction unobserved.

The live menus record 148 raw proposals across eight requests. Geometry
excluded 140 and left one eligible candidate per request. Six probes
passed and two failed, with zero cap losses. The same B diagonal passed in
both Hold arms and was rejected for Engagement Range transit in both
Screen arms. The receipt records the selected and rejected IDs, exact
actor/request bindings, strict replay and objective-specific VP awards.

| Arm | Expansion 2 OC at A3 turn end (A–B) | B3 turn end | A4 Command end | Expansion 2 VP gain (A–B) |
| --- | ---: | ---: | ---: | ---: |
| Hold, E holds | 0–0 | 0–10 | 0–10 | 0–3 |
| Hold, E follows | 2–0 | 2–10 | 2–10 | 0–3 |
| Screen, E holds | 0–0 | 0–0 | 0–0 | 0–0 |
| Screen, E follows | 2–0 | 2–0 | 2–0 | 5–0 |

E's gain in A-minus-B VP was +5 after Screen and 0 after Hold, yielding
a +5 VP interaction. Expansion 2 accounted for every VP award. The
origin and all four endpoints passed exact persistence and strict replay.
All arms retained 12 models and 34 wounds, with zero active RNG draws.

#### West policy follow-through

Run the opt-in development evaluation on the same four West arms.

```sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_objective_contact --west-policy
```

Both E follow-through arms rank the generated Normal Move menu from E's
acting-player view. The selector probes at most two candidates on disposable
forks and submits the first native-accepted proposal to E's live request.
When neither candidate passes, E uses its issued Hold. Both omission arms
use the issued Hold without running the selector. The four arms share the
West stem, S and B controls, A4 horizon, native VP ledger and strict replay.
The evaluation records its common strict-replay checkpoint on the current
runtime and verifies the archived stem's move menus and decision count.

The worker reports each policy menu's generated count and separate times for
candidate generation, ranking, native validation, and live proposal commit,
plus independent replay time per endpoint. The 1,200-second worker cap
reports completed arms, the active arm if it timed out, and other
unobserved arms separately.

### Split central objective cooperation pilot

The [four-arm receipt](stage4-split-objective-receipt.json) covers Disruption
versus Disruption, Layout C, with one central objective shared by two terrain
areas. The October Event Companion v1.3 diagram on page 38 identifies the
layout and the Outmanoeuvre pairing. The October layout artifact links
`disruption-vs-disruption-layout-3-central-01` to terrain areas `08` and
`09`. The receipt records both placed footprint polygons. The separate July
v1.1 mission and primary scoring import awards 5 VP per controlled non-home
objective at the active player's Command end in rounds two and three. Scoring
was verified against that retained import. The October scoring clause remains
unverified.

The frozen setup uses three independent single-model Core units with 40 mm
circular bases, a 6-inch Move and 1 OC each. All three placements passed through
the ordinary facade. The opt-in setup reopens the checkpoint with matching
state and actor views before the shared round-one stem.

```sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry \
  --split-objective prepare --checkpoint /tmp/stage4-split-setup.json
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry \
  --split-objective replay --checkpoint /tmp/stage4-split-setup.json
```

Round-two Screen and ally follow moves target the west and east linked areas,
respectively. B's actor-visible Normal Move rule reserves one native probe for
each route when both are offered. It prefers the west approach, then the
northwest diagonal, then the issued Hold. Both Hold arms took the west
approach. Both Screen arms triggered the native Engagement Range transit
rejection and took the northwest fallback. Each arm reached its declared
actions with a two-probe cap before endpoint evaluation. The horizon is A's
first round-three Movement offer after Command scoring. Setup and replay
use separate worker caps of 120 and 1,100 seconds and verify the sealed receipt.

The eight post-fork Normal Move menus produced 256 proposals. The geometry
predicates excluded 232. Eight eligible B alternatives fell outside the
two-probe cap and remain untested. Native validation accepted 14 of the 16
probes and rejected two for Engagement Range transit. The receipt preserves
those dispositions, the selected responses and the objective-level records.

| Arm | Central 1 OC at A2 turn end (A-B) | B2 Command end | B2 turn end | A3 Command end | Central 1 VP gain (A-B) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hold, ally omitted | 0-0 | 0-0 | 0-1 | 0-1 | 0-0 |
| Hold, ally follows | 1-0 | 1-0 | 1-1 | 1-1 | 0-0 |
| Screen, ally omitted | 1-0 | 1-0 | 1-1 | 1-1 | 0-0 |
| Screen, ally follows | 2-0 | 2-0 | 2-1 | 2-1 | 5-0 |

In West, Screen supplied zero OC and B Held after its preferred move was blocked.
Here, Screen supplied 1 OC and B's legal fallback still supplied 1 OC.
Only Screen plus ally exceeded B's OC. Ally follow changed the A-minus-B VP
margin by 0 after Hold and +5 after Screen, yielding a +5 VP interaction.
The +5 estimate applies to the combined change in OC and the opponent's route.
The effect of blocking the route alone remains unmeasured.

All four arms restored and replayed exactly and retained three living models,
15 wounds and zero active RNG draws. This one-seed group is development-only
and yields zero training rows.

### Layout C policy input and delayed target

Use the existing setup checkpoint from `--split-objective prepare` for this
opt-in, offline link. The worker freezes the actor's round-two movement
decision before forking, and emits one `development_policy_target` line only
after the four strict replays and their receipts agree with #765.

```sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry \
  --split-objective link --checkpoint /tmp/stage4-split-setup.json
PYTHONPATH=src:. uv run --no-sync pytest -q --no-cov -p no:cacheprovider \
  scripts/stage4_policy_target_checks.py
```

The link uses `stage4-development-policy-target-v2`. Its `feature_columns`
pins the order of both numeric vectors. The finite `policy_input` begins
with the issued option count and carries the ordered generic action IDs
alongside the vector. The `movement_offer_input` is captured on the actual
Screen Normal Move child request, before proposal generation and native
probing. It contains only the four shared tactical columns. Both Screen arms
must reproduce the same child binding. Hold and Advance have no child row in
this link. Each input has its own hash in the evidence.

| Shared column | Measurement |
| --- | --- |
| `visible_contact_oc_margin` | Sum of visible current OC for all friendly models touching the linked objective, minus the corresponding opponent sum. A model touching either or both linked areas contributes once. |
| `acting_unit_gap_inches` | Minimum horizontal footprint gap from a placed model in the acting rules unit to the linked objective. |
| `other_ally_gap_inches` | Minimum horizontal footprint gap for another placed friendly model to that same objective. |
| `opponent_gap_inches` | Minimum horizontal footprint gap for a placed visible opponent model to that same objective. |

The reference objective is the one with the smallest unrounded acting-unit
gap. When objectives tie, use the lowest visible OC margin and each side's
shortest gap across the tied objectives. Gaps are rounded to four decimal
places after geometry and contact checks. A missing side's gap or an unknown
contacting model's OC is null. Missing linked geometry, an unavailable
acting-unit placement, or unsupported visible model geometry leaves all
four columns null. This schema uses centered circular, oval and rectangular
footprints from the actor's battlefield projection. It measures horizontal
spacing and visible OC at contact. Native rules determine legal paths and
objective ownership, including modifiers and persistent control.

Observation and replay hashes, source and request IDs, seed, policy settings,
proposal IDs, future scores and native verdicts stay in evidence or delayed
targets. The link retains native acceptance and rejection, the commit,
unprobed cap losses, and geometry exclusions. The targets attach to the
committed Screen path and its matched Hold control. The remaining issued
options and unplayed proposals are unlabelled.

Targets are changes in each side's VP, surviving models and remaining
wounds from the common origin to the first A3 Movement offer after Command
scoring. Screen minus Hold is paired within each ally policy, with ally
omission and ally follow-through kept separate. Layout C contributes one
development evaluation group. Source, geometry family and verified trajectory
bindings connect overlapping families transitively. Future partition
assignments must keep every connected component intact and admit separately
sourced reserve families before any reserve scores are examined. The link
emits zero training rows.

The three known development origins issue the same three finite options.
Their tactical inputs capture different current situations.

| Development origin | Visible OC margin | Acting gap (in) | Other ally gap (in) | Opponent gap (in) |
| --- | ---: | ---: | ---: | ---: |
| West | 0 | 8.3601 | 1.4878 | 23.8695 |
| Guard | +4 | 0.0000 | 13.4952 | 0.0000 |
| Layout C | 0 | 0.4626 | 0.2126 | 0.1126 |

Guard already has both sides in contact. Layout C has both sides close
and out of contact, while West's other ally is substantially nearer than
the opponent. At the Layout C Screen child offer, the same tactical values
are measured anew from the unchanged board. These comparisons characterize
the pre-choice position. Prediction and ranking require a separate evaluation.

Freeze and admit reserved connected components from independently sourced
layouts and objective geometry, with examples of empty, contested and
already held linked objectives. Include earlier and later intervention
windows with the same response opportunity and a declared common scoring
horizon. Compare further opponent rules, including a passive control and
an active alternate route, with matched ally omission and follow-through.
Keep timing, response, seed, side-swap and repeated trajectories within
their source and geometry components. Predeclare the live cap, eligibility,
horizon and chance handling before opening any reserved labels.

### Layout C native scoring timing comparison

Use the existing `--split-objective prepare` checkpoint with the same
benchmark entry point.

```sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry \
  --split-objective timing --checkpoint /tmp/stage4-split-setup.json
PYTHONPATH=src:. uv run --no-sync pytest -q --no-cov -p no:cacheprovider \
  scripts/stage4_scoring_timing_checks.py
```

The timing worker freezes its protocol before advancing the shared history.
It reproduces the four-arm receipt, then continues only the two Screen arms
from their exact A3 Movement offers. The selected Screen and B2 northwest
paths must match between the arms. The only intervention difference is the
ally's A2 follow-through. Both players Hold, complete phases, and decline
optional reactions through the first B4 Movement offer, with at most 60
additional accepted decisions per arm and a 1,700-second worker cap.
The two continuations preserve placement and material, consume no additional
draws, and must pass strict restore with both actor views and independent
replay.

The July v1.1 Outmanoeuvre import awards 5 VP per controlled non-home objective
at the active player's Command end in rounds two and three. From round four it
awards 6 VP per controlled non-home objective at that player's turn end. The
comparison reads native target OC, controller and boundary-local VP from B2
turn end through A4 turn end, including the intervening Command boundaries.
The run reconciles every new ledger award with its native objective record.
It emits the paired boundary VP differences, exact endpoint identities, and
path, material and scoring provenance.

The native cadence and award value change together across rounds. This
comparison uses passive continuations of the already played interventions
within the same development family and single seed. It adds no delayed-move
arm, feature columns or training rows. Verification covers the July scoring
import alongside the October layout.

### Native Shooting chance pilot

The [frozen protocol](stage4-native-shooting-protocol.json) records six startup
seeds and two native target alternatives for one ordinary A1 Normal Shooting
declaration. The cannon fires at either one enemy Character Leader or one enemy
Vehicle Monster. The flat synthetic board retains Layout C's deployment zones
and mission assignments. Keep the setup, every seed and branch, and the
shared Layout C lineage in the same development partition. This pilot emits
zero training rows.

The first setup had only one eligible friendly unit, so the engine completed
Shooting automatically after its activation. The protocol added an idle
friendly unit before reading any damage outcome to preserve the next A1
Shooting unit offer as the common endpoint. The seed list, target alternatives,
response policy and measures stayed fixed. Both native alternatives submit
the same single cannon profile through the actor facade. The response policy
declines optional reactions, keeps natural rolls and selects the first issued
ID in lexicographic order for the listed mandatory attack requests.

```sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry \
  --native-shooting verify
```

On PowerShell set `$env:PYTHONPATH = 'src;.'` first. Use `measure` in place of
`verify` to emit a fresh receipt for comparison. The worker has a 300-second
wall limit, with separate setup and branch decision caps. Verification compares
the deterministic evidence to the [recorded receipt](stage4-native-shooting-receipt.json).
Each origin and endpoint must survive a strict persistence round-trip, both
actor views and event streams, and independent exact replay.

The two arms of a seed share the same pre-declaration checkpoint and use the
same fixed startup seed for reproducibility. Native dice can vary with
decision or event history, stream label and draw index. Interpret the arms as
separate native realizations at the fixed local boundary. This pilot measures
damage and RNG consumption for one volley on one synthetic setup.

| Startup seed byte | Leader wounds lost | Leader draws | Vehicle wounds lost | Vehicle draws |
| --- | ---: | ---: | ---: | ---: |
| `01` | 0 | 4 | 0 | 3 |
| `02` | 3 | 6 | 0 | 3 |
| `03` | 0 | 4 | 0 | 4 |
| `04` | 3 | 6 | 0 | 3 |
| `05` | 3 | 4 | 3 | 5 |
| `06` | 0 | 4 | 0 | 2 |

Each displayed byte repeats 32 times in the full startup seed. The Leader
lost three wounds in three of six runs, and the Vehicle lost three wounds in
one of six. There were zero casualties. All six origins had zero draws.
The Leader arm used 4–6 draws per run and the Vehicle arm used 2–5. All 12
branches reached the declared endpoint and passed strict replay. Each arm
needed 3–7 actor submissions and added 5–9 decision records. The engine records
automatic resolution of the sole declared target and weapon group.

The serial measurement took 126.348 seconds inside the worker on Windows 11
with Python 3.14.5 and an AMD Ryzen Threadripper 3970X. The timer starts
after import and runtime identification. Setup with origin verification
took 4.974–11.409 seconds per seed. Each branch, including restoration and
strict verification, took 6.654–8.415 seconds. The receipt records individual
times and the runtime and dependency lock identities.

### Unseen-layout evaluation contract

Freeze a provenance-only manifest before a same-release split. Validate it
with the opt-in development command. The command also accepts a
development-only inventory while a reserve is being prepared.

```sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_evaluation validate-split PATH
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_evaluation baselines --hindsight
PYTHONPATH=src:. uv run --no-sync pytest -q --no-cov -p no:cacheprovider \
  scripts/stage4_evaluation_checks.py scripts/stage4_policy_target_checks.py
```

The manifest uses schema `stage4-unseen-layout-split-v1`. Its
`layout_release` object declares `package`, `artifact_sha256` (the
artifact's canonical package hash), and `pdf_sha256` for the imported
Event Companion layout release. Each object in `families` carries a unique
`id`, one `partition` (`development` or `reserve`), and its
`scoring_artifact_sha256`. Declare the full inventory of development and
proposed reserve families. A reserve assignment requires a development
comparator.

Every family supplies nonempty inventories of `source_diagram_pages`,
`scenario_lineage`, `geometry_families`, `geometry_sha256`, and
`trajectory_sha256`. The reviewed release has one layout diagram per layout
page. Use its PDF identity and page for a source diagram and stable shared
IDs for scenario lineage and reviewed geometry variants. Include canonical
geometry fingerprints and verified trajectory hashes for reused setups,
origins, prefixes and continuations wherever they overlap. Review the
inventory for complete provenance across all arms, ally policies, timings,
seeds, opponent responses, side swaps and repeats before assigning the
family as a unit. Shared diagram, lineage, geometry or trajectory bindings
join families transitively, and a connected component can have only one
partition. Full layout and scoring artifact hashes serve as audit provenance.
Independent diagrams in the same package can therefore occupy different
partitions when their other bindings are independent. The validator checks
the declared inventory and the imported source diagram pages. Geometry
lineage and trajectory completeness require review of the underlying
evidence.

The baseline command reads the sealed West, Central Guard and Layout C
receipts. Each row uses the same origin and scoring horizon for Hold and
Screen with fixed ally follow-through. The margin is the change in A-minus-B
VP at the family's first A Movement offer after Command scoring. Both issued
movement controls tie on immediate wound swing, so
`immediate-material-hold-v1` selects Hold. The optional hindsight ceiling
takes the larger of the two observed margins in each row.

| Development family | Horizon | Always Hold | Always Screen | Immediate material | Hindsight ceiling |
| --- | --- | ---: | ---: | ---: | ---: |
| West | A4 Movement | -3 | 5 | -3 | 5 |
| Central Guard | A4 Movement | 13 | 5 | 13 | 13 |
| Layout C | A3 Movement | 0 | 5 | 0 | 5 |

Central Guard reverses the Screen advantage seen in the other two cases.
These three paired results describe the sealed development plays at their
respective horizons.

### First prospective Movement policy comparison

Freeze this comparison before collecting reserve outcomes. It uses the
October v1.3 layout release and the engine's July v1.1 scoring import.
Keep the layout's assigned missions and record both mission IDs and the
scoring artifact hash for each family. The endpoint and VP calculation
are identical across families. The native mission awards can differ by
layout. Each paired contrast keeps both sides' mission assignments fixed.

**Action and horizon.** At A's round-two `select_movement_action` request
for the designated screen unit S, compare exactly two actions. Hold is
the issued `remain_stationary` option. Screen is the issued `normal_move`
option followed by one generated, natively accepted path matching the
family's frozen Screen predicate. Exclude the other issued options from
the evaluation menu and report them in the inventory. Require both
options to bind to the same actor and request, and require the Screen
path to be available under the live cap. Freeze the affected linked
non-home objective, the units S and E, and the route predicates before
preflight. For each required route, order matching raw proposals by
stable candidate ID. Spend at most two native probes per request on
disposable forks. For the two-route response, give each route one slot
when both have matching proposals. If only one route has candidates, it
may use both slots. Select the first native accept in route-priority
order, then candidate ID order, and commit it through the actor facade.

All evaluated policies choose Hold or Screen once from the same
actor-visible pre-choice observation and two action IDs. Freeze the
challenger implementation and any decision randomness before reserve
collection. Use one deterministic challenger for this comparison. The
common Screen selector handles the child path for every policy. E must
use the same frozen follow-through rule toward the declared objective
in both arms. Stop at A's first round-three `select_movement_unit`
offer after Command scoring and before any A3 movement. Both arms
must originate from the same verified checkpoint for each seed. Require
exact restore, both viewer projections and visible event streams, and
independent event replay at origin and endpoint.

**Responses and seeds.** Run both opponent rules on every pair and weight
them equally. Passive B uses its issued Hold. Active B takes the first
natively accepted candidate on its frozen preferred approach, then
its alternate approach, then the issued Hold if neither passes the
live cap. Record the route and every probe disposition. The same B
unit and route predicates apply after either A action. E follows in
both response blocks. During the continuation both sides Hold with other
units. In the prefix and continuation, skip Shooting and Charge and
decline optional reactions. Both sides use fixed Assassination and
Bring It Down. Freeze required
submission IDs or deterministic selectors, relevant phase completions
and worker and decision caps in the fixture recipe. An unexpected
request, absent required E move, missed endpoint or replay mismatch
is a typed gap. A prescribed B Hold after exhausting its route probes
is an observed response.

Use exactly the two native startup seeds given by SHA-256 of the UTF-8
strings `stage4-movement-comparison-v1/1` and
`stage4-movement-comparison-v1/2`. Use the 32 digest bytes as each seed
and record their lowercase hex values. Pair on startup seed and origin,
with independent native continuations from that origin. Record realized
draw counts, including zero. Keep the seed and continuation evidence
outside the policy input. Run every action, response and seed combination
for every locked family. There is no seed replacement or extension.

**Reserve intake.** Start with all 45 imported diagrams in ascending PDF
page order. Exclude diagrams used in policy development and any setup
that shares a declared scenario, geometry or trajectory binding with
development. Include the West, Central Guard and Layout C lineages and
their related mechanism, timing and Shooting controls in that inventory.
Use at most one admitted family per force-disposition pairing. Review
the remaining pages in that order, with at most one ordinary-setup
recipe per page. Publish the target objective, setup recipe, route
predicates and caps for each candidate before its preflight. Preflight
may construct and verify the A2 origins for both seeds and probe the
immediate S action. Do it from the native actor facade. Keep future
scoring and continuation receipts sealed.

Lock exactly eight disjoint reserve components. Use the lexicographically
first ordered eight-page list that passes the outcome-free preflight
and includes at least two families of each origin type, using the
target's actor-visible state at both seeds. Use empty with no current
controller and no visible OC contact, contested with both sides
contributing positive visible OC, and held with exactly one side
contributing positive visible OC and controlling the objective. The
other two families may be of any of these types. Check overlap and partition
assignments with `validate-split` using verified prefix and origin
hashes. Record every attempted diagram and its preflight disposition.
If eight cannot be locked, report an intake gap with the counts and
leave outcomes sealed. Before any endpoint collection, freeze the
validated split and fixture recipes, the engine and candidate-generator
revisions, and the challenger revision. After collection, check the
inventory again with all continuation bindings before releasing any
outcomes. Quarantine any newly colliding component. A collision or
an incomplete locked block leaves feasibility incomplete.
Retain gaps and failures in the original cohort without substitution.

**Paired metric and reporting.** For each arm, compute the native change
in A-minus-B total VP from origin to endpoint. For each
family × response × seed block, subtract the margin for Always Hold
and for Always Screen from the margin of the challenger's frozen
selection. The two constant policies use the same menu and continuations
as the challenger. The immediate-material rule is an alias of Always
Hold on this Movement menu and gets no additional contrast. Report
margins in VP over the fixed local horizon.

Average the four paired differences per contrast within each family.
Give each of the eight connected components equal weight in the
descriptive means. This preregistered cohort evaluates feasibility.
Report whether intake succeeded and all 32 paired blocks passed the
native eligibility, common horizon and replay checks. Report each
family mean, both overall means, and the minimum and maximum of the
eight leave-one-family-out means for each contrast. These ranges show
sensitivity to dropping a family and carry no confidence coverage.
Report choice counts, planned and complete blocks, gaps by cause,
cap losses and seed draw counts. When a block is incomplete, report the
observed paired rows outside quarantine with their denominators and
withhold the overall summaries. This cohort yields no superiority
verdict.

**Separate confirmatory decision.** Register a new cohort of connected
components disjoint from development and feasibility. Keep the same
paired endpoint, contrasts and equal family weights. Before collecting
its outcomes, freeze the challenger, target family population, sampling
and admission plan, family count and completion criteria. Justify the
count using family-level design scenarios for the smallest gains worth
detecting. Include structural zeros, variability and adverse differences,
and check joint detection across plausible family mixtures. Check
false-positive calibration when either contrast is at its null boundary.
Require a design supported by the available independent families and
these calibration checks. If they do not, report feasibility only. Keep both
feasibility observations and repeated seeds out of the confirmatory
family count.

For the single claim of a positive mean VP difference against **both**
constants, require each family-level one-sided Student t test of
mean difference `<= 0` to reject at 0.05. In the complete preregistered
cohort of `n` families, both statistics must exceed the 0.95 t quantile
with `n - 1` degrees of freedom. A zero-variance contrast or an incomplete locked block
leaves the joint criterion unmet. This intersection–union rule has
nominal size at most 0.05 for the conjunctive claim because under its
null at least one component null is true, and both tests must reject.
That argument depends on the individual test calibration. Treat the
t calibration as approximate for designed families with structural
zeros and justify it in the confirmatory plan. Report both estimates
and both marginal one-sided 95% lower bounds when defined. The bounds
have marginal coverage and no simultaneous 95% coverage guarantee.
See [Berger's intersection–union result](https://doi.org/10.1080/00401706.1982.10487790).

**Synthetic design check.** If the challenger chooses the same action
at both seeds within each family, at least one contrast has at most four
nonzero family means among eight families. For a positive mean and
`k` nonzero entries, Cauchy–Schwarz bounds the statistic by
`sqrt(7k / (8 - k))`. With `k <= 4`, the bound is 2.646, below the
2.841 cutoff of a two-sided 97.5% t interval with seven degrees of
freedom. The table illustrates the separate joint rule at a hypothetical
eight-family cutoff of 1.895 for each one-sided test. These arithmetic
examples establish reachability for the balanced case.

| Synthetic case | Family means vs Hold (VP) | Family means vs Screen (VP) | t vs Hold / Screen | Joint criterion |
| --- | --- | --- | --- | --- |
| Balanced gains | 4, 4, 4, 4, 0, 0, 0, 0 | 0, 0, 0, 0, 4, 4, 4, 4 | 2.646 / 2.646 | Met |
| Heterogeneous gains | 8, 1, 1, 1, 0, 0, 0, 0 | 0, 0, 0, 0, 4, 4, 4, 4 | 1.429 / 2.646 | Unmet |
| Exact ties vs Hold | 0, 0, 0, 0, 0, 0, 0, 0 | 0, 0, 0, 0, 4, 4, 4, 4 | Undefined / 2.646 | Unmet |

Use the existing sealed movement baselines and Shooting receipt as
development smoke checks. Their respective horizons and seed repeats
provide no rows for this comparison. No reserve family is admitted by
this contract alone.

#### Frozen synthetic confirmatory calibration v1

Run this development check on invented pairs of family means in VP. One draw
represents one complete independent component after averaging its four paired
seed × response blocks. It contributes the pair (challenger minus Always Hold,
challenger minus Always Screen) with equal family weight. The zeros on either
axis model selection of the same baseline action across blocks. The (0, 0)
outcome also allows identical scores. A pair with two nonzero entries models
different selections across blocks. The simulation assumes independent,
identically distributed families within each scenario.

Freeze six family counts (8, 12, 16, 24, 32, 48), 20,000 replicates per
scenario and count, and cell seed `410000 + 100 * scenario_id + family_count`.
Start a fresh Python `random.Random` for each cell. Each draw selects one of
16 equiprobable slots using `int(rng.random() * 16)`. Fill the slots in the
listed order and repeat a pair by its multiplicity. Draw a new full cohort
for each replicate. The two coordinates always come from the same slot.

| ID | Scenario | Family pair × multiplicity | Population means vs Hold / Screen (VP) |
| --- | --- | --- | --- |
| 1 | Both boundaries, symmetric | (0, 0) × 4, (2, 0) × 3, (−2, 0) × 3, (0, 2) × 3, (0, −2) × 3 | 0 / 0 |
| 2 | Hold boundary, skewed | (0, 0) × 4, (1, 0) × 6, (−6, 0) × 1, (0, 4) × 4, (0, −1) × 1 | 0 / 0.9375 |
| 3 | Screen boundary, skewed | Scenario 2 with coordinates swapped in the same order | 0.9375 / 0 |
| 4 | Adverse Hold mean | Scenario 2 with (−8, 0) in place of (−6, 0) | −0.125 / 0.9375 |
| 5 | Exact Hold ties | (0, 0) × 4, (0, 2) × 8, (0, −1) × 4 | 0 / 0.75 |
| 6 | Small gains, balanced | (0, 0) × 4, (2, 0) × 5, (−2, 0) × 1, (0, 2) × 5, (0, −2) × 1 | 0.5 / 0.5 |
| 7 | Small gains, heterogeneous | (0, 0) × 4, (1, 0) × 4, (8, 0) × 1, (−4, 0) × 1, (0, 1) × 4, (0, 8) × 1, (0, −4) × 1 | 0.5 / 0.5 |
| 8 | Unequal gains | (0, 0) × 4, (4, 0) × 2, (−4, 0) × 1, (0, 4) × 8, (0, −4) × 1 | 0.25 / 1.75 |
| 9 | Larger gains, mixed actions | (0, 0) × 4, (4, 0) × 3, (0, 4) × 3, (2, 2) × 4, (−2, 0) × 1, (0, −2) × 1 | 1.125 / 1.125 |

The 0.5 VP pair is an illustrative small gain for comparing mixtures. The
unequal case puts one contrast below it. The scenarios assume complete
cohorts and do not estimate admission, completion, or independence in a real
population. No outcomes, fixture recipes, or native continuations are input.

Use the frozen 0.95 Student t quantiles for 7, 11, 15, 23, 31, and 47 degrees
of freedom. Apply the strict joint rule above and count undefined contrasts
separately. An incomplete cohort cannot meet the criterion. For each cell
report the seed, population means, both marginal rejection and undefined
counts, and the joint count, rate and two-sided 95% Wilson interval over the
Monte Carlo replicates. Also report the first replicate's two mean estimates
and marginal one-sided 95% lower bounds where defined to illustrate the
per-cohort statistic. This example is selected by fixed replicate index.
Label scenarios 1–5 as joint false-positive estimates and 6–9 as joint
detection under the stated assumptions. Report every cell. Use the intervals
as pointwise measures of simulation precision. Interpret null calibration
and detection across assumptions before considering any family count.

```sh
uv run --no-sync python -B -m scripts.stage4_confirmatory_calibration
uv run --no-sync pytest -q --no-cov -p no:cacheprovider scripts/stage4_confirmatory_calibration_checks.py
```


**Synthetic results.** Each entry is the joint rejection rate as a percent
of 20,000 complete synthetic cohorts. The CLI gives the counts and pointwise
Wilson interval for every cell.

| Scenario | 8 | 12 | 16 | 24 | 32 | 48 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Both boundaries, symmetric | 0.29 | 0.24 | 0.28 | 0.26 | 0.34 | 0.32 |
| Hold boundary, skewed | 8.38 | 20.14 | 23.65 | 19.15 | 12.35 | 11.95 |
| Screen boundary, skewed | 8.71 | 20.38 | 23.71 | 18.64 | 12.04 | 11.82 |
| Adverse Hold mean | 8.15 | 20.29 | 24.24 | 18.94 | 12.44 | 5.73 |
| Exact Hold ties | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| Small gains, balanced | 9.21 | 17.07 | 25.10 | 46.56 | 63.97 | 84.87 |
| Small gains, heterogeneous | 2.18 | 4.52 | 5.50 | 6.85 | 10.07 | 19.94 |
| Unequal gains | 2.33 | 6.01 | 11.26 | 15.78 | 18.88 | 26.57 |
| Larger gains, mixed actions | 26.42 | 50.98 | 69.59 | 89.77 | 96.86 | 99.79 |

The first five rows estimate false positives under their respective joint
nulls. At 16 families the skewed Hold and Screen boundaries reached 23.65%
(95% Wilson interval 23.07–24.24%) and 23.71% (23.13–24.30%). At 48
families both exceeded 11%, and even the adverse Hold mean yielded
5.73% (5.41–6.06%). When rare losses are underrepresented, the relevant
component t test can overreject and the intersection–union rule inherits
that miscalibration. The exact ties made the Hold statistic undefined in
every replicate.

The last four rows estimate detection under the stated alternatives. At 48
families the same 0.5 VP means gave 84.87% detection with balanced gains
(84.37–85.36%) and 19.94% with heterogeneous gains (19.39–20.50%). The
intervals quantify Monte Carlo error under each fixed distribution. They do
not account for uncertainty in those distributions, establish uniform error
control, or measure the availability of independent families. The grid
supports no definitive confirmatory family count. The roadmap still calls
for feasibility-only reporting unless an independently justified
confirmatory design and cohort are available.

#### First live preflight

The first recipe in source page order is
[Take and Hold vs Take and Hold, Layout A](stage4-layout-intake-recipe.json)
on page 9. Both sides retain Battlefield Dominance from the imported mission
assignments. The target is the Central Objective linked to the two central
terrain footprints. The recipe freezes S, E and B's deployment, direction
predicates, and caps. The prefix selects S before E, holds every round-one
Move, skips Shooting and Charge, and declines optional reactions. The future
E selector uses the same southward predicate in both arms. Active B uses
the northward predicate first, then the north-west predicate. Passive B uses
its issued Hold. The live preflight exercises only S's immediate choice.

```sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry --layout-intake
PYTHONPATH=src:. uv run --no-sync pytest -q --no-cov -p no:cacheprovider scripts/stage4_layout_intake_checks.py
```

Both frozen seeds reached the same actor-visible A2 S offer after 19 native
decisions and zero draws each. The Central Objective was empty, with zero
visible contact OC on each side and no controller. Exact persistence,
both player projections and event streams, and independent replay matched
at origin. The finite menu issued Hold, Normal Move and Advance. Advance
was excluded. The generator returned 32 paths per seed, with two matching
the Screen predicate. The first ID-sorted witness passed the native probe
and was accepted on the Screen fork. The Hold fork accepted its issued
stationary action.

The receipt emits a provenance-only split manifest. The imported diagrams
on pages 13, 14 and 38 cover Central Guard, West and Layout C respectively.
The Layout C mechanism and timing controls reuse its lineage, and the
flat Shooting control stays in the same component. Page 9 forms a
separate component on the declared source, geometry, prefix and origin
bindings. Its eligibility is provisional pending the sealed continuation
overlap check. The first preflight supplies one empty-origin candidate
toward the eight-family feasibility intake.

#### Batched native preflight

The [batch recipe](stage4-layout-batch-recipe.json) records one proposed
construction or exclusion per diagram in source page order. It inherits the
Page 9 roster, seeds, native probe and prefix caps. A listed round-one move uses
the same direction filter, stable candidate order and two-probe limit as Screen.
All other prefix actions use the Page 9 driver.

The retained #774 receipt records an exploratory run. Commit
`6fe315c49b9723ff86966b6a1077fd2bed7862da` records the plan's local
precommitment. Publication of that recipe before the first preflight is
unverified. The run found 28 provisionally eligible pages and zero eight-page
lists meeting the pairing, overlap and origin quotas. Its original evidence and
receipt schema are retained.

Verify the retained preflight receipt without starting a trajectory:

```sh
PYTHONPATH=src:. uv run --no-sync python -B -m scripts.stage4_benchmark_entry --layout-intake-verify /path/to/batch-receipt.json
PYTHONPATH=src:. uv run --no-sync pytest -q --no-cov -p no:cacheprovider scripts/stage4_layout_intake_checks.py -k 'not screen_probe_uses_native_child_fork'
```

The verifier rejects the historical scored receipts before reading them. It
rebuilds the complete provenance graph from the committed recipes, imported
source data, frozen development bindings and verified A2 commitments in the
supplied receipt. This includes proposed pages that failed before A2 or were
never exercised. It checks the full connected components before deriving
eligibility and quota counts. New receipts record preflight execution separately
from final eligibility so a wall-cap skip remains visible even when the page
shares a development component. The stricter `split_manifest` projection contains
only reserve rows with verified trajectory bindings outside development.
`stage4_evaluation validate-split` checks that projection.

Pages 10, 11, 21, 22, 28, 30, 32, 39 and 47 are unproposed in the retained
recipe and compatible with anchors 20, 24 and 50 at the source level. Their
target setups and native origin categories are unverified.

For a prospective run, publish the complete candidate recipe and order at an
immutable revision before starting any preflight. Record the publication
reference and timestamp, the plan digest, the engine and generator identities,
and the time of the first attempt. Freeze target and actor bindings, selectors,
both seeds, and work caps in the published recipe. Verify the resulting
preflight receipt and apply the frozen source order, component, pairing and
origin rules. Record any shortfall as an intake gap. Each preflight fork ends
immediately after S's action. Any qualifying cohort proposal still requires
the separate sealed continuation-overlap check and cohort lock.

### Pickup-layout source and prospective protocol v2

The [pickup-layout protocol](stage4-pickup-layout-protocol.md) defines a
separate source for independently authored pickup-game boards. It keeps the
October intake and its historical receipts under their original authority.
The successor retains the A2 Hold/Screen choice, two original seeds, two
opponent policies, A3 Movement horizon, eight disjoint matchup families
and the frozen actor-visible challenger versus both constant policies.
The population is authored pickup boards. The results apply to that
population and local horizon.

The [Fractured Fronts v2 feasibility report](stage4-fractured-fronts-v2-feasibility.md)
and [compact receipt](stage4-fractured-fronts-v2-receipt.json) record the
completed eight-family feasibility comparison. All 32 pairs and 64 endpoint
replays passed with zero post-lock exclusions. The challenger tied both
constant policies on the registered local VP metric. A superiority claim requires a separate prospective cohort.

## 7. Performance and evaluation before scaling

Measure the actual headless workload, with and without the reference transport under matched conditions:
- process startup, source loading and cache temperature separately from steady state;
- proposal generation, candidate validation, ranking/inference, authoritative commit and actual retries;
- fork/restore/isolation, geometry/pathing/visibility, attack resolution, scoring, serialization and event projection;
- successful operations and costly rejected candidates/commits separately;
- game wall time, CPU-seconds/core-hours, peak memory, GPU-seconds/utilization, batch size, storage and concurrency contention.

Record hardware/OS/runtime/dependency/build identities, workload composition (models, terrain, mission, decisions and candidate budgets), seed protocol, cold/warm conditions, completion rate, sample sizes, median/p95/p99/max and uncertainty. Preserve censored timeouts. Report per-game distributions and total attempted/complete games, not only average successful operations. The standing 60s mean/300s observed-max uses its declared reference workload; finite samples are not a universal bound.

Optimize only measured owners, considering shared exact calculations, batching, caching with full semantic identity and invalidation, and exact early rejection. Retain equivalent accepted/rejected rules behavior, isolation, replay and expensive hard cases. Do not lower fidelity, silently raise budgets or expand broad deferred optimization work on the strength of a planning recommendation.

Evaluation uses frozen heuristic baselines, prior model checkpoints and specialist opponents, paired side-swapped scenarios/chance schedules, held-out rosters/missions/layouts when supported, and matchup confidence intervals. Elo is supplementary; specialist attacks are robustness probes, not formal exploitability estimates. Count attempted/completed games, typed failures, invalid proposals, protocol retries, candidate coverage, decision latency, search work and eligible data volume. Do not suppress failed episodes to improve win rate.

Suspicious self-play goes to the existing Core/faction remediation owner with a minimal replay and source-linked invariant. Quarantine affected outcomes and dependent labels, retain diagnostics, repair under a separately authorized engine task and rerun the affected benchmark. AI must not exploit bugs or compensate by altering rules.

Substantial training and evaluations run outside PR CI. Preserve successful covered-shard approval within 27 minutes (1,620 seconds inclusive), timing-only termination strictly after 30 minutes (1,800 seconds), and complete retained results for late passing workloads, which still fail approval. The supervisor includes source history, index construction, mirror, parallel tests and child report finalization; outer cleanup grace is not an approval allowance. Keep twelve shards, the 69% full-package branch-coverage floor, all existing tests/quality requirements and the separate mirror/performance/quality bounds. A future PR still needs the actual-base assessment and serial smoke required by policy, including a documentation PR; this local planning revision does not claim those gates passed.

## 8. Recommendation disposition and review changes

Dispositions apply to the supplied requirements and identifiable claims in the recovered November 5 plans. The separate external evaluation's full original text was not present in this input; no unseen quote or claim is attributed to it.

| Recommendation / claim | Disposition | Treatment |
|---|---|---|
| Engine authority, strict routes, explicit failure | Accepted | Preserve implemented PR2 boundary and ordinary decision authority. |
| Redesign around shared representation rather than compulsory V1 hierarchy | Accepted | Compact shared baseline; goals/hierarchy are measured extensions. |
| A General/Commander enum forces separate models | Rejected | Artifact roles can share one model through explicit interfaces. |
| Explicit candidate generation and coverage | Accepted | Four-stage lifecycle, validated variable-size sets, typed exhaustion and separate generator/ranker metrics. |
| Each rejected internal candidate needs a new live request | Rejected | Internal validation does not commit; only actual protocol retries follow family lifecycle. |
| Eight authoritative retries as a default policy recovery | Rejected | Current strict runner fails committed rejection; first experiment has no retries. |
| Performance/sample efficiency before large self-play | Accepted with scope | Measure real workload; contract and supported local experiments have narrower prerequisites. |
| HTTP timings prove whole-game infeasibility or millions of games are mandatory | Rejected | Historical component evidence cannot quantify that gap. |
| 60-second target is merely aspirational | Rejected | Standing product requirement, unqualified today; preserved with its actual workload/hardware scope. |
| Full-authority fork is sufficient for AI search | Rejected | Separate independent-randomness, visibility and mutable-state boundary required. |
| Every experiment needs a general hidden-state constructor | Rejected | Require only the information model the declared fixture/search needs. |
| All Tactical cards are hidden, or Hidden means secret coordinates | Rejected | Verify phase/pack disclosure; active face-up cards and hidden deck order differ. |
| Win utility replaced by expected VP margin | Rejected | Match outcome primary; margin/scoring auxiliary. |
| PPO, discount per request, universal shallow search depth | Qualified / not selected | Compare data-compatible methods; undiscounted finite-game baseline and budgeted search selected by evidence. |
| Existing TrainingRow fully specifies modern training/replay metadata | Rejected | Preserve its useful core; version minimal typed linkage/target/behavior/scope extensions. |
| Points-only or known-operator update automatically validates old labels | Rejected | Separate initialization, evaluation, transition reuse, re-simulation and deployment. |
| Two certified factions before every learning experiment | Rejected as blanket addition | Preserve actual Core/faction gates and require broader coverage only for broader claims. |
| Human corpus, full-game Daemons readiness or competitive strength already exist | Unverified / not claimed | Verified fixture inventory and explicit readiness/admission gates only. |
| Old phase numbers/counts can be copied from review | Rejected | Registry and maintained roadmap audited; ambiguous subphase mappings remain explicit. |

Original planning revision: verified post-PR2 state; moved performance/data admission earlier; replaced mandatory hierarchy and live-retry assumptions; added candidate, information-safe simulation, learning/provenance and semantic-change contracts; defined a bounded delayed-tradeoff experiment; retained actual gates and targets. Its updated files were this maintained plan, `AI_POLICY_INTERFACE.md`, and the required `performance/change-assessment.json` for publication. That planning revision changed no code, schema, tests, CI, faction data or generated support files.
