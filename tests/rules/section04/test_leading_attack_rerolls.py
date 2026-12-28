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


@pytest.mark.parametrize(
    ("owner", "axis", "own_phase"),
    [
        ("335593f32e5adef23a756aefa16fb785b6f0097ab431f33afaa5bb12b0fb7b0b", "melee", False),
        ("41735e253e5420f54b0b3dc82d73f22de27859a7f7c23f7e48eaae037762f6ec", "ranged", True),
        ("576771479e6770b12ad5eb313c704c5f8251451dc390b0157606fbf7925b29c3", "ranged", False),
        ("6f900e6a554d007ee07076e6d8cd9f4a5c475ef8f44853d1c560d91f4886c19f", "ranged", True),
    ],
)
def test_optional_unit_hit_ones(owner: str, axis: str, own_phase: bool) -> None:
    prefix = "In your Shooting phase, this" if own_phase else "This"
    body = f"{prefix} unit's {axis} attacks can re-roll hit rolls of 1."
    ir = _compile(owner, body)
    assert RuleIR.from_payload(ir.to_payload()) == ir
    (clause,) = ir.clauses
    grant = scoped_attack_reroll(clause)
    assert grant is not None
    assert grant.unmodified_value == 1
    assert not grant.mandatory
    assert grant.unit_hit_source is AbilitySourceKind.DATASHEET
    assert grant.requires_own_shooting is own_phase
    assert grant.melee_only is (axis == "melee")
    assert catalog_rule_ir_consumers_for_clause(clause)
    for changed in (
        body.replace("of 1", "of 2"),
        body.replace("attacks", "attacks against Monsters"),
    ):
        assert all(scoped_attack_reroll(c) is None for c in _compile(owner, changed).clauses)


@pytest.mark.parametrize(
    "owner",
    [
        "a462427db2d8842ea9736dd9f53453a56cc98834d3200122083a68f913d89f8a",
        "f51df4d2f30cb69ef37c5ac5ad35dbfd119567c019b87ab58ed71616e0654843",
    ],
)
def test_optional_melee_hit_one_from_equipment(
    owner: str, section04_definitions: Section02Definitions
) -> None:
    from typing import cast

    from tests.support.section04_fixtures import combat_state
    from warhammer40k_core.engine.abilities import (
        GENERIC_RULE_IR_ABILITY_HANDLER_ID,
        AbilityCatalogIndex,
        AbilityCatalogRecord,
        AbilityDefinition,
        AbilityTimingDescriptor,
    )
    from warhammer40k_core.engine.catalog_datasheet_rule_runtime import CatalogDatasheetRuleRuntime
    from warhammer40k_core.engine.event_log import JsonValue
    from warhammer40k_core.engine.phase import BattlePhase
    from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionContext
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind
    from warhammer40k_core.engine.weapon_instances import (
        equipped_weapon_profile_instances_for_model,
    )

    ir = _compile(owner, "This unit's melee attacks can re-roll hit rolls of 1.")
    unit = section04_definitions.unit("000004080", identity="attacker")
    state = combat_state(section04_definitions, unit, phase=BattlePhase.FIGHT, distance=2)
    attacker = unit.own_models[-1]
    weapon = next(
        i.weapon_profile
        for i in equipped_weapon_profile_instances_for_model(
            model=attacker, army_catalog=section04_definitions.package.army_catalog
        )
        if i.weapon_profile.range_profile.kind.value == "melee"
    )
    ctx = AttackRerollPermissionContext(
        state=state,
        player_id="owner",
        attacking_unit_instance_id=unit.unit_instance_id,
        attacker_model_instance_id=attacker.model_instance_id,
        target_unit_instance_id=next(a for a in state.army_definitions if a.player_id == "opponent")
        .units[0]
        .unit_instance_id,
        source_phase=BattlePhase.FIGHT,
        roll_type="attack_sequence.hit",
        timing_window="attack_sequence.hit",
        weapon_profile=weapon,
    )
    for equipped in (False, True):
        source = AbilityCatalogRecord(
            record_id=owner,
            definition=AbilityDefinition(
                ability_id=owner,
                name="Unit Hit reroll",
                source_id=ir.source_id,
                when_descriptor="Attack",
                effect_descriptor="Re-roll",
                restrictions_descriptor="Equipped",
                timing=AbilityTimingDescriptor(trigger_kind=TimingTriggerKind.DURING_PHASE),
                handler_id=GENERIC_RULE_IR_ABILITY_HANDLER_ID,
                replay_payload={"rule_ir": cast(JsonValue, ir.to_payload())},
            ),
            source_kind=AbilitySourceKind.WARGEAR,
            datasheet_id=unit.datasheet_id,
            wargear_id=unit.own_models[0].wargear_ids[0] if equipped else "test:absent",
        )
        runtime = CatalogDatasheetRuleRuntime(
            {
                "owner": AbilityCatalogIndex.from_records((source,)),
                "opponent": AbilityCatalogIndex.from_records(()),
            },
            tuple(state.army_definitions),
        )
        bindings = runtime.attack_reroll_permission_bindings()
        if not equipped:
            assert not bindings
            continue
        (binding,) = bindings
        grant = binding.handler(ctx)
        assert grant is not None
        assert not grant.permission.mandatory
        assert binding.handler(replace(ctx, source_phase=BattlePhase.SHOOTING)) is None
        assert binding.handler(replace(ctx, attacker_model_instance_id="test:absent")) is None


