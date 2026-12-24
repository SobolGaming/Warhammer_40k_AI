"""December Wraithknight equipment on an analytical target, without roster admission."""

from dataclasses import replace
from typing import cast

import pytest

from tests.phase15c_fight_order_helpers import fight_config, fight_lifecycle
from tests.support.faction_batch01 import events
from tests.support.section04_fixtures import (
    declare_shooting,
    finish_attacks,
    shooting_request,
    weapon_rows,
)
from tests.support.section12_fixtures import begin
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.datasheet import (
    BaseSizeDefinition,
    BaseSizeKind,
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
    DatasheetWargearOption,
    DatasheetWargearOptionEffect,
    WargearOptionEffectKind,
)
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import WargearSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.objective_terminology import ObjectiveRuleScope
from warhammer40k_core.rules.rule_compiler import compile_rule_source_text
from warhammer40k_core.rules.source_data import RuleSourceText
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    datasheet_keyword_lexicon_2026_06_14,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as december,
)

SOURCE = "faction-app:aeldari:datasheet:wraithknight"
SHEET = "000000614"
SHIELD = f"{SHEET}:scattershield"
GUN = f"{SHEET}:heavy-wraithcannon"
SUN = f"{SHEET}:suncannon"
FEET = f"{SHEET}:titanic-feet"
COMPONENT = "core-vehicle-monster"


def _shield() -> DatasheetAbilityDescriptor:
    (card,) = (o for o in december.source_audit().observations if o.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.source_url == "https://www.40k.app/1008/factions/aeldari/units/wraithknight"
    assert (
        "This model is equipped with: suncannon; titanic feet; scattershield."
        in card.operative_text
    )
    for item in ("suncannon", "scattershield"):
        assert (
            f"This model\u2019s {item} can be replaced with 1 heavy wraithcannon."
            in card.operative_text
        )
    text = card.operative_text.split("WARGEAR\nScattershield\n\n")[1].split("\n")[0]
    assert text == (
        "The bearer has a 4+ invulnerable save and each time an attack is allocated "
        "to the bearer, subtract 1 from the Damage characteristic of that attack."
    )
    ir = compile_rule_source_text(
        RuleSourceText.from_raw(
            source_id=SOURCE, raw_text=text, objective_scope=ObjectiveRuleScope.NON_CORE_RULES
        ),
        source_keyword_sequence_parts=datasheet_keyword_lexicon_2026_06_14.canonical_datasheet_keyword_sequence_parts(),
    ).rule_ir
    assert len(ir.clauses) == 2
    assert all(c.is_supported for c in ir.clauses)
    return DatasheetAbilityDescriptor(
        ability_id=SHIELD,
        name="Scattershield",
        source_id=SOURCE,
        source_wargear_id=SHIELD,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        source_kind=CatalogAbilitySourceKind.WARGEAR,
        effect_description=text,
        rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
    )


def _catalog(damage: int) -> ArmyCatalog:
    # Analytical weapons and placement only. The defender never attacks.
    base = ArmyCatalog.phase9a_canonical_content_pack()
    carrier = base.datasheet_by_id(COMPONENT)
    (profile,) = carrier.model_profiles
    stats = {
        Characteristic.TOUGHNESS: 12,
        Characteristic.WOUNDS: 18,
        Characteristic.SAVE: 2,
        Characteristic.MOVEMENT: 12,
        Characteristic.OBJECTIVE_CONTROL: 10,
    }
    target = replace(
        carrier,
        datasheet_id=SHEET,
        name="Wraithknight component",
        model_profiles=(
            replace(
                profile,
                base_size=BaseSizeDefinition(BaseSizeKind.OVAL, length_mm=120, width_mm=92),
                characteristics=tuple(
                    CharacteristicValue.from_raw(c.characteristic, stats[c.characteristic])
                    if c.characteristic in stats
                    else c
                    for c in profile.characteristics
                ),
            ),
        ),
        wargear_options=(
            DatasheetWargearOption(
                "stock",
                COMPONENT,
                (SUN, FEET, SHIELD),
                (SUN, FEET, SHIELD),
                3,
                3,
                source_ids=(SOURCE,),
            ),
            *(
                DatasheetWargearOption(
                    item,
                    COMPONENT,
                    (),
                    (GUN,),
                    source_ids=(SOURCE,),
                    effects=(
                        DatasheetWargearOptionEffect(
                            WargearOptionEffectKind.REPLACE_WARGEAR, GUN, 1, 1, item
                        ),
                    ),
                )
                for item in (SUN, SHIELD)
            ),
        ),
        abilities=(_shield(),),
        source_ids=(SOURCE,),
    )
    (weapon,) = (w for w in base.wargear if w.wargear_id == "core-heavy-cannon")
    (shot,) = weapon.weapon_profiles
    probe = replace(
        shot,
        attack_profile=replace(shot.attack_profile, fixed_attacks=8),
        skill=CharacteristicValue.from_raw(Characteristic.BALLISTIC_SKILL, 2),
        strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, 20),
        armor_penetration=CharacteristicValue.from_raw(Characteristic.ARMOR_PENETRATION, -4),
        damage_profile=replace(shot.damage_profile, fixed_damage=damage),
    )
    equipment = tuple(
        Wargear(item, item.split(":")[1], source_ids=(SOURCE,)) for item in (SUN, SHIELD, GUN, FEET)
    )
    return replace(
        base,
        datasheets=(*base.datasheets, target),
        detachments=tuple(
            replace(d, unit_datasheet_ids=(*d.unit_datasheet_ids, SHEET)) for d in base.detachments
        ),
        wargear=tuple(
            replace(w, weapon_profiles=(probe,)) if w == weapon else w for w in base.wargear
        )
        + equipment,
    )


