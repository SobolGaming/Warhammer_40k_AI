"""Steel Hammer's retained RuleIR on a canonical shooting component."""

from dataclasses import replace

from tests.phase13b_shooting_declaration_helpers import (
    _canonical_catalog,
    _compact_intercessor_catalog,
    _shooting_lifecycle,
)
from tests.support.cavalcade_detachment_fixtures import grant_cp, runtime_content_bundle
from tests.support.faction_batch01 import events
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import DatasheetKeywordSet
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose

FACTION = "astra-militarum"
DETACHMENT = "steel-hammer"
SHEET = "canonical:regiment"
CARD = "000010788007"
SOURCE = (
    "gw-11e-phase17e-exact-faction-subrules-2026-27:stratagem:astra-militarum:steel-hammer:" + CARD
)


def _session() -> LocalGameSession:
    base = _compact_intercessor_catalog(_canonical_catalog())
    unit = replace(
        base.datasheet_by_id("core-intercessor-like-infantry"),
        datasheet_id=SHEET,
        keywords=DatasheetKeywordSet(
            keywords=("INFANTRY", "REGIMENT"), faction_keywords=("ASTRA MILITARUM",)
        ),
        abilities=(),
        source_ids=("fixture:regiment",),
    )
    faction = FactionDefinition(
        faction_id=FACTION,
        name="Astra Militarum",
        faction_keywords=("ASTRA MILITARUM",),
        source_ids=("fixture:astra",),
    )
    detachment = DetachmentDefinition(
        canonical_detachment_id=DETACHMENT,
        detachment_id=DETACHMENT,
        name="Steel Hammer",
        faction_id=FACTION,
        detachment_point_cost=2,
        unit_datasheet_ids=(SHEET,),
        force_disposition_ids=("purge-the-foe",),
        source_ids=("fixture:steel-hammer",),
    )
    catalog = replace(
        base,
        datasheets=(*base.datasheets, unit),
        factions=(*base.factions, faction),
        detachments=(*base.detachments, detachment),
    )
    life, _ = _shooting_lifecycle(
        alpha_unit_ids=("first", "second"),
        alpha_unit_specs=tuple((u, SHEET, "core-intercessor-like", 1) for u in ("first", "second")),
        catalog=catalog,
        alpha_faction_id=FACTION,
        alpha_detachment_ids=(DETACHMENT,),
        enemy_pose=Pose.at(16, 35),
        game_id="steel-hammer",
    )
    assert life.state is not None
    # The compact fixture installs mustered armies after lifecycle.start().
    bundle = runtime_content_bundle(life)
    assert DETACHMENT in bundle.activation.selected_detachment_ids
    grant_cp(life.state, player_id="player-a", amount=2)
    return LocalGameSession(life)


def test_accuracy_under_pressure_before_shooter_selection() -> None:
    session = _session()
    request = begin(session)
    assert request.decision_type == "use_stratagem", request
    assert request.actor_id == "player-a"
    offers = {o.option_id for o in request.options if CARD in o.option_id}
    assert offers == {f"use-stratagem:{CARD}:target:army-alpha:{u}" for u in ("first", "second")}
    choose(session, f"use-stratagem:{CARD}:target:army-alpha:first", result_id="pay")
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("player-a") == 0
    choose(session, "army-alpha:first", result_id="shooter")
    declaration = choose(session, "normal", result_id="normal")
    row = weapon_rows(declaration)[0]
    status = submit(session, [row], ["army-beta:enemy"], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    reroll = begin(session)
    assert reroll.decision_type == "select_dice_reroll", reroll
    snapshot = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(snapshot)
    assert session.to_persistence_payload() == snapshot
    state = session.lifecycle.state
    assert state is not None
    (effect,) = (
        e
        for e in state.persisting_effects_for_unit("army-alpha:first")
        if e.source_rule_id == SOURCE
    )
    assert effect.owner_player_id == "player-a"
    assert not any(
        e.source_rule_id == SOURCE for e in state.persisting_effects_for_unit("army-alpha:second")
    )
    ids: list[str] = []
    for i, face in enumerate((1, 5, 1)):
        request = begin(session)
        assert request.decision_type == "select_dice_reroll"
        assert request.actor_id == "player-a"
        assert [o.option_id for o in request.options] == ["decline", "reroll:0"]
        data = request.payload
        assert isinstance(data, dict)
        assert data["current_values"] == [face]
        assert data["roll_type"] == "attack_sequence.hit"
        assert data["source_rule_id"] == (
            SOURCE + f":phase17s:stratagem:astra-militarum:steel-hammer:{CARD}"
            ":effect:001:reroll_permission"
        )
        roll_id = data["roll_id"]
        assert isinstance(roll_id, str)
        ids.append(roll_id)
        choose(session, "decline" if i == 0 else "reroll:0", result_id=f"reroll-{i}")
    assert len(set(ids)) == 3
    (declined,) = events(session, "dice_reroll_declined")
    assert declined["roll_id"] == ids[0]
    assert len(events(session, "dice_reroll_resolved")) == 2
    assert len([e for e in events(session, "attack_sequence_step") if e["step"] == "hit"]) == 3
    assert begin(session).decision_type == "select_shooting_unit"
    assert effect in state.persisting_effects_for_unit("army-alpha:first")
    choose(session, "complete_shooting_phase", result_id="finish")
    assert state.current_battle_phase is BattlePhase.CHARGE
    assert not any(
        e.source_rule_id == SOURCE for e in state.persisting_effects_for_unit("army-alpha:first")
    )
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="accuracy")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() > 0