@pytest.mark.parametrize(
    ("owner", "half"),
    [
        ("34c494189e4d0745cfa8fbad19c68e439175ee4344038ae7320791e8a1c3b2b3", False),
        ("6892f6cffbf3a028f507eaf979208b02471a3eafc03b6db825babe9d0b9ef4ae", True),
        ("8ab338107cb847b994e7abd32c22b47be0f4889669977966d4529b84c42f6f3d", False),
        ("d32797b877d327de0f73a95ca4fb8f07c467029b77302091100290dcce66fabc", True),
    ],
)
def test_melee_unit_full_rerolls(owner: str, half: bool) -> None:
    text = (
        "While this unit is at or below half-strength, "
        "this unit's melee attacks can re-roll wound rolls."
        if half
        else "This unit's melee attacks can re-roll hit rolls."
    )
    ir = _compile(owner, text)
    assert RuleIR.from_payload(ir.to_payload()) == ir
    (clause,) = ir.clauses
    grant = scoped_attack_reroll(clause)
    assert grant is not None
    assert grant.melee_only
    assert grant.at_or_below_half is half
    assert grant.roll_type == ("wound" if half else "hit")
    assert grant.unmodified_value is None
    assert not grant.mandatory
    assert catalog_rule_ir_consumers_for_clause(clause)
    for changed in (
        text.replace("melee", "ranged"),
        text.replace("at or below", "below") if half else text.replace("hit", "wound"),
    ):
        assert all(scoped_attack_reroll(c) is None for c in _compile(owner, changed).clauses)


