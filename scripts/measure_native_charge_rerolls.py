"""Measure matched native optional Charge reroll and checkpoint paths."""

from __future__ import annotations

import json
import time
from collections.abc import Callable

from tests.unit.test_charge_rerolls import (
    test_heroic_native_reroll_restores_replays_and_never_spends_second_cp,
    test_ordinary_native_reroll_precedes_command_and_prevents_rerolling_twice,
)

from scripts.measure_order65 import _host_inventory
from warhammer40k_core.build_identity import verified_engine_build_identity

WORKLOAD = "native-charge-reroll-choice-restore-replay-v1"
SAMPLES = 3


def _time(operation: Callable[[bool], None], accept: bool) -> list[float]:
    samples = []
    for _ in range(SAMPLES):
        start = time.perf_counter()
        operation(accept)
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
                    "ordinary-native-accept": _time(
                        test_ordinary_native_reroll_precedes_command_and_prevents_rerolling_twice,
                        True,
                    ),
                    "ordinary-native-decline-command": _time(
                        test_ordinary_native_reroll_precedes_command_and_prevents_rerolling_twice,
                        False,
                    ),
                    "heroic-native-accept-restore": _time(
                        test_heroic_native_reroll_restores_replays_and_never_spends_second_cp,
                        True,
                    ),
                    "heroic-native-decline-restore": _time(
                        test_heroic_native_reroll_restores_replays_and_never_spends_second_cp,
                        False,
                    ),
                },
            }
        )
    )


if __name__ == "__main__":
    main()
