"""December winged Prince allocation on an analytical melee component."""

from dataclasses import replace
from typing import cast

import pytest

from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.support.section04_fixtures import finish_attacks
from tests.support.section12_fixtures import declare, decline_moves, events, select_fight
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
    DatasheetKeywordSet,
)
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.objective_terminology import ObjectiveRuleScope
from warhammer40k_core.rules.rule_compiler import compile_rule_source_text
from warhammer40k_core.rules.rule_ir import RuleTargetKind
from warhammer40k_core.rules.source_data import RuleSourceText
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    datasheet_keyword_lexicon_2026_06_14,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as december,
)

SLUG = "daemon-prince-of-slaanesh-with-wings"
SOURCE = f"faction-app:emperors-children:datasheet:{SLUG}"
PRINCE = "000004087"
CONTROL = "component:ordinary-target"
PROFILE = "core-character-leader"


def _pain() -> DatasheetAbilityDescriptor:
    (card,) = (o for o in december.source_audit().observations if o.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.source_url == f"https://www.40k.app/1008/factions/emperors-children/units/{SLUG}"
    assert (
        "Daemon Prince of Slaanesh with Wings 60mm\n\n"
        'Invulnerable save: 4+\n\n14"\n9\n2+\n10\n6+\n3\n' in card.operative_text
    )
    text = card.operative_text.split("\nStimulated by Pain\n\n")[1].split("\n")[0]
    assert text == (
        "Each time an attack is allocated to this model, subtract 1 from the Damage "
        "characteristic of that attack."
    )
    ir = compile_rule_source_text(
        RuleSourceText.from_raw(
            source_id=SOURCE, raw_text=text, objective_scope=ObjectiveRuleScope.NON_CORE_RULES
        ),
        source_keyword_sequence_parts=datasheet_keyword_lexicon_2026_06_14.canonical_datasheet_keyword_sequence_parts(),
    ).rule_ir
    (clause,) = ir.clauses
    assert clause.is_supported
    assert clause.target is not None
    assert clause.target.kind is RuleTargetKind.THIS_MODEL
    return DatasheetAbilityDescriptor(
        ability_id=f"{PRINCE}:stimulated-by-pain",
        name="Stimulated by Pain",
        source_id=SOURCE,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        source_kind=CatalogAbilitySourceKind.DATASHEET,
        effect_description=text,
        rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
    )


def _arena() -> ArmyCatalog:
    # Both targets carry the same profile save. Only the winged Prince owns the modifier.
    base = ArmyCatalog.phase9a_canonical_content_pack()
    carrier = base.datasheet_by_id(PROFILE)
    (profile,) = carrier.model_profiles
    stats = {
        Characteristic.TOUGHNESS: 9,
        Characteristic.WOUNDS: 10,
        Characteristic.SAVE: 2,
        Characteristic.INVULNERABLE_SAVE: 4,
        Characteristic.LEADERSHIP: 6,
        Characteristic.MOVEMENT: 14,
        Characteristic.OBJECTIVE_CONTROL: 3,
    }
    target = replace(
        carrier,
        datasheet_id=CONTROL,
        name="Ordinary component",
        keywords=DatasheetKeywordSet(
            keywords=("CHARACTER", "MONSTER", "FLY"), faction_keywords=("CORE MARINES",)
        ),
        model_profiles=(
            replace(
                profile,
                base_size=BaseSizeDefinition(BaseSizeKind.CIRCULAR, diameter_mm=60),
                characteristics=tuple(
                    CharacteristicValue.from_raw(c.characteristic, stats[c.characteristic])
                    if c.characteristic in stats
                    else c
                    for c in profile.characteristics
                ),
            ),
        ),
        abilities=(),
        attachment_eligibilities=(),
        source_ids=("fixture:control",),
    )
    prince = replace(
        target,
        datasheet_id=PRINCE,
        name="Winged Prince component",
        abilities=(_pain(),),
        source_ids=(SOURCE,),
    )
    (weapon,) = (w for w in base.wargear if w.wargear_id == "core-leader-blade")
    (blade,) = weapon.weapon_profiles
    assert blade.damage_profile.fixed_damage == 2
    probe = replace(
        blade,
        attack_profile=replace(blade.attack_profile, fixed_attacks=8),
        strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, 10),
        armor_penetration=CharacteristicValue.from_raw(Characteristic.ARMOR_PENETRATION, -4),
    )
    return replace(
        base,
        datasheets=(*base.datasheets, target, prince),
        detachments=tuple(
            replace(d, unit_datasheet_ids=(*d.unit_datasheet_ids, CONTROL, PRINCE))
            for d in base.detachments
        ),
        wargear=tuple(
            replace(w, weapon_profiles=(probe,)) if w == weapon else w for w in base.wargear
        ),
    )


@pytest.mark.parametrize("victim", ["prince", "ordinary"])
def test_stimulated_by_pain_only_reduces_damage_allocated_to_its_model(victim: str) -> None:
    life, units = fight_lifecycle(
        game_id="pain",
        alpha_unit_ids=("attacker",),
        enemy_unit_ids=("prince", "ordinary"),
        datasheet_id=PROFILE,
        model_profile_id=PROFILE,
        model_count=1,
        enemy_unit_specs={"prince": (PRINCE, PROFILE, 1), "ordinary": (CONTROL, PROFILE, 1)},
        catalog=_arena(),
        fights_first_unit_keys=("attacker",),
        origins={
            "attacker": Pose.at(10, 10),
            "prince": Pose.at(12.5 if victim == "prince" else 22, 10),
            "ordinary": Pose.at(12.5 if victim == "ordinary" else 22, 10),
        },
    )
    target = units[victim]
    (model,) = target.own_models
    game = LocalGameSession(life)
    activation = decline_moves(game)
    assert activation.actor_id == "player-a"
    select_fight(game, units["attacker"].unit_instance_id)
    request = decline_moves(game)
    assert request.decision_type == "submit_melee_declaration"
    saved = game.to_persistence_payload()
    game = LocalGameSession.from_persistence_payload(saved)
    assert game.to_persistence_payload() == saved
    assert game.lifecycle.pending_decision_request() == request
    status = declare(game)
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    finish_attacks(game)
    rows = events(game, "attack_sequence_step")
    damages = [r["payload"] for r in rows if r["step"] == "damage"]
    assert damages
    saved_count = 0
    failed_count = 0
    for step in damages:
        assert isinstance(step, dict)
        roll = step["saving_throw"]
        assert isinstance(roll, dict)
        raw = roll["unmodified_roll"]
        assert isinstance(raw, int)
        hit = step["damage_application"]
        assert roll["successful"] is (raw >= 4)
        if raw >= 4:
            assert roll["save_kind"] == "invulnerable"
            assert roll["target_number"] == 4
            option = roll["option"]
            assert isinstance(option, dict)
            assert option["source_rule_ids"] == []
            assert hit is None
            saved_count += 1
        else:
            assert isinstance(hit, dict)
            assert hit["model_instance_id"] == model.model_instance_id
            assert hit["target_unit_instance_id"] == target.unit_instance_id
            assert hit["requested_damage"] == (1 if victim == "prince" else 2)
            failed_count += 1
    assert failed_count > 0
    assert saved_count > 0
    replay = ReplayRunner.from_payload(game.replay_artifact(artifact_id="stimulated")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == game.decision_record_count() > 0