@pytest.mark.parametrize(
    ("owner", "body", "recipient", "keyword"),
    [
        (
            "7a56c9e9311b689199063261a8f930a8ea6e4c07cc257094d64e95750a1f0a21",
            "This model's attacks that target a CHARACTER unit can: "
            "Re-roll hit rolls of 1. Re-roll wound rolls of 1.",
            RuleTargetKind.THIS_MODEL,
            "CHARACTER",
        ),
        (
            "84f1b728617107d9eefa26042b9ca9d1b875e18ba2860cd2696cf28fd6414382",
            "This model's attacks that target a CHARACTER unit: "
            "Can re-roll hit rolls of 1. Can re-roll wound rolls of 1.",
            RuleTargetKind.THIS_MODEL,
            "CHARACTER",
        ),
        (
            "9bb0bd3817c4a38522a3b6e84c1f93a732dcd0fef6588b5a44aded538a0826f0",
            "This model's attacks that target a CHARACTER unit can: "
            "Re-roll hit rolls of 1. Re-roll wound rolls of 1.",
            RuleTargetKind.THIS_MODEL,
            "CHARACTER",
        ),
        (
            "c22af1eb1591173f00cd04dca42b245d53d98a3defe8e16a222a899498634c9f",
            "This unit's attacks that target a CHARACTER unit can: "
            "Re-roll hit rolls of 1 Re-roll wound rolls of 1.",
            RuleTargetKind.THIS_UNIT,
            "CHARACTER",
        ),
        (
            "dd6c2c0eaf43b593e427be28eb6198d80dfd4cfb48a3cd6dec4985a75e871b16",
            "This unit's attacks that target an INFANTRY unit can: "
            "Re-roll hit rolls of 1. Re-roll wound rolls of 1.",
            RuleTargetKind.THIS_UNIT,
            "INFANTRY",
        ),
    ],
)
def test_targeted_paired_ones(
    owner: str, body: str, recipient: RuleTargetKind, keyword: str
) -> None:
    ir = _compile(owner, body)
    assert RuleIR.from_payload(ir.to_payload()) == ir
    assert len(ir.clauses) == 2
    for clause, roll in zip(ir.clauses, ("hit", "wound"), strict=True):
        assert clause.target is not None
        assert clause.target.kind is recipient
        grant = scoped_attack_reroll(clause)
        assert grant is not None
        assert grant.target_keywords == (keyword,)
        assert grant.roll_type == roll
        assert grant.all_attacks
        assert not grant.mandatory
        assert grant.unmodified_value == 1
        assert scoped_attack_reroll(replace(clause, conditions=())) is None
    wrong = _compile(owner, body.replace("wound rolls of 1", "wound rolls of 2"))
    assert all(scoped_attack_reroll(c) is None for c in wrong.clauses)


def test_melee_monster_or_vehicle_wounds() -> None:
    owner = "290fa4ff33837773c5c3180df2d7e2bb2d1f8f22036c4dcc9b043deb6877b663"
    body = "This unit's melee attacks that target a MONSTER/VEHICLE unit can re-roll wound rolls."
    rule = _compile(owner, body)
    assert RuleIR.from_payload(rule.to_payload()) == rule
    (clause,) = rule.clauses
    grant = scoped_attack_reroll(clause)
    assert grant is not None
    assert grant.target_keywords == ("MONSTER", "VEHICLE")
    assert grant.melee_only
    assert not grant.all_attacks
    assert not grant.mandatory
    assert grant.unmodified_value is None
    assert grant.roll_type == "wound"
    assert scoped_attack_reroll(replace(clause, conditions=())) is None
    for word in ("ranged", "psychic"):
        other = _compile(owner, body.replace("melee", word))
        assert all(scoped_attack_reroll(c) is None for c in other.clauses)


@pytest.mark.parametrize(
    ("owner", "body", "gates"),
    [
        (
            "5ffc1aab4aa8dfdae0f0d22b0329e34753b9b6f93d7f3ea83042660b75c92cbc",
            "Each time this model makes an attack that targets a unit that is below its "
            "Starting Strength, you can re-roll the Hit roll. If that target is Below "
            "Half-strength, you can re-roll the Wound roll as well.",
            ("below_starting", "below_half"),
        ),
        (
            "800fbe6b30cb1f572a74d3134c25bc4086796c1c79890dba1e6693ebb30e6344",
            "Each time this model makes an attack that targets an enemy unit that is at its "
            "Starting Strength, you can re-roll the Hit roll.",
            ("starting",),
        ),
        (
            "a3b90fb626a4eaffed46521b075f9811ff9c78c0c296efeb8bf38be6197c5526",
            "Each time a model in this unit makes a ranged attack, re-roll a Hit roll of 1. "
            "If that attack targets a unit that is at its Starting Strength, you can re-roll "
            "the Hit roll instead.",
            ("starting_or_ones",),
        ),
        (
            "bbfa8fdca091535d177a9a08041be615bae19a5287ef993f02ceefe5c576e791",
            "Each time this model makes an attack that targets an enemy unit that is Below "
            "Half-strength, you can re-roll the Hit roll and you can re-roll the Wound roll.",
            ("below_half", "below_half"),
        ),
    ],
)
def test_strength_gated_attack_rerolls(owner: str, body: str, gates: tuple[str, ...]) -> None:
    rule = _compile(owner, body)
    assert RuleIR.from_payload(rule.to_payload()) == rule
    assert len(rule.clauses) == len(gates)
    for i, (clause, gate) in enumerate(zip(rule.clauses, gates, strict=True)):
        grant = scoped_attack_reroll(clause)
        assert grant is not None
        assert grant.roll_type == ("hit" if not i else "wound")
        assert grant.target_strength == gate
        assert not grant.melee_only
        assert clause.target is not None
        unit = gate == "starting_or_ones"
        assert clause.target.kind is (
            RuleTargetKind.THIS_UNIT if unit else RuleTargetKind.THIS_MODEL
        )
        assert scoped_attack_reroll(replace(clause, conditions=())) is None
    other = _compile(
        owner,
        body.replace("Starting Strength", "maximum size").replace("Below Half-strength", "damaged"),
    )
    assert all(scoped_attack_reroll(c) is None for c in other.clauses)


