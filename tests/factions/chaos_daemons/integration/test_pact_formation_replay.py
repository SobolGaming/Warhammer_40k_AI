"""Narrow Shadow Legion integration replay from immutable, detached lifecycle fixtures."""

import gzip
import hashlib
from copy import deepcopy
from pathlib import Path
from typing import cast

import msgspec
import pytest

from warhammer40k_core.adapters.local_session import (
    LOCAL_GAME_SESSION_PERSISTENCE_SCHEMA_VERSION,
    LocalGameSession,
    LocalGameSessionPersistenceError,
)
from warhammer40k_core.engine.catalog_modifier_ignore import (
    ModifierIgnoreKind,
    modifier_ignore_permissions_for_subject,
)
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.effects import EffectExpirationBoundary, PersistingEffectPayload
from warhammer40k_core.engine.event_log import (
    EventLog,
    EventRecordPayload,
    JsonValue,
    canonical_json,
    validate_json_value,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner, replay_event_log_hash
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

PINS = {
    "fight-pending": "48a118660b2cb0421a9af99d32b6087fd9b7162947a283d74f459a6e4b25d1b6",
    "shoot-pending": "524dc555b5073cfb1dca5666d57680e9fb9a49aae40ce92e96f9e46a3f4d2620",
    "before-88": "39ab4390597f35866776026d240180f46ded1d5f1066e1f09562761ba02dd162",
    "complete": "c2605b3cd65f4256f2f12f9f674b5665ef974eaea0a4c2ad24553ddee08ce5a4",
    "fight-window": "e3c22601df04d104224528fdb842e59bdf7c61f2ce4dd0242fa7b3994526c8cc",
    "fight-rolled": "cb817eaacab9d80ed33ae0323a58a87098b296e916addb90aed28a7966f54a7f",
    "opening": "0e823de808dd7bc2e550ba321d7c7c4d854672a858c591a6e91ca9f2cf1bbd4e",
    "up-before": "ded1e1a0826f6b4da0b3566a2be1bdd9e8da9c0799c2fbaa85f6d29cf4eeb801",
    "up-pending": "3fd854bda16407f0aef09d13dffaa87340841ee0f1894937f2ca083a838b7da7",
    "down-3": "76b8f0e25ee71d4b6c1332f8abd2c48da27d23ca29f8c3955670eea39fb6c716",
    "up-after": "a36b0e8cb95a4f084d0f0a568c9401e6b090c2ead86ea79f3504c77fbaf2f71c",
    "decline": "7d153dff39ed1d1329e981bc7c2caef09f79c1fac9eeb467ee1b062163e6e935",
}
ROOT = Path(__file__).with_name("faith_cases")


def obj(value: JsonValue, *keys: str | int) -> dict[str, JsonValue]:
    for key in keys:
        if isinstance(key, int):
            assert isinstance(value, list)
            value = value[key]
        else:
            assert isinstance(value, dict)
            value = value[key]
    assert isinstance(value, dict)
    return value


def array(value: JsonValue) -> list[JsonValue]:
    assert isinstance(value, list)
    return value


def fixture(key: str) -> GameLifecyclePayload:
    raw = gzip.decompress((ROOT / (key + ".json.gz")).read_bytes())
    assert hashlib.sha256(raw).hexdigest() == PINS[key]
    # The digest authenticates a whole saved lifecycle before any test mutates it.
    payload = validate_json_value(msgspec.json.decode(raw))
    assert isinstance(payload, dict)
    assert {
        "config",
        "parameterized_movement_proposals",
        "state",
        "decisions",
        "reaction_queue",
    } <= payload.keys()
    # Preserve the entire source-pinned snapshot. Only the faction package
    # checksum and its dependent audit commitments differ in the current build.
    # Pin both identities independently of the runtime that restores the game.
    original = "f75b55fd627ea8be710833330972ba93cd3506d0db20d469f1a0dedd86f3112c"
    current = "2e6de0ab54b8f51d8a4ef442261f9e582dec4ffdac4e360b12e3dd6fa3afc3be"
    audit = obj(payload, "runtime_content_audit")
    activation = obj(audit, "activation")
    for row in (activation, audit):
        assert row["source_package_hashes"] == [original]
    assert activation["activation_hash"] == digest({**activation, "activation_hash": ""})
    assert audit["bundle_summary_hash"] == digest({**audit, "bundle_summary_hash": ""})
    activation["source_package_hashes"] = [current]
    audit["source_package_hashes"] = [current]
    activation["activation_hash"] = digest({**activation, "activation_hash": ""})
    audit["bundle_summary_hash"] = digest({**audit, "bundle_summary_hash": ""})
    return cast(GameLifecyclePayload, payload)


def before() -> GameLifecyclePayload:
    return fixture("before-88")


def final() -> GameLifecyclePayload:
    return fixture("complete")


def digest(value: object) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def persistence(initial: GameLifecyclePayload, life: GameLifecycle) -> dict[str, JsonValue]:
    # Rebuild all envelope commitments, including the correlated replay tail.
    artifact = ReplayArtifact.capture(
        artifact_id=f"session-persistence:{life.config.game_id}",
        initial_lifecycle_payload=initial,
        final_lifecycle=life,
    )
    controller = life.decision_controller
    assert life.state is not None
    rng = DiceRollManager(
        life.state.private_rng_seed, event_log=controller.event_log
    ).rng.to_payload()
    p = life.to_payload()
    body = {
        "schema_version": LOCAL_GAME_SESSION_PERSISTENCE_SCHEMA_VERSION,
        "lifecycle": p,
        "initial_replay_lifecycle": initial,
        "source_identity": artifact.source_identity.to_payload(),
        "rng_state": rng,
        "replay_artifact": artifact.to_payload(),
        "lifecycle_hash": digest(p),
        "decision_records_hash": digest(p["decisions"]["records"]),
        "event_log_hash": replay_event_log_hash(life),
        "rng_state_hash": digest(rng),
    }
    return obj(validate_json_value({**body, "content_hash": digest(body)}))


def test_completed_resume() -> None:
    initial = fixture("up-before")
    p = fixture("up-after")
    envelope = persistence(initial, exact(p))
    session = LocalGameSession.from_persistence_payload(envelope)
    assert session.lifecycle.to_payload() == p
    events = p["decisions"]["event_log"]
    (reroll,) = [obj(e["payload"]) for e in events if e["event_type"] == "dice_reroll_resolved"]
    (replacement,) = [
        obj(e["payload"])
        for e in events
        if e["event_type"] == "dice_rolled"
        and obj(e["payload"])["roll_id"]
        == obj(reroll, "rerolls", 0, "replacement_result")["roll_id"]
    ]
    swap = array(replacement["values"])[::-1]
    assert swap != replacement["values"]
    replacement["values"] = swap
    (resolved,) = [
        obj(e["payload"])
        for e in events
        if e["event_type"] == "chaos_space_marines_dark_pact_resolved"
    ]
    for row in (reroll, obj(resolved, "leadership_roll")):
        row["current_values"] = swap
        obj(row, "rerolls", 0, "replacement_result")["values"] = swap
    obj(resolved, "leadership_modified_roll", "unmodified")["component_values"] = swap
    # Corrupt both the save and replay tail. Rebuild every derived hash, including RNG.
    with pytest.raises(GameLifecycleError, match="Completed Leadership RNG journal drift"):
        GameLifecycle.from_payload(deepcopy(p))
    envelope["lifecycle"] = validate_json_value(p)
    obj(envelope, "replay_artifact")["event_records"] = validate_json_value(
        events[len(initial["decisions"]["event_log"]) :]
    )
    envelope["rng_state"] = validate_json_value(
        DiceRollManager(
            p["state"]["private_rng_seed"], event_log=EventLog.from_payload(events)
        ).rng.to_payload()
    )
    envelope["lifecycle_hash"] = digest(p)
    envelope["event_log_hash"] = digest(events)
    envelope["rng_state_hash"] = digest(envelope["rng_state"])
    envelope["content_hash"] = digest({k: v for k, v in envelope.items() if k != "content_hash"})
    with pytest.raises(LocalGameSessionPersistenceError, match="could not be reconstructed") as exc:
        LocalGameSession.from_persistence_payload(envelope)
    assert isinstance(exc.value.__cause__, GameLifecycleError)
    assert "Completed Leadership RNG journal drift" in str(exc.value.__cause__)
    print("standalone and fully rehashed session", str(exc.value.__cause__))


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("fight-pair", "RNG journal drift"),
        ("replacement-only", "RNG journal drift"),
        ("mirror-only", "outcome drift"),
        ("modified-only", "modified components drift"),
        ("paired-grant", "first roll or grant drift"),
        ("paired-original", "first roll or grant drift"),
        ("missing-choice", "missing acceptance"),
        ("wrong-link", "first roll or grant drift"),
        ("terminal-mirror", "outcome drift"),
        ("decline", "RNG journal drift"),
        ("damage-link", "Mortal-wound application start authority lacks exactly one continuation"),
        ("missing-outcome", "terminal resolution absent"),
        ("late-target", "completed damage target drift"),
        ("damage-draw", "failure damage draw drift"),
        ("false-source", "unregistered source"),
    ],
)
def test_completed_drift(case: str, reason: str) -> None:
    key = {"fight-pair": "fight-rolled", "terminal-mirror": "down-3", "decline": "decline"}.get(
        case, "up-after"
    )
    if case in ("damage-link", "damage-draw", "late-target", "missing-outcome"):
        key = "down-3"
    p = fixture(key)
    decisions = p["decisions"]
    events = decisions["event_log"]
    request = next(
        r["request"]
        for r in decisions["records"]
        if r["request"]["decision_type"] == "select_dice_reroll"
    )
    pos = next(
        i
        for i, e in enumerate(events)
        if e["event_type"] == "decision_recorded" and obj(e["payload"])["request"] == request
    )
    requests = [
        obj(request["payload"]),
        obj(events[pos]["payload"], "request", "payload"),
        obj(events[pos - 1]["payload"], "payload"),
    ]
    (resolved,) = [
        obj(e["payload"])
        for e in events
        if e["event_type"] == "chaos_space_marines_dark_pact_resolved"
    ]
    if case == "missing-outcome":
        resolved.pop("leadership_roll")
    elif case == "late-target":
        obj(resolved, "mortal_wound_application")["target_unit_instance_id"] = "different-unit"
    elif case == "damage-link":
        started = next(
            obj(e["payload"])
            for e in events
            if e["event_type"] == "mortal_wound_application_started"
        )
        started["application_id"] = "other-commit"
    elif case == "damage-draw":
        assert events[pos + 3]["event_type"] == "dice_rolled"
        values = array(obj(events[pos + 3]["payload"])["values"])
        values[0] = 5 if values[0] == 6 else 6
    elif case == "false-source":
        for q in requests:
            obj(q, "source")["source_ability_id"] = "other-printed-rule"
    elif case == "decline":
        obj(events[pos + 1]["payload"])["decision_id"] = "other-decline"
    elif case == "missing-choice":
        events[pos]["event_type"] = "unused"
        events[pos]["payload"] = {}
    elif case == "wrong-link":
        for q in requests:
            q["preparation_result_id"] = "other-commit"
    elif case == "paired-grant":
        for q in requests:
            obj(q, "source")["source_model_instance_id"] = "other-bearer"
    elif case == "paired-original":
        original = obj(events[pos - 2]["payload"])
        original["values"] = array(original["values"])[::-1]
        assert original["values"] != obj(request["payload"])["current_values"]
        for q in requests:
            q["current_values"] = original["values"]
    elif case == "modified-only":
        parts = obj(resolved, "leadership_modified_roll", "unmodified")["component_values"]
        array(parts).reverse()
    else:
        replacement = obj(events[pos + 1]["payload"])
        rev = list(reversed(array(replacement["values"])))
        assert rev != replacement["values"]
        if case in ("fight-pair", "replacement-only"):
            replacement["values"] = rev
        if case != "replacement-only":
            targets = [obj(resolved, "leadership_roll")]
            if case == "fight-pair":
                targets.append(obj(events[pos + 2]["payload"]))
            for target in targets:
                target["current_values"] = rev
                obj(target, "rerolls", 0, "replacement_result")["values"] = rev
            obj(resolved, "leadership_modified_roll", "unmodified")["component_values"] = rev
    expected = reason if case == "damage-link" else "Completed Leadership " + reason
    with pytest.raises(GameLifecycleError, match=expected) as exc:
        GameLifecycle.from_payload(p)
    print(case, str(exc.value))


