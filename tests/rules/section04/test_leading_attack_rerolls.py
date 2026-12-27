"""December full attack rerolls use physical leader eligibility, not an inferred dice trigger."""

from dataclasses import replace

import pytest

from tests.support.section02_fixtures import Section02Definitions
from warhammer40k_core.engine.abilities import AbilitySourceKind
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_ir_consumers_for_clause,
    catalog_rule_ir_hook_ids_for_rule,
)
from warhammer40k_core.engine.catalog_scoped_attack_rerolls import scoped_attack_reroll
from warhammer40k_core.rules.parsed_tokens import parse_normalized_tokens
from warhammer40k_core.rules.rule_compiler import compile_normalized_rule_text
from warhammer40k_core.rules.rule_ir import RuleIR, RuleTargetKind, parameter_payload
from warhammer40k_core.rules.text_normalization import normalize_rule_text

HIT = (
    "While this model is leading a unit, each time a model in that unit makes an attack, "
    "you can re-roll the Hit roll"
)
VAHL = HIT + " and you can re-roll the Wound roll."


def _compile(owner: str, body: str) -> RuleIR:
    text = normalize_rule_text(body)
    return compile_normalized_rule_text(
        source_id="40k-app:v1008:" + owner,
        normalized_text=text,
        parsed_tokens=parse_normalized_tokens(text),
        source_keyword_sequence_parts=("INFANTRY",),
    )


@pytest.mark.parametrize(
    ("owner", "body", "rolls"),
    [
        pytest.param(
            "1ded3e1c4fe2e53a46ad8027a103b44477fe4272dfc138a3b673e1fa652efd78",
            HIT + ".",
            ("hit",),
            id="Alpha Leader",
        ),
        pytest.param(
            "32909ee454f05cc6797affd3eebc0775a6cb2518ed0b41e2949d3f9a1adb5228",
            HIT + ".",
            ("hit",),
            id="Control Edict",
        ),
        pytest.param(
            "7291fa506aedd55ddab084be0ae6d23dbed9119933de1046e8e0bb3ab92a6920",
            HIT + ".",
            ("hit",),
            id="Cult Demagogue",
        ),
        pytest.param(
            "99150a029451380c4b79e303af8637236232a15e383874be885626b0e710fb0c",
            VAHL,
            ("hit", "wound"),
            id="Abbess Sanctorum",
        ),
    ],
)
def test_full_attacks(owner: str, body: str, rolls: tuple[str, ...]) -> None:
    ir = _compile(owner, body)
    assert RuleIR.from_payload(ir.to_payload()) == ir
    assert len(ir.clauses) == len(rolls)
    for clause, roll in zip(ir.clauses, rolls, strict=True):
        descriptor = scoped_attack_reroll(clause)
        assert descriptor is not None
        assert descriptor.roll_type == roll
        assert descriptor.all_attacks
        assert descriptor.closest_range_inches is None
        assert clause.clause_id.startswith(ir.source_id + ":clause:")
        assert not descriptor.mandatory
        assert descriptor.unmodified_value is None
        assert scoped_attack_reroll(replace(clause, conditions=())) is None


def test_melee_below_strength_must_not_grant_unconditional_rerolls() -> None:
    ir = _compile(
        "restricted-control",
        "While this model is leading a unit, each time a model in that unit makes a "
        "melee attack that targets a unit that is below its Starting Strength, you can "
        "re-roll the Hit roll. If that unit is Below Half-strength, you can "
        "re-roll the Wound roll as well.",
    )
    assert all(scoped_attack_reroll(c) is None for c in ir.clauses)


