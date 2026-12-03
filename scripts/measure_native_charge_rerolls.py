"""Measure matched native Charge roll, reroll choice and checkpoint paths."""

from __future__ import annotations

import json
import time
from collections.abc import Callable

from tests.phase15a_charge_test_support import (
    _conditional_charge_lifecycle,
    _conditional_charge_pair_options,
    _decision_request,
    _submit_option,
)
from tests.rules.section11.test_connected_endpoints import (
    test_named_ruleset_charge_completion_survives_persistence,
)
from tests.rules.section11.test_required_target_protocol import (
    test_source_backed_conditional_charge_selects_pair_and_round_trips_required_target,
)

from scripts.measure_order65 import _host_inventory
from warhammer40k_core.build_identity import verified_engine_build_identity
from warhammer40k_core.engine.dice import DICE_REROLL_DECISION_TYPE
from warhammer40k_core.engine.phase import LifecycleStatusKind

WORKLOAD = "native-charge-reroll-choice-restore-replay-v1"
SAMPLES = 3


def _accept_source_backed_charge_reroll() -> None:
    lifecycle, units = _conditional_charge_lifecycle(game_id="matched-native-charge-reroll")
    selection = _decision_request(lifecycle.advance_until_decision_or_terminal())
    grant = _decision_request(
        _submit_option(
            lifecycle,
            request=selection,
            option_id=units["charger"].unit_instance_id,
            result_id="matched-charge:select",
        )
    )
    pair = _conditional_charge_pair_options(grant)[units["enemy-1"].unit_instance_id]
    option_id = pair["hook_id"]
    assert isinstance(option_id, str)
    reroll = _decision_request(
        _submit_option(
            lifecycle, request=grant, option_id=option_id, result_id="matched-charge:grant"
        )
    )
    assert reroll.decision_type == DICE_REROLL_DECISION_TYPE
    status = _submit_option(
        lifecycle, request=reroll, option_id="reroll:0,1", result_id="matched-charge:reroll"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    assert not (
        status.decision_request is not None
        and status.decision_request.decision_type == DICE_REROLL_DECISION_TYPE
    )


def _time(operation: Callable[[], None]) -> list[float]:
    samples = []
    for _ in range(SAMPLES):
        start = time.perf_counter()
        operation()
        samples.append(time.perf_counter() - start)
    return samples


def main() -> None:
    cpu, memory = _host_inventory()
    print(
        json.dumps(
            {
                "runtime_build_id": verified_engine_build_identity().build_id,
                "cpu": cpu,
                "memory_bytes": memory,
                "samples": {
                    "conditional-accept": _time(_accept_source_backed_charge_reroll),
                    "conditional-decline-restore": _time(
                        test_source_backed_conditional_charge_selects_pair_and_round_trips_required_target
                    ),
                    "named-charge-persistence": _time(
                        test_named_ruleset_charge_completion_survives_persistence
                    ),
                },
            }
        )
    )


if __name__ == "__main__":
    main()
