"""Blue Horrors declare their own Psychic Pistol after checking engagement."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import events, exact_restore
from tests.factions.chaos_daemons.enrapturess import (
    enrapturess_config,
    psychic_melee_config,
    resume,
)
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import accepted_pools, submit
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids as engaged,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose

if TYPE_CHECKING:
    pass

SOURCE = "40k-app:v1008:chaos-daemons:blue-horrors:000002583:sullen-malevolence"
PROFILE = "000002583:blue-horrors"


def _config() -> GameConfig:
    base = enrapturess_config(attached=False, solo=True, seed="01")
    ours, theirs = base.army_muster_requests
    assert ours.warlord_selection is not None
    caster = "000001462:changecaster"
    request = replace(
        ours,
        points_source_package_id=None,
        unit_points=(),
        unit_selections=(
            UnitMusterSelection(
                unit_selection_id="caster",
                datasheet_id="000001462",
                model_profile_selections=(ModelProfileSelection(caster, 1),),
            ),
            *(
                UnitMusterSelection(
                    unit_selection_id=key,
                    datasheet_id="000002583",
                    model_profile_selections=(ModelProfileSelection(PROFILE, 10),),
                )
                for key in ("blue", "other")
            ),
        ),
        warlord_selection=replace(
            ours.warlord_selection, unit_selection_id="caster", model_profile_id=caster
        ),
        attachment_declarations=(AttachmentDeclaration("caster", "blue"),),
    )
    assert base.army_catalog is not None
    points = calculate_mfm_army_points(catalog=base.army_catalog, request=request)
    request = replace(
        request,
        points_source_package_id=ours.points_source_package_id,
        unit_points=points.roster_unit_point_values(),
    )
    return replace(base, army_muster_requests=(request, theirs))


@pytest.mark.parametrize("contact", [True, False])
def test_engaged(contact: bool) -> None:
    cfg = _config()
    ours = cfg.army_muster_requests[0]
    theirs = psychic_melee_config(friendly=False).army_muster_requests[1]
    life, units = formation_model_scene(
        config=replace(cfg, army_muster_requests=(ours, theirs)),
        poses={
            "caster": (Pose.at(18, 55),),
            "blue": tuple(Pose.at(11 + i * 1.2, y) for y in (54, 55.2) for i in range(5)),
            "other": tuple(Pose.at(30 + i * 1.2, y) for y in (55, 56.2) for i in range(5)),
            "belakor": (Pose.at(40.5, 55),),
            "harp": (Pose.at(36.7 if contact else 38.7, 55 if contact else 58.6),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    assert life.state is not None
    source = units["other"].unit_instance_id
    enemy = units["harp"].unit_instance_id
    far = units["belakor"].unit_instance_id
    assert engaged(state=life.state, unit_instance_id=source) == ((enemy,) if contact else ())
    game = formation_session(life)
    assert begin(game).decision_type == "select_shooting_unit"
    mode = choose(game, source, result_id="activate")
    print("mode", contact, mode.decision_type, [o.option_id for o in mode.options], flush=True)
    kind = "close_quarters" if contact else "normal"
    assert [o.option_id for o in mode.options] == [kind]
    recovered = resume(game)
    request = choose(recovered, kind, result_id="mode")
    rows = weapon_rows(request)
    mid = units["other"].own_model_ids()[4]
    (row,) = [r for r in rows if r["model_instance_id"] == mid]
    assert row["weapon_profile_id"] == "000002583:coruscating-blue-flames:1"
    for target, shooting in [(enemy, "normal" if contact else "close_quarters")] + (
        [(far, kind)] if contact else []
    ):
        before = recovered.to_persistence_payload()
        status = submit(recovered, [row], [target], shooting, result_id="deny-" + shooting)
        print(
            "refused", contact, shooting, status.status_kind, str(status.payload)[:225], flush=True
        )
        assert status.status_kind is LifecycleStatusKind.INVALID
        assert before == recovered.to_persistence_payload()
    status = submit(recovered, [row], [enemy], kind, result_id="legal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    (pool,) = accepted_pools(recovered)
    assert pool["attacker_model_instance_id"] == mid
    assert pool["shooting_type"] == kind
    assert payload_object(pool["weapon_profile"])["keywords"] == ["Pistol", "Psychic"]
    assert pool["target_unit_instance_id"] == enemy
    print("pool", contact, mid, pool["weapon_profile_id"], flush=True)
    for j in range(16):
        pending = begin(recovered)

        if pending.decision_type in ("select_shooting_unit", "select_charging_unit"):
            break
        if pending.decision_type in {
            "select_attack_weapon_group",
            "select_attack_allocation_order",
            "select_damage_allocation_model",
            "select_post_roll_attack_pool",
        }:
            choice = pending.options[0].option_id
        else:
            choice = next(
                o.option_id
                for o in pending.options
                if o.option_id
                in {
                    "decline_stratagem_window",
                    "keep",
                    "keep_all_modifiers",
                    "keep-all-modifiers",
                    "keep-all-rerolls",
                    "decline",
                }
            )
        choose(recovered, choice, result_id=f"roll-{j}")
    else:
        pytest.fail("Return volley did not complete")
    steps = [
        payload_object(e.payload)
        for e in events(recovered.lifecycle, "attack_sequence_step")[
            len(events(life, "attack_sequence_step")) :
        ]
    ]
    wounds = [payload_object(t["payload"]) for t in steps if t["step"] == "wound"]
    assert all(w["is_psychic_attack"] is True for w in wounds)
    print("psychic", contact, len(wounds), flush=True)
    hits = [payload_object(step["payload"]) for step in steps if step["step"] == "hit"]

    assert len(hits) == 2
    assert all(hit["is_psychic_attack"] is True for hit in hits)
    assert all(hit["weapon_profile_id"] == row["weapon_profile_id"] for hit in hits)
    print("hits", [(h["weapon_profile_id"], h["unmodified_roll"]) for h in hits], flush=True)
    exact_restore(recovered.lifecycle)
    result = ReplayRunner.from_payload(recovered.replay_artifact(artifact_id="blue-contact")).run()
    assert result.reproduced_exactly
    assert result.reproduced_decision_count == 5
    print("exact", result.reproduced_decision_count, result.final_event_log_hash, flush=True)