@pytest.mark.parametrize(
    ("owner", "body", "gate", "axis"),
    [
        (
            "7245b52ded169d7a00dc83498dd1ba0b4f189ddf2311843ec26319a8051d727f",
            "This unit's attacks can: Re-roll hit rolls of 1. Or: If the target of those "
            "attacks does not have IMPERIUM/CHAOS, re-roll hit rolls.",
            "neither_imperium_nor_chaos",
            "any",
        ),
        (
            "7b2789ea62816ddf440a72917119e90016a3ee9aad6d93cd9928c8d40e68a2d4",
            "This unit's attacks can: Re-roll hit rolls of 1. Or: If the target of those "
            "attacks does not have IMPERIUM/CHAOS, re-roll hit rolls.",
            "neither_imperium_nor_chaos",
            "any",
        ),
        (
            "73fe4bdce194f1d80dd3f3a1bc692161cce637a53fd444464b458d836aed628f",
            "Each time a model in this unit makes a melee attack, re-roll a Hit roll of 1. "
            "If this unit made a Charge move this turn, you can re-roll the Hit roll "
            "instead.",
            "charged_this_turn",
            "melee",
        ),
        (
            "bf4aec1906e99c7f76cffde08cbcd1bff2f1cf2ba48f15a8fd0c4b5333ba3f24",
            "Each time a model in this unit makes a ranged attack, re-roll a Hit roll of 1. "
            "If the target of that attack is the closest eligible target, you can re-roll "
            "the Hit roll instead.",
            "closest_eligible",
            "ranged",
        ),
        (
            "26f8d0bd626cbbe1035a1da6be333a312c945c102450c1d0dac9fea43258cc90",
            "While this model is leading a unit, each time a model in that unit makes an "
            "attack, re-roll a Wound roll of 1. While that unit is below its Starting "
            "Strength, each time a model in that unit makes an attack, you can re-roll the "
            "Wound roll instead.",
            "led_below_starting",
            "any",
        ),
    ],
)
def test_upgrade_uses_one_permission(owner: str, body: str, gate: str, axis: str) -> None:
    rule = _compile(owner, body)
    assert RuleIR.from_payload(rule.to_payload()) == rule
    (clause,) = rule.clauses
    grant = scoped_attack_reroll(clause)
    assert grant is not None
    assert grant.full_reroll_when == gate
    assert grant.roll_type == ("wound" if gate == "led_below_starting" else "hit")
    assert grant.all_attacks == (axis == "any")
    assert grant.melee_only == (axis == "melee")
    assert grant.mandatory == (gate != "neither_imperium_nor_chaos")
    assert grant.unmodified_value == 1
    assert scoped_attack_reroll(replace(clause, conditions=())) is None
    other = _compile(
        owner, body.replace("rolls of 1", "rolls of 2").replace("roll of 1", "roll of 2")
    )
    assert not any(
        g is not None and g.full_reroll_when for g in map(scoped_attack_reroll, other.clauses)
    )


def test_only_melee_hit_ones_extend_to_equipped_unit_source() -> None:
    for body, allow_gear in (
        ("This unit's melee attacks can re-roll hit rolls of 1.", True),
        (
            "This unit's melee attacks that target a MONSTER/VEHICLE unit can re-roll wound rolls.",
            False,
        ),
    ):
        (clause,) = _compile("source-kind", body).clauses
        descriptor = scoped_attack_reroll(clause)
        assert descriptor is not None
        assert descriptor.permits_source(AbilitySourceKind.DATASHEET)
        assert descriptor.permits_source(AbilitySourceKind.WARGEAR) is allow_gear