def test_unrelated_and_terminal() -> None:
    # A non-Fiery completed game should only validate its original formation and expiration.
    lifecycle = exact(final())
    assert lifecycle.state is not None
    assert not lifecycle.state.persisting_effects
    assert not lifecycle.decision_controller.queue.pending_requests
    assert len(lifecycle.decision_controller.records) == 89


def submit(life: GameLifecycle, opt: str, rid: str) -> None:
    (q,) = life.decision_controller.queue.pending_requests
    assert q.actor_id == "player-b"
    status = LocalGameSession(lifecycle=life).submit_option(
        request_id=q.request_id, option_id=opt, result_id=rid
    )
    assert status.status_kind == LifecycleStatusKind.WAITING_FOR_DECISION


def no_optional_permission(life: GameLifecycle, uid: str) -> None:
    # Real bearer components and loaded permissions, before rolling.
    state = life.state
    assert state is not None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=uid)
    ix = life.ability_index_for_player("player-b")
    for model in unit.alive_models():
        assert not modifier_ignore_permissions_for_subject(
            state=state,
            ability_index=ix,
            unit_instance_id=uid,
            kind=ModifierIgnoreKind.LEADERSHIP_CHARACTERISTIC,
            model_instance_id=model.model_instance_id,
            weapon_profile_id=None,
            attack_context=None,
        )
    assert not modifier_ignore_permissions_for_subject(
        state=state,
        ability_index=ix,
        unit_instance_id=uid,
        kind=ModifierIgnoreKind.LEADERSHIP_ROLL,
        model_instance_id=None,
        weapon_profile_id=None,
        attack_context=None,
    )


