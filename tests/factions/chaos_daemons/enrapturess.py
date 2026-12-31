"""December Infernal Enrapturess roster, pending decisions and replay checkpoints."""

from dataclasses import replace

from tests.factions.chaos_daemons.december_game import december_config, exact_restore
from tests.support.section11_fixtures import begin
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

PROFILE = "000001589:infernal-enrapturess"


def _unit(key: str, points: int, *profiles: tuple[str, int]) -> PlayerArmyListUnit:
    return PlayerArmyListUnit(
        declared_points=points,
        selection=UnitMusterSelection(
            unit_selection_id=key,
            datasheet_id=profiles[0][0].split(":")[0],
            model_profile_selections=tuple(ModelProfileSelection(p, n) for p, n in profiles),
        ),
    )


def enrapturess_config(*, attached: bool, seed: str, solo: bool = False) -> GameConfig:
    assert not (solo and attached)
    leader = _unit("harp", 60, (PROFILE, 1))
    guard = _unit("claws", 90, ("000001142:alluress", 1), ("000001142:daemonettes", 9))
    return _muster(seed, (leader,) if solo else (leader, guard), (), attached=attached)


def psychic_melee_config(*, friendly: bool) -> GameConfig:
    caster = _unit("caster", 60, ("000001462:changecaster", 1))
    harp = _unit("harp", 60, (PROFILE, 1))
    return _muster("01", (caster, harp) if friendly else (caster,), () if friendly else (harp,))


def _muster(
    seed: str,
    own: tuple[PlayerArmyListUnit, ...],
    allies_of_belakor: tuple[PlayerArmyListUnit, ...],
    *,
    attached: bool = False,
) -> GameConfig:
    base = december_config()
    original = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    cavalry = player_army_list_from_json_bytes(
        prices.roster_bytes("cavalcade-shadow-bloodthirster")
    )
    assert original.warlord_selection
    (monster,) = (u for u in cavalry.units if u.selection.unit_selection_id == "belakor")
    enemies = (monster, *allies_of_belakor)
    warlord = own[0].selection
    ours = replace(
        original,
        units=own,
        declared_total_points=sum(u.declared_points for u in own),
        detachment_selection=replace(original.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        attachment_declarations=(AttachmentDeclaration("harp", "claws"),) if attached else (),
        warlord_selection=replace(
            original.warlord_selection,
            unit_selection_id=warlord.unit_selection_id,
            model_profile_id=warlord.model_profile_selections[0].model_profile_id,
        ),
    )
    theirs = replace(
        cavalry,
        units=enemies,
        declared_total_points=sum(u.declared_points for u in enemies),
        detachment_selection=replace(cavalry.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        attachment_declarations=(),
    )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=base.army_catalog, army_list=roster, army_id=aid, player_id=pid
        )
        for roster, aid, pid in (
            (ours, "army-alpha", "player-a"),
            (theirs, "army-beta", "player-b"),
        )
    )
    return replace(base, private_rng_seed=seed * 32, army_muster_requests=requests)


def resume(s: LocalGameSession) -> LocalGameSession:
    checkpoint = s.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    assert begin(restored) == begin(s)
    return restored


def assert_replay(s: LocalGameSession) -> None:
    exact_restore(s.lifecycle)
    assert (
        ReplayRunner.from_payload(s.replay_artifact(artifact_id="enrapturess"))
        .run()
        .reproduced_exactly
    )


def opposed_heralds_config() -> GameConfig:
    herald = ("000001462:changecaster", 1)
    return _muster(
        "02",
        (
            _unit("harp", 60, (PROFILE, 1)),
            _unit("scribes", 75, ("000001119:the-blue-scribes", 1)),
            _unit("herald", 60, herald),
        ),
        (_unit("caster", 60, herald),),
    )


def death_hex_config() -> GameConfig:
    caster = _unit("caster", 60, ("000001462:changecaster", 1))
    harp = _unit("harp", 60, (PROFILE, 1))
    slug = "sorcerer-in-terminator-armour"
    sheet = "csm-v1008:" + slug
    sorcerer = PlayerArmyListUnit(
        declared_points=85,
        selection=UnitMusterSelection(
            unit_selection_id=slug,
            datasheet_id=sheet,
            model_profile_selections=(ModelProfileSelection(sheet + ":" + slug, 1),),
        ),
    )
    return _muster("c3", (caster,), (sorcerer, harp))


# Shared December roster helpers for other Daemon activation tests.
muster_daemon_duel = _muster
daemon_unit = _unit
