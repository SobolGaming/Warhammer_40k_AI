"""24.07 simultaneous normal shooting on constructed physical loadouts."""

from dataclasses import replace

import pytest

from tests.phase13b_shooting_declaration_helpers import _compact_shooting_lifecycle
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import pending, shooting_request, weapon_rows
from tests.support.section10_fixtures import accepted_pools, assert_valid, submit
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.core.weapon_profiles import WeaponKeyword
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner

RIFLE = "core-bolt-rifle"
SIDEARM = "section24-sidearm"


def _sidearms(kind: str) -> LocalGameSession:
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    rifle = next(w for w in catalog.wargear if w.wargear_id == RIFLE)
    sidearm = Wargear(
        wargear_id=SIDEARM,
        name="Constructed sidearm",
        weapon_profiles=(
            replace(
                rifle.weapon_profiles[0],
                profile_id=SIDEARM + ":standard",
                keywords=(WeaponKeyword.CLOSE_QUARTERS,),
                abilities=(),
            ),
        ),
    )
    infantry = catalog.datasheet_by_id("core-intercessor-like-infantry")
    (option,) = infantry.wargear_options
    assert option.default_wargear_ids == (RIFLE,)
    both = (RIFLE, SIDEARM)
    variant = replace(
        infantry,
        keywords=replace(infantry.keywords, keywords=(kind,)),
        wargear_options=(
            replace(
                option,
                default_wargear_ids=both,
                allowed_wargear_ids=both,
                min_selections=2,
                max_selections=2,
            ),
        ),
    )
    loadout = replace(
        catalog,
        wargear=(*catalog.wargear, sidearm),
        datasheets=tuple(variant if s == infantry else s for s in catalog.datasheets),
    )
    life, _ = _compact_shooting_lifecycle(catalog=loadout, game_id=f"sidearm-{kind.lower()}")
    return LocalGameSession(life)


@pytest.mark.parametrize("kind", ["MONSTER", "VEHICLE", "INFANTRY"])
@pytest.mark.parametrize("sidearm_first", [True, False])
def test_same_model_mixed_normal_fire(kind: str, sidearm_first: bool) -> None:
    game = _sidearms(kind)
    first = game.advance_until_decision_or_terminal()
    assert first.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    request = shooting_request(game, "army-alpha:intercessor-1")
    rows = weapon_rows(request)
    assert len(rows) == 2
    (ordinary,) = (r for r in rows if r["wargear_id"] == RIFLE)
    (cq,) = (r for r in rows if r["wargear_id"] == SIDEARM)
    assert cq["model_instance_id"] == ordinary["model_instance_id"]
    assert cq["weapon_instance_id"] != ordinary["weapon_instance_id"]
    model_id = cq["model_instance_id"]
    assert isinstance(model_id, str)
    state = game.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("player-a")
    assert army is not None
    assert (
        kind
        in army.source_unit_by_id("army-alpha:intercessor-1").own_model_by_id(model_id).keywords
    )
    pair = [cq, ordinary] if sidearm_first else [ordinary, cq]
    before = game.lifecycle.to_payload()
    status = submit(game, pair, ["army-beta:enemy"] * 2, "normal")
    if kind == "INFANTRY":
        assert status.status_kind is LifecycleStatusKind.INVALID
        validation = payload_object(payload_object(status.payload)["proposal_validation"])
        violations = validation["violations"]
        assert isinstance(violations, list)
        (error,) = violations
        assert (
            payload_object(error)["violation_code"]
            == "mixed_close_quarters_non_close_quarters_declaration"
        )
        assert game.lifecycle.to_payload() == before
        assert pending(game) == request
        pair = pair[:1]
        status = submit(game, pair, ["army-beta:enemy"], "normal", result_id="retry")
    assert_valid(status)
    pools = accepted_pools(game)
    assert len(pools) == len(pair)
    assert {payload_text(p["weapon_instance_id"]) for p in pools} == {
        payload_text(r["weapon_instance_id"]) for r in pair
    }
    assert all(p["attacker_model_instance_id"] == model_id for p in pools)
    assert all(p["target_unit_instance_id"] == "army-beta:enemy" for p in pools)
    replay = ReplayRunner.from_payload(game.replay_artifact(artifact_id="mixed-normal")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == game.decision_record_count() > 0