@pytest.mark.parametrize(
    ("start", "window", "end", "first", "after", "accept"),
    [
        ("shoot-pending", "opening", "down-3", 7, 3, True),
        ("up-before", "up-pending", "up-after", 3, 6, True),
        ("shoot-pending", "opening", "decline", 7, 7, False),
        ("fight-pending", "fight-window", "fight-rolled", 2, 9, True),
    ],
)
def test_pledge(start: str, window: str, end: str, first: int, after: int, accept: bool) -> None:
    origin = fixture(start)
    life = exact(origin)
    (q,) = life.decision_controller.queue.pending_requests
    fight = start == "fight-pending"
    phase = "fight" if fight else "shooting"
    assert q.decision_type == "select_" + phase + "_unit_grant"
    uid = obj(q.payload)["unit_instance_id"]
    assert isinstance(uid, str)
    no_optional_permission(life, uid)
    commit = "pact-commit-fight" if fight else "pact:34"
    submit(life, next(o.option_id for o in q.options if o.label == "Make a Dark Pact"), commit)
    assert life.to_payload() == fixture(window)
    life = exact(fixture(window))
    (q,) = life.decision_controller.queue.pending_requests
    assert q.decision_type == "select_dice_reroll"
    assert (
        obj(q.payload, "source")["source_ability_id"] == "csm-v1008:cultist-firebrand:fiery-faith"
    )
    assert [o.option_id for o in q.options] == ["decline", "reroll:0,1"]
    rid = "faith-fight" if fight else "faith:35"
    submit(life, "reroll:0,1" if accept else "decline", rid)
    if after < 6:
        for i in range(3):
            life = exact(life.to_payload())
            (q,) = life.decision_controller.queue.pending_requests
            assert q.decision_type == "select_mortal_wound_model"
            submit(
                life,
                next(o.option_id for o in q.options if o.option_id.startswith("cav:cultist-mob:")),
                f"allocate:{i}",
            )
    assert life.to_payload() == fixture(end)
    final_life = exact(life.to_payload())
    seq = final_life.decision_controller.event_log.records[len(origin["decisions"]["event_log"]) :]

    def rows(kind: str) -> list[JsonValue]:
        return [e.payload for e in seq if e.event_type == kind]

    (event,) = rows("chaos_space_marines_dark_pact_resolved")
    event_data = obj(event)
    roll = obj(event_data, "leadership_roll")
    assert event_data["unit_grant_commitment_result_id"] == commit
    assert obj(roll, "original_result")["total"] == first
    assert (
        roll["current_total"] == obj(event_data, "leadership_modified_roll")["final_value"] == after
    )
    assert event_data["leadership_target"] == 6
    assert event_data["passed"] == (after >= 6)
    assert len(array(roll["rerolls"])) == len(rows("dice_reroll_resolved")) == int(accept)
    assert len(rows("dice_reroll_declined")) == int(not accept)
    if accept:
        assert obj(roll, "rerolls", 0)["selected_indices"] == [0, 1]
        assert obj(roll, "rerolls", 0)["decision_id"] == rid
    else:
        assert roll["current_values"] == obj(roll, "original_result")["values"]
    assert len(rows("d3_roll_resolved")) == int(after < 6)
    assert (
        len(rows("mortal_wound_model_allocated"))
        == len(rows("model_destroyed"))
        == (3 if after < 6 else 0)
    )
    (q,) = final_life.decision_controller.queue.pending_requests
    assert [o.label for o in q.options] == [
        "Dark Pacts: Lethal Hits",
        "Dark Pacts: Sustained Hits 1",
    ]
    a = ReplayArtifact.capture(
        artifact_id="joined-faith", initial_lifecycle_payload=origin, final_lifecycle=final_life
    )
    rep = ReplayRunner.from_payload(a.to_payload()).run()
    assert rep.reproduced_exactly
    assert rep.reproduced_decision_count == (5 if after < 6 else 2)
    print(phase, first, after, "reroll", accept, "replay", rep.reproduced_decision_count)


