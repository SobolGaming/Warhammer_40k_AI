# Approved review policy for subsequent remediation orders

The repository owner approved this policy on 30 September 2026 during Order101.
It applies to subsequent orders, beginning with `THROUGHPUT-AFTER-101`, then
Order102 onward. Order101 finishes under its existing acceptance and review gates.

Prioritize complete playable rules and faction support. This priority does not
expand an order's authorized implementation scope, authorize prohibited content,
or present load-only faction content as implemented gameplay.


## Temporary covered-workload timing policy - 15 December 2026

Covered behavioral CI requires successful completion within 45 minutes (2,700 seconds
inclusive). The supervisor allows execution through exactly 50 minutes, with termination
only when elapsed time exceeds 3,000 seconds. This supersedes the earlier timing
amendments, including the temporary 40/45-minute policy, for current execution.
Revisit these limits after World Eaters and Emperor’s Children faction closure
(Q7/Q9).

The same monotonic clock includes source/history/index setup, isolated cases,
parallel tests and report finalization. Late passing, failed and incomplete workloads
still fail approval; retain complete or available partial diagnostics truthfully.
The covered step has a 52-minute cleanup/reporting guard; the 55-minute job guard
also leaves setup and upload time. Neither is an approval allowance.

Raise the combined full-package branch coverage floor from 69% to 72% using the
same calculation and precision. Keep all selected cases,
fixture/trust checks, subprocess cleanup, CPU/wall telemetry, the 120-second mirror,
180-second serial performance smoke and 600-second quality limits unchanged.
Historical observations, receipts and their original budgets remain unchanged;
this amendment does not turn an earlier failed run into a pass.

The owner approved sixteen behavioral jobs on 29 December 2026.
CI discovers behavioral tests from the current checkout and assigns each
collected node exactly once to sixteen jobs. Weekly successful default-branch
runs publish timing hints. New nodes can merge using the default weight, and
faction and AI test additions can run independently from the same base. Review
the actual merged checkout for behavior, typing, imports and contract
compatibility. The exact quality contexts and covered-shard approval, execution
and coverage limits still apply.

For hot-path or unclassified diffs, keep the exact-base assessment, matched
comparisons for affected workloads, and serial smoke. Other diffs produce an
explicit scope receipt checked by the same code-quality aggregate. The
[performance policy](performance/PERFORMANCE_POLICY.md) records the scope rules.

## Blocking findings

Block on incorrect rules, normal legal gameplay failures, and save/load or replay
failures reproducible from engine-generated valid state. Explicitly required
trust-boundary failures also block. Every blocking finding must state:

1. The reproduced entry path and exact reviewed head.
2. The concrete user impact.
3. Whether normal engine-generated state reaches the failure, including evidence
   and any unproven step.
4. The violated order acceptance requirement or explicitly required supported-input
   boundary.

A source suspicion or hypothetical attack is not a reproduced normal-play defect.
Distinguish incorrect rules, normal gameplay, genuine save/load/replay, supported
input validation, and manually modified historical state in the report.

## Separately queued work

Queue deeper tamper resistance and coordinated hand-edited-history findings as
separate integrity-hardening work when no normal path or necessary supported-input
boundary is demonstrated. Preserve the reproduction and evidence without claiming
the queued issue is fixed or that snapshot integrity is universally certified.
The queue is not authorization to implement or merge that work silently.

Keep review focused on the order's acceptance criteria and affected behavior.
Expanding implementation or blocking scope requires an explicit decision. A
reviewer must identify the new scope and why the current acceptance requirement
cannot be completed locally before asking for expansion.

## Pull request validation and delivery gates

Faction-content, RuleIR/catalog and AI PRs use one implementation pass on any
approved coding agent or model at Standard (1x) speed. Before opening a draft,
run Ruff lint and format checks, mypy, Pyright, import lint and focused pytest
with `--no-cov` in one final pass. Record the exact head and base, check outcomes,
applicable performance evidence and any pending evidence in the draft. Draft
CI runs the applicable hosted quality checks.

Require independent coding review and a separate parent audit when a PR
modifies `src/warhammer40k_core/geometry/`, `src/warhammer40k_core/core/`,
`src/warhammer40k_core/engine/lifecycle.py`, or adapter security or redaction
contracts. This applies to mixed diffs as well. Run any required coding review
alongside local validation and any required parent audit alongside hosted CI.