def test_persisted_rerolls_require_the_declared_attack_kind(
    section04_definitions: Section02Definitions,
) -> None:
    """RuleIR effect boundary only. No Stratagem or faction admission is implied."""
    from tests.support.section04_fixtures import combat_state
    from warhammer40k_core.engine.effects import EffectExpiration, generic_rule_persisting_effect
    from warhammer40k_core.engine.phase import BattlePhase
    from warhammer40k_core.engine.rule_execution import (
        RuleExecutionContext,
        generic_rule_effect_payload,
    )
    from warhammer40k_core.engine.source_backed_rerolls import (
        source_backed_reroll_permission_contexts_for_unit,
    )
    from warhammer40k_core.rules.parsed_tokens import TextSpan
    from warhammer40k_core.rules.rule_ir import (
        RuleClause,
        RuleEffectKind,
        RuleEffectSpec,
        RuleParameter,
        RuleTargetKind,
        RuleTargetSpec,
    )

    unit = section04_definitions.unit("000004078", identity="attacker")
    state = combat_state(section04_definitions, unit, phase=BattlePhase.FIGHT, distance=2)
    targets = (unit.unit_instance_id,)
    context = RuleExecutionContext(
        game_id=state.game_id,
        player_id="owner",
        battle_round=1,
        phase=BattlePhase.FIGHT,
        active_player_id="owner",
        target_unit_instance_ids=targets,
    )
    for roll in ("hit", "wound"):
        for axis in ("melee", "ranged", None):
            source = f"section04:{roll}:{axis or 'all'}"
            text = f"Re-roll {roll} rolls of 1 for {axis or 'all'} attacks."
            span = TextSpan(text=text, start=0, end=len(text))
            params: tuple[RuleParameter, ...] = (
                RuleParameter("attack_role", "attacker"),
                RuleParameter("roll_type", roll),
                RuleParameter("reroll_unmodified_value", 1),
            )
            if axis is not None:
                params += (RuleParameter("attack_kind", axis),)
            effect = RuleEffectSpec(RuleEffectKind.REROLL_PERMISSION, span, params)
            clause = RuleClause(
                clause_id=source + ":clause",
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(effect,),
            )
            ir = RuleIR(
                rule_id=source + ":rule",
                source_id=source,
                normalized_text=text,
                parser_version="section04",
                clauses=(clause,),
            )
            payload = generic_rule_effect_payload(
                rule_ir=ir, clause=clause, effect=effect, context=context
            )
            state.record_persisting_effect(
                generic_rule_persisting_effect(
                    effect_id=source,
                    source_rule_id=source,
                    owner_player_id="owner",
                    target_unit_instance_ids=targets,
                    started_battle_round=1,
                    started_phase=BattlePhase.FIGHT,
                    expiration=EffectExpiration.end_phase(
                        battle_round=1, phase=BattlePhase.FIGHT, player_id="owner"
                    ),
                    effect_payload=payload,
                )
            )
        for kind in ("melee", "ranged", None):
            permissions = source_backed_reroll_permission_contexts_for_unit(
                state=state,
                player_id="owner",
                unit_instance_id=unit.unit_instance_id,
                roll_type="attack_sequence." + roll,
                timing_window="attack_sequence." + roll,
                attack_kind=kind,
            )
            expected = {f"section04:{roll}:all"}
            if kind is not None:
                expected.add(f"section04:{roll}:{kind}")
            for permission in permissions:
                actual = permission.source_payload["source_id"]
                assert isinstance(actual, str)
                assert actual in expected
                expected.remove(actual)
                assert permission.source_payload[f"conditional_{roll}_reroll"] == {
                    "reroll_unmodified_values": [1]
                }
            assert not expected