def exact(p: GameLifecyclePayload) -> GameLifecycle:
    life = GameLifecycle.from_payload(deepcopy(p))
    assert canonical_json(life.to_payload()) == canonical_json(p)
    return life


def installation(p: GameLifecyclePayload) -> EventRecordPayload:
    (row,) = [
        e
        for e in p["decisions"]["event_log"]
        if e["event_type"] == "generic_detachment_rule_effects_applied"
        and isinstance(descriptor := obj(e["payload"])["coverage_descriptor_id"], str)
        and "shadow-legion" in descriptor
    ]
    return row


def test_terminal() -> None:
    p = before()
    end = final()
    assert len(end["decisions"]["records"]) == 89
    assert len(end["decisions"]["event_log"]) == 1080
    life = exact(p)
    assert life.state is not None
    effects = [e for e in life.state.persisting_effects if "shadow-legion" in e.effect_id]
    assert len(effects) == 7
    assert all(e.expires_at(EffectExpirationBoundary.battle_end()) for e in effects)
    assert installation(end) == installation(p)
    row = end["decisions"]["records"][-1]
    assert p["decisions"]["queue"]["pending_requests"] == [row["request"]]
    status = life.submit_decision(DecisionResult.from_payload(row["result"]))
    if status.status_kind != LifecycleStatusKind.TERMINAL:
        status = life.advance_until_decision_or_terminal()
    assert status.status_kind == LifecycleStatusKind.TERMINAL
    assert life.to_payload() == end
    cold = exact(end)
    assert cold.state is not None
    assert not cold.state.persisting_effects
    assert not cold.decision_controller.queue.pending_requests
    assert canonical_json(cold.state.game_result_payload()) == canonical_json(
        end["decisions"]["event_log"][-1]["payload"]
    )
    a = ReplayArtifact.capture(
        artifact_id="genuine-end", initial_lifecycle_payload=p, final_lifecycle=cold
    )
    rep = ReplayRunner.from_payload(a.to_payload()).run()
    assert rep.reproduced_exactly
    assert rep.reproduced_decision_count == 1
    print("terminal cold and last-decision replay exact")


