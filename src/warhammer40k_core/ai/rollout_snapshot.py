"""Process-local snapshots of a trusted local session for speculative branches."""

from __future__ import annotations

from collections.abc import Mapping
from copy import copy, deepcopy
from dataclasses import dataclass
from functools import partial
from gc import get_referents
from types import MappingProxyType, MethodType
from typing import cast

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.ai.player_policy import PolicyError
from warhammer40k_core.engine.phase import GameLifecycleStage


def _mapping_memo(root: LocalGameSession, *, memo: dict[int, object]) -> dict[int, object]:
    """Copy the backing data of read-only mappings without changing copy dispatch."""
    pending: list[object] = [root]
    proxies: list[tuple[Mapping[object, object], dict[object, object]]] = []
    seen = set(memo)
    # Native event records validate their payloads as JSON when recorded.
    # The regular deepcopy still detaches those payloads for each branch.
    event_log = root.lifecycle.decision_controller.event_log
    seen.update(id(record.payload) for record in event_log.records)
    while pending:
        value = pending.pop()
        identity = id(value)
        if identity in seen:
            continue
        seen.add(identity)
        if isinstance(value, MappingProxyType):
            proxy = cast(Mapping[object, object], value)
            backing: dict[object, object] = {}
            memo[identity] = MappingProxyType(backing)
            proxies.append((proxy, backing))
            pending.extend(proxy.keys())
            pending.extend(proxy.values())
        elif isinstance(value, dict):
            mapping = cast(dict[object, object], value)
            pending.extend(mapping.keys())
            pending.extend(mapping.values())
        elif isinstance(value, (tuple, list, set, frozenset)):
            pending.extend(
                cast(tuple[object, ...] | list[object] | set[object] | frozenset[object], value)
            )
        elif isinstance(value, MethodType):
            pending.append(value.__self__)
        elif isinstance(value, partial) or (
            type(value).__module__.startswith("warhammer40k_core.") and not isinstance(value, type)
        ):
            pending.extend(get_referents(value))
    for proxy, backing in proxies:
        backing.update(deepcopy(dict(proxy), memo))
    return memo


def _copy_session(source: LocalGameSession) -> LocalGameSession:
    shell = copy(source)
    replay_origin = shell._initial_replay_lifecycle_payload  # pyright: ignore[reportPrivateUsage]
    shell._initial_replay_lifecycle_payload = None  # pyright: ignore[reportPrivateUsage]
    # Both caches derive from live state. The dispatch table contains callbacks
    # bound to the lifecycle that built it, including closure-backed callbacks.
    # Let the ordinary lifecycle constructor hook rebind those on the branch.
    shell._persistence_payload_cache = None  # pyright: ignore[reportPrivateUsage]
    shell._viewer_identity_snapshot = None  # pyright: ignore[reportPrivateUsage]
    registry = source.lifecycle._decision_dispatch_registry  # pyright: ignore[reportPrivateUsage]
    memo = _mapping_memo(shell, memo={id(registry): registry})
    branch = deepcopy(shell, memo)
    branch._initial_replay_lifecycle_payload = deepcopy(  # pyright: ignore[reportPrivateUsage]
        replay_origin
    )
    branch.lifecycle.__post_init__()
    return branch


@dataclass(frozen=True, slots=True)
class RolloutSnapshot:
    """Repeatably branch a live game at a decision or terminal boundary.

    Snapshots are private, in-memory copies of trusted process state. They do
    not accept external bytes or provide the checks of persistence restore.
    """

    _session: LocalGameSession

    @classmethod
    def capture(cls, session: LocalGameSession) -> RolloutSnapshot:
        """Store an isolated copy when the live source will advance independently."""
        return cls(cls.branch_from(session))

    @classmethod
    def branch_from(cls, session: LocalGameSession) -> LocalGameSession:
        """Fork a live decision boundary directly without an intermediate copy."""
        if type(session) is not LocalGameSession:
            raise PolicyError("Rollout snapshots require a native LocalGameSession.")
        lifecycle = session.lifecycle
        state = lifecycle.state
        if state is None or (
            lifecycle.pending_decision_request() is None
            and state.stage is not GameLifecycleStage.COMPLETE
        ):
            raise PolicyError("Capture rollout state at a pending decision or completed game.")
        return _copy_session(session)

    def branch(self) -> LocalGameSession:
        """Return an independent local session with fresh derived caches."""
        return self.branch_from(self._session)