def test_monster_or_vehicle_unit_rerolls_preserve_both_roll_and_attack_axes() -> None:
    cases = (
        (
            "7322d1bc79497ef6b004875f7abe0883667a8aeab9c5b836c7107c27b141a0f1",
            "Each time a model in this unit makes a ranged attack that targets a MONSTER "
            "or VEHICLE unit, re\u2010roll a Hit roll of 1 and re\u2010roll a Wound roll of 1.",
            ("hit", "wound"),
            True,
        ),
        (
            "ad4eebb8752b312c8fe649e2685b1ec2b101460ce7c89f214ef6554a6baccd42",
            "Each time a model in this unit makes an attack that targets a MONSTER "
            "or VEHICLE unit, you can re-roll the Wound roll.",
            ("wound",),
            False,
        ),
    )
    for owner, body, rolls, ones in cases:
        ir = _compile(owner, body)
        assert RuleIR.from_payload(ir.to_payload()) == ir
        for clause, roll in zip(ir.clauses, rolls, strict=True):
            grant = scoped_attack_reroll(clause)
            assert grant is not None
            assert grant.roll_type == roll
            assert grant.target_keywords == ("MONSTER", "VEHICLE")
            assert not grant.exclude_keywords
            assert grant.mandatory is ones
            assert grant.all_attacks is not ones
            assert grant.unmodified_value == (1 if ones else None)
            assert scoped_attack_reroll(replace(clause, conditions=())) is None

    # Allocation to a physical model is stricter than targeting a rules unit.
    for owner in (
        "24b904461cd05f2c34878b40887b1917deba1df03a78e1870cc0cdab18f3d135",
        "c7fcd737e8f7feccb0ae7aac0fcf49ccad73cf648d35afa42f7b21cd8009017e",
    ):
        ir = _compile(
            owner,
            "Each time a ranged attack made by this model is allocated to a "
            "MONSTER or VEHICLE model, you can re-roll the Damage roll.",
        )
        assert RuleIR.from_payload(ir.to_payload()) == ir
        (allocated,) = ir.clauses
        assert allocated.target is not None
        assert allocated.target.kind is RuleTargetKind.THIS_MODEL
        (gate,) = allocated.conditions
        assert parameter_payload(gate.parameters) == {
            "gate_subject": "allocated_model",
            "keyword_match": "any",
            "required_keywords": ("MONSTER", "VEHICLE"),
        }
        (effect,) = allocated.effects
        assert parameter_payload(effect.parameters) == {
            "attack_kind": "ranged",
            "roll_type": "damage",
            "mandatory": False,
        }
        assert scoped_attack_reroll(allocated) is None
        assert not catalog_rule_ir_consumers_for_clause(allocated)
        assert not catalog_rule_ir_hook_ids_for_rule(ir)

    # Include the closest eligible target alongside unrestricted Hit-one grants.
    closest = "a ranged attack that targets the closest eligible target"
    for owner, subject, action, kind in (
        (
            "3c988a6c09d5cc290b1a07de40bceb0826a226132263c0aee70ed07e02d9bbc4",
            "this unit",
            closest,
            AbilitySourceKind.DATASHEET,
        ),
        (
            "c92b33211e3020f7ad6511f8ac41d49ad5be5d09b1bb1b589d165b40f9d84910",
            "this unit",
            "a ranged attack",
            AbilitySourceKind.DATASHEET,
        ),
        (
            "29cafbddb94aa0338316f795a68cf55c1a345cd5bd5a104666167632cd767148",
            "the bearer's unit",
            "a ranged attack",
            AbilitySourceKind.WARGEAR,
        ),
        (
            "103637db4087b120879279207f7fc3b7047ca24af361942b88dc782b6c6c004c",
            "the bearer\u2019s unit",
            "an attack",
            AbilitySourceKind.WARGEAR,
        ),
    ):
        text = f"Each time a model in {subject} makes {action}, re-roll a Hit roll of 1."
        parsed = _compile(owner, text)
        assert RuleIR.from_payload(parsed.to_payload()) == parsed
        (single,) = parsed.clauses
        grant = scoped_attack_reroll(single)
        assert grant is not None
        assert grant.unit_hit_source is kind
        assert grant.requires_closest_eligible is (action == closest)
        assert grant.closest_range_inches is None
        assert grant.all_attacks is (action == "an attack")
        assert grant.mandatory
        assert grant.roll_type == "hit"
        assert grant.unmodified_value == 1
        assert not grant.target_keywords
        assert scoped_attack_reroll(replace(single, conditions=())) is None
        (other,) = _compile(owner, text.replace(action, "a melee attack")).clauses
        assert scoped_attack_reroll(other) is None

    owner = "f4d436f5f157e18b113dd6769e84febe67faf19a8cb13b7c5cab2319da4bc3e5"
    spotted = (
        "Each time a model in this unit makes an attack that targets a Spotted unit, "
        "you can re-roll the Hit roll."
    )
    (single,) = RuleIR.from_payload(_compile(owner, spotted).to_payload()).clauses
    grant = scoped_attack_reroll(single)
    assert grant is not None
    assert grant.requires_spotted_target
    assert grant.unit_hit_source is AbilitySourceKind.DATASHEET
    assert grant.roll_type == "hit"
    assert grant.all_attacks
    assert not grant.mandatory
    assert grant.unmodified_value is None
    assert scoped_attack_reroll(replace(single, conditions=())) is None
    for variant in (spotted.replace("Spotted", "Guided"), spotted.replace("you can ", "")):
        (other,) = _compile(owner, variant).clauses
        assert scoped_attack_reroll(other) is None