@pytest.mark.parametrize(
    ("tag", "reason"),
    [
        ("resurrect", "inventory differs"),
        ("missing_early", "inventory differs"),
        ("early_pair", "installation differs"),
        ("forged_terminal_install", "installation differs"),
        ("missing_setup", "installation history"),
        ("premature_terminal_record", "expiration outside"),
        ("duplicate_end", "expiration outside"),
        (
            "phase_drift",
            r"^ObjectiveControlRecord completed phase history player context is invalid\.$",
        ),
        ("score_drift", "differs from final records"),
        ("missing_end", "requires a completed battle"),
    ],
)
def test_invalid(tag: str, reason: str) -> None:
    p = before() if tag in ("missing_early", "early_pair", "premature_terminal_record") else final()
    ev = p["decisions"]["event_log"]
    row = installation(p)
    inv = array(obj(row["payload"])["persisting_effects"])
    from warhammer40k_core.engine.effects import PersistingEffect

    installed = [
        PersistingEffect.from_payload(cast(PersistingEffectPayload, obj(value))).to_payload()
        for value in inv
    ]
    assert installed == inv
    assert len(inv) == 7
    if tag == "resurrect":
        p["state"]["persisting_effects"].append(deepcopy(installed[0]))
    elif tag in ("missing_early", "early_pair"):
        p["state"]["persisting_effects"].remove(installed[0])
        if tag == "early_pair":
            inv.pop(0)
    elif tag == "forged_terminal_install":
        obj(inv[0], "effect_payload")["rule_ir_hash"] = "f" * 64
    elif tag == "missing_setup":
        row["event_type"] = "unused"
        row["payload"] = {}
    elif tag in ("premature_terminal_record", "duplicate_end"):
        prior = next(e for e in ev if e["event_type"] == "timing_window_opened")
        prior["event_type"] = "game_completed"
        prior["payload"] = final()["decisions"]["event_log"][-1]["payload"]
    elif tag == "phase_drift":
        obj(ev[-2]["payload"])["completed_phase"] = "movement"
    elif tag == "score_drift":
        data = obj(ev[-1]["payload"])
        rid = data["result_id"]
        assert isinstance(rid, str)
        data["result_id"] = rid + "-tamper"
    elif tag == "missing_end":
        ev[-1]["event_type"] = "unused"
        ev[-1]["payload"] = {}
    else:
        raise AssertionError(tag)
    with pytest.raises(
        GameLifecycleError, match=reason if tag == "phase_drift" else "Formation grant .*" + reason
    ) as exc:
        GameLifecycle.from_payload(p)
    print(tag, str(exc.value))


