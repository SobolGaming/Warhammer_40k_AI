"""Temporary replay verification releases its native decision handlers on exit."""

from weakref import ReferenceType, ref

import pytest

from tests.shared.category_migration.phase9b_lifecycle import _start_lifecycle
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.setup_flow import SECONDARY_MISSION_DECISION_TYPE


def test_replay_verification_scope_releases_handlers_on_exception() -> None:
    lifecycle = _start_lifecycle()
    pending = lifecycle.pending_decision_request()
    handler: ReferenceType[object] | None = None

    def stop_verification() -> None:
        nonlocal handler
        with GameLifecycle.replay_verification_scope(lifecycle.to_payload()) as verification:
            assert verification.pending_decision_request() == pending
            registry = verification._decision_dispatch_registry  # pyright: ignore[reportPrivateUsage]
            handler = ref(registry.handler_for(SECONDARY_MISSION_DECISION_TYPE).pre_validator)
            assert handler() is not None
            del registry
            raise RuntimeError("verification stopped")

    with pytest.raises(RuntimeError, match="verification stopped"):
        stop_verification()

    assert handler is not None
    assert handler() is None
    assert lifecycle.pending_decision_request() == pending
