"""Stock December opponent Shooting-start choices with a real enemy shooter."""

from copy import deepcopy
from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import events, exact_restore
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import resume
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    swallow_energy,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose

MISCHIEF = "40k-app:v1008:chaos-daemons:the-changeling:000001118:mischief-and-confusion"
FASCINATION = "40k-app:v1008:chaos-daemons:contorted-epitome:000001647:horrible-fascination"


def _shooting_positions() -> dict[str, tuple[Pose, ...]]:
    return {
        "epitome": (Pose.at(27.8, 55),),
        "daemonettes": tuple(Pose.at(30 + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
        "belakor": (Pose.at(40.5, 55),),
    }


def test_unattached_epitome_backlash_never_uses_the_nearby_bodyguard() -> None:
    from warhammer40k_core.engine.damage_allocation import model_by_id

    config = epitome_daemonettes_config(attached=False)
    life, units = formation_model_scene(
        config=replace(config, private_rng_seed="0e" * 32),
        poses=_shooting_positions(),
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    session = formation_session(life)
    caster = units["epitome"]
    (bearer,) = caster.own_model_ids()
    guards = units["daemonettes"].own_model_ids()
    target = units["belakor"].unit_instance_id
    request = begin(session)
    assert request.actor_id == "player-a"
    assert request.decision_type == "select_faction_rule_shooting_phase_start_option"
    (pair,) = (o for o in request.options if o.option_id != "decline")
    choice = payload_object(pair.payload)
    assert choice["source_rule_id"] == FASCINATION
    assert choice["source_rules_unit_instance_id"] == caster.unit_instance_id
    assert choice["source_model_instance_id"] == bearer
    assert choice["target_unit_instance_id"] == target
    assert life.state is not None
    initial = {
        mid: model_by_id(state=life.state, model_instance_id=mid).current_wounds
        for mid in (bearer, *guards)
    }
    session = resume(session)
    pending = choose(session, pair.option_id, result_id="disrupt")
    assert pending.actor_id == "player-b"
    assert pending.decision_type == "select_shooting_unit"
    assert target in {o.option_id for o in pending.options}
    game = exact_restore(session.lifecycle)
    (record,) = events(game, "shooting_disruption_resolved")
    row = payload_object(record.payload)
    assert (row["d6"], row["mortal_wounds"]) == (1, 2)
    application = payload_object(row["mortal_wound_application"])
    assert application["target_unit_instance_id"] == caster.unit_instance_id
    assert application["spill_over"] is False
    assert application["ignored_mortal_wounds"] == 0
    protections = application["feel_no_pain_resolutions"]
    assert isinstance(protections, list)
    assert len(protections) == 2
    for protection in protections:
        assert payload_object(protection)["source"] is None
        assert payload_object(protection)["rolls"] == []
    assert game.state is not None
    assert not any(e.source_rule_id == FASCINATION for e in game.state.persisting_effects)
    for mid, wounds in initial.items():
        model = model_by_id(state=game.state, model_instance_id=mid)
        assert model.current_wounds == wounds - (2 if mid == bearer else 0)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="solo-backlash"))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize(
    ("changeling", "seed", "face"),
    [
        (True, "01", 5),
        (False, "05", 2),
        (True, "03", 1),
        (True, "10", 6),
        (False, "03", 1),
        (False, "14", 6),
    ],
)
def test_opponent_shooting_disruption(changeling: bool, seed: str, face: int) -> None:
    config = epitome_daemonettes_config(attached=True)
    poses = _shooting_positions()
    if changeling:
        ours, theirs = config.army_muster_requests
        assert ours.warlord_selection is not None
        assert config.army_catalog is not None
        profile = "000001118:the-changeling"
        unit = UnitMusterSelection(
            unit_selection_id="changeling",
            datasheet_id="000001118",
            model_profile_selections=(ModelProfileSelection(profile, 1),),
        )
        stripped = replace(
            ours,
            unit_selections=(unit, ours.unit_selections[1]),
            warlord_selection=replace(
                ours.warlord_selection, unit_selection_id="changeling", model_profile_id=profile
            ),
            attachment_declarations=(),
            points_source_package_id=None,
            unit_points=(),
        )
        points = calculate_mfm_army_points(catalog=config.army_catalog, request=stripped)
        config = replace(
            config,
            army_muster_requests=(
                replace(
                    stripped,
                    unit_points=points.roster_unit_point_values(),
                    points_source_package_id=ours.points_source_package_id,
                ),
                theirs,
            ),
        )
        poses["changeling"] = poses.pop("epitome")
    life, units = formation_model_scene(
        config=replace(config, private_rng_seed=seed * 32),
        poses=poses,
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    session = formation_session(life)
    request = begin(session)
    assert request.decision_type == "select_faction_rule_shooting_phase_start_option"
    assert request.actor_id == "player-a"
    source = MISCHIEF if changeling else FASCINATION
    assert payload_object(request.payload)["source_rule_id"] == source
    assert [o.option_id for o in request.options if o.option_id == "decline"] == (
        [] if changeling else ["decline"]
    )
    (pair,) = (o for o in request.options if o.option_id != "decline")
    model = units["changeling" if changeling else "epitome"].own_model_ids()[0]
    target = units["belakor"].unit_instance_id
    assert payload_object(pair.payload)["source_model_instance_id"] == model
    assert payload_object(pair.payload)["target_unit_instance_id"] == target
    exact_restore(life)
    pending = choose(session, pair.option_id, result_id="disrupt")
    if pending.decision_type == "select_feel_no_pain":
        assert face == 1
        assert not changeling
        session = resume(session)
        life = session.lifecycle
        assert life.pending_decision_request() == pending
        changed = deepcopy(life.to_payload())
        (pair_event,) = (
            e for e in changed["decisions"]["event_log"] if e["event_type"] == "d3_roll_resolved"
        )
        payload_object(pair_event["payload"])["value"] = 2
        with pytest.raises(GameLifecycleError, match="Shooting disruption D3 drift"):
            GameLifecycle.from_payload(changed)
        pending = choose(session, swallow_energy.SOURCE, result_id="ignore-backlash")
    (record,) = events(life, "shooting_disruption_resolved")
    resolved = payload_object(record.payload)
    assert resolved["source_rule_id"] == source
    assert resolved["source_model_instance_id"] == model
    assert resolved["target_unit_instance_id"] == target
    assert resolved["d6"] == face
    (roll,) = [
        r
        for event in events(life, "dice_rolled")
        if (r := payload_object(event.payload))["roll_id"] == resolved["roll_id"]
    ]
    assert roll["source"] == "rng"
    assert roll["values"] == [face]
    assert payload_object(roll["spec"])["actor_id"] == model
    assert pending.actor_id == "player-b"
    if face == 6:
        assert pending.decision_type == "select_charging_unit"
        assert not any(
            r.request.decision_type == "select_shooting_unit"
            for r in life.decision_controller.records
        )
    else:
        assert pending.decision_type == "select_shooting_unit"
        assert target in {o.option_id for o in pending.options}
    assert life.state is not None
    effects = [
        e for e in life.state.persisting_effects_for_unit(target) if e.source_rule_id == source
    ]
    if face == 1:
        assert not effects
        if changeling:
            # A no-effect receipt still belongs to its original physical D6.
            drifted = deepcopy(life.to_payload())
            for event in drifted["decisions"]["event_log"]:
                if event["event_type"] == "shooting_disruption_resolved" or (
                    event["event_type"] == "dice_rolled"
                    and payload_object(event["payload"])["roll_id"] == resolved["roll_id"]
                ):
                    payload_object(event["payload"])["roll_id"] = "roll-999999"
            with pytest.raises(GameLifecycleError, match="Shooting disruption physical roll drift"):
                GameLifecycle.from_payload(drifted)
        else:
            drifted = deepcopy(life.to_payload())
            (derived_event,) = (
                e
                for e in drifted["decisions"]["event_log"]
                if e["event_type"] == "d3_roll_resolved"
            )
            payload_object(derived_event["payload"])["value"] = 2
            with pytest.raises(GameLifecycleError, match="Shooting disruption D3 drift"):
                GameLifecycle.from_payload(drifted)
        for owner in (source, "unregistered-source"):
            changed = deepcopy(life.to_payload())
            log = changed["decisions"]["event_log"]
            extra = deepcopy(next(e for e in log if e["event_id"] == record.event_id))
            extra["event_id"] = f"event-{len(log) + 1:06d}"
            payload_object(extra["payload"])["source_rule_id"] = owner
            log.append(extra)
            with pytest.raises(GameLifecycleError, match="Shooting disruption unexpected"):
                GameLifecycle.from_payload(changed)
        if changeling:
            assert "mortal_wounds" not in resolved
        else:
            # The damage result must be the consequence of this caster's
            # immediate D3, including through an interrupted Feel No Pain.
            checkpoint = exact_restore(life).to_payload()
            # The caster survived. The two agreeing summaries still have to
            # match the protection offered for this wound at allocation.
            for field, value in (("source_id", source), ("threshold", 5), ("mortal_wounds", False)):
                altered = deepcopy(checkpoint)
                copies: list[str] = []
                for entry in altered["decisions"]["event_log"]:
                    kind = entry["event_type"]
                    if kind == "mortal_wound_model_destructions_finalized":
                        key = "application"
                    elif kind == "shooting_disruption_resolved":
                        key = "mortal_wound_application"
                    else:
                        continue
                    packet = payload_object(payload_object(entry["payload"])[key])
                    saves = packet["feel_no_pain_resolutions"]
                    assert isinstance(saves, list)
                    protection = payload_object(saves[0])
                    attempts = protection["rolls"]
                    assert isinstance(attempts, list)
                    (attempt,) = attempts
                    for item in (protection, payload_object(attempt)):
                        prevention = payload_object(item["source"])
                        assert prevention["source_id"] == swallow_energy.SOURCE
                        prevention[field] = value
                    copies.append(key)
                assert copies == ["application", "mortal_wound_application"]
                with pytest.raises(
                    GameLifecycleError, match="Mortal-wound prevention source drift"
                ):
                    GameLifecycle.from_payload(altered)

            for mutation in ("ignored", "reused", "order", "truncated", "swap"):
                altered = deepcopy(checkpoint)
                mutated_events = altered["decisions"]["event_log"]
                for entry in mutated_events:
                    if entry["event_type"] == "mortal_wound_model_destructions_finalized":
                        key = "application"
                    elif entry["event_type"] == "shooting_disruption_resolved":
                        key = "mortal_wound_application"
                    else:
                        continue
                    packet = payload_object(payload_object(entry["payload"])[key])
                    saves = packet["feel_no_pain_resolutions"]
                    assert isinstance(saves, list)
                    assert len(saves) == 3
                    if mutation == "swap":
                        assert all(
                            payload_object(item)["ignored_wounds"] == 1 for item in saves[1:]
                        )
                        saves[1], saves[2] = saves[2], saves[1]
                    elif mutation == "order":
                        saves.reverse()
                    elif mutation == "reused":
                        saves[0] = deepcopy(saves[1])
                    else:
                        packet["ignored_mortal_wounds"] = 1
                        packet["remaining_mortal_wounds_lost"] = 1
                        if mutation == "truncated":
                            saves.pop()
                if mutation == "truncated":
                    last = max(
                        i
                        for i, e in enumerate(mutated_events)
                        if e["event_type"] == "mortal_wound_model_allocated"
                    )
                    mutated_events.pop(last)
                    for number, row_event in enumerate(mutated_events, 1):
                        row_event["event_id"] = f"event-{number:06d}"
                with pytest.raises(GameLifecycleError, match="Mortal-wound prevention"):
                    GameLifecycle.from_payload(altered)

            for field, replacement in (
                ("mortal_wounds", 2),
                ("target_unit_instance_id", target + "-changed"),
                ("source_model_instance_id", model + "-changed"),
                ("roll_id", "roll:wrong-source"),
                ("mortal_wound_application", None),
            ):
                broken = deepcopy(checkpoint)
                (receipt,) = (
                    e
                    for e in broken["decisions"]["event_log"]
                    if e["event_type"] == "shooting_disruption_resolved"
                )
                payload_object(receipt["payload"])[field] = replacement
                with pytest.raises(GameLifecycleError, match="Shooting disruption"):
                    GameLifecycle.from_payload(broken)
            # The opponent's Shooting choice follows the caster's damage receipt.
            delayed = deepcopy(checkpoint)
            history = delayed["decisions"]["event_log"]
            idx = next(i for i, e in enumerate(history) if e["event_id"] == record.event_id)
            receipt = history[idx]
            issued = next(e for e in history[idx + 1 :] if e["event_type"] == "decision_requested")
            receipt["event_type"], issued["event_type"] = (
                issued["event_type"],
                receipt["event_type"],
            )
            receipt["payload"], issued["payload"] = issued["payload"], receipt["payload"]
            with pytest.raises(
                GameLifecycleError, match="Shooting disruption self-damage resolution drift"
            ):
                GameLifecycle.from_payload(delayed)
            reused = deepcopy(checkpoint)
            trail = reused["decisions"]["event_log"]
            d3 = next(i for i, e in enumerate(trail) if e["event_type"] == "d3_roll_resolved")
            raw = payload_object(trail[d3 - 1]["payload"])
            derived = payload_object(trail[d3]["payload"])
            raw["roll_id"] = resolved["roll_id"]
            payload_object(derived["source_d6_result"])["roll_id"] = resolved["roll_id"]
            with pytest.raises(GameLifecycleError, match="Shooting disruption D3"):
                GameLifecycle.from_payload(reused)
            application = payload_object(resolved["mortal_wound_application"])
            assert application["spill_over"] is False
            assert application["mortal_wounds"] == resolved["mortal_wounds"]
            assert (
                application["target_unit_instance_id"]
                == "attached-unit:" + units["daemonettes"].unit_instance_id
            )
            assert resolved["mortal_wounds"] == 3
            assert application["ignored_mortal_wounds"] == 2
            rows = application["applications"]
            assert isinstance(rows, list)
            (damage,) = rows
            assert payload_object(damage)["model_instance_id"] == model
            assert payload_object(damage)["wounds_lost"] == 1
            resolutions = application["feel_no_pain_resolutions"]
            assert isinstance(resolutions, list)
            assert len(resolutions) == 3
            assert all(
                payload_object(payload_object(r)["source"])["source_id"] == swallow_energy.SOURCE
                for r in resolutions
            )
    else:
        saved = payload_object(resolved["persisting_effect"])
        assert saved["source_rule_id"] == source
        assert saved["target_unit_instance_ids"] == [target]
        assert saved["owner_player_id"] == "player-a"
        assert payload_object(saved["effect_payload"])["effect_kind"] == (
            "shooting_prohibition" if face == 6 else "attacking_unit_hit_penalty"
        )
        if face != 6:
            (effect,) = effects
            assert effect.to_payload() == saved
            # A legal shooter menu alone cannot establish the penalty on its future attacks.
            restored = exact_restore(life)
            assert restored.pending_decision_request() == pending
            broken = deepcopy(restored.to_payload())
            broken["state"]["persisting_effects"].remove(effect.to_payload())
            with pytest.raises(GameLifecycleError, match="Shooting disruption effect inventory"):
                GameLifecycle.from_payload(broken)
            broken = deepcopy(restored.to_payload())
            (receipt,) = (
                e
                for e in broken["decisions"]["event_log"]
                if e["event_type"] == "shooting_disruption_resolved"
            )
            payload_object(receipt["payload"])["d6"] = 6
            with pytest.raises(GameLifecycleError, match="Shooting disruption resolution"):
                GameLifecycle.from_payload(broken)
    if face in (2, 5):
        grant = choose(session, target, result_id="attacker")
        assert grant.decision_type == "select_shooting_unit_grant"
        choose(session, "decline_shooting_unit_grant", result_id="no-grant")
        declaration = choose(session, "normal", result_id="ordinary")
        row = next(
            w
            for w in weapon_rows(declaration)
            if w["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
        )
        victim = units["daemonettes"].unit_instance_id
        if not changeling:
            victim = "attached-unit:" + victim
        assert (
            submit(session, [row], [victim], "normal").status_kind
            is not LifecycleStatusKind.INVALID
        )
        for i in range(60):
            pending = begin(session)
            if pending.decision_type == "select_charging_unit":
                break
            if pending.decision_type == "select_psychic_attack_modifier_ignores":
                assert pending.actor_id == "player-b"
                assert payload_object(pending.payload)["hit_roll_modifier"] == -1
                option = "keep-all-modifiers"
            elif pending.decision_type == "select_feel_no_pain":
                option = swallow_energy.SOURCE
            else:
                assert pending.decision_type in (
                    "select_damage_allocation_model",
                    "select_mortal_wound_model",
                )
                option = next(
                    o.option_id
                    for o in pending.options
                    if o.option_id in units["daemonettes"].own_model_ids()
                )
            choose(session, option, result_id=f"volley-{i}")
        else:
            pytest.fail("Volley did not return to unit selection.")
        hits = [
            payload_object(step["payload"])
            for event in events(life, "attack_sequence_step")
            if (step := payload_object(event.payload))["step"] == "hit"
        ]
        assert hits
        assert all(
            h["weapon_profile_id"] == row["weapon_profile_id"] and h["modifier"] == -1 for h in hits
        )
    elif face == 1:
        choose(session, "complete_shooting_phase", result_id="finish")
    assert len(events(life, "shooting_phase_completed")) == 1
    assert life.state is not None
    assert life.state.current_battle_phase is BattlePhase.CHARGE
    assert all(e.source_rule_id != source for e in life.state.persisting_effects)
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="shooting-disruption"))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize("near", [True, False])
def test_only_eligible_psykers_share_one_optional_fascination(near: bool) -> None:
    config = epitome_daemonettes_config(attached=True)
    ours, theirs = config.army_muster_requests
    assert config.army_catalog is not None
    second = replace(ours.unit_selections[0], unit_selection_id="second")
    expanded = replace(
        ours,
        unit_selections=(*ours.unit_selections, second),
        points_source_package_id=None,
        unit_points=(),
    )
    points = calculate_mfm_army_points(catalog=config.army_catalog, request=expanded)
    paid = replace(
        expanded,
        unit_points=points.roster_unit_point_values(),
        points_source_package_id=ours.points_source_package_id,
    )
    shift = 0 if near else -4
    life, units = formation_model_scene(
        config=replace(config, army_muster_requests=(paid, theirs)),
        poses={
            "epitome": (Pose.at(27.8 + shift, 55),),
            "second": (Pose.at(31, 51),),
            "daemonettes": tuple(
                Pose.at(30 + shift + i * 1.30, y) for y in (55, 56.3) for i in range(5)
            ),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    session = formation_session(life)
    request = begin(session)
    assert request.actor_id == "player-a"
    assert request.decision_type == "select_faction_rule_shooting_phase_start_option"
    assert payload_object(request.payload)["source_rule_id"] == FASCINATION
    casters = [units["second"].own_model_ids()[0]]
    if near:
        casters.append(units["epitome"].own_model_ids()[0])
    choices = [payload_object(o.payload) for o in request.options if o.option_id != "decline"]
    assert len(choices) == len(casters)
    assert {payload_text(c["source_model_instance_id"]) for c in choices} == set(casters)
    assert all(c["target_unit_instance_id"] == units["belakor"].unit_instance_id for c in choices)
    assert exact_restore(life).pending_decision_request() == request
    # A nearby bodyguard cannot manifest the ability. A valid sibling offer
    # cannot disappear just because the saved history agrees with the queue.
    broken = deepcopy(life.to_payload())
    history = broken["decisions"]["event_log"]
    (issued,) = [
        payload_object(event["payload"])
        for event in history
        if event["event_type"] == "decision_requested"
        and payload_object(event["payload"])["request_id"] == request.request_id
    ]
    (queued,) = broken["decisions"]["queue"]["pending_requests"]
    for options in (queued["options"], issued["options"]):
        assert isinstance(options, list)
        offers = [row for row in options if isinstance(row, dict) and row["option_id"] != "decline"]
        if near:
            del options[next(i for i, row in enumerate(options) if row is offers[0])]
        else:
            payload_object(offers[0]["payload"])["source_model_instance_id"] = units[
                "daemonettes"
            ].own_model_ids()[0]
    with pytest.raises(GameLifecycleError, match="Pending Shooting phase start request differs"):
        GameLifecycle.from_payload(broken)
    pending = choose(session, "decline", result_id="decline-fascination")
    assert pending.actor_id == "player-b"
    assert pending.decision_type == "select_shooting_unit"
    assert not events(life, "shooting_disruption_resolved")
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="decline-fascination"))
        .run()
        .reproduced_exactly
    )