@pytest.mark.parametrize("case", ["paired-effect", "selection", "paired-bearer"])
def test_pending_tamper(case: str) -> None:
    p = fixture("fight-window")
    events = p["decisions"]["event_log"]
    if case == "paired-effect":
        effect = events[-5]["payload"]
        assert events[-5]["event_type"] == "fight_unit_selected_effect_granted"
        for row in [obj(effect, "grant", "persisting_effect"), obj(effect, "persisting_effect")]:
            row["source_rule_id"] = "other-grant"
    elif case == "selection":
        obj(events[-6]["payload"], "activation_selection")["result_id"] = "other-activation"
    else:
        for data in (
            obj(events[-1]["payload"])["payload"],
            p["decisions"]["queue"]["pending_requests"][0]["payload"],
        ):
            obj(data, "source")["source_model_instance_id"] = "other-bearer"
    with pytest.raises(GameLifecycleError) as err:
        GameLifecycle.from_payload(p)
    print(case, str(err.value))
    assert str(err.value) == "Leadership selection, RNG or source history drift."


def test_forward_audit_windows() -> None:
    """Typed controller ledger only, not a second Pact in the same native game."""
    from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
    from warhammer40k_core.engine.completed_grant_rolls import GrantAuditDice
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_record import DecisionRecord

    seed = "two-historical-choice-windows"
    controller = DecisionController()
    log = controller.event_log
    from warhammer40k_core.core.dice import DiceRollState
    from warhammer40k_core.engine.decision_request import DecisionRequest

    cases: list[
        tuple[
            int,
            tuple[DecisionRecord, DecisionRecord],
            DiceRollSpec,
            DecisionRequest,
            DecisionResult,
            DiceRollState,
            int,
        ]
    ] = []
    for number, key in enumerate(("up-after", "fight-rolled"), 1):
        if number == 2:
            DiceRollManager(seed, event_log=log).roll(
                DiceRollSpec(
                    expression=DiceExpression(quantity=1, sides=6),
                    reason="Independent hit",
                    roll_type="hit_roll",
                    actor_id="other",
                )
            )
        accepted: list[DecisionRecord] = []
        for raw in fixture(key)["decisions"]["records"][-3:-1]:
            template = DecisionRecord.from_payload(raw)
            controller.request_decision(template.request)
            accepted.append(controller.submit_result(template.result))
        spec = DiceRollSpec(
            expression=DiceExpression(quantity=2, sides=6),
            reason=f"Leadership test {number}",
            roll_type="leadership_test",
            actor_id="player-b",
        )
        cut = len(log.records)
        forward = DiceRollManager(seed, event_log=log)
        initial = forward.roll(spec)
        req = forward.build_reroll_request(
            initial, request_id=f"decision-request-{number * 3:06d}", allowed_selections=((0, 1),)
        )
        controller.request_decision(req)
        result = DecisionResult.for_request(
            request=req, result_id=f"decision:{number}", selected_option_id="reroll:0,1"
        )
        controller.submit_result(result)
        final = DiceRollManager(seed, event_log=log).resolve_reroll(
            initial, request=req, result=result, record_decision=False
        )
        first_record, second_record = accepted
        cases.append(
            (cut, (first_record, second_record), spec, req, result, final, len(log.records))
        )
    original = canonical_json(log.to_payload())
    events = log.records
    audit = GrantAuditDice(seed, controller.records)
    for cut, pair, spec, req, result, final, stop in cases:
        audit.advance(events, cut, *pair)
        first = audit.roll(spec)
        offered = audit.build_reroll_request(
            first, request_id=audit.next_request_id(), allowed_selections=((0, 1),)
        )
        assert offered == req
        audit.offer(offered)
        assert audit.resolve_reroll(first, request=offered, result=result) == final
        assert audit.event_log.records_since(cut) == events[cut:stop]
        assert (
            audit.rng.to_payload()
            == DiceRollManager(seed, event_log=EventLog(list(events[:stop]))).rng.to_payload()
        )
    assert audit.rng.draw_count == 9
    assert canonical_json(log.to_payload()) == original
    with pytest.raises(GameLifecycleError, match="non-monotonic roll cutoff"):
        audit.advance(events, cases[0][0], *cases[0][1])
    print("two windows, one unrelated D6, nine draws, exact ordered journal, unchanged input")