def test_accuracy_after_decline_excludes_selected_unit() -> None:
    from tests.optional_shooting_helpers import optional_payload

    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    session = _session()
    bundle = runtime_content_bundle(session.lifecycle)
    index = bundle.stratagem_indexes_by_player_id["player-a"]
    (card,) = (
        r.definition
        for r in index.records_for(TimingTriggerKind.DURING_PHASE)
        if r.definition.stratagem_id == CARD
    )
    assert card.source_id == SOURCE
    assert card.command_point_cost == 2
    assert card.target_spec.required_faction_keywords == ("ASTRA MILITARUM",)
    assert card.target_spec.target_policy_id == "not_selected_to_shoot_unit"
    assert isinstance(card.effect_payload, dict)
    assert card.effect_payload["requires_own_turn"] is True
    assert not any(
        r.definition.stratagem_id == CARD for r in index.records_for(TimingTriggerKind.START_PHASE)
    )
    assert begin(session).decision_type == "use_stratagem"
    choose(session, "decline_stratagem_window", result_id="decline")
    choose(session, "army-alpha:first", result_id="first")
    declaration = choose(session, "normal", result_id="normal")
    status = session.submit_parameterized_payload(
        request_id=declaration.request_id,
        result_id="no-targets",
        payload=optional_payload(declaration),
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    later = begin(session)
    assert later.decision_type == "use_stratagem"
    assert [o.option_id for o in later.options if CARD in o.option_id] == [
        f"use-stratagem:{CARD}:target:army-alpha:second"
    ]
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("player-a") == 2
    assert not any(
        e.source_rule_id == SOURCE for e in state.persisting_effects_for_unit("army-alpha:first")
    )
    choose(session, f"use-stratagem:{CARD}:target:army-alpha:second", result_id="late")
    assert state.command_point_total("player-a") == 0
    assert any(
        e.source_rule_id == SOURCE for e in state.persisting_effects_for_unit("army-alpha:second")
    )
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="late")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() > 0


def test_accuracy_independent_turn_and_faction_guards() -> None:
    """Query both real armies independently of detachment availability and CP."""
    from warhammer40k_core.engine.stratagems_generic_metadata import (
        stratagem_turn_unavailable_reason,
    )
    from warhammer40k_core.engine.stratagems_model import (
        StratagemEligibilityContext,
        StratagemTargetBinding,
    )
    from warhammer40k_core.engine.stratagems_targeting import _target_binding_error
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    session = _session()
    assert begin(session).decision_type == "use_stratagem"
    state = session.lifecycle.state
    assert state is not None
    index = runtime_content_bundle(session.lifecycle).stratagem_indexes_by_player_id["player-a"]
    (card,) = (
        r.definition
        for r in index.records_for(TimingTriggerKind.DURING_PHASE)
        if r.definition.stratagem_id == CARD
    )
    for player, unit, turn_error, target_error in (
        ("player-a", "army-alpha:first", None, None),
        (
            "player-b",
            "army-beta:enemy",
            "stratagem_requires_own_turn",
            "unit_missing_required_faction_keyword",
        ),
    ):
        context = StratagemEligibilityContext.from_state(
            state=state, player_id=player, trigger_kind=TimingTriggerKind.DURING_PHASE
        )
        assert stratagem_turn_unavailable_reason(definition=card, context=context) == turn_error
        assert (
            _target_binding_error(
                state=state,
                player_id=player,
                target_spec=card.target_spec,
                policy=card.restriction_policy,
                target_binding=StratagemTargetBinding(
                    target_kind=card.target_spec.target_kind,
                    target_player_id=player,
                    target_unit_instance_id=unit,
                ),
                context=context,
                ruleset_descriptor=None,
                army_catalog=None,
            )
            == target_error
        )