@pytest.mark.parametrize(
    ("owner", "body", "axis", "keywords", "rolls"),
    [
        (
            "16262e5d842ca510e213642e14d67350d0b8f55b4d1526e4703a915473b1721a",
            "Each time this model makes a melee attack that targets a "
            "CHARACTER unit, you can re-roll the Hit roll and you can re-roll the Wound roll.",
            "melee",
            ("CHARACTER",),
            ("hit_roll", "wound_roll"),
        ),
        (
            "59d14a50e57e8dbfa6ef5ff675d87f7524edc04bd0c9fe9102220f060ae855f4",
            "Each time this model makes an attack that targets a "
            "CHARACTER unit, you can re-roll the Hit roll and you can re-roll the Wound roll.",
            None,
            ("CHARACTER",),
            ("hit_roll", "wound_roll"),
        ),
        (
            "f5443470ccbab2f19d3fd4b94170085469d37a5ecff9dd21f0e9cfe92e767398",
            "Each time this model makes a melee attack that targets a "
            "CHARACTER or MONSTER unit, you can re-roll the Wound roll.",
            "melee",
            ("CHARACTER", "MONSTER"),
            ("wound_roll",),
        ),
    ],
)
def test_physical_target_reroll_shapes(
    owner: str, body: str, axis: str | None, keywords: tuple[str, ...], rolls: tuple[str, ...]
) -> None:
    from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
        conditional_attack_reroll_descriptor_for_clause as describe,
    )
    from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
        exact_datasheet_runtime_descriptor_for_clause,
    )

    (clause,) = RuleIR.from_payload(_compile(owner, body).to_payload()).clauses
    descriptor = describe(clause)
    assert descriptor is not None
    assert descriptor == exact_datasheet_runtime_descriptor_for_clause(clause)
    assert descriptor.attack_kind == axis
    assert descriptor.source_scope == "this_model"
    assert descriptor.required_target_keywords == keywords
    assert descriptor.roll_types == rolls
    assert scoped_attack_reroll(clause) is None
    assert describe(replace(clause, trigger=None)) is None
    assert describe(replace(clause, conditions=clause.conditions[:1])) is None
    assert describe(replace(clause, effects=clause.effects * 2)) is None


def test_ranged_paired_ones_keep_optional_unit_scope_on_both_rolls() -> None:
    rule = _compile(
        "3ab7f260c4dd81c9cf961d7fee91b1e9c85986cc8c0f0a357875bc73395b5200:clause-1",
        "Each time a model in this unit makes a ranged attack, that model can re-roll a Hit "
        "roll of 1 and re-roll a Wound roll of 1.",
    )
    assert RuleIR.from_payload(rule.to_payload()) == rule
    for clause, roll in zip(rule.clauses, ("hit", "wound"), strict=True):
        desc = scoped_attack_reroll(clause)
        assert desc is not None
        assert desc.roll_type == roll
        assert not desc.mandatory
        assert desc.unmodified_value == 1
        assert not desc.melee_only
        assert not desc.all_attacks
        assert desc.permits_source(AbilitySourceKind.DATASHEET)
        assert not desc.permits_source(AbilitySourceKind.WARGEAR)
        assert scoped_attack_reroll(replace(clause, conditions=())) is None


def test_unit_wound_ones_upgrade_at_an_objective_not_controlled_by_attacker() -> None:
    owner = "b76ecd91f7bc74121db15d453ab76853bb894c0de9049f60b76a9a6d7f4b7317"
    body = (
        "Each time a model in this unit makes a ranged attack, re-roll a Wound roll of 1. "
        "If that attack targets a unit within range of an objective marker you do not control, "
        "you can re-roll the Wound roll instead."
    )
    rule = _compile(owner, body)
    assert RuleIR.from_payload(rule.to_payload()) == rule
    (clause,) = rule.clauses
    grant = scoped_attack_reroll(clause)
    assert grant is not None
    assert grant.roll_type == "wound"
    assert grant.mandatory
    assert grant.unmodified_value == 1
    assert not grant.all_attacks
    assert not grant.melee_only
    assert grant.full_reroll_when == "objective_not_controlled"
    wrong = _compile(owner, body.replace("you do not control", "your opponent controls"))
    assert not any(
        g is not None and g.full_reroll_when == "objective_not_controlled"
        for g in map(scoped_attack_reroll, wrong.clauses)
    )