# The original b8b30d31 digests belong to the earlier captures.
# DiceRollManager produced these pins from the current captures, including neutral
# events and all decision tokens. GrantAuditDice must reproduce the same history.
_CURRENT_CAPTURE_HISTORIES: dict[str, list[str | int]] = {
    "fight-rolled": [
        "922a1a7579fca62c81f7941f9166366516cc92c3aa8d121236a0b45b0635d778",
        6,
        373,
        369,
    ],
    "down-3": ["5780261a1b31d7fdfa028083c5f386e07064d533f1a7c1042588f293db87776a", 5, 309, 303],
    "decline": ["fef06716d94397c1a34b87b2983a4176e59beca974b3899f139cb612c3f88f1a", 2, 277, 279],
    "up-after": ["22d8a669c809eb4bdced7debcecdc1b4220f467757143d99160109ed18a47b55", 4, 278, 280],
}


@pytest.mark.parametrize("key", tuple(_CURRENT_CAPTURE_HISTORIES))
def test_audit_prefix_parity(key: str) -> None:
    from warhammer40k_core.engine.completed_grant_rolls import GrantAuditDice
    from warhammer40k_core.engine.decision_controller import DecisionController

    p = fixture(key)
    dc = DecisionController.from_payload(p["decisions"])
    seed = p["state"]["private_rng_seed"]
    expected = DiceRollManager(seed, event_log=dc.event_log)
    cursor = GrantAuditDice(seed, dc.records)
    events = dc.event_log.records
    cursor.advance(events, len(events), *dc.records[-2:])
    assert cursor.rng.to_payload() == expected.rng.to_payload()
    assert cursor.decision_records == dc.records == expected.decision_records
    assert cursor.history_counters[0] == len(events)
    assert cursor.history_counters[1] == expected.history_counters[1]
    assert cursor.history_counters[2] == expected.history_counters[2]
    assert cursor.history_counters[3] == expected.history_counters[3]
    assert [
        cursor.rng.history_digest(),
        cursor.rng.draw_count,
        len(events),
        len(cursor.rng.history),
    ] == _CURRENT_CAPTURE_HISTORIES[key]
    assert dc.to_payload() == p["decisions"]


