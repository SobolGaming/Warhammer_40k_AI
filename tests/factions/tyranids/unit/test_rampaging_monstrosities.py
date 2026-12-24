"""Crusher Stampede timing on analytical phase 9 models, without stock roster claims."""

from dataclasses import replace

from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.support.cavalcade_detachment_fixtures import grant_cp, runtime_content_bundle
from tests.support.faction_batch01 import events
from tests.support.section02_consumers import payload_text
from tests.support.section04_fixtures import body, choose, pending
from tests.support.section12_fixtures import (
    begin,
    declare,
    decline_moves,
    finite_default,
    select_fight,
    submit_move,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetKeywordSet
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.tyranids import army_rule
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems_model import (
    StratagemEligibilityContext,
    StratagemTargetBinding,
)
from warhammer40k_core.engine.stratagems_targeting import _target_binding_error
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry.pose import Pose

DETACHMENT = "crusher-stampede"
CARD = "000008422003"
ROW = f"stratagem:tyranids:{DETACHMENT}:{CARD}"
SOURCE = f"gw-11e-phase17e-exact-faction-subrules-2026-27:{ROW}"
OPTION = f"use-stratagem:{CARD}:target:army-alpha:"
LEADER = "core-character-leader"


def _session(*, active: str, funded: bool = True) -> LocalGameSession:
    base = ArmyCatalog.phase9a_canonical_content_pack()
    blade = base.datasheet_by_id(LEADER)
    monster = replace(
        blade,
        datasheet_id="component:tyranid-monster",
        name="Canonical Tyranid Monster",
        keywords=DatasheetKeywordSet(keywords=("MONSTER",), faction_keywords=("TYRANIDS",)),
        abilities=(),
        attachment_eligibilities=(),
        source_ids=("fixture:crusher-monster",),
    )
    infantry = replace(
        monster,
        datasheet_id="component:tyranid-infantry",
        name="Canonical Tyranid Infantry",
        keywords=replace(monster.keywords, keywords=("INFANTRY",)),
        source_ids=("fixture:crusher-infantry",),
    )
    # Keep the opposing army's own faction and the same physical five-wound blade profile.
    other = replace(
        blade,
        keywords=replace(blade.keywords, keywords=("MONSTER",)),
        abilities=(),
        attachment_eligibilities=(),
        source_ids=("fixture:foreign-monster",),
    )
    faction = FactionDefinition(
        faction_id="tyranids",
        name="Tyranids",
        faction_keywords=("TYRANIDS",),
        source_ids=(army_rule.SOURCE_RULE_ID,),
    )
    detachment = DetachmentDefinition(
        canonical_detachment_id=DETACHMENT,
        detachment_id=DETACHMENT,
        name="Crusher Stampede",
        faction_id="tyranids",
        detachment_point_cost=2,
        unit_datasheet_ids=(infantry.datasheet_id, monster.datasheet_id),
        force_disposition_ids=("purge-the-foe",),
        source_ids=("fixture:crusher-stampede",),
    )
    catalog = replace(
        base,
        datasheets=(
            *(other if s.datasheet_id == LEADER else s for s in base.datasheets),
            monster,
            infantry,
        ),
        factions=(*base.factions, faction),
        detachments=(*base.detachments, detachment),
    )
    # Two independent pairings, both 40 mm bases, 2 inches between centres.
    life, _ = fight_lifecycle(
        game_id=f"crusher-{active}",
        turn_player_id=active,
        alpha_unit_ids=("first", "second", "ordinary"),
        enemy_unit_ids=("left", "right"),
        origins={
            "first": Pose.at(10, 10),
            "second": Pose.at(10, 22),
            "ordinary": Pose.at(22, 22),
            "left": Pose.at(12, 10),
            "right": Pose.at(12, 22),
        },
        fights_first_unit_keys=("first", "second"),
        datasheet_id=LEADER,
        model_profile_id=LEADER,
        model_count=1,
        alpha_unit_specs={
            "first": (monster.datasheet_id, LEADER, 1),
            "second": (monster.datasheet_id, LEADER, 1),
            "ordinary": (infantry.datasheet_id, LEADER, 1),
        },
        catalog=catalog,
        alpha_faction_id="tyranids",
        alpha_detachment_ids=(DETACHMENT,),
    )
    assert life.state is not None
    if funded:
        grant_cp(life.state, player_id="player-a", amount=1)
    return LocalGameSession(life)


def _replay(session: LocalGameSession) -> None:
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="crusher")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() > 0


def test_rampaging_monstrosities_activation_and_keyword_gates() -> None:
    session = _session(active="player-a")
    index = runtime_content_bundle(session.lifecycle).stratagem_indexes_by_player_id["player-a"]
    (card,) = (
        row.definition
        for row in index.records_for(TimingTriggerKind.DURING_PHASE)
        if row.definition.stratagem_id == CARD
    )
    assert not any(
        row.definition.stratagem_id == CARD
        for row in index.records_for(TimingTriggerKind.START_PHASE)
    )
    assert card.source_id == SOURCE
    assert card.command_point_cost == 1
    assert card.timing.phase is BattlePhase.FIGHT
    assert card.target_spec.target_policy_id == "not_selected_to_fight_unit"
    assert card.target_spec.required_keywords == ("MONSTER",)
    assert card.target_spec.required_faction_keywords == ("TYRANIDS",)
    assert isinstance(card.effect_payload, dict)
    ir = card.effect_payload["rule_ir"]
    assert isinstance(ir, dict)
    assert ir["ir_hash"] == "ffeb1d9bb8fd91860ab84c5a092083017ad4c4e54b827490d55997481f739139"
    request = decline_moves(session)
    assert request.decision_type == "use_stratagem"
    assert request.actor_id == "player-a"
    assert {o.option_id for o in request.options if CARD in o.option_id} == {
        OPTION + "first",
        OPTION + "second",
    }
    state = session.lifecycle.state
    assert state is not None
    # Test both keyword checks independently of detachment selection and CP.
    for player, unit, expected in (
        ("player-a", "army-alpha:first", None),
        ("player-a", "army-alpha:ordinary", "unit_missing_required_keyword"),
        ("player-b", "army-beta:left", "unit_missing_required_faction_keyword"),
    ):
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
                context=StratagemEligibilityContext.from_state(
                    state=state, player_id=player, trigger_kind=TimingTriggerKind.DURING_PHASE
                ),
                ruleset_descriptor=None,
                army_catalog=None,
            )
            == expected
        )