def test_model_hit_rerolls_require_the_printed_target_and_weapon_kind() -> None:
    cases = (
        (
            "cf3744bf0ca9baf74a95651d6fb4566989935402d59a5a01a5d7aa0e80a4e4da",
            "Each time this model makes an attack that targets a unit that can FLY, "
            "you can re-roll the Hit roll.",
            ("FLY",),
            True,
        ),
        (
            "85e6da261662e3ac5f6f67ebcfad9a80bddb8c8de479567b62117b61e277d8be",
            "Each time this model makes a ranged attack that targets a unit that can FLY, "
            "you can re-roll the Hit roll.",
            ("FLY",),
            False,
        ),
        (
            "52ccff28e9345fd5ef749e95899fc1aaf14b0c55524da4fbd22a44625b37a37a",
            "Each time this model makes a ranged attack that targets a TITANIC or TOWERING unit, "
            "you can re-roll the Hit roll.",
            ("TITANIC", "TOWERING"),
            False,
        ),
        (
            "0fa8c77b34d55e62e77820ffcb60eb4ad2a73019f01375405b975fb647a490ea",
            "Each time this model makes an attack that targets a CHARACTER unit, "
            "you can re-roll the Hit roll",
            ("CHARACTER",),
            True,
        ),
    )
    for owner, text, targets, both in cases:
        ir = _compile(owner, text)
        (clause,) = RuleIR.from_payload(ir.to_payload()).clauses
        grant = scoped_attack_reroll(clause)
        assert grant is not None
        assert grant.roll_type == "hit"
        assert grant.target_keywords == targets
        assert grant.all_attacks is both
        assert grant.unmodified_value is None
        assert not grant.mandatory
        assert not grant.exclude_keywords
        assert scoped_attack_reroll(replace(clause, conditions=())) is None
        if targets == ("CHARACTER",):
            (required,) = _compile(owner, text.replace("you can ", "")).clauses
            assert scoped_attack_reroll(required) is None

    priest = "57589837be271bb266eac649287049dca069006a9c4d5d93a098c6535625429b"
    melee = (
        "Each time this model makes a melee attack, unless this model\u2019s unit is "
        "Battle-shocked, you can re-roll the Hit roll."
    )
    holy = _compile(priest, melee)
    (clause,) = RuleIR.from_payload(holy.to_payload()).clauses
    grant = scoped_attack_reroll(clause)
    assert grant is not None
    assert grant.requires_unshocked_melee_model
    assert grant.roll_type == "hit"
    assert not grant.all_attacks
    assert not grant.mandatory
    assert grant.unmodified_value is None
    assert scoped_attack_reroll(replace(clause, conditions=())) is None
    for altered in (melee.replace("melee", "ranged"), melee.replace("you can ", "")):
        (other,) = _compile(priest, altered).clauses
        assert scoped_attack_reroll(other) is None