@pytest.mark.parametrize(
    "field", ["clean", "secret", "neutral", "actor", "wrong-record", "missing"]
)
def test_pair_preconditions(field: str) -> None:
    from warhammer40k_core.engine.completed_grant_rolls import GrantAuditDice
    from warhammer40k_core.engine.decision_record import DecisionRecord

    p = fixture("fight-rolled")
    record = DecisionRecord.from_payload(p["decisions"]["records"][0])
    seed = p["state"]["private_rng_seed"]
    offered = obj(validate_json_value(record.request.to_payload()))
    accepted = deepcopy(record.to_payload())
    if field == "secret":
        offered["secret"] = True
    elif field == "neutral":
        assert isinstance(offered["payload"], dict)
        offered["payload"]["weapon_instance_id"] = "untrusted"
    elif field == "actor":
        offered["actor_id"] = "other"
    elif field == "wrong-record":
        accepted["record_id"] = "decision-record-000002"
    log = EventLog()
    q = log.append("decision_requested", offered)
    r = log.append("decision_recorded", accepted)
    cursor = GrantAuditDice(seed, () if field == "missing" else (record,))
    before = cursor.rng.to_payload()
    taken = cursor.project_pair(q, r)
    assert taken is (field == "clean")
    if taken:
        assert cursor.rng.to_payload() == DiceRollManager(seed, event_log=log).rng.to_payload()
    else:
        assert cursor.rng.to_payload() == before
        assert cursor.history_counters[0] == 0
        assert cursor.history_counters[2] == 0
        assert not cursor.decision_records
