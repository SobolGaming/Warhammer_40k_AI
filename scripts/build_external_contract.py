from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from export_ui_contract_fixtures import (
    build_local_session_at_movement_request,
    export_ui_contract_files,
)
from external_contract_session_examples import phase18e_session_examples
from jsonschema import Draft202012Validator
from proposal_source_index import ProposalSourceIndex
from referencing import Resource
from referencing.jsonschema import DRAFT202012, EMPTY_REGISTRY, Schema, SchemaRegistry
from tacoma_2026_source_audit import TacomaSourceAudit

from warhammer40k_core.adapters import capability_manifest, session_protocol, session_recovery
from warhammer40k_core.adapters.access_control import (
    DEV_ADMIN_TOKEN,
    DEV_PLAYER_A_TOKEN,
    DEV_PLAYER_B_TOKEN,
    bearer_authorization,
)
from warhammer40k_core.adapters.capability_manifest import (
    CAPABILITY_MANIFEST_SCHEMA_SHA256,
    CAPABILITY_MANIFEST_SCHEMA_VERSION,
)
from warhammer40k_core.adapters.contracts import AdapterGameSession
from warhammer40k_core.adapters.external_contract import (
    CREATE_SESSION_SCHEMA_VERSION,
    DECISION_FAMILY_COVERAGE_SCHEMA_VERSION,
    DECISION_REQUEST_VIEW_SCHEMA_VERSION,
    ERROR_ENVELOPE_SCHEMA_VERSION,
    EVENT_STREAM_DELTA_SCHEMA_VERSION,
    EXTERNAL_CONTRACT_VERSION,
    FINITE_SUBMISSION_SCHEMA_VERSION,
    LIFECYCLE_STATUS_SCHEMA_VERSION,
    PARAMETERIZED_SUBMISSION_SCHEMA_VERSION,
    SESSION_COMMAND_ENVELOPE_SCHEMA_VERSION,
    SESSION_COMMAND_OUTCOME_SCHEMA_VERSION,
    SESSION_COMMAND_RESULT_SCHEMA_VERSION,
    SESSION_CREATE_SCHEMA_VERSION,
    SESSION_METADATA_SCHEMA_VERSION,
    SESSION_PERSISTENCE_SCHEMA_VERSION,
    SESSION_PROJECTION_SCHEMA_VERSION,
)
from warhammer40k_core.adapters.projection import (
    PROJECTION_SCHEMA_VERSION,
    RULES_CATALOG_VIEW_SCHEMA_VERSION,
)
from warhammer40k_core.adapters.redaction import HIDDEN_DECISION_TYPE
from warhammer40k_core.adapters.server import AdapterGameServer, ServerResponse
from warhammer40k_core.adapters.session_events import SessionCursorCodec
from warhammer40k_core.adapters.setup_smoke import canonical_setup_prebattle_smoke_config
from warhammer40k_core.adapters.support_profile import SUPPORT_PROFILE_SCHEMA_VERSION
from warhammer40k_core.build_identity import ENGINE_BUILD_ID_PREFIX, current_engine_build_id
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.decision_request import (
    DecisionOption,
    DecisionRequest,
    parameterized_decision_option,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.interaction_metadata import (
    INTERACTION_ANNOTATED_REQUEST_SCHEMA_VERSION,
    INTERACTION_DESCRIPTOR_SCHEMA_VERSION,
    InteractionKind,
    ParameterizedRequestLayout,
    interaction_annotated_decision_request_payload,
    parameterized_request_layout,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.replay import REPLAY_ARTIFACT_SCHEMA_VERSION
from warhammer40k_core.engine.stratagems import (
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemEligibilityContext,
    StratagemTargetBinding,
    StratagemTargetKind,
    StratagemTargetProposal,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.weapon_abilities import WEAPON_ABILITY_SELECTION_DECISION_TYPE

# The examples document the build-ID shape and retain a stable example value.
# Live session creation and recovery continue to verify the actual runtime ID.
_EXAMPLE_BUILD_ID = (
    ENGINE_BUILD_ID_PREFIX + "730bd603be5fa6d67b3b9460ce47902c57da9639759263b892c67810e4b21051"
)

ROOT = Path(__file__).resolve().parents[1]
_GENERATED_OUTPUT_ROOT_ENV = "_WARHAMMER40K_EXTERNAL_CONTRACT_OUTPUT_ROOT"
_GENERATED_CONTRACT_SUBTREES = (Path("examples"),)
_GENERATED_CONTRACT_FILES = (Path("manifest.json"),)
GENERATED_OUTPUT_ROOT = Path(os.environ.get(_GENERATED_OUTPUT_ROOT_ENV, ROOT)).resolve()
CONTRACT_ROOT = GENERATED_OUTPUT_ROOT / "contracts"
SCHEMA_DIR = CONTRACT_ROOT / "schemas"
EXAMPLE_DIR = CONTRACT_ROOT / "examples"
PROJECTION_EXAMPLE_DIR = EXAMPLE_DIR / "projections"
BATTLEFIELD_EXAMPLE_DIR = EXAMPLE_DIR / "battlefield"
DECISION_EXAMPLE_DIR = EXAMPLE_DIR / "decisions"
PROPOSAL_EXAMPLE_DIR = DECISION_EXAMPLE_DIR / "proposals"
PARAMETERIZED_EXAMPLE_DIR = DECISION_EXAMPLE_DIR / "parameterized"
DECISION_FAMILY_EXAMPLE_DIR = DECISION_EXAMPLE_DIR / "families"
EVENT_EXAMPLE_DIR = EXAMPLE_DIR / "events"
ERROR_EXAMPLE_DIR = EXAMPLE_DIR / "errors"
STATUS_EXAMPLE_DIR = EXAMPLE_DIR / "statuses"
SESSION_EXAMPLE_DIR = EXAMPLE_DIR / "sessions"
PERSISTENCE_EXAMPLE_DIR = EXAMPLE_DIR / "persistence"
COMPATIBILITY_DIR = CONTRACT_ROOT / "compatibility"
MANIFEST_PATH = CONTRACT_ROOT / "manifest.json"
OPENAPI_PATH = CONTRACT_ROOT / "openapi.yaml"
SRC_ROOT = ROOT / "src" / "warhammer40k_core"
_PROPOSAL_SOURCE_INDEX = ProposalSourceIndex()
_SPECIAL_PARAMETERIZED_PAYLOAD_KINDS = frozenset(
    {
        "cult_ambush_marker_placement",
        "cult_ambush_no_marker",
        "dice_reroll_components",
        "submit_faction_rule_battle_round_quantity",
        "submit_return_on_death_placement",
    }
)

PRIMARY_SCHEMA_NAMES = frozenset(
    {
        "annotated-decision-request.schema.json",
        "capability-manifest.schema.json",
        "create-session.schema.json",
        "decision-request-view.schema.json",
        "error-envelope.schema.json",
        "event-delta.schema.json",
        "finite-submission.schema.json",
        "game-view.schema.json",
        "interaction-descriptor.schema.json",
        "interaction-conformance.schema.json",
        "lifecycle-status.schema.json",
        "parameterized-submission.schema.json",
        "proposal-payload.schema.json",
        "replay-metadata.schema.json",
        "rules-catalog.schema.json",
        "support-profile.schema.json",
        "session-command-result.schema.json",
        "session-command-envelope.schema.json",
        "session-command-outcome.schema.json",
        "session-create.schema.json",
        "session-metadata.schema.json",
        "session-projection.schema.json",
    }
)
PAYLOAD_SCHEMA_VERSION_BY_NAME = {
    "capability-manifest.schema.json": (
        "schema_version",
        CAPABILITY_MANIFEST_SCHEMA_VERSION,
    ),
    "create-session.schema.json": ("schema_version", CREATE_SESSION_SCHEMA_VERSION),
    "decision-family-coverage.schema.json": (
        "schema_version",
        DECISION_FAMILY_COVERAGE_SCHEMA_VERSION,
    ),
    "decision-request-view.schema.json": (
        "schema_version",
        DECISION_REQUEST_VIEW_SCHEMA_VERSION,
    ),
    "error-envelope.schema.json": ("schema_version", ERROR_ENVELOPE_SCHEMA_VERSION),
    "event-delta.schema.json": ("schema_version", EVENT_STREAM_DELTA_SCHEMA_VERSION),
    "finite-submission.schema.json": ("schema_version", FINITE_SUBMISSION_SCHEMA_VERSION),
    "game-view.schema.json": ("projection_schema", PROJECTION_SCHEMA_VERSION),
    "interaction-descriptor.schema.json": (
        "schema_version",
        INTERACTION_DESCRIPTOR_SCHEMA_VERSION,
    ),
    "annotated-decision-request.schema.json": (
        "schema_version",
        INTERACTION_ANNOTATED_REQUEST_SCHEMA_VERSION,
    ),
    "lifecycle-status.schema.json": ("schema_version", LIFECYCLE_STATUS_SCHEMA_VERSION),
    "parameterized-submission.schema.json": (
        "schema_version",
        PARAMETERIZED_SUBMISSION_SCHEMA_VERSION,
    ),
    "replay-metadata.schema.json": ("schema_version", REPLAY_ARTIFACT_SCHEMA_VERSION),
    "rules-catalog.schema.json": (
        "projection_schema",
        RULES_CATALOG_VIEW_SCHEMA_VERSION,
    ),
    "support-profile.schema.json": ("schema_version", SUPPORT_PROFILE_SCHEMA_VERSION),
    "session-command-result.schema.json": (
        "schema_version",
        SESSION_COMMAND_RESULT_SCHEMA_VERSION,
    ),
    "session-command-envelope.schema.json": (
        "schema_version",
        SESSION_COMMAND_ENVELOPE_SCHEMA_VERSION,
    ),
    "session-command-outcome.schema.json": (
        "schema_version",
        SESSION_COMMAND_OUTCOME_SCHEMA_VERSION,
    ),
    "session-create.schema.json": ("schema_version", SESSION_CREATE_SCHEMA_VERSION),
    "session-metadata.schema.json": ("schema_version", SESSION_METADATA_SCHEMA_VERSION),
    "session-persistence.schema.json": (
        "schema_version",
        SESSION_PERSISTENCE_SCHEMA_VERSION,
    ),
    "session-projection.schema.json": (
        "schema_version",
        SESSION_PROJECTION_SCHEMA_VERSION,
    ),
}


class ExternalContractError(ValueError):
    """Raised when the committed external contract bundle is invalid or drifted."""


@contextmanager
def _example_build_identity() -> Iterator[None]:
    """Use the sample ID for example generation, before deriving scoped hashes."""
    runtime_id = current_engine_build_id()
    if (runtime_id, runtime_id, runtime_id) != (
        session_protocol.ENGINE_BUILD_ID,
        session_recovery.ENGINE_BUILD_ID,
        capability_manifest.ENGINE_BUILD_ID,
    ):
        raise ExternalContractError("Contract example generation requires the verified runtime.")
    session_protocol.ENGINE_BUILD_ID = _EXAMPLE_BUILD_ID
    session_recovery.ENGINE_BUILD_ID = _EXAMPLE_BUILD_ID
    capability_manifest.ENGINE_BUILD_ID = _EXAMPLE_BUILD_ID
    try:
        yield
    finally:
        session_protocol.ENGINE_BUILD_ID = runtime_id
        session_recovery.ENGINE_BUILD_ID = runtime_id
        capability_manifest.ENGINE_BUILD_ID = runtime_id


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build or verify the versioned Phase 18D-18L contract bundle."
    )
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--write-baseline", action="store_true")
    parser.add_argument("--base-ref")
    args = parser.parse_args()
    if args.check and args.write_baseline:
        raise ExternalContractError("--check and --write-baseline are mutually exclusive.")
    source_audit = TacomaSourceAudit()
    if args.check:
        _verify_regenerated_contract_bundle()
        verify_contract_bundle(base_ref=args.base_ref, source_audit=source_audit)
        return 0
    if args.write_baseline:
        _new_compatibility_baseline_target(base_ref=args.base_ref)
    _clean_generated_contract_outputs(contract_root=CONTRACT_ROOT)
    with _example_build_identity():
        write_contract_examples(source_audit=source_audit)
    if args.write_baseline:
        _write_new_compatibility_baseline(base_ref=args.base_ref)
    _write_json(MANIFEST_PATH, _contract_manifest())
    verify_contract_bundle(base_ref=args.base_ref, source_audit=source_audit)
    return 0


def write_contract_examples(*, source_audit: TacomaSourceAudit | None = None) -> None:
    if source_audit is None:
        source_audit = TacomaSourceAudit()
    source_audit.check(ROOT)
    export_ui_contract_files(output_root=GENERATED_OUTPUT_ROOT)
    _write_missing_proposal_examples()

    config = canonical_setup_prebattle_smoke_config(game_id="phase18d-contract-session")
    create_payload: JsonValue = {
        "schema_version": CREATE_SESSION_SCHEMA_VERSION,
        "config": config.to_payload(),
    }
    _write_json(SESSION_EXAMPLE_DIR / "create-session.json", create_payload)
    for name, payload in phase18e_session_examples().items():
        _write_json(SESSION_EXAMPLE_DIR / name, payload)

    server = AdapterGameServer(
        cursor_codec=SessionCursorCodec(secret=b"core-v2-local-dev-cursor-secret")
    )
    created = _successful_response(
        server.handle(
            method="POST",
            path="/games",
            body=create_payload,
            authorization=bearer_authorization(DEV_ADMIN_TOKEN),
        ),
        expected_status=201,
    )
    _write_json(STATUS_EXAMPLE_DIR / "advanced.json", created)
    waiting = _successful_response(
        server.handle(
            method="POST",
            path=f"/games/{config.game_id}/advance",
            authorization=bearer_authorization(DEV_ADMIN_TOKEN),
        ),
        expected_status=200,
    )
    _write_json(STATUS_EXAMPLE_DIR / "waiting-for-decision.json", waiting)

    player_a_view = _successful_response(
        server.handle(
            method="GET",
            path=f"/games/{config.game_id}/view",
            authorization=bearer_authorization(DEV_PLAYER_A_TOKEN),
        ),
        expected_status=200,
    )
    player_a_view = _json_object(player_a_view["projection"], "player A projection")
    pending = _json_object(player_a_view["pending_decision"], "pending decision")
    options = _json_list(pending["options"], "pending decision options")
    first_option = _json_object(options[0], "pending decision option")
    finite_submission: JsonValue = {
        "schema_version": FINITE_SUBMISSION_SCHEMA_VERSION,
        "actor_id": _required_string(pending, "actor_id"),
        "option_id": _required_string(first_option, "option_id"),
        "result_id": "phase18d-finite-result-000001",
    }
    _write_json(DECISION_EXAMPLE_DIR / "finite-submission.json", finite_submission)

    _write_server_read_examples(server=server, game_id=config.game_id)
    _write_json(
        PERSISTENCE_EXAMPLE_DIR / "session-persistence.json",
        _phase18l_persistence_example(),
    )
    _write_decision_family_examples()
    _write_parameterized_submission_examples()
    _write_interaction_conformance_examples()
    _write_status_examples(game_id=config.game_id)
    _write_error_examples()


def _phase18l_persistence_example() -> JsonValue:
    base_config = canonical_setup_prebattle_smoke_config(game_id="phase18l-contract-persistence")
    mission_setup = base_config.mission_setup
    if mission_setup is None:
        raise ExternalContractError("Phase 18L persistence example requires mission setup.")
    compact_mission_setup = replace(
        mission_setup,
        battlefield_layout_id=None,
        deployment_map_id="phase18l-contract-custom-deployment",
        terrain_layout_id="phase18l-contract-custom-terrain",
        objective_markers=(),
        deployment_zones=(),
        battlefield_regions=(),
        terrain_areas=(),
        objective_terrain_areas=(),
        terrain_features=(),
    )
    config = replace(base_config, mission_setup=compact_mission_setup)
    timestamp = datetime(2026, 8, 21, 16, 0, tzinfo=UTC)
    server = AdapterGameServer(
        clock=lambda: timestamp,
        cursor_codec=SessionCursorCodec(secret=b"core-v2-contract-persistence-cursor-key"),
    )
    created = _successful_response(
        server.handle(
            method="POST",
            path="/sessions",
            body={
                "schema_version": SESSION_CREATE_SCHEMA_VERSION,
                "config": config.to_payload(),
            },
            authorization=bearer_authorization(DEV_ADMIN_TOKEN),
        ),
        expected_status=201,
    )
    session_id = _required_string(created, "session_id")
    _successful_response(
        server.handle(
            method="POST",
            path=f"/sessions/{session_id}/commands",
            body={
                "schema_version": SESSION_COMMAND_ENVELOPE_SCHEMA_VERSION,
                "command_id": "phase18l-contract-start-000001",
                "session_id": session_id,
                "expected_session_revision": 0,
                "request_id": None,
                "result_id": None,
                "submission": {"submission_kind": "start_session"},
            },
            authorization=bearer_authorization(DEV_ADMIN_TOKEN),
        ),
        expected_status=200,
    )
    for token in (DEV_PLAYER_A_TOKEN, DEV_PLAYER_B_TOKEN, DEV_ADMIN_TOKEN):
        _successful_response(
            server.handle(
                method="GET",
                path=f"/sessions/{session_id}/projection",
                authorization=bearer_authorization(token),
            ),
            expected_status=200,
        )
    return server.persistence_payload()


def verify_contract_bundle(
    *, base_ref: str | None = None, source_audit: TacomaSourceAudit | None = None
) -> None:
    if source_audit is None:
        source_audit = TacomaSourceAudit()
    source_audit.check(ROOT)
    schemas = _schema_payloads()
    if set(schemas) != set(_schema_file_names()):
        raise ExternalContractError("External contract schema discovery drifted.")
    missing_primary = PRIMARY_SCHEMA_NAMES - set(schemas)
    if missing_primary:
        raise ExternalContractError(
            "External contract is missing primary schemas: " + ", ".join(sorted(missing_primary))
        )
    registry = _schema_registry(schemas)
    for schema in schemas.values():
        Draft202012Validator.check_schema(schema)
    _verify_python_schema_versions(schemas)

    manifest = _json_object(_read_json(MANIFEST_PATH), "contract manifest")
    if manifest["contract_version"] != EXTERNAL_CONTRACT_VERSION:
        raise ExternalContractError("External contract manifest version drifted.")
    expected_manifest = _contract_manifest()
    if manifest != expected_manifest:
        raise ExternalContractError(
            "External contract manifest drifted; run scripts/build_external_contract.py."
        )

    example_bindings = _json_object(manifest["example_schema_by_path"], "example bindings")
    for relative_path, schema_name_value in sorted(example_bindings.items()):
        if type(schema_name_value) is not str:
            raise ExternalContractError("Example schema binding must be a string.")
        schema = schemas[schema_name_value]
        Draft202012Validator(schema, registry=registry).validate(
            _read_json(CONTRACT_ROOT / relative_path)
        )

    _verify_decision_and_proposal_coverage()
    _verify_openapi(schemas)
    _verify_compatibility(schemas)
    _verify_base_contract_compatibility(schemas=schemas, base_ref=base_ref)
    _verify_released_baselines_immutable(base_ref=base_ref)


def _verify_regenerated_contract_bundle() -> None:
    with tempfile.TemporaryDirectory(prefix="warhammer40k-external-contract-") as temporary:
        regenerated_output_root = Path(temporary)
        regenerated_contract_root = regenerated_output_root / "contracts"
        _prepare_regenerated_contract_root(
            committed_root=CONTRACT_ROOT,
            regenerated_root=regenerated_contract_root,
        )
        environment = os.environ.copy()
        environment[_GENERATED_OUTPUT_ROOT_ENV] = str(regenerated_output_root)
        completed = subprocess.run(
            (sys.executable, str(Path(__file__).resolve())),
            cwd=ROOT,
            env=environment,
            check=False,
            capture_output=True,
            encoding="utf-8",
        )
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip()
            raise ExternalContractError(
                "External contract regeneration failed during --check."
                + (f"\n{detail}" if detail else "")
            )
        drift = _contract_tree_drift(
            committed_root=CONTRACT_ROOT,
            regenerated_root=regenerated_contract_root,
        )
    if drift:
        raise ExternalContractError(
            "External contract generated files drifted; run "
            "scripts/build_external_contract.py.\n" + "\n".join(drift)
        )


def _prepare_regenerated_contract_root(
    *,
    committed_root: Path,
    regenerated_root: Path,
) -> None:
    """Copy contract inputs while clearing every generator-owned output path."""

    shutil.copytree(committed_root, regenerated_root)
    _clean_generated_contract_outputs(contract_root=regenerated_root)


def _clean_generated_contract_outputs(*, contract_root: Path) -> None:
    """Remove generator-owned outputs before emitting the current inventory."""

    for relative_path in _GENERATED_CONTRACT_SUBTREES:
        generated_subtree = contract_root / relative_path
        if generated_subtree.exists():
            shutil.rmtree(generated_subtree)
    for relative_path in _GENERATED_CONTRACT_FILES:
        generated_file = contract_root / relative_path
        if generated_file.exists():
            generated_file.unlink()


def _contract_tree_drift(
    *,
    committed_root: Path,
    regenerated_root: Path,
) -> tuple[str, ...]:
    committed = _contract_tree_snapshot(committed_root)
    regenerated = _contract_tree_snapshot(regenerated_root)
    paths = sorted(set(committed) | set(regenerated))
    drift: list[str] = []
    for path in paths:
        committed_content = committed.get(path)
        regenerated_content = regenerated.get(path)
        if committed_content is None:
            drift.append(f"added: contracts/{path}")
        elif regenerated_content is None:
            drift.append(f"removed: contracts/{path}")
        elif committed_content != regenerated_content:
            drift.append(f"changed: contracts/{path}")
            drift.extend(
                _bounded_unified_diff(
                    path=path,
                    committed_content=committed_content,
                    regenerated_content=regenerated_content,
                )
            )
    return tuple(drift)


def _bounded_unified_diff(
    *,
    path: str,
    committed_content: bytes,
    regenerated_content: bytes,
) -> tuple[str, ...]:
    line_limit = 80
    diff = tuple(
        difflib.unified_diff(
            committed_content.decode("utf-8").splitlines(),
            regenerated_content.decode("utf-8").splitlines(),
            fromfile=f"committed/contracts/{path}",
            tofile=f"regenerated/contracts/{path}",
            n=1,
            lineterm="",
        )
    )
    if len(diff) <= line_limit:
        return diff
    return (*diff[:line_limit], f"... diff truncated after {line_limit} lines")


def _contract_tree_snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _verify_python_schema_versions(schemas: dict[str, Schema]) -> None:
    for schema_name, (property_name, expected) in PAYLOAD_SCHEMA_VERSION_BY_NAME.items():
        schema = _json_object(schemas[schema_name], schema_name)
        properties = _json_object(schema["properties"], f"{schema_name} properties")
        property_schema = _json_object(
            properties[property_name],
            f"{schema_name} {property_name}",
        )
        if property_schema.get("const") != expected:
            raise ExternalContractError(
                f"{schema_name} {property_name} drifted from Python payload version {expected}."
            )
    capability_schema_hash = _file_hash(SCHEMA_DIR / "capability-manifest.schema.json")
    if capability_schema_hash != CAPABILITY_MANIFEST_SCHEMA_SHA256:
        raise ExternalContractError(
            "Capability manifest runtime contract-schema hash drifted from the canonical schema."
        )


def _write_server_read_examples(*, server: AdapterGameServer, game_id: str) -> None:
    for viewer, token in (
        ("player-a", DEV_PLAYER_A_TOKEN),
        ("player-b", DEV_PLAYER_B_TOKEN),
    ):
        projection = _successful_response(
            server.handle(
                method="GET",
                path=f"/games/{game_id}/view",
                authorization=bearer_authorization(token),
            ),
            expected_status=200,
        )
        event_payload = _successful_response(
            server.handle(
                method="GET",
                path=f"/games/{game_id}/events",
                query={"cursor": _required_string(projection, "event_cursor")},
                authorization=bearer_authorization(token),
            ),
            expected_status=200,
        )
        _write_json(EVENT_EXAMPLE_DIR / f"initial-{viewer}.json", event_payload)
    _write_json(
        EXAMPLE_DIR / "support-profile.json",
        _successful_response(
            server.handle(
                method="GET",
                path=f"/games/{game_id}/support-profile",
                authorization=bearer_authorization(DEV_ADMIN_TOKEN),
            ),
            expected_status=200,
        ),
    )
    for viewer, token in (
        ("player-a", DEV_PLAYER_A_TOKEN),
        ("player-b", DEV_PLAYER_B_TOKEN),
    ):
        _write_json(
            EXAMPLE_DIR / f"support-profile-{viewer}-redacted.json",
            _successful_response(
                server.handle(
                    method="GET",
                    path=f"/games/{game_id}/support-profile",
                    authorization=bearer_authorization(token),
                ),
                expected_status=200,
            ),
        )
    _write_json(
        EXAMPLE_DIR / "replay-metadata.json",
        _successful_response(
            server.handle(
                method="GET",
                path=f"/games/{game_id}/replay",
                authorization=bearer_authorization(DEV_ADMIN_TOKEN),
            ),
            expected_status=200,
        ),
    )


def _write_decision_family_examples() -> None:
    for path in DECISION_FAMILY_EXAMPLE_DIR.glob("*.json"):
        path.unlink()

    initial_view = _read_json(PROJECTION_EXAMPLE_DIR / "initial_setup_view_player1.json")
    initial_pending = _json_object(initial_view["pending_decision"], "initial pending decision")
    live_examples: dict[str, JsonValue] = {
        _required_string(initial_pending, "decision_type"): initial_pending,
    }

    session, status = build_local_session_at_movement_request(
        game_id="phase18d-decision-family-contract"
    )
    movement_unit_request = status.decision_request
    if movement_unit_request is None:
        raise ExternalContractError("Movement contract scenario requires a pending request.")
    live_examples[movement_unit_request.decision_type] = _pending_decision_view(
        session=session,
        actor_id=_required_actor_id(movement_unit_request.actor_id),
    )
    status = session.submit_option(
        request_id=movement_unit_request.request_id,
        option_id=movement_unit_request.options[0].option_id,
        result_id="phase18d-family-select-movement-unit",
    )
    movement_action_request = status.decision_request
    if movement_action_request is None:
        raise ExternalContractError("Movement action contract scenario requires a request.")
    live_examples[movement_action_request.decision_type] = _pending_decision_view(
        session=session,
        actor_id=_required_actor_id(movement_action_request.actor_id),
    )
    normal_move_option_id = _movement_action_option_id(
        request=movement_action_request,
        movement_phase_action="normal_move",
    )
    status = session.submit_option(
        request_id=movement_action_request.request_id,
        option_id=normal_move_option_id,
        result_id="phase18d-family-select-normal-move",
    )
    movement_proposal_request = status.decision_request
    if movement_proposal_request is None:
        raise ExternalContractError("Movement proposal contract scenario requires a request.")
    live_examples[movement_proposal_request.decision_type] = _pending_decision_view(
        session=session,
        actor_id=_required_actor_id(movement_proposal_request.actor_id),
    )

    live_paths: dict[str, str] = {}
    for decision_type, payload in sorted(live_examples.items()):
        path = DECISION_FAMILY_EXAMPLE_DIR / f"{decision_type}.json"
        _write_json(path, payload)
        live_paths[decision_type] = path.relative_to(CONTRACT_ROOT).as_posix()
    _write_json(
        DECISION_EXAMPLE_DIR / "family-coverage.json",
        _decision_family_coverage_payload(live_paths=live_paths),
    )


def _pending_decision_view(*, session: AdapterGameSession, actor_id: str) -> dict[str, JsonValue]:
    view_payload = session.view(viewer_player_id=actor_id)
    return _json_object(view_payload["pending_decision"], "pending decision view")


def _required_actor_id(actor_id: str | None) -> str:
    if actor_id is None:
        raise ExternalContractError("Live decision family request requires an actor.")
    return actor_id


def _movement_action_option_id(*, request: DecisionRequest, movement_phase_action: str) -> str:
    for option in request.options:
        if not isinstance(option.payload, dict):
            continue
        if option.payload.get("movement_phase_action") == movement_phase_action:
            return option.option_id
    raise ExternalContractError("Movement action contract scenario is missing its option.")


def _decision_family_coverage_payload(*, live_paths: dict[str, str]) -> JsonValue:
    rows: list[JsonValue] = []
    registered_contracts = GameLifecycle().decision_dispatch_contracts
    for contract in registered_contracts:
        live_path = live_paths.get(contract.decision_type)
        rows.append(
            {
                "decision_type": contract.decision_type,
                "registry_scope": "registered",
                "submission_kind": contract.submission_kind.value,
                "interaction_kinds": list(contract.interaction_kinds),
                "coverage_status": "live_scenario" if live_path is not None else "envelope_only",
                "example_path": live_path,
            }
        )
    rows.append(
        {
            "decision_type": WEAPON_ABILITY_SELECTION_DECISION_TYPE,
            "registry_scope": "nested",
            "submission_kind": "finite",
            "interaction_kinds": [InteractionKind.FINITE_OPTION_LIST.value],
            "coverage_status": "envelope_only",
            "example_path": None,
        }
    )
    rows.append(
        {
            "decision_type": HIDDEN_DECISION_TYPE,
            "registry_scope": "redaction",
            "submission_kind": "not_submittable",
            "interaction_kinds": [],
            "coverage_status": "redaction_only",
            "example_path": None,
        }
    )
    sorted_rows = sorted(
        rows,
        key=lambda row: _required_string(_json_object(row, "row"), "decision_type"),
    )
    decision_types = {
        _required_string(_json_object(row, "row"), "decision_type") for row in sorted_rows
    }
    if len(decision_types) != len(sorted_rows):
        raise ExternalContractError("Decision family coverage types must be unique.")
    return {
        "schema_version": DECISION_FAMILY_COVERAGE_SCHEMA_VERSION,
        "registered_decision_type_count": len(registered_contracts),
        "known_external_token_count": len(sorted_rows),
        "interaction_kind_count": len(InteractionKind),
        "live_scenario_count": len(live_paths),
        "standard_interaction_kinds": sorted(kind.value for kind in InteractionKind),
        "families": sorted_rows,
    }


def _write_parameterized_submission_examples() -> None:
    proposal_paths = {
        _parameterized_payload_kind(_read_json(path)): path
        for path in sorted(PROPOSAL_EXAMPLE_DIR.glob("*.json"))
    }
    expected_kinds = set(_parameterized_payload_kind_tokens())
    if set(proposal_paths) != expected_kinds:
        missing = sorted(expected_kinds - set(proposal_paths))
        extra = sorted(set(proposal_paths) - expected_kinds)
        raise ExternalContractError(
            f"Proposal example coverage drifted; missing={missing}, extra={extra}."
        )
    for proposal_kind, path in sorted(proposal_paths.items()):
        wrapper: JsonValue = {
            "schema_version": PARAMETERIZED_SUBMISSION_SCHEMA_VERSION,
            "actor_id": "player-a",
            "payload": _read_json(path),
            "result_id": f"phase18d-{proposal_kind}-result-000001",
        }
        _write_json(PARAMETERIZED_EXAMPLE_DIR / f"{proposal_kind}.json", wrapper)


def _write_interaction_conformance_examples() -> None:
    cases: list[JsonValue] = []
    registered_contracts = GameLifecycle().decision_dispatch_contracts
    for contract in registered_contracts:
        if contract.submission_kind.value != "finite":
            continue
        request = DecisionRequest(
            request_id=f"interaction-conformance:{contract.decision_type}",
            decision_type=contract.decision_type,
            actor_id="player-a",
            payload={"contract_fixture": True},
            options=(
                DecisionOption(
                    option_id="contract-option",
                    label="Contract Option",
                    payload={"contract_fixture": True},
                ),
            ),
        )
        cases.append(
            {
                "case_id": f"finite:{contract.decision_type}",
                "request": interaction_annotated_decision_request_payload(request),
                "submission_variant_id": "finite_option",
                "proposal_payload": None,
            }
        )

    nested_request = DecisionRequest(
        request_id=f"interaction-conformance:{WEAPON_ABILITY_SELECTION_DECISION_TYPE}",
        decision_type=WEAPON_ABILITY_SELECTION_DECISION_TYPE,
        actor_id="player-a",
        payload={"contract_fixture": True},
        options=(
            DecisionOption(
                option_id="contract-option",
                label="Contract Option",
                payload={"contract_fixture": True},
            ),
        ),
    )
    cases.append(
        {
            "case_id": f"nested:{WEAPON_ABILITY_SELECTION_DECISION_TYPE}",
            "request": interaction_annotated_decision_request_payload(nested_request),
            "submission_variant_id": "finite_option",
            "proposal_payload": None,
        }
    )

    for path in sorted(PROPOSAL_EXAMPLE_DIR.glob("*.json")):
        proposal_payload = _read_json(path)
        payload_kind = _parameterized_payload_kind(proposal_payload)
        decision_type = _parameterized_decision_type(payload_kind)
        proposal_kind = _interaction_proposal_kind(
            payload_kind=payload_kind,
            proposal_payload=proposal_payload,
        )
        context: dict[str, JsonValue] = {"proposal_kind": proposal_kind}
        if payload_kind == "fight_model_sacrifice":
            context.update(
                submission_kind="parameterized",
                active_player_id="player-b",
                game_id="interaction-conformance",
                battle_round=1,
                player_id="player-a",
                source_phase="fight",
                success_threshold=4,
                activation_request_id="activation:request-1",
                activation_result_id="activation:result-1",
                source_rule_id=(
                    "40k-app:v1008:chaos-daemons:blue-horrors:000002583:exploding-horrors"
                ),
                unit_instance_id="army-alpha:unit-1",
                eligible_target_unit_instance_ids=["army-beta:unit-1"],
                eligible_model_instance_ids=[
                    "army-alpha:unit-1:model-1",
                    "army-alpha:unit-1:model-2",
                ],
            )
        if payload_kind == "dice_reroll_components":
            context["max_selected_indices"] = 2
        request = DecisionRequest(
            request_id=f"interaction-conformance:{payload_kind}",
            decision_type=decision_type,
            actor_id="player-a",
            payload=(
                context
                if parameterized_request_layout(decision_type) is ParameterizedRequestLayout.FLAT
                else {"proposal_request": context}
            ),
            options=(parameterized_decision_option(),),
        )
        annotated = interaction_annotated_decision_request_payload(request)
        variant_id = _interaction_variant_id(payload_kind=payload_kind)
        variants = annotated["interaction"]["submission_variants"]
        if variant_id not in {variant["variant_id"] for variant in variants}:
            raise ExternalContractError(
                f"Interaction conformance variant {variant_id} is not published."
            )
        cases.append(
            {
                "case_id": f"parameterized:{payload_kind}",
                "request": annotated,
                "submission_variant_id": variant_id,
                "proposal_payload": proposal_payload,
            }
        )

    _write_json(
        DECISION_EXAMPLE_DIR / "interaction-conformance.json",
        {
            "schema_version": "interaction-conformance-v3-weapon-instances",
            "cases": sorted(
                cases,
                key=lambda case: _required_string(_json_object(case, "case"), "case_id"),
            ),
        },
    )


def _parameterized_decision_type(payload_kind: str) -> str:
    if payload_kind in {
        "advance",
        "charge_move",
        "consolidate",
        "fall_back",
        "normal_move",
        "pile_in",
        "surge_move",
    }:
        return "submit_movement_proposal"
    if payload_kind == "deployment_placement":
        return "submit_deployment_placement"
    if payload_kind == "redeploy_placement":
        return "submit_redeploy_placement"
    if payload_kind == "healing_revival_placement":
        return "submit_healing_revival_placement"
    if payload_kind == "model_materialization_placement":
        return "submit_catalog_model_materialization_placement"
    if payload_kind == "scout_move":
        return "submit_scout_move"
    if payload_kind == "scout_reserve_setup":
        return "submit_scout_reserve_setup"
    if payload_kind == "shooting_declaration":
        return "submit_shooting_declaration"
    if payload_kind == "fight_model_sacrifice":
        return "submit_fight_model_sacrifice"
    if payload_kind == "melee_declaration":
        return "submit_melee_declaration"
    if payload_kind == "stratagem_target_binding":
        return "submit_stratagem_target_proposal"
    if payload_kind in {
        "cult_ambush_placement",
        "deep_strike_placement",
        "disembark_placement",
        "reinforcement_placement",
        "strategic_reserves_placement",
    }:
        return "submit_placement_proposal"
    if payload_kind in {"cult_ambush_marker_placement", "cult_ambush_no_marker"}:
        return "submit_cult_ambush_marker_placement"
    if payload_kind in {
        "submit_faction_rule_battle_round_quantity",
        "submit_return_on_death_placement",
    }:
        return payload_kind
    if payload_kind == "dice_reroll_components":
        return "submit_dice_reroll_components"
    raise ExternalContractError(
        f"Parameterized payload {payload_kind} is missing a decision-family mapping."
    )


def _interaction_proposal_kind(*, payload_kind: str, proposal_payload: JsonValue) -> str:
    if payload_kind in {"cult_ambush_marker_placement", "cult_ambush_no_marker"}:
        return "cult_ambush_marker_placement"
    if payload_kind == "submit_faction_rule_battle_round_quantity":
        return "battle_round_quantity"
    if payload_kind == "submit_return_on_death_placement":
        return "return_on_death_placement"
    if payload_kind in {"dice_reroll_components", "stratagem_target_binding"}:
        return payload_kind
    return _required_string(_json_object(proposal_payload, "proposal payload"), "proposal_kind")


def _interaction_variant_id(*, payload_kind: str) -> str:
    if payload_kind == "cult_ambush_marker_placement":
        return "place_marker"
    if payload_kind == "cult_ambush_no_marker":
        return "no_marker"
    if payload_kind == "submit_faction_rule_battle_round_quantity":
        return "battle_round_quantity"
    if payload_kind == "submit_return_on_death_placement":
        return "return_on_death_placement"
    return payload_kind


def _write_missing_proposal_examples() -> None:
    examples = _supplemental_proposal_examples()
    for proposal_kind, payload in sorted(examples.items()):
        _write_json(PROPOSAL_EXAMPLE_DIR / f"{proposal_kind}.json", payload)


def _supplemental_proposal_examples() -> dict[str, JsonValue]:
    pose = {
        "position": {"x": 12.0, "y": 18.0, "z": 0.0},
        "facing": {"degrees": 0.0},
    }
    model_placement = {
        "army_id": "army-alpha",
        "player_id": "player-a",
        "unit_instance_id": "army-alpha:unit-1",
        "model_instance_id": "army-alpha:unit-1:model-1",
        "pose": pose,
    }
    placement = {
        "army_id": "army-alpha",
        "player_id": "player-a",
        "unit_instance_id": "army-alpha:unit-1",
        "model_placements": [model_placement],
    }
    empty_witness = {"model_paths": []}
    source_hash = "0" * 64
    return {
        "advance": {
            "proposal_request_id": "contract-advance-request-000001",
            "proposal_kind": "advance",
            "unit_instance_id": "army-alpha:unit-1",
            "movement_phase_action": "advance",
            "movement_mode": "advance",
            "witness": empty_witness,
        },
        "dice_reroll_components": {
            "submission_kind": "dice_reroll_components",
            "selected_indices": [0, 2],
        },
        "cult_ambush_marker_placement": {
            "request_id": "contract-cult-ambush-marker-request-000001",
            "submission_kind": "cult_ambush_marker_placement",
            "marker_id": "cult-ambush-marker:contract:000001",
            "player_id": "player-a",
            "x_inches": 12.0,
            "y_inches": 18.0,
        },
        "cult_ambush_no_marker": {
            "request_id": "contract-cult-ambush-marker-request-000001",
            "submission_kind": "cult_ambush_no_marker",
            "marker_id": "cult-ambush-marker:contract:000001",
            "player_id": "player-a",
            "no_marker_reason": "no_legal_marker_position",
        },
        "consolidate": {
            "proposal_request_id": "contract-consolidate-request-000001",
            "proposal_kind": "consolidate",
            "unit_instance_id": "army-alpha:unit-1",
            "movement_phase_action": "consolidate",
            "movement_mode": "consolidate",
            "consolidate_target_unit_instance_ids": [],
        },
        "cult_ambush_placement": {
            "proposal_request_id": "contract-cult-ambush-request-000001",
            "proposal_kind": "cult_ambush_placement",
            "unit_instance_id": "army-alpha:unit-1",
            "placement_kind": "cult_ambush",
            "attempted_placement": placement,
        },
        "deep_strike_placement": {
            "proposal_request_id": "contract-deep-strike-request-000001",
            "proposal_kind": "deep_strike_placement",
            "unit_instance_id": "army-alpha:unit-1",
            "placement_kind": "deep_strike",
            "attempted_placement": placement,
        },
        "disembark_placement": {
            "proposal_request_id": "contract-disembark-request-000001",
            "proposal_kind": "disembark_placement",
            "unit_instance_id": "army-alpha:unit-1",
            "placement_kind": "disembark",
            "transport_unit_instance_id": "army-alpha:transport-1",
            "disembark_mode": "tactical_disembark",
            "attempted_placement": placement,
        },
        "fall_back": {
            "proposal_request_id": "contract-fall-back-request-000001",
            "proposal_kind": "fall_back",
            "unit_instance_id": "army-alpha:unit-1",
            "movement_phase_action": "fall_back",
            "movement_mode": "ordered_retreat",
            "witness": empty_witness,
        },
        "healing_revival_placement": {
            "proposal_request_id": "contract-healing-revival-request-000001",
            "proposal_kind": "healing_revival_placement",
            "unit_instance_id": "army-alpha:unit-1",
            "placement_kind": "return_to_battlefield",
            "attempted_placement": placement,
        },
        "fight_model_sacrifice": {
            "proposal_kind": "fight_model_sacrifice",
            "proposal_request_id": "interaction-conformance:fight_model_sacrifice",
            "target_unit_instance_id": "army-beta:unit-1",
            "model_instance_ids": ["army-alpha:unit-1:model-1", "army-alpha:unit-1:model-2"],
        },
        "model_materialization_placement": {
            "proposal_request_id": "contract-model-materialization-request-000001",
            "proposal_kind": "model_materialization_placement",
            "unit_instance_id": "army-alpha:horrors-1",
            "placement_kind": "split_unit",
            "attempted_placement": {
                "army_id": "army-alpha",
                "player_id": "player-a",
                "unit_instance_id": "army-alpha:horrors-1",
                "model_placements": [
                    {
                        "army_id": "army-alpha",
                        "player_id": "player-a",
                        "unit_instance_id": "army-alpha:horrors-1",
                        "model_instance_id": "army-alpha:horrors-1:materialized:model-1",
                        "pose": pose,
                    },
                    {
                        "army_id": "army-alpha",
                        "player_id": "player-a",
                        "unit_instance_id": "army-alpha:horrors-1",
                        "model_instance_id": "army-alpha:horrors-1:materialized:model-2",
                        "pose": {
                            "position": {"x": 13.0, "y": 18.0, "z": 0.0},
                            "facing": {"degrees": 0.0},
                        },
                    },
                ],
            },
        },
        "pile_in": {
            "proposal_request_id": "contract-pile-in-request-000001",
            "proposal_kind": "pile_in",
            "unit_instance_id": "army-alpha:unit-1",
            "movement_phase_action": "pile_in",
            "movement_mode": "pile_in",
            "pile_in_target_unit_instance_ids": [],
        },
        "redeploy_placement": {
            "proposal_request_id": "contract-redeploy-request-000001",
            "proposal_kind": "redeploy_placement",
            "game_id": "phase18d-contract-session",
            "ruleset_descriptor_hash": source_hash,
            "setup_step": "redeploy_units",
            "player_id": "player-a",
            "unit_instance_id": "army-alpha:unit-1",
            "action_kind": "redeploy",
            "source_rule_id": "source-rule:redeploy",
            "placement_kind": "redeploy",
            "model_placements": [model_placement],
            "context": {"contract_fixture": True},
        },
        "reinforcement_placement": {
            "proposal_request_id": "contract-reinforcement-request-000001",
            "proposal_kind": "reinforcement_placement",
            "unit_instance_id": "army-alpha:unit-1",
            "placement_kind": "strategic_reserves",
            "attempted_placement": placement,
        },
        "scout_move": {
            "proposal_request_id": "contract-scout-move-request-000001",
            "proposal_kind": "scout_move",
            "game_id": "phase18d-contract-session",
            "ruleset_descriptor_hash": source_hash,
            "setup_step": "resolve_prebattle_actions",
            "player_id": "player-a",
            "unit_instance_id": "army-alpha:unit-1",
            "action_kind": "scout_move",
            "source_rule_id": "source-rule:scouts",
            "scout_distance_inches": 6,
            "witness": empty_witness,
            "context": {"contract_fixture": True},
        },
        "scout_reserve_setup": {
            "proposal_request_id": "contract-scout-reserve-request-000001",
            "proposal_kind": "scout_reserve_setup",
            "game_id": "phase18d-contract-session",
            "ruleset_descriptor_hash": source_hash,
            "setup_step": "resolve_prebattle_actions",
            "player_id": "player-a",
            "unit_instance_id": "army-alpha:unit-1",
            "action_kind": "scout_reserve_setup",
            "source_rule_id": "source-rule:scouts",
            "placement_kind": "strategic_reserves",
            "model_placements": [model_placement],
            "context": {"contract_fixture": True},
        },
        "stratagem_target_binding": _stratagem_proposal_example(),
        "strategic_reserves_placement": {
            "proposal_request_id": "contract-strategic-reserves-request-000001",
            "proposal_kind": "strategic_reserves_placement",
            "unit_instance_id": "army-alpha:unit-1",
            "placement_kind": "strategic_reserves",
            "attempted_placement": placement,
        },
        "surge_move": {
            "proposal_request_id": "contract-surge-request-000001",
            "proposal_kind": "surge_move",
            "unit_instance_id": "army-alpha:unit-1",
            "movement_phase_action": "surge_move",
            "movement_mode": "surge_move",
            "witness": empty_witness,
        },
        "submit_faction_rule_battle_round_quantity": {
            "submission_kind": "submit_faction_rule_battle_round_quantity",
            "quantity": 2,
        },
        "submit_return_on_death_placement": {
            "submission_kind": "submit_return_on_death_placement",
            "attempted_placement": placement,
        },
    }


def _stratagem_proposal_example() -> JsonValue:
    context = StratagemEligibilityContext(
        game_id="phase18d-contract-session",
        player_id="player-a",
        battle_round=1,
        phase=BattlePhaseKind.MOVEMENT,
        active_player_id="player-a",
        trigger_kind=TimingTriggerKind.START_PHASE,
    )
    record = StratagemCatalogRecord(
        record_id="phase18d-contract-parameterized-stratagem",
        definition=StratagemDefinition(
            stratagem_id="phase18d-parameterized-target",
            name="Phase 18D Parameterized Target",
            source_id="source:phase18d-parameterized-target",
            command_point_cost=1,
            category=StratagemCategory.BATTLE_TACTIC,
            when_descriptor="Start of Movement phase",
            target_descriptor="One friendly unit",
            effect_descriptor="Contract fixture effect",
            restrictions_descriptor="Contract fixture restriction",
            timing=StratagemTimingDescriptor(
                trigger_kind=TimingTriggerKind.START_PHASE,
                phase=BattlePhaseKind.MOVEMENT,
            ),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                enumerable=False,
                target_policy_id="contract-friendly-unit",
            ),
        ),
    )
    proposal = StratagemTargetProposal.for_request(
        context=context,
        catalog_record=record,
    ).with_binding(
        StratagemTargetBinding(
            target_kind=StratagemTargetKind.FRIENDLY_UNIT,
            target_player_id="player-a",
            target_unit_instance_id="army-alpha:unit-1",
        )
    )
    return {"proposal": cast(JsonValue, proposal.to_payload())}


def _write_status_examples(*, game_id: str) -> None:
    statuses: dict[str, JsonValue] = {
        "invalid": _status_example(game_id=game_id, status_kind="invalid", message="Invalid."),
        "terminal": _status_example(
            game_id=game_id,
            status_kind="terminal",
            message="Game complete.",
        ),
        "unsupported": _status_example(
            game_id=game_id,
            status_kind="unsupported",
            message="Unsupported rule path.",
        ),
    }
    for name, payload in statuses.items():
        _write_json(STATUS_EXAMPLE_DIR / f"{name}.json", payload)


def _status_example(*, game_id: str, status_kind: str, message: str) -> JsonValue:
    return {
        "schema_version": LIFECYCLE_STATUS_SCHEMA_VERSION,
        "game_id": game_id,
        "status": {
            "stage": "complete" if status_kind == "terminal" else "setup",
            "status_kind": status_kind,
            "message": message,
            "payload": {"contract_fixture": True},
            "pending_request_id": None,
            "decision_type": None,
            "actor_id": None,
        },
    }


def _write_error_examples() -> None:
    errors = {
        "conflict": ("session_revision_conflict", "Session revision conflicted."),
        "corruption": ("session_corruption", "Session recovery verification failed."),
        "forbidden": (
            "access_denied",
            "Authenticated principal is not authorized for this resource.",
        ),
        "invalid": ("proposal_invalid", "Proposal is invalid."),
        "malformed": ("malformed_payload", "Payload is malformed."),
        "stale": ("stale_decision_request", "Decision request is stale."),
        "terminal": ("session_terminal", "Session is terminal."),
        "unsupported": ("rule_path_unsupported", "Rule path is unsupported."),
    }
    for name, (code, message) in errors.items():
        _write_json(
            ERROR_EXAMPLE_DIR / f"{name}.json",
            {
                "schema_version": ERROR_ENVELOPE_SCHEMA_VERSION,
                "error": {"code": code, "message": message},
            },
        )

    for name, code, diagnostics in (
        (
            "invalid-diagnostics",
            "proposal_invalid",
            {
                "kind": "proposal_validation",
                "violations": [
                    {
                        "violation_code": "movement_witness_model_inventory_mismatch",
                        "field": "witness",
                    }
                ],
            },
        ),
        (
            "unsupported-diagnostics",
            "rule_path_unsupported",
            {
                "kind": "unsupported_reason",
                "reason_code": "phase_body_not_implemented",
            },
        ),
    ):
        _write_json(
            ERROR_EXAMPLE_DIR / f"{name}.json",
            {
                "schema_version": ERROR_ENVELOPE_SCHEMA_VERSION,
                "error": {
                    "code": code,
                    "message": "Submitted command was rejected.",
                    "diagnostics": cast(JsonValue, diagnostics),
                },
            },
        )


def _contract_manifest() -> JsonValue:
    schemas = _schema_payloads()
    example_bindings = _example_schema_bindings()
    family_coverage = _json_object(
        _read_json(DECISION_EXAMPLE_DIR / "family-coverage.json"),
        "decision family coverage",
    )
    interaction_conformance = _json_object(
        _read_json(DECISION_EXAMPLE_DIR / "interaction-conformance.json"),
        "interaction conformance",
    )
    hashes: dict[str, str] = {}
    for path in sorted(
        (
            *(SCHEMA_DIR.glob("*.json")),
            *(CONTRACT_ROOT.rglob("*.md")),
            OPENAPI_PATH,
            *(CONTRACT_ROOT.glob("*.json")),
            *(COMPATIBILITY_DIR.glob("*-shape.json")),
            *(EXAMPLE_DIR.rglob("*.json")),
        )
    ):
        if path == MANIFEST_PATH or not path.is_file():
            continue
        hashes[path.relative_to(CONTRACT_ROOT).as_posix()] = _file_hash(path)
    return {
        "contract_version": EXTERNAL_CONTRACT_VERSION,
        "known_external_decision_token_count": family_coverage["known_external_token_count"],
        "interaction_kind_count": family_coverage["interaction_kind_count"],
        "interaction_conformance_case_count": len(
            _json_list(interaction_conformance["cases"], "interaction conformance cases")
        ),
        "live_decision_scenario_count": family_coverage["live_scenario_count"],
        "registered_decision_type_count": family_coverage["registered_decision_type_count"],
        "example_schema_by_path": example_bindings,
        "file_sha256": hashes,
        "proposal_kind_count": len(_proposal_kind_tokens()),
        "parameterized_payload_kind_count": len(_parameterized_payload_kind_tokens()),
        "schema_ids": {
            name: _required_string(_json_object(schema, name), "$id")
            for name, schema in sorted(schemas.items())
        },
    }


def _example_schema_bindings() -> dict[str, JsonValue]:
    bindings: dict[str, JsonValue] = {}
    for path in sorted(BATTLEFIELD_EXAMPLE_DIR.glob("*.json")):
        bindings[path.relative_to(CONTRACT_ROOT).as_posix()] = "battlefield-view.schema.json"
    for path in sorted(PROJECTION_EXAMPLE_DIR.glob("*.json")):
        schema = (
            "rules-catalog.schema.json"
            if path.name == "rules_catalog_view.json"
            else ("game-view.schema.json")
        )
        bindings[path.relative_to(CONTRACT_ROOT).as_posix()] = schema
    bindings[
        (DECISION_EXAMPLE_DIR / "pending_movement_request.json")
        .relative_to(CONTRACT_ROOT)
        .as_posix()
    ] = "decision-request-view.schema.json"
    bindings[
        (DECISION_EXAMPLE_DIR / "finite-submission.json").relative_to(CONTRACT_ROOT).as_posix()
    ] = "finite-submission.schema.json"
    for path in sorted(DECISION_FAMILY_EXAMPLE_DIR.glob("*.json")):
        bindings[path.relative_to(CONTRACT_ROOT).as_posix()] = "decision-family-live.schema.json"
    bindings["examples/decisions/family-coverage.json"] = "decision-family-coverage.schema.json"
    bindings["examples/decisions/interaction-conformance.json"] = (
        "interaction-conformance.schema.json"
    )
    for path in sorted(PARAMETERIZED_EXAMPLE_DIR.glob("*.json")):
        bindings[path.relative_to(CONTRACT_ROOT).as_posix()] = (
            "parameterized-submission.schema.json"
        )
    for path in sorted(PROPOSAL_EXAMPLE_DIR.glob("*.json")):
        bindings[path.relative_to(CONTRACT_ROOT).as_posix()] = "proposal-payload.schema.json"
    bindings["examples/decisions/opportunity_window.json"] = (
        "opportunity-window-example.schema.json"
    )
    for path in sorted(EVENT_EXAMPLE_DIR.glob("*.json")):
        bindings[path.relative_to(CONTRACT_ROOT).as_posix()] = "event-delta.schema.json"
    for path in sorted(ERROR_EXAMPLE_DIR.glob("*.json")):
        bindings[path.relative_to(CONTRACT_ROOT).as_posix()] = "error-envelope.schema.json"
    for path in sorted(STATUS_EXAMPLE_DIR.glob("*.json")):
        bindings[path.relative_to(CONTRACT_ROOT).as_posix()] = "lifecycle-status.schema.json"
    bindings["examples/sessions/create-session.json"] = "create-session.schema.json"
    bindings["examples/sessions/session-create.json"] = "session-create.schema.json"
    bindings["examples/sessions/session-metadata-created.json"] = "session-metadata.schema.json"
    bindings["examples/sessions/session-command-started.json"] = (
        "session-command-outcome.schema.json"
    )
    bindings["examples/sessions/session-command-envelope.json"] = (
        "session-command-envelope.schema.json"
    )
    bindings["examples/sessions/session-command-outcome.json"] = (
        "session-command-outcome.schema.json"
    )
    bindings["examples/persistence/session-persistence.json"] = "session-persistence.schema.json"
    bindings["examples/support-profile.json"] = "support-profile.schema.json"
    bindings["examples/support-profile-player-a-redacted.json"] = "support-profile.schema.json"
    bindings["examples/support-profile-player-b-redacted.json"] = "support-profile.schema.json"
    bindings["examples/replay-metadata.json"] = "replay-metadata.schema.json"
    return bindings


def _verify_decision_and_proposal_coverage() -> None:
    coverage = _json_object(
        _read_json(DECISION_EXAMPLE_DIR / "family-coverage.json"),
        "decision family coverage",
    )
    rows = tuple(
        _json_object(row, "decision family coverage row")
        for row in _json_list(coverage["families"], "decision family coverage families")
    )
    rows_by_type = {_required_string(row, "decision_type"): row for row in rows}
    if len(rows_by_type) != len(rows):
        raise ExternalContractError("Decision family coverage rows must be unique.")

    registered_contracts = GameLifecycle().decision_dispatch_contracts
    registered_contract_by_type = {
        contract.decision_type: contract for contract in registered_contracts
    }
    expected_types = {
        *registered_contract_by_type,
        WEAPON_ABILITY_SELECTION_DECISION_TYPE,
        HIDDEN_DECISION_TYPE,
    }
    if set(rows_by_type) != expected_types:
        raise ExternalContractError("Decision family coverage inventory drifted.")
    for decision_type, contract in registered_contract_by_type.items():
        row = rows_by_type[decision_type]
        if row.get("registry_scope") != "registered":
            raise ExternalContractError("Registered decision coverage scope drifted.")
        if row.get("submission_kind") != contract.submission_kind.value:
            raise ExternalContractError("Registered decision submission metadata drifted.")
        if row.get("interaction_kinds") != list(contract.interaction_kinds):
            raise ExternalContractError("Registered decision interaction metadata drifted.")

    nested_row = rows_by_type[WEAPON_ABILITY_SELECTION_DECISION_TYPE]
    if (
        nested_row.get("registry_scope") != "nested"
        or nested_row.get("submission_kind") != "finite"
        or nested_row.get("interaction_kinds") != [InteractionKind.FINITE_OPTION_LIST.value]
        or nested_row.get("coverage_status") != "envelope_only"
    ):
        raise ExternalContractError("Nested decision coverage metadata drifted.")
    redaction_row = rows_by_type[HIDDEN_DECISION_TYPE]
    if (
        redaction_row.get("registry_scope") != "redaction"
        or redaction_row.get("submission_kind") != "not_submittable"
        or redaction_row.get("interaction_kinds") != []
        or redaction_row.get("coverage_status") != "redaction_only"
    ):
        raise ExternalContractError("Hidden decision redaction metadata drifted.")

    actual_live_types = {path.stem for path in DECISION_FAMILY_EXAMPLE_DIR.glob("*.json")}
    declared_live_types = {
        decision_type
        for decision_type, row in rows_by_type.items()
        if row.get("coverage_status") == "live_scenario"
    }
    if actual_live_types != declared_live_types:
        raise ExternalContractError("Live decision-family example coverage drifted.")
    for decision_type, row in rows_by_type.items():
        coverage_status = row.get("coverage_status")
        example_path = row.get("example_path")
        if coverage_status == "live_scenario":
            expected_path = f"examples/decisions/families/{decision_type}.json"
            if example_path != expected_path:
                raise ExternalContractError("Live decision family example path drifted.")
            example = _json_object(
                _read_json(CONTRACT_ROOT / expected_path),
                "live decision family example",
            )
            if example.get("decision_type") != decision_type:
                raise ExternalContractError("Live decision family type drifted.")
            expected_parameterized = row.get("submission_kind") == "parameterized"
            if example.get("is_parameterized") is not expected_parameterized:
                raise ExternalContractError("Live decision family submission kind drifted.")
            if _contains_key(example, "contract_fixture"):
                raise ExternalContractError("Live decision fixtures must come from real scenarios.")
        elif example_path is not None:
            raise ExternalContractError("Envelope-only decision families cannot claim fixtures.")

    if coverage.get("registered_decision_type_count") != len(registered_contracts):
        raise ExternalContractError("Registered decision coverage count drifted.")
    if coverage.get("known_external_token_count") != len(expected_types):
        raise ExternalContractError("Known decision token count drifted.")
    if coverage.get("live_scenario_count") != len(actual_live_types):
        raise ExternalContractError("Live decision scenario count drifted.")
    expected_interaction_kinds = sorted(kind.value for kind in InteractionKind)
    if coverage.get("standard_interaction_kinds") != expected_interaction_kinds:
        raise ExternalContractError("Standard interaction kind inventory drifted.")
    if coverage.get("interaction_kind_count") != len(expected_interaction_kinds):
        raise ExternalContractError("Standard interaction kind count drifted.")

    expected_proposals = set(_parameterized_payload_kind_tokens())
    actual_proposals = {path.stem for path in PARAMETERIZED_EXAMPLE_DIR.glob("*.json")}
    if actual_proposals != expected_proposals:
        raise ExternalContractError("Parameterized proposal example coverage drifted.")

    interaction_conformance = _json_object(
        _read_json(DECISION_EXAMPLE_DIR / "interaction-conformance.json"),
        "interaction conformance",
    )
    conformance_cases = tuple(
        _json_object(case, "interaction conformance case")
        for case in _json_list(interaction_conformance["cases"], "interaction conformance cases")
    )
    actual_case_ids = {_required_string(case, "case_id") for case in conformance_cases}
    expected_case_ids = {
        *(
            f"finite:{contract.decision_type}"
            for contract in registered_contracts
            if contract.submission_kind.value == "finite"
        ),
        f"nested:{WEAPON_ABILITY_SELECTION_DECISION_TYPE}",
        *(f"parameterized:{kind}" for kind in expected_proposals),
    }
    if len(actual_case_ids) != len(conformance_cases) or actual_case_ids != expected_case_ids:
        raise ExternalContractError("Interaction conformance case inventory drifted.")

    support_profile = _json_object(
        _read_json(EXAMPLE_DIR / "support-profile.json"),
        "support profile",
    )
    support_rows = tuple(
        _json_object(row, "decision interaction support row")
        for row in _json_list(
            support_profile["decision_interaction_support_rows"],
            "decision interaction support rows",
        )
    )
    support_rows_by_type = {_required_string(row, "decision_type"): row for row in support_rows}
    if len(support_rows_by_type) != len(support_rows):
        raise ExternalContractError("Decision interaction support rows must be unique.")

    for case in conformance_cases:
        request = _json_object(case["request"], "interaction conformance request")
        decision_type = _required_string(request, "decision_type")
        interaction = _json_object(
            request["interaction"],
            "interaction conformance descriptor",
        )
        variants = tuple(
            _json_object(variant, "interaction conformance submission variant")
            for variant in _json_list(
                interaction["submission_variants"],
                "interaction conformance submission variants",
            )
        )
        variant_interaction_kinds = _exact_interaction_kind_set(
            [variant["interaction_kind"] for variant in variants],
            "interaction conformance submission variant kinds",
        )
        family_row = rows_by_type.get(decision_type)
        if family_row is None:
            raise ExternalContractError(
                "Interaction conformance request is missing its family coverage row."
            )
        support_row = support_rows_by_type.get(decision_type)
        if support_row is None:
            raise ExternalContractError(
                "Interaction conformance request is missing its support-profile row."
            )
        family_interaction_kinds = _exact_interaction_kind_set(
            family_row["interaction_kinds"],
            "decision family interaction kinds",
        )
        support_interaction_kinds = _exact_interaction_kind_set(
            support_row["interaction_kinds"],
            "decision support interaction kinds",
        )
        contract = registered_contract_by_type.get(decision_type)
        if contract is None:
            if decision_type != WEAPON_ABILITY_SELECTION_DECISION_TYPE:
                raise ExternalContractError(
                    "Interaction conformance request has no dispatch contract."
                )
            contract_interaction_kinds = variant_interaction_kinds
        else:
            contract_interaction_kinds = _exact_interaction_kind_set(
                list(contract.interaction_kinds),
                "decision dispatch interaction kinds",
            )
        if not (
            variant_interaction_kinds
            == contract_interaction_kinds
            == family_interaction_kinds
            == support_interaction_kinds
        ):
            raise ExternalContractError(
                f"Interaction conformance renderer-kind inventories drifted for {decision_type}."
            )


def _verify_openapi(schemas: dict[str, Schema]) -> None:
    openapi = _json_object(_read_json(OPENAPI_PATH), "OpenAPI document")
    if openapi.get("openapi") != "3.1.0":
        raise ExternalContractError("OpenAPI document must use version 3.1.0.")
    info = _json_object(openapi["info"], "OpenAPI info")
    if info.get("version") != EXTERNAL_CONTRACT_VERSION:
        raise ExternalContractError("OpenAPI contract version drifted.")
    refs = _schema_refs(openapi)
    missing = sorted(
        ref for ref in refs if ref.startswith("./schemas/") and Path(ref).name not in schemas
    )
    if missing:
        raise ExternalContractError("OpenAPI references missing schemas: " + ", ".join(missing))
    referenced_names = {Path(ref).name for ref in refs if ref.startswith("./schemas/")}
    if not referenced_names >= PRIMARY_SCHEMA_NAMES:
        raise ExternalContractError("OpenAPI does not reference every primary contract schema.")


def _verify_compatibility(schemas: dict[str, Schema]) -> None:
    baseline_path = _baseline_for_current_major()
    baseline = _json_object(_read_json(baseline_path), "compatibility baseline")
    baseline_version = _required_string(baseline, "contract_version")
    baseline_schemas = _json_object(baseline["schemas"], "baseline schemas")
    baseline_operations = _string_set(baseline.get("openapi_operations"))
    _verify_contract_snapshot_compatibility(
        reference_label=f"oldest supported-major baseline {baseline_version}",
        reference_version=baseline_version,
        reference_schemas=baseline_schemas,
        reference_operations=baseline_operations,
        current_version=EXTERNAL_CONTRACT_VERSION,
        current_schemas=schemas,
        current_operations=set(_openapi_operations()),
        require_version_progress=False,
    )


def _verify_base_contract_compatibility(
    *,
    schemas: dict[str, Schema],
    base_ref: str | None,
) -> None:
    if base_ref is None:
        return
    snapshot = _base_contract_snapshot(_validated_base_ref(base_ref))
    if snapshot is None:
        return
    base_version, base_schemas, base_operations = snapshot
    _verify_contract_snapshot_compatibility(
        reference_label="pull request base contract",
        reference_version=base_version,
        reference_schemas=base_schemas,
        reference_operations=base_operations,
        current_version=EXTERNAL_CONTRACT_VERSION,
        current_schemas=schemas,
        current_operations=set(_openapi_operations()),
        require_version_progress=True,
    )


def _verify_contract_snapshot_compatibility(
    *,
    reference_label: str,
    reference_version: str,
    reference_schemas: dict[str, JsonValue],
    reference_operations: set[str],
    current_version: str,
    current_schemas: dict[str, Schema],
    current_operations: set[str],
    require_version_progress: bool,
) -> None:
    breaking = [
        f"openapi operation removed: {operation}"
        for operation in sorted(reference_operations - current_operations)
    ]
    for name, reference_schema in sorted(reference_schemas.items()):
        current = current_schemas.get(name)
        if current is None:
            breaking.append(f"schemas.{name}: removed")
            continue
        breaking.extend(
            _breaking_changes(
                _json_object(reference_schema, f"{reference_label} {name}"),
                cast(dict[str, JsonValue], current),
                path=f"schemas.{name}",
            )
        )
    reference_semver = _semantic_version(reference_version)
    current_semver = _semantic_version(current_version)
    if current_semver < reference_semver:
        raise ExternalContractError("External contract version cannot move backwards.")
    if breaking and current_semver[0] <= reference_semver[0]:
        raise ExternalContractError(
            f"Breaking change from {reference_label} requires a major version increment:\n"
            + "\n".join(breaking)
        )
    schemas_changed = set(reference_schemas) != set(current_schemas) or any(
        reference_schema != current_schemas.get(name)
        for name, reference_schema in reference_schemas.items()
    )
    if (
        require_version_progress
        and (schemas_changed or reference_operations != current_operations)
        and current_semver <= reference_semver
    ):
        raise ExternalContractError(
            f"Changes from {reference_label} require a contract version increment."
        )


def _breaking_changes(
    baseline: dict[str, JsonValue],
    current: dict[str, JsonValue],
    *,
    path: str,
) -> list[str]:
    changes: list[str] = []
    if "$ref" in baseline and current.get("$ref") != baseline["$ref"]:
        changes.append(f"{path}.$ref changed")
    if "const" in baseline and current.get("const") != baseline["const"]:
        changes.append(f"{path}.const changed")
    baseline_types = _type_tokens(baseline.get("type"))
    current_types = _type_tokens(current.get("type"))
    if baseline_types and not baseline_types <= current_types:
        changes.append(f"{path}.type narrowed")
    baseline_enum = _json_scalar_set(baseline.get("enum"))
    current_enum = _json_scalar_set(current.get("enum"))
    if baseline_enum and not baseline_enum <= current_enum:
        changes.append(f"{path}.enum narrowed")
    _compare_numeric_bound(
        baseline, current, path=path, key="minimum", higher_breaks=True, out=changes
    )
    _compare_numeric_bound(
        baseline, current, path=path, key="minLength", higher_breaks=True, out=changes
    )
    _compare_numeric_bound(
        baseline, current, path=path, key="minItems", higher_breaks=True, out=changes
    )
    _compare_numeric_bound(
        baseline, current, path=path, key="maximum", higher_breaks=False, out=changes
    )
    _compare_numeric_bound(
        baseline, current, path=path, key="maxLength", higher_breaks=False, out=changes
    )
    _compare_numeric_bound(
        baseline, current, path=path, key="maxItems", higher_breaks=False, out=changes
    )

    baseline_required = _string_set(baseline.get("required"))
    current_required = _string_set(current.get("required"))
    for key in sorted(current_required - baseline_required):
        changes.append(f"{path}.required added {key}")

    baseline_properties = _object_or_empty(baseline.get("properties"))
    current_properties = _object_or_empty(current.get("properties"))
    for key, baseline_property in sorted(baseline_properties.items()):
        current_property = current_properties.get(key)
        if current_property is None:
            changes.append(f"{path}.properties.{key} removed")
            continue
        if isinstance(baseline_property, dict) and isinstance(current_property, dict):
            changes.extend(
                _breaking_changes(
                    baseline_property,
                    current_property,
                    path=f"{path}.properties.{key}",
                )
            )

    for key in ("items", "additionalProperties"):
        baseline_value = baseline.get(key)
        current_value = current.get(key)
        if baseline_value is True and current_value is False:
            changes.append(f"{path}.{key} became restrictive")
        if isinstance(baseline_value, dict):
            if not isinstance(current_value, dict):
                if current_value is False:
                    changes.append(f"{path}.{key} removed allowed values")
            else:
                changes.extend(
                    _breaking_changes(
                        baseline_value,
                        current_value,
                        path=f"{path}.{key}",
                    )
                )
    baseline_definitions = _object_or_empty(baseline.get("$defs"))
    current_definitions = _object_or_empty(current.get("$defs"))
    for key, baseline_definition in sorted(baseline_definitions.items()):
        current_definition = current_definitions.get(key)
        if current_definition is None:
            changes.append(f"{path}.$defs.{key} removed")
            continue
        if isinstance(baseline_definition, dict) and isinstance(current_definition, dict):
            changes.extend(
                _breaking_changes(
                    baseline_definition,
                    current_definition,
                    path=f"{path}.$defs.{key}",
                )
            )
    for key in ("oneOf", "anyOf"):
        baseline_options = _object_list(baseline.get(key))
        current_options = _object_list(current.get(key))
        for index, baseline_option in enumerate(baseline_options):
            if not any(
                _schema_accepts_baseline(option, baseline_option) for option in current_options
            ):
                changes.append(f"{path}.{key}[{index}] removed or narrowed")
    return changes


def _schema_accepts_baseline(current: dict[str, JsonValue], baseline: dict[str, JsonValue]) -> bool:
    return not _breaking_changes(baseline, current, path="option")


def _compare_numeric_bound(
    baseline: dict[str, JsonValue],
    current: dict[str, JsonValue],
    *,
    path: str,
    key: str,
    higher_breaks: bool,
    out: list[str],
) -> None:
    baseline_value = baseline.get(key)
    current_value = current.get(key)
    if not isinstance(baseline_value, int | float):
        if isinstance(current_value, int | float):
            out.append(f"{path}.{key} added")
        return
    if not isinstance(current_value, int | float):
        return
    if (higher_breaks and current_value > baseline_value) or (
        not higher_breaks and current_value < baseline_value
    ):
        out.append(f"{path}.{key} narrowed")


def _compatibility_baseline() -> JsonValue:
    return {
        "contract_version": EXTERNAL_CONTRACT_VERSION,
        "openapi_operations": list(_openapi_operations()),
        "schemas": {
            name: cast(JsonValue, schema) for name, schema in sorted(_schema_payloads().items())
        },
    }


def _write_new_compatibility_baseline(*, base_ref: str | None) -> None:
    target = _new_compatibility_baseline_target(base_ref=base_ref)
    _write_json(target, _compatibility_baseline())


def _new_compatibility_baseline_target(*, base_ref: str | None) -> Path:
    existing_paths = _compatibility_baseline_paths()
    current_version = _semantic_version(EXTERNAL_CONTRACT_VERSION)
    target = COMPATIBILITY_DIR / f"{EXTERNAL_CONTRACT_VERSION}-shape.json"
    if base_ref is not None:
        base_texts = _base_compatibility_baseline_texts(_validated_base_ref(base_ref))
        if target.name in base_texts:
            raise ExternalContractError("Released compatibility baselines are immutable.")
        if base_texts:
            previous_major = max(
                _semantic_version(
                    _required_string(
                        _json_object(validate_json_value(json.loads(raw)), name),
                        "contract_version",
                    )
                )[0]
                for name, raw in base_texts.items()
            )
            if current_version[0] <= previous_major:
                raise ExternalContractError(
                    "A new compatibility baseline requires a new contract major version."
                )
        return target
    if existing_paths:
        previous_major = max(_baseline_version(path)[0] for path in existing_paths)
        if current_version[0] <= previous_major:
            raise ExternalContractError(
                "A new compatibility baseline requires a new contract major version."
            )
    if target.exists():
        raise ExternalContractError("Released compatibility baselines are immutable.")
    return target


def _baseline_for_current_major() -> Path:
    current_major = _semantic_version(EXTERNAL_CONTRACT_VERSION)[0]
    candidates = tuple(
        path
        for path in _compatibility_baseline_paths()
        if _baseline_version(path)[0] == current_major
    )
    if not candidates:
        raise ExternalContractError(
            "Current contract major requires a committed compatibility baseline."
        )
    return min(candidates, key=_baseline_version)


def _compatibility_baseline_paths() -> tuple[Path, ...]:
    paths = tuple(sorted(COMPATIBILITY_DIR.glob("*-shape.json"), key=_baseline_version))
    for path in paths:
        payload = _json_object(_read_json(path), "compatibility baseline")
        if _required_string(payload, "contract_version") != _baseline_version_text(path):
            raise ExternalContractError(
                "Compatibility baseline filename and contract_version must match."
            )
    return paths


def _verify_released_baselines_immutable(*, base_ref: str | None) -> None:
    current_paths = _compatibility_baseline_paths()
    _baseline_for_current_major()
    if base_ref is None:
        return
    base_texts = _base_compatibility_baseline_texts(_validated_base_ref(base_ref))
    current_by_name = {path.name: path for path in current_paths}
    missing = sorted(set(base_texts) - set(current_by_name))
    if missing:
        raise ExternalContractError(
            "Released compatibility baselines cannot be removed: " + ", ".join(missing)
        )
    for name, base_text in sorted(base_texts.items()):
        if current_by_name[name].read_text(encoding="utf-8") != base_text:
            raise ExternalContractError(f"Released compatibility baseline changed: {name}.")

    new_names = set(current_by_name) - set(base_texts)
    current_major = _semantic_version(EXTERNAL_CONTRACT_VERSION)[0]
    if base_texts:
        previous_major = max(
            _semantic_version(
                _required_string(
                    _json_object(validate_json_value(json.loads(raw)), name),
                    "contract_version",
                )
            )[0]
            for name, raw in base_texts.items()
        )
        if new_names and current_major <= previous_major:
            raise ExternalContractError(
                "A new compatibility baseline requires a contract major increment."
            )
    expected_new_name = f"{EXTERNAL_CONTRACT_VERSION}-shape.json"
    if new_names and new_names != {expected_new_name}:
        raise ExternalContractError(
            "A new compatibility baseline must use the current contract version filename."
        )


def _base_compatibility_baseline_texts(base_ref: str) -> dict[str, str]:
    listing = _git_output(
        "ls-tree",
        "-r",
        "--name-only",
        base_ref,
        "--",
        "contracts/compatibility",
    )
    relative_paths = tuple(
        line
        for line in listing.splitlines()
        if line.startswith("contracts/compatibility/") and line.endswith("-shape.json")
    )
    baseline_texts: dict[str, str] = {}
    for relative_path in relative_paths:
        name = Path(relative_path).name
        raw = _git_output("show", f"{base_ref}:{relative_path}")
        try:
            validate_json_value(json.loads(raw))
        except json.JSONDecodeError as exc:
            raise ExternalContractError(
                f"Base compatibility baseline is not valid JSON: {relative_path}."
            ) from exc
        baseline_texts[name] = raw
    return baseline_texts


def _base_contract_snapshot(
    base_ref: str,
) -> tuple[str, dict[str, JsonValue], set[str]] | None:
    listing = set(
        _git_output("ls-tree", "-r", "--name-only", base_ref, "--", "contracts").splitlines()
    )
    if not listing:
        return None
    required_paths = {"contracts/manifest.json", "contracts/openapi.yaml"}
    if not required_paths <= listing:
        raise ExternalContractError("Pull request base contract snapshot is incomplete.")
    schema_paths = sorted(
        path for path in listing if path.startswith("contracts/schemas/") and path.endswith(".json")
    )
    if not schema_paths:
        raise ExternalContractError("Pull request base contract has no canonical schemas.")
    manifest = _git_json_object(base_ref, "contracts/manifest.json")
    openapi = _git_json_object(base_ref, "contracts/openapi.yaml")
    schemas = {
        Path(path).name: cast(JsonValue, _git_json_object(base_ref, path)) for path in schema_paths
    }
    return (
        _required_string(manifest, "contract_version"),
        schemas,
        set(_openapi_operations_from_payload(openapi)),
    )


def _git_json_object(base_ref: str, relative_path: str) -> dict[str, JsonValue]:
    raw = _git_output("show", f"{base_ref}:{relative_path}")
    try:
        payload = validate_json_value(json.loads(raw))
    except json.JSONDecodeError as exc:
        raise ExternalContractError(
            f"Pull request base contract file is not valid JSON: {relative_path}."
        ) from exc
    return _json_object(payload, f"pull request base {relative_path}")


def _validated_base_ref(base_ref: object) -> str:
    if type(base_ref) is not str or not base_ref.strip():
        raise ExternalContractError("Compatibility base ref must be a non-empty string.")
    return base_ref.strip()


def _git_output(*args: str) -> str:
    try:
        result = subprocess.run(
            ("git", *args),
            check=True,
            capture_output=True,
            cwd=ROOT,
            encoding="utf-8",
        )
    except subprocess.CalledProcessError as exc:
        raise ExternalContractError("Compatibility baseline Git audit failed.") from exc
    return result.stdout


def _baseline_version(path: Path) -> tuple[int, int, int]:
    return _semantic_version(_baseline_version_text(path))


def _baseline_version_text(path: Path) -> str:
    suffix = "-shape.json"
    if not path.name.endswith(suffix):
        raise ExternalContractError("Compatibility baseline filename is invalid.")
    return path.name.removesuffix(suffix)


def _semantic_version(value: str) -> tuple[int, int, int]:
    parts = value.split(".")
    if len(parts) != 3 or any(not part.isdigit() for part in parts):
        raise ExternalContractError("Contract version must use numeric semantic versioning.")
    return int(parts[0]), int(parts[1]), int(parts[2])


def _openapi_operations() -> tuple[str, ...]:
    openapi = _json_object(_read_json(OPENAPI_PATH), "OpenAPI document")
    return _openapi_operations_from_payload(openapi)


def _openapi_operations_from_payload(openapi: dict[str, JsonValue]) -> tuple[str, ...]:
    paths = _json_object(openapi["paths"], "OpenAPI paths")
    operations: list[str] = []
    for path, path_item_value in sorted(paths.items()):
        path_item = _json_object(path_item_value, f"OpenAPI path {path}")
        for method in sorted(path_item):
            if method in {"delete", "get", "head", "options", "patch", "post", "put"}:
                operations.append(f"{method.upper()} {path}")
    return tuple(operations)


def _schema_payloads() -> dict[str, Schema]:
    return {path.name: cast(Schema, _read_json(path)) for path in sorted(SCHEMA_DIR.glob("*.json"))}


def _schema_registry(schemas: dict[str, Schema]) -> SchemaRegistry:
    registry = EMPTY_REGISTRY
    for schema in schemas.values():
        schema_id = schema.get("$id")
        if type(schema_id) is not str:
            raise ExternalContractError("External contract schemas require string $id values.")
        registry = registry.with_resource(
            schema_id,
            Resource.from_contents(schema, default_specification=DRAFT202012),
        )
    return registry


def _proposal_kind_tokens() -> tuple[str, ...]:
    return _PROPOSAL_SOURCE_INDEX.tokens(_source_paths())


def _parameterized_payload_kind_tokens() -> tuple[str, ...]:
    return tuple(sorted({*_proposal_kind_tokens(), *_SPECIAL_PARAMETERIZED_PAYLOAD_KINDS}))


def _source_paths() -> tuple[Path, ...]:
    return tuple(sorted(path for path in SRC_ROOT.rglob("*.py") if path.is_file()))


def _schema_refs(value: JsonValue) -> set[str]:
    refs: set[str] = set()
    if isinstance(value, dict):
        for key, nested in value.items():
            if key == "$ref" and type(nested) is str:
                refs.add(nested)
            else:
                refs.update(_schema_refs(nested))
    elif isinstance(value, list):
        for nested in value:
            refs.update(_schema_refs(nested))
    return refs


def _contains_key(value: JsonValue, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(_contains_key(nested, key) for nested in value.values())
    if isinstance(value, list):
        return any(_contains_key(nested, key) for nested in value)
    return False


def _schema_file_names() -> tuple[str, ...]:
    return tuple(path.name for path in sorted(SCHEMA_DIR.glob("*.json")))


def _parameterized_payload_kind(payload: JsonValue) -> str:
    proposal = _json_object(payload, "proposal example")
    proposal_kind = proposal.get("proposal_kind")
    if type(proposal_kind) is str and proposal_kind:
        return proposal_kind
    submission_kind = proposal.get("submission_kind")
    if type(submission_kind) is str and submission_kind in _SPECIAL_PARAMETERIZED_PAYLOAD_KINDS:
        return submission_kind
    if set(proposal) == {"proposal"}:
        return _parameterized_payload_kind(proposal["proposal"])
    raise ExternalContractError("Parameterized payload example requires a public discriminator.")


def _successful_response(response: ServerResponse, *, expected_status: int) -> dict[str, JsonValue]:
    if response.status_code != expected_status:
        raise ExternalContractError(
            f"Contract fixture server expected {expected_status}, got {response.status_code}."
        )
    return _json_object(response.payload, "server response")


def _read_json(path: Path) -> JsonValue:
    return validate_json_value(json.loads(path.read_text(encoding="utf-8")))


def _write_json(path: Path, payload: JsonValue) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(validate_json_value(payload), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _json_object(value: JsonValue, field_name: str) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise ExternalContractError(f"{field_name} must be a JSON object.")
    return value


def _json_list(value: JsonValue, field_name: str) -> list[JsonValue]:
    if not isinstance(value, list):
        raise ExternalContractError(f"{field_name} must be a JSON list.")
    return value


def _exact_interaction_kind_set(value: JsonValue, field_name: str) -> frozenset[str]:
    values = _json_list(value, field_name)
    interaction_kinds: list[str] = []
    for item in values:
        if type(item) is not str or not item:
            raise ExternalContractError(f"{field_name} must contain interaction-kind strings.")
        interaction_kinds.append(item)
    if not interaction_kinds:
        raise ExternalContractError(f"{field_name} must not be empty.")
    if len(interaction_kinds) != len(set(interaction_kinds)):
        raise ExternalContractError(f"{field_name} must not contain duplicates.")
    return frozenset(interaction_kinds)


def _required_string(payload: dict[str, JsonValue], key: str) -> str:
    value = payload[key]
    if type(value) is not str or not value:
        raise ExternalContractError(f"{key} must be a non-empty string.")
    return value


def _string_constant(node: ast.expr | None) -> str | None:
    if not isinstance(node, ast.Constant) or type(node.value) is not str:
        return None
    return node.value


def _type_tokens(value: JsonValue | None) -> set[str]:
    if type(value) is str:
        return {value}
    if isinstance(value, list):
        return {item for item in value if type(item) is str}
    return set()


def _string_set(value: JsonValue | None) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {item for item in value if type(item) is str}


def _json_scalar_set(value: JsonValue | None) -> set[str | int | float | bool | None]:
    if not isinstance(value, list):
        return set()
    return {item for item in value if not isinstance(item, dict | list)}


def _object_or_empty(value: JsonValue | None) -> dict[str, JsonValue]:
    if isinstance(value, dict):
        return value
    return {}


def _object_list(value: JsonValue | None) -> list[dict[str, JsonValue]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _file_hash(path: Path) -> str:
    canonical_text = path.read_text(encoding="utf-8")
    return hashlib.sha256(canonical_text.encode("utf-8")).hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())