Promote one PR at a time to ready for review for the full hosted run. Before doing
so, bring the PR onto current main and verify the committed behavioral selectors
and measured scheduling inventory. Merge requires all applicable independent
reviews and GitHub checks for the final head and actual base, including the
complete sixteen-shard behavioral suite and combined full-package branch coverage
of at least 72%.
The complete local covered profile is available for scheduling evidence and
diagnosis. Local focused results and scheduling evidence are recorded separately
from hosted coverage and complete-suite outcomes.

Preserve required regression tests, positive legal-path controls, truthful source
evidence, shared engine authority and all quality, generated, contract, package,
performance and branch protection gates. Refresh stale reviews and applicable
evidence when the head or base changes. This policy grants no merge authorization
by itself.

## Required prompt text

Include the following with the order's explicit acceptance criteria in the
implementation prompt and in any required review and parent audit:

> Apply `docs/SEQUENTIAL_REMEDIATION_REVIEW_POLICY.md`. Prioritize the complete
> playable behavior in this order. Block on incorrect rules, normal legal-play
> failures, engine-generated valid-state save/load/replay failures, and explicitly
> required trust-boundary failures. For each blocker provide the reproduced entry
> path, impact, normal reachability and violated acceptance requirement. Queue
> coordinated hand-edited-history hardening separately when no necessary supported
> input boundary or normal path is demonstrated. Keep scope within this order;
> expansion requires an explicit decision. Preserve positive controls, regression
> tests, source truthfulness and every required local/remote exact-head gate.

For each required review, the author provides the selected source obligations,
affected owners, consumer paths, supported input boundaries, pending checks and
exact base and head. Reviewers independently derive requirements from that evidence.

## Roadmap completion record

Every implementation PR must update its own Orders-table **How it is currently
done** cell in `CORE_RULES_REMEDIATION_ROADMAP.md` before the final input freeze.
Replace generic audit-gap text with the concrete prior behavior and the resulting
shared implementation, grounded in the scoped source, code and tests. Preserve
unrelated table content and carry this requirement into the next-order handoff.

## Historical coverage and delivery notes

Keep automatic evidence capture off the critical path and preserve the required
check outcomes. Report the execution settings and durations that can be verified.

On 29 October 2026, the owner raised the temporary coverage floor to 64%
(from the 50% floor approved on 28 October),
superseding the active 85% requirement. Coverage still measures the complete
warhammer40k_core package with branches; the denominator and default omissions
and exclusions are unchanged. CI must combine all required successful behavioral
shards before enforcing the threshold. Retained test failures and every other
required gate continue to block merge. This authorization is not a coverage,
CI, publication or merge success claim.

Post-merge coverage work must rebuild coverage and restore the 85% requirement
in configuration, CI and active documented commands. Historical 85% receipts,
source pins and prior qualification records retain their original meaning and
bytes; the temporary floor does not reclassify a historical failure as a pass.

For these bounded repairs, the default performance evidence is the existing
serial current-runtime smoke and exact-base assessment. Detailed benchmarks are
required for deliberate performance changes or a demonstrated serious regression.
Preserve historical measurements and live semantic/work/cache checks. This
owner direction supersedes broader comparison defaults, without extending the
Order 103-only numerical exception or claiming full-game performance certification.

For the next few orders, retain timestamped phase transitions and actual command
durations, review findings and their normal reachability, repair/revalidation
cycles, invalidated evidence, interruptions and first/final head identities. Track
elapsed time and rework separately. Concurrent command sums are not wall time;
unknown active time remains unknown. Evaluate measured results before claiming a
throughput or quality improvement.

## PR591 prototype cutover exception — 28 October 2026

The owner explicitly approved removing fresh comparative benchmark evidence as
a prerequisite for this cutover and deferring the exact 260 comparison/preservation
quality cases recorded in the cutover ledger. Preserve historical reports with
their original outcomes; deferred comparisons and checks are not passing results.
All 4,886 selected gameplay cases remain required. Keep active quality, both type
checkers, lint, source/dependency integrity and the serial absolute performance
smoke with its unchanged 180-second complete-command allowance.

For this PR only, focused local checks plus the required hosted twelve covered
shards replace the duplicate complete local covered run. The hosted shards must
all succeed and their combined full-package branch coverage must meet 64%. No
local partial result substitutes for that gate. Preserve all other required CI
checks and branch protections. Restore 85% through the documented post-merge work.

On 29 October 2026, the owner separately approved deferring the exact 103
historical-preservation controls in addition to the prior 157 comparison controls.
The 260-case list remains finite and code-pinned. These include adversarial checks
of retained historical helpers; they are not passing results. Keep helper code,
active production and preflight/postflight validators, 1,848 active quality checks
and all 4,886 selected gameplay cases. No additional omission is authorized.

## Coverage floor update — 1 November 2026