def test_hit_upgrade_requires_the_exact_friendly_keyword_pair_and_distance() -> None:
    owner = "9f91ae6bc48e4cdc22f78b8bd9bd33d9671375540461af35b89c6c4c3770d603"
    body = (
        "Each time a model in this unit makes an attack, re-roll a Hit roll of 1. "
        'While this unit is within 6" of one or more friendly ADEPTUS MECHANICUS BATTLELINE '
        "units, you can re-roll the Hit roll instead."
    )
    rule = _compile(owner, body)
    assert RuleIR.from_payload(rule.to_payload()) == rule
    (clause,) = rule.clauses
    grant = scoped_attack_reroll(clause)
    assert grant is not None
    assert grant.full_reroll_when == "friendly_keyword_range"
    assert grant.friendly_keywords == ("ADEPTUS MECHANICUS", "BATTLELINE")
    assert grant.friendly_distance_inches == 6
    assert grant.all_attacks
    assert grant.roll_type == "hit"
    assert grant.mandatory
    assert grant.unmodified_value == 1
    for old, new in (('6"', '9"'), ("friendly", "enemy"), ("BATTLELINE", "VEHICLE")):
        other = _compile(owner, body.replace(old, new))
        assert not any(
            g and g.full_reroll_when == "friendly_keyword_range"
            for g in map(scoped_attack_reroll, other.clauses)
        )


def test_unit_hit_ones_add_wound_ones_only_for_targets_in_objective_range() -> None:
    body = (
        "Each time a model in this unit makes an attack, re-roll a Hit roll of 1. "
        "If the target is within range of one or more objective markers, "
        "re-roll a Wound roll of 1 as well."
    )
    owner = "ce4ff06bb4ab203f1deacd588b1fe015f20c40eeb1fa706d506ba4f01e0cb5df"
    rule = _compile(owner, body)
    assert RuleIR.from_payload(rule.to_payload()) == rule
    for clause, roll in zip(rule.clauses, ("hit", "wound"), strict=True):
        grant = scoped_attack_reroll(clause)
        assert grant is not None
        assert grant.roll_type == roll
        assert grant.mandatory
        assert grant.unmodified_value == 1
        assert grant.all_attacks
        assert grant.requires_objective_target is (roll == "wound")
        assert catalog_rule_ir_consumers_for_clause(clause)
        assert scoped_attack_reroll(replace(clause, conditions=())) is None
    assert not _compile(owner, body.replace("the target", "this model")).is_supported


def test_any_objective_improves_unit_wounds_without_control_or_phase_filter() -> None:
    rule = _compile(
        "1382b30c3ac89db20d656a526179d73bc66a239263728ab0792f8dd7fbc1b42b",
        "Each time a model in this unit makes an attack, re-roll a Wound roll of 1. "
        "If the target of that attack is an enemy unit within range of an objective marker, "
        "you can re-roll the Wound roll.",
    )
    assert RuleIR.from_payload(rule.to_payload()) == rule
    (clause,) = rule.clauses
    grant = scoped_attack_reroll(clause)
    assert grant is not None
    assert grant.full_reroll_when == "target_in_objective_range"
    assert grant.roll_type == "wound"
    assert grant.unmodified_value == 1
    assert grant.mandatory
    assert grant.all_attacks
    assert catalog_rule_ir_consumers_for_clause(clause)