@pytest.mark.parametrize(("shield", "damage"), [(True, 3), (False, 3), (True, 1)])
def test_scattershield_follows_the_selected_bearer(shield: bool, damage: int) -> None:
    config = fight_config(
        game_id="scattershield",
        alpha_unit_ids=("gunner",),
        enemy_unit_ids=("knight",),
        datasheet_id=COMPONENT,
        model_profile_id=COMPONENT,
        model_count=1,
        enemy_unit_specs={"knight": (SHEET, COMPONENT, 1)},
        catalog=_catalog(damage),
    )
    own, foe = config.army_muster_requests
    (selection,) = foe.unit_selections
    swap = WargearSelection(SUN if shield else SHIELD, COMPONENT, (GUN,))
    foe = replace(foe, unit_selections=(replace(selection, wargear_selections=(swap,)),))
    life, units = fight_lifecycle(
        config=replace(config, army_muster_requests=(own, foe)),
        game_id=config.game_id,
        alpha_unit_ids=("gunner",),
        enemy_unit_ids=("knight",),
        origins={"gunner": Pose.at(10, 10), "knight": Pose.at(24, 10)},
        battle_phase=BattlePhase.SHOOTING,
    )
    target = units["knight"]
    (model,) = target.own_models
    assert sorted(model.wargear_ids) == sorted((GUN, FEET, SHIELD if shield else SUN))
    price = (
        december.source_package().faction_by_id("aeldari").unit_by_record_id("units-wraithknight")
    )
    (extra,) = price.wargear_costs
    assert extra.wargear_id == "heavy-wraithcannon"
    assert (
        price.cost_bracket_for_unit_number(1).points_for_model_count(1)
        + extra.points_per_item * model.wargear_ids.count(GUN)
        == 395
    )
    game = LocalGameSession(life)
    assert begin(game).decision_type == "select_shooting_unit"
    request = shooting_request(game, units["gunner"].unit_instance_id)
    (row,) = weapon_rows(request)
    declare_shooting(game, request, [row], [target.unit_instance_id])
    finish_attacks(game)
    rows = events(game, "attack_sequence_step")
    saves = [r["payload"] for r in rows if r["step"] == "save"]
    assert saves
    benefited = False
    for save in saves:
        assert isinstance(save, dict)
        raw = save["unmodified_roll"]
        assert isinstance(raw, int)
        # A failed invulnerable check falls through to the 2+ armour save at AP -4.
        saved_by_shield = shield and raw >= 4
        benefited |= saved_by_shield and raw < 6
        assert save["save_kind"] == ("invulnerable" if saved_by_shield else "armour")
        assert save["target_number"] == (4 if saved_by_shield else 2)
        assert save["successful"] is (saved_by_shield or raw >= 6)
        options = save["save_options"]
        assert isinstance(options, list)
        offered = [o for o in options if isinstance(o, dict) and o["save_kind"] == "invulnerable"]
        assert [o["target_number"] for o in offered] == ([4] if shield else [])
        for option in offered:
            assert option["source_rule_ids"] == [SOURCE]
    assert benefited is shield
    applications = [r["payload"] for r in rows if r["step"] == "damage"]
    assert len(applications) == len(saves)
    failures = 0
    for step in applications:
        assert isinstance(step, dict)
        hit = step["damage_application"]
        roll = step["saving_throw"]
        assert isinstance(roll, dict)
        if roll["successful"] is True:
            assert hit is None
            continue
        assert roll["successful"] is False
        failures += 1
        assert isinstance(hit, dict)
        assert hit["model_instance_id"] == model.model_instance_id
        assert hit["target_unit_instance_id"] == target.unit_instance_id
        assert hit["requested_damage"] == max(1, damage - int(shield))
    assert failures > 0
    saved = game.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="scattershield")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == game.decision_record_count() > 0
