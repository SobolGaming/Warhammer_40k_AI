#!/usr/bin/env bash
set -euo pipefail
mkdir -p reports
capture_resources() {
  phase="$1"
  shift
  if ! uv run --no-sync python -B -m scripts.ci_resource_diagnostics \
    --phase "$phase" --output "reports/resource-${phase}.json" --workload-pid "$$" "$@"; then
    echo "Resource diagnostic capture failed for phase $phase; workload status is unchanged." >&2
  fi
}
finish_resources() {
  workload_status=$?
  trap - EXIT
  capture_resources after --before reports/resource-before.json --workload-status "$workload_status"
  exit "$workload_status"
}
trap finish_resources EXIT
capture_resources before
mapfile -t shard_paths < "$SHARD_MANIFEST"
source_index_deadline="$BEHAVIOR_EXECUTION_DEADLINE"
if [[ "${WH40K_SOURCE_HISTORY_PREVALIDATED:-0}" != "1" ]]; then
  uv run --no-sync python -B -m scripts.validate_source_history
fi
source_index_pid=""
source_index_args=()
finish_source_index_build() {
  if [[ -n "$source_index_pid" ]]; then
    if wait "$source_index_pid"; then
      source_index_pid=""
    else
      source_index_status=$?
      exit "$source_index_status"
    fi
  fi
}
if [[ "$SELECTED_INDEX_CACHE_HIT" != "true" ]]; then
  completion_dir=$(mktemp -d "$RUNNER_TEMP/source-index-completion.XXXXXX")
  uv run --no-sync python -B -m scripts.ci_source_index \
    data/source_snapshots/wahapedia/10th-edition/2026-06-14/json \
    "$SELECTED_ARMY_SOURCE_INDEX" "$completion_dir/result.json" \
    "$SELECTED_INDEX_INPUT_KEY" &
  source_index_pid=$!
  source_index_args=(-p scripts.ci_source_index
    --ci-source-index-result "$completion_dir/result.json"
    --ci-source-index-target "$SELECTED_ARMY_SOURCE_INDEX"
    --ci-source-index-key "$SELECTED_INDEX_INPUT_KEY"
    --ci-source-index-monotonic
    --ci-source-index-deadline "$source_index_deadline")