def test_weapon_upgrade_requires_profile_objective_and_friendly_unit(
    section04_definitions: Section02Definitions,
) -> None:
    from warhammer40k_core.rules.leading_attack_reroll_source import bind_catalog_weapon_rerolls
    from warhammer40k_core.rules.rule_ir import RuleIRError

    owner = "5185f5a0557a841a305ea7948a56e3826dd389c82158aefce2cb5079b5474d45"
    body = (
        "Each time a model in this unit makes an attack with a phosphor torch that targets "
        "an enemy unit within range of an objective marker, re-roll a Wound roll of 1. "
        'If this unit is also within 6" of one or more friendly ADEPTUS MECHANICUS BATTLELINE '
        "units, each time such an attack targets such a unit, "
        "you can re-roll the Wound roll instead."
    )
    rule = _compile(owner, body)
    assert not rule.is_supported
    from warhammer40k_core.core.range_profiles import RangeProfileKind

    gun = next(
        w
        for item in section04_definitions.package.army_catalog.wargear
        for w in item.weapon_profiles
        if w.range_profile.kind is RangeProfileKind.DISTANCE
    )
    profile = gun.profile_id
    torch = replace(gun, name="Phosphor torch")
    bound = bind_catalog_weapon_rerolls(rule, profiles=(torch,))
    assert RuleIR.from_payload(bound.to_payload()) == bound
    (clause,) = bound.clauses
    grant = scoped_attack_reroll(clause)
    assert grant is not None
    assert grant.weapon_profile_id == profile
    assert grant.roll_type == "wound"
    assert grant.mandatory
    assert grant.unmodified_value == 1
    assert grant.full_reroll_when == "friendly_keyword_range_on_objective"
    assert catalog_rule_ir_consumers_for_clause(clause)
    with pytest.raises(RuleIRError):
        bind_catalog_weapon_rerolls(rule, profiles=(replace(gun, name="Flechette blaster"),))
    with pytest.raises(RuleIRError):
        bind_catalog_weapon_rerolls(_compile(owner, body.replace('6"', '9"')), profiles=(torch,))


def test_weapon_bindings_enforce_profile_identity_and_physical_scope(
    section04_definitions: Section02Definitions,
) -> None:
    from warhammer40k_core.core.range_profiles import RangeProfileKind
    from warhammer40k_core.rules.leading_attack_reroll_source import bind_catalog_weapon_rerolls
    from warhammer40k_core.rules.rule_ir import RuleIRError

    catalog = section04_definitions.package.army_catalog
    profiles = tuple(w for item in catalog.wargear for w in item.weapon_profiles)
    melee = next(w for w in profiles if w.range_profile.kind is RangeProfileKind.MELEE)
    gun = next(w for w in profiles if w.range_profile.kind is RangeProfileKind.DISTANCE)
    torch = replace(gun, name="Phosphor torch")
    krumpa = replace(melee, name="Kustom Krumpa")
    rule = _compile(
        "4af0a65b8824066482e3fed9b8be252f6f1f65202a4cc1949019866230542586",
        "Attacks made with this model's Kustom Krumpa weapon can re-roll hit rolls "
        "and wound rolls.",
    )
    assert not rule.is_supported
    for candidates in ((), (torch,), (krumpa, krumpa), (replace(gun, name=krumpa.name),)):
        with pytest.raises(RuleIRError):
            bind_catalog_weapon_rerolls(rule, profiles=candidates)
    bound = bind_catalog_weapon_rerolls(rule, profiles=(torch, krumpa))
    assert RuleIR.from_payload(bound.to_payload()) == bound
    for clause, roll in zip(bound.clauses, ("hit", "wound"), strict=True):
        assert clause.target is not None
        assert clause.target.kind is RuleTargetKind.THIS_MODEL
        grant = scoped_attack_reroll(clause)
        assert grant is not None
        assert grant.weapon_profile_id == melee.profile_id
        assert grant.roll_type == roll
        assert grant.melee_only
        assert not grant.mandatory
        assert catalog_rule_ir_consumers_for_clause(clause)
        assert (
            scoped_attack_reroll(
                replace(clause, target=replace(clause.target, kind=RuleTargetKind.THIS_UNIT))
            )
            is None
        )


def test_own_shooting_hit_grant_requires_this_turn_ingress() -> None:
    owner = "340fcb3b004471a7f23d6376c482f5e7d399db668f3380c81d4b8c3a999a5e3c"
    body = (
        "In your Shooting phase, if this unit made an ingress move this turn, "
        "this unit's ranged attacks can re-roll hit rolls."
    )
    rule = _compile(owner, body)
    assert RuleIR.from_payload(rule.to_payload()) == rule
    (clause,) = rule.clauses
    grant = scoped_attack_reroll(clause)
    assert grant is not None
    assert grant.roll_type == "hit"
    assert grant.requires_own_shooting
    assert grant.requires_ingress_this_turn
    assert not grant.mandatory
    assert grant.unmodified_value is None
    assert catalog_rule_ir_consumers_for_clause(clause)
    for changed in (
        body.replace("this turn", "this battle round"),
        body.replace("ingress", "normal"),
        body.replace("your Shooting", "the Shooting"),
    ):
        assert not _compile(owner, changed).is_supported