def test_rampaging_monstrosities_late_melee_rerolls_restore_and_expire() -> None:
    session = _session(active="player-b")
    first = decline_moves(session)
    assert first.decision_type == "use_stratagem"
    assert first.actor_id == "player-a"
    assert {o.option_id for o in first.options if CARD in o.option_id} == {
        OPTION + "first",
        OPTION + "second",
    }
    choose(session, first, "decline_stratagem_window")
    select_fight(session, "army-alpha:first")
    assert decline_moves(session).decision_type == "submit_melee_declaration"
    assert declare(session).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("player-a") == 1
    for _ in range(60):
        request = begin(session)
        if request.decision_type == "use_stratagem":
            offers = [o.option_id for o in request.options if CARD in o.option_id]
            if offers:
                assert request.actor_id == "player-a"
                assert offers == [OPTION + "second"]
                assert state.fight_phase_state is not None
                assert set(
                    state.fight_phase_state.fight_order_state.selected_to_fight_unit_ids
                ) == {"army-alpha:first"}
                assert state.command_point_total("player-a") == 1
                assert not any(
                    e.source_rule_id == SOURCE
                    for e in state.persisting_effects_for_unit("army-alpha:first")
                )
                choose(session, request, offers[0])
                break
            choose(session, request, "decline_stratagem_window")
        elif request.decision_type == "submit_movement_proposal":
            assert submit_move(session).status_kind is not LifecycleStatusKind.INVALID
        else:
            assert request.decision_type not in {"select_dice_reroll", "select_fight_activation"}
            finite_default(session)
    else:
        raise AssertionError("Expected a new opportunity before the second fighter")
    assert state.command_point_total("player-a") == 0
    (effect,) = (
        e
        for e in state.persisting_effects_for_unit("army-alpha:second")
        if e.source_rule_id == SOURCE
    )
    assert effect.owner_player_id == "player-a"
    assert effect.target_unit_instance_ids == ("army-alpha:second",)
    select_fight(session, "army-alpha:second")
    assert decline_moves(session).decision_type == "submit_melee_declaration"
    assert declare(session).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    assert begin(session).decision_type == "select_dice_reroll"
    snapshot = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(snapshot)
    assert session.to_persistence_payload() == snapshot
    state = session.lifecycle.state
    assert state is not None
    ids: list[str] = []
    for _ in range(80):
        session.advance_until_decision_or_terminal()
        if state.current_battle_phase is not BattlePhase.FIGHT:
            break
        request = pending(session)
        assert not any(CARD in option.option_id for option in request.options)
        if request.decision_type == "select_dice_reroll":
            assert request.actor_id == "player-a"
            data = body(request)
            assert data["roll_type"] == "attack_sequence.hit"
            assert data["source_rule_id"] == f"{SOURCE}:phase17s:{ROW}:effect:001:reroll_permission"
            assert [o.option_id for o in request.options] == ["decline", "reroll:0"]
            roll_id = data["roll_id"]
            assert isinstance(roll_id, str)
            assert roll_id not in ids
            ids.append(roll_id)
            choose(session, request, "reroll:0" if len(ids) == 2 else "decline")
        elif request.decision_type == "submit_movement_proposal":
            assert submit_move(session).status_kind is not LifecycleStatusKind.INVALID
        elif request.decision_type == "submit_melee_declaration":
            assert request.actor_id == "player-b"
            assert declare(session).status_kind is not LifecycleStatusKind.INVALID
        else:
            finite_default(session)
    else:
        raise AssertionError("Fight phase did not finish")
    # Five attacks, with at least three needed to destroy the five-wound model.
    assert 3 <= len(ids) <= 5
    assert [e["roll_id"] for e in events(session, "dice_reroll_declined")] == [ids[0], *ids[2:]]
    (resolved,) = events(session, "dice_reroll_resolved")
    original = resolved["original_result"]
    assert isinstance(original, dict)
    assert original["roll_id"] == ids[1]
    rerolls = resolved["rerolls"]
    assert isinstance(rerolls, list)
    (reroll,) = rerolls
    assert isinstance(reroll, dict)
    assert reroll["selected_indices"] == [0]
    assert not any(
        e.source_rule_id == SOURCE for e in state.persisting_effects_for_unit("army-alpha:second")
    )
    _replay(session)


def test_unfunded_monster_still_gets_its_fight_activation() -> None:
    session = _session(active="player-b", funded=False)
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("player-a") == 0
    request = decline_moves(session)
    assert request.decision_type == "select_fight_activation"
    assert request.actor_id == "player-a"
    assert {
        payload_text(option.payload["unit_instance_id"])
        for option in request.options
        if isinstance(option.payload, dict) and option.payload.get("fight_type") == "normal"
    } == {"army-alpha:first", "army-alpha:second"}
    assert all(
        effect.source_rule_id != SOURCE
        for key in ("first", "second")
        for effect in state.persisting_effects_for_unit("army-alpha:" + key)
    )