After Defiler PR604, the owner directed raising the active coverage requirement
from 64% to 65%. Configuration, the combined CI coverage gate and active local
commands enforce 65%. Full-package branch measurement, default omissions and
exclusions, required behavioral selection, the exact 260 deferred quality cases,
and all timing budgets remain unchanged. Later coverage work must restore 85%.

The PR591 cutover ledger and its authenticated 64% field remain historical source
records. Their admission checks retain that exact value; they do not configure the
active coverage threshold. Prior measurements, approvals and qualification records
retain their original meaning. This update does not claim any gate has passed.

## CI and coverage update - 6 November 2026

The owner approved a thirteen-minute CI goal and raised the active coverage
threshold from 65% to 66.5%. Behavioral source-index setup and covered execution
use a 780-second step cutoff. Local configuration, documented commands and the
combined CI coverage gate enforce 66.5%, with two decimal places so the fractional
boundary is checked precisely.

Full-package branch measurement, the selected tests, coverage omissions and
exclusions, the exact 260 deferred quality cases, the 120-second bounded mirror
runner, performance comparisons and every other delivery gate remain unchanged.
The separate 180-second complete performance command and 600-second quality-lane
limits remain in force. Post-merge coverage work must still restore 85%.
Historical records retain their original thresholds and outcomes; no prior failed
CI run is reclassified. A per-step cutoff does not prove the end-to-end CI goal.

The owner's subsequent conditional authorization took effect after behavioral
shard 12 in run 42285919569 completed all 259 cases but timed out during
finalization at thirteen minutes. The active CI goal and behavioral setup/test
cutoff are now fourteen minutes (840 seconds), superseding the earlier
thirteen-minute limit. The 66.5% coverage floor, complete branch denominator,
selected cases, exact 260 deferrals, 120-second mirror runner, 180-second serial
smoke, 600-second quality limits and every other check remain required. Earlier
failed runs retain their original outcomes; this update is not a qualification
claim.

## CI and coverage update - 9 November 2026

After PR647, the owner directed raising the active full-package branch-coverage
floor from 66.5% to 67% and allowing a fifteen-minute CI limit. Configuration,
active local commands and the combined CI coverage gate enforce 67%, retaining
two decimal places. The behavioral source-index setup and covered-test step,
including its internal source-index deadline, now allow 900 seconds. The total
CI goal is fifteen minutes; a per-step cutoff does not prove that goal passed.

The complete branch denominator, selected tests and inventories, omissions and
exclusions, exact 260 deferred quality cases, 120-second bounded mirror runner,
180-second serial performance command and 600-second quality limits remain
unchanged. Exact-base assessment, applicable independent reviews and all other
required local and remote gates remain mandatory. Later coverage work must restore 85%.

Earlier thresholds and outcomes remain historical. PR647 main run 42625649279
attempts 1 and 2 failed behavioral shard 8 at the fourteen-minute limit; combined
coverage did not run. Incomplete worker progress journals do not establish
completed tests or passing coverage. This policy update does not reclassify those
failures or establish that the fifteen-minute limit is sufficient.

## Covered-shard timing amendment - 9 November 2026

The owner's subsequent direction supersedes the fifteen-minute timing target
above. Every covered behavioral shard must complete successfully within 18 minutes
(1,080 seconds inclusive) for approval. Timing alone must not terminate a running
shard at that approval boundary: execution is allowed through exactly 30 minutes,
with process-group termination only when elapsed time exceeds 1,800 seconds.

A shard whose tests pass after 18 minutes still fails approval. Preserve its full
JUnit, coverage and timing results. On termination or failure, preserve available
logs, progress journals, partial reports and coverage fragments as diagnostics;
never fabricate completed tests, complete coverage or a passing timing result.
The combined coverage gate continues to fail if any shard is late, failed or
incomplete, even when available tests passed.

One monotonic supervisor clock includes source-history validation, source-index
construction, the isolated mirror, parallel tests and child report finalization.
The cold construction barrier consumes the same exact monotonic execution deadline.
Supervisor diagnostic copying/log replay is recorded separately from observed
workload completion. The workflow's 32-minute outer safety guard supplies cleanup
and reporting grace; it is not an approval allowance.

Keep twelve shards, all existing behavioral tests, the complete 67% branch
coverage floor, mirror 120-second bound, serial performance 180-second bound and
quality 600-second limits. Verify exact boundaries, late passing-test result
retention, descendant cleanup and partial-result failure behavior. Report observed
durations separately from limits. Earlier fifteen-minute timeout records remain
historical failures and do not reveal when unfinished tests would have completed.

## Covered-shard timing amendment - 11 November 2026