def test_leading_melee_rerolls_split_target_thresholds() -> None:
    owner = "4c184a6bf963c3a086278e052369f42236b290fa9617efd3196e8ed307569b2f"
    body = (
        "While this model is leading a unit, each time a model in that unit makes a melee "
        "attack that targets a unit that is below its Starting Strength, you can re-roll "
        "the Hit roll. If that unit is Below Half-strength, you can re-roll the Wound roll as well."
    )
    from warhammer40k_core.core.attachment_eligibility import (
        AttachmentEligibility,
        AttachmentRole,
        AttachmentTargetEligibility,
    )
    from warhammer40k_core.rules.leading_attack_reroll_source import (
        bind_catalog_leading_target_rerolls,
    )
    from warhammer40k_core.rules.rule_ir import RuleIRError

    raw = _compile(owner, body)
    eligibility = AttachmentEligibility(
        AttachmentRole.LEADER, (AttachmentTargetEligibility("raiders", (owner,)),)
    )
    with pytest.raises(RuleIRError):
        bind_catalog_leading_target_rerolls(
            raw, eligibility=replace(eligibility, role=AttachmentRole.SUPPORT)
        )
    rule = bind_catalog_leading_target_rerolls(raw, eligibility=eligibility)
    assert RuleIR.from_payload(rule.to_payload()) == rule
    for clause, roll, threshold in zip(
        rule.clauses, ("hit", "wound"), ("below_starting", "below_half"), strict=True
    ):
        grant = scoped_attack_reroll(clause)
        assert grant is not None
        assert grant.melee_only
        assert grant.requires_leading
        assert grant.roll_type == roll
        assert not grant.mandatory
        assert grant.target_strength == threshold
        assert catalog_rule_ir_consumers_for_clause(clause)
    assert not _compile(owner, body.replace("melee", "ranged")).is_supported


def test_melee_rerolls_require_distinct_typed_roles(
    section04_definitions: Section02Definitions,
) -> None:
    from warhammer40k_core.rules.leading_attack_reroll_source import bind_catalog_role_rerolls
    from warhammer40k_core.rules.rule_ir import RuleIRError

    owner = "56edc9abca7723e259c4934d8f40befe965efde20b4b5b44b42dda68d6c66975"
    text = (
        "While this unit contains a Repentia Superior model, each time a Sisters Repentia model "
        "in this unit makes a melee attack, you can re-roll the Hit roll and "
        "you can re-roll the Wound roll."
    )
    raw = _compile(owner, text)
    assert not raw.is_supported
    base = section04_definitions.package.army_catalog.datasheets[0].model_profiles[0]
    superior = replace(base, model_profile_id="superior", name="Repentia Superior")
    sister = replace(base, model_profile_id="sister", name="Sister Repentia")
    bound = bind_catalog_role_rerolls(raw, profiles=(sister, superior))
    assert RuleIR.from_payload(bound.to_payload()) == bound
    for clause, roll in zip(bound.clauses, ("hit", "wound"), strict=True):
        desc = scoped_attack_reroll(clause)
        assert desc is not None
        assert desc.roll_type == roll
        assert desc.melee_only
        assert not desc.mandatory
        assert desc.melee_role_pair == ("superior", "sister")
        assert catalog_rule_ir_consumers_for_clause(clause)
    for invalid in (
        (sister,),
        (superior,),
        (sister, sister, superior),
        (sister, replace(superior, model_profile_id="sister")),
    ):
        with pytest.raises(RuleIRError):
            bind_catalog_role_rerolls(raw, profiles=invalid)
    with pytest.raises(RuleIRError):
        bind_catalog_role_rerolls(
            _compile(owner, text.replace("melee", "ranged")), profiles=(superior, sister)
        )