fi
isolated_status=0
parallel_timing_dir="$TEST_TIMING_DIR"
isolated_case="tests/factions/chaos_daemons/integration/test_cavalcade_v995_roster.py::test_exact_mirror_deploys_all_78_models_and_replays_to_battle"
timed_cases=$(uv run --no-sync python -B -c '
from scripts.live_behavioral_shards import ISOLATED_TIMED_SMOKE_CASES

print("\n".join(sorted(ISOLATED_TIMED_SMOKE_CASES)))
')
timed_cases=$'\n'"$timed_cases"$'\n'
isolated_selectors=()
timed_selectors=()
parallel_paths=()
for selector in "${shard_paths[@]}"; do
  if [[ "$selector" == "$isolated_case" ]]; then
    isolated_selectors+=("$selector")
  elif [[ "$timed_cases" == *$'\n'"$selector"$'\n'* ]]; then
    timed_selectors+=("$selector")
  else
    parallel_paths+=("$selector")
  fi
done
native_owners=(
  "tests/factions/chaos_daemons/integration/test_cavalcade_native_screen_prefix.py"
  "tests/factions/chaos_daemons/integration/test_cavalcade_opening_movement_unit.py"
)
for native_owner in "${native_owners[@]}"; do
  native_count=0
  for selector in "${shard_paths[@]}"; do
    if [[ "$selector" == "$native_owner" ]]; then
      native_count=$((native_count + 1))
    fi
  done
  if (( ${#isolated_selectors[@]} != native_count || native_count > 1 )); then
    echo "Mirror/native checkpoint cohort must be selected together exactly once." >&2
    exit 1
  fi
done
parallel_expected_nodes="${BEHAVIORAL_EXPECTED_NODES:-}"
if (( ${#timed_selectors[@]} )); then
  # Give each pytest worker the exact subset it is responsible for checking.
  lane_manifests=$(mktemp -d "${RUNNER_TEMP:-$PWD/reports}/lane-nodes.XXXXXX")
  uv run --no-sync python -B -c '
import json
import sys
from pathlib import Path

from scripts.live_behavioral_shards import ISOLATED_TIMED_SMOKE_CASES

expected, target = map(Path, sys.argv[1:3])
nodes = json.loads(expected.read_bytes())
if not isinstance(nodes, list) or any(not isinstance(node, str) for node in nodes):
    raise ValueError("Behavioral preflight must contain a list of node IDs.")
if len(nodes) != len(set(nodes)):
    raise ValueError("Behavioral preflight contains duplicate node IDs.")
timed = ISOLATED_TIMED_SMOKE_CASES.intersection(nodes)
if sorted(timed) != sorted(sys.argv[3:]):
    raise ValueError("Timed smoke selectors differ from the behavioral preflight.")
(target / "timed.json").write_text(json.dumps(sorted(timed)), encoding="utf-8")
(target / "parallel.json").write_text(
    json.dumps([node for node in nodes if node not in timed]), encoding="utf-8"
)
' "${BEHAVIORAL_EXPECTED_NODES:?Expected preflight nodes are required}" \
    "$lane_manifests" "${timed_selectors[@]}"
  parallel_expected_nodes="$lane_manifests/parallel.json"
fi
export WH40K_COVERED_FIXTURE_CACHE
WH40K_COVERED_FIXTURE_CACHE=$(mktemp -d "${RUNNER_TEMP:-$PWD/reports}/fixture-checkpoints.XXXXXX")
export WH40K_COVERED_FIXTURE_RUN_ID="${WH40K_COVERED_FIXTURE_CACHE##*/}"
isolation_args=(--deselect "$isolated_case")
coverage_append=()
run_covered_isolated_cases() {
  local lane=$1
  shift
  TEST_TIMING_DIR="$TEST_TIMING_DIR/$lane" \
    uv run --no-sync python -m pytest "$@" "${source_index_args[@]}" "${coverage_append[@]}" \
      -n 1 \
      --dist=worksteal \
      -o faulthandler_timeout=180 \
      -o faulthandler_exit_on_timeout=false \
      --selected-army-source-index="$SELECTED_ARMY_SOURCE_INDEX" \
      --cov=warhammer40k_core \
      --cov-report= \
      --cov-fail-under=0 \
      --durations=100 \
      --durations-min=0.1 \
      --junitxml="reports/behavior-shard-${SHARD_ID}-$lane.xml"
}
if (( ${#isolated_selectors[@]} )); then
  # The isolated mirror publishes the ordinary setup checkpoint for the native modules.
  if BEHAVIORAL_ISOLATED_MIRROR=1 run_covered_isolated_cases isolated-mirror "${isolated_selectors[@]}"; then
    echo "Isolated covered setup cases passed."
  else
    isolated_status=$?
  fi
  coverage_append=(--cov-append)
  parallel_timing_dir="$TEST_TIMING_DIR/remainder"
  finish_source_index_build
fi
if (( ${#timed_selectors[@]} )); then
  finish_source_index_build
  if BEHAVIORAL_EXPECTED_NODES="$lane_manifests/timed.json" \
    run_covered_isolated_cases isolated-smokes "${timed_selectors[@]}"; then
    echo "Isolated timed smoke cases passed."
  else
    isolated_status=$?
  fi
  coverage_append=(--cov-append)
  parallel_timing_dir="$TEST_TIMING_DIR/remainder"
  for selector in "${timed_selectors[@]}"; do
    isolation_args+=(--deselect "$selector")
  done
fi
parallel_status=0
if (( ${#parallel_paths[@]} )); then
  if TEST_TIMING_DIR="$parallel_timing_dir" \
    BEHAVIORAL_EXPECTED_NODES="$parallel_expected_nodes" \
    uv run --no-sync python -m pytest "${parallel_paths[@]}" "${isolation_args[@]}" "${coverage_append[@]}" \
    "${source_index_args[@]}" \
    -n auto \
    --dist=worksteal \
    -o faulthandler_timeout=180 \
    -o faulthandler_exit_on_timeout=false \
    --selected-army-source-index="$SELECTED_ARMY_SOURCE_INDEX" \
    --cov=warhammer40k_core \
    --cov-report= \
    --cov-fail-under=0 \
    --durations=100 \
    --durations-min=0.1 \
    --junitxml="reports/behavior-shard-${SHARD_ID}.xml"; then
    echo "Parallel shard cases passed."
  else
    parallel_status=$?
  fi
fi
finish_source_index_build
if (( isolated_status != 0 || parallel_status != 0 )); then
  exit 1
fi