The November 11, 14, 15 and 22 records below describe requirements at the time. The
28 November section above governs the current local-versus-hosted PR sequence.

After the current hosted run `43105204846` and concurrent local covered run
finished, the owner raised covered behavioral approval to 27 minutes
(1,620 seconds inclusive). This supersedes the active 18-minute approval target
above. Timing alone still permits execution through exactly 30 minutes and
terminates the owned process group only when elapsed time exceeds 1,800 seconds.
A successful workload completing after 1,620 seconds fails approval while its
complete results are retained. Failed, interrupted, terminated or incomplete
workloads still fail, and the combined coverage gate still requires every shard
to succeed. The monotonic clock scope and 32-minute outer cleanup guard are unchanged.

Earlier 1,080-second receipts, validators of that historical evidence and all
original run outcomes remain unchanged; this amendment does not reclassify any
prior failure. The accepted allocation retains its finite 1,076 / 1,054 / 1,050
planning budgets on their original 18-minute basis. Keep all 6,282 behavioral
cases, twelve shards, four hosted workers, local 32-worker qualification, 67%
full-package branch coverage, exact 260 deferred quality cases, mirror 120-second
bound, serial performance 180-second bound and quality 600-second limits. Fresh
local and hosted gates and any required reviews must apply to the exact head.

## Current planning amendment - 14 November 2026

The owner authorized a bounded adjustment to empirical current scheduling estimates
instead of prolonged marginal allocation tuning. The current compatibility descriptor
now declares `native-serial-current-planning-v1`: all ten current projections use a
1,350-second planning ceiling, rounded to a 30-second boundary, while retaining the
existing twelve-shard assignment. The 270-second gap to actual approval is a planning
allowance, not guaranteed runtime headroom or a passing timing result. The projections
combine historical case, setup and role-residual observations with the separately
source-bound local native serial context; they are neither physical lower bounds nor
new hosted measurements.

This amendment supersedes only the requirement that the current derived assignment
use the original 1,076 / 1,054 / 1,050 planning budgets. Historical constants, allocator
behavior, source snapshots, costs, receipts and outcomes remain unchanged, as do the
maximum-of-current-and-historical dispatch hints. The complete current baseline and
both native serial observations retain their original producers and contexts.

Actual covered execution must still pass within 1,620 seconds inclusive; timing alone
terminates the owned process group only above 1,800 seconds. Keep all 6,331 behavioral
cases, 508 selectors, twelve shards, four hosted workers, local 32-worker qualification,
67% full-package branch coverage, the unchanged 120-second bounded runner, 180-second
serial performance command and 600-second quality limits. All required exact-head
local and hosted gates and applicable independent reviews remain mandatory. This
planning change does not approve a workload, reclassify any prior failure or
establish hosted robustness.

## Current planning alignment - 15 November 2026

The owner aligned the internal current planning ceiling with the approved covered
execution limit. `native-serial-current-planning-v2` uses 1,620 seconds for all ten
current projections, retaining the existing twelve-shard assignment and leaving
no planning gap below actual approval. This supersedes only the current 1,350-second
forecast ceiling in the 14 November amendment. A passing forecast is not execution
qualification or a runtime guarantee.

Actual covered approval remains successful completion within 1,620 seconds inclusive.
Timing alone still permits execution through exactly 1,800 seconds, with termination
only above that boundary. Keep all 6,331 behavioral cases, 508 selectors, twelve shards,
four hosted workers, local 32-worker qualification, 67% full-package branch coverage,
the 120-second bounded runner, 180-second serial performance command and 600-second
quality limits. Fresh exact-head local and hosted gates and applicable independent
reviews remain required. No actual allowed runtime or hard-stop limit increases.

Historical constants, source snapshots, costs, observations, memberships and outcomes
retain their original meaning. The maximum-of-current-and-pinned-historical dispatch
rule is unchanged; no prior local dispatch floors or retrospective passing outcomes
are introduced by this alignment.

## Combined coverage floor amendment - 22 November 2026

The owner raised the required combined full-package coverage floor to 68%.
The ready pull-request `coverage-gate` and the complete local covered profile
enforce 68% with branch measurement and two-decimal reporting. The measured
package, selected behavioral cases, exclusions, twelve shards and existing
timing limits remain in force. The earlier 67% threshold and its recorded
results retain their original meaning.


## Combined coverage floor amendment - 28 November 2026

The owner raised the required combined full-package branch coverage floor to
69% on 28 November. The ready pull-request coverage gate and the complete local
covered profile enforced it with two-decimal reporting. The 15 December amendment
supersedes this floor and preserves the original results.
