"""Exercise source-linked mono-god bindings through the normal lifecycle bundle."""

from dataclasses import replace
from typing import cast

import pytest

from tests.support.cavalcade_detachment_fixtures import grant_cp, runtime_content_bundle
from tests.support.faction_batch01 import Scene, anchor, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.fall_back_hooks import FallBackEligibilityContext
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    STRATAGEM_DECISION_TYPE,
    StratagemEligibilityContext,
)
from warhammer40k_core.engine.stratagems_requests import request_phase_preselection_stratagem
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_rule_effects import (
    movement_transit_through_terrain_features_allowed,
)
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11 as native,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
)

_CASES = (
    (source.PHANTASMAL_LONGING, "Seekers"),
    (source.ROT_AND_RENEWAL, "Plaguebearers"),
    (source.FATEBORNE_NIGHTMARES, "Lord of Change"),
)


def _scene(rule: source.TimedStratagemRule, sheet_name: str) -> Scene:
    package = native.catalog_package()
    catalog = package.army_catalog
    datasheets = {row.name: row.datasheet_id for row in catalog.datasheets}
    points_row = next(
        row
        for row in mfm_2026_10.faction_record("chaos-daemons").detachments
        if row.detachment_id == rule.detachment_id
    )
    detachment = DetachmentDefinition(
        detachment_id=points_row.detachment_id,
        canonical_detachment_id=points_row.detachment_id,
        name=points_row.name,
        faction_id="chaos-daemons",
        detachment_point_cost=points_row.detachment_point_cost,
        unit_datasheet_ids=tuple(sorted(datasheets.values())),
        # This component checkpoint uses the common shooting fixture map.
        force_disposition_ids=("purge-the-foe", "take-and-hold"),
        source_ids=(points_row.source_id,),
    )
    definitions = Section02Definitions(
        replace(package, army_catalog=replace(catalog, detachments=(detachment,))),
        0.0,
    )
    battle = scene(
        definitions,
        (
            selection(definitions, datasheets[sheet_name], "subject"),
            selection(definitions, datasheets["Bloodcrushers"], "wrong-keyword"),
        ),
        (selection(definitions, datasheets[sheet_name], "enemy"),),
        detachment_id_by_faction={"chaos-daemons": rule.detachment_id},
    )
    grant_cp(battle.state, player_id="owner", amount=1)
    anchor(battle, physical=False)
    return battle


@pytest.mark.parametrize(("rule", "sheet_name"), _CASES)
@pytest.mark.parametrize("accept", [True, False])
def test_mono_god_terrain_transit_accept_decline_and_restore(
    rule: source.TimedStratagemRule, sheet_name: str, accept: bool
) -> None:
    battle = _scene(rule, sheet_name)
    lifecycle = battle.session.lifecycle
    bundle = runtime_content_bundle(lifecycle)
    index = bundle.stratagem_indexes_by_player_id["owner"]
    records = tuple(
        row for row in index.all_records() if row.definition.stratagem_id == rule.stratagem_id
    )
    assert {row.definition.timing.phase for row in records} == {
        BattlePhase.MOVEMENT,
        BattlePhase.CHARGE,
    }
    for row in records:
        payload = row.definition.effect_payload
        assert isinstance(payload, dict)
        rule_ir = RuleIR.from_payload(cast(RuleIRPayload, payload["rule_ir"]))
        assert rule_ir.source_id == row.definition.source_id
        assert rule_ir.source_id.startswith(
            f"{source.OFFICIAL_PACK_SOURCE_ID}:p{rule.source_page}:"
        )

    offer = request_phase_preselection_stratagem(
        state=battle.state,
        decisions=lifecycle.decision_controller,
        stratagem_index=index,
        cost_modifiers=bundle.stratagem_cost_modifier_registry,
        context=StratagemEligibilityContext.from_state(
            state=battle.state,
            player_id="owner",
            trigger_kind=TimingTriggerKind.DURING_PHASE,
            timing_window_id="mono-god-test:movement:preselection",
        ),
    )
    assert offer is not None
    assert offer.decision_request is not None
    assert offer.decision_request.decision_type == STRATAGEM_DECISION_TYPE
    initial = battle.session.advance_until_decision_or_terminal()
    assert initial.decision_request == offer.decision_request
    checkpoint = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    viewer = ViewerContext.for_player("owner")
    pending = restored.view_for_context(viewer=viewer)["pending_decision"]
    assert pending is not None
    (option_id,) = (
        option["option_id"]
        for option in pending["options"]
        if rule.stratagem_id in option["option_id"]
    )
    assert "own:subject" in option_id
    with pytest.raises(DecisionError, match="option"):
        restored.submit_viewer_option(
            viewer=viewer,
            request_id=pending["request_id"],
            option_id=option_id.replace("own:subject", "own:wrong-keyword"),
            result_id="mono-god-test:wrong-keyword",
        )
    assert restored.to_persistence_payload() == checkpoint
    restored.submit_viewer_option(
        viewer=viewer,
        request_id=pending["request_id"],
        option_id=option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id="mono-god-test:choice",
    )
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="mono-god-transit")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()
    state = restored.lifecycle.state
    assert state is not None
    effects = state.persisting_effects_for_unit("own:subject")
    assert (
        movement_transit_through_terrain_features_allowed(
            effects,
            owner_player_id="owner",
            movement_mode="normal",
            unit_keywords=(),
            nonlevel=True,
        )
        is accept
    )


def test_beguiling_aura_only_grants_charge_to_eligible_slaanesh_units() -> None:
    battle = _scene(source.PHANTASMAL_LONGING, "Seekers")
    registry = runtime_content_bundle(battle.session.lifecycle).fall_back_hook_registry
    for unit_id, expected in (("own:subject", True), ("own:wrong-keyword", False)):
        grants = registry.grants_for(
            FallBackEligibilityContext(
                state=battle.state,
                player_id="owner",
                battle_round=1,
                unit_instance_id=unit_id,
                movement_request_id="mono-god-test:fallback",
                movement_result_id="mono-god-test:fallback:result",
            )
        )
        beguiling = tuple(
            grant for grant in grants if grant.source_id == source.BEGUILING_AURA_SOURCE_ID
        )
        assert bool(beguiling) is expected
        if expected:
            (grant,) = beguiling
            payload: JsonValue = grant.replay_payload
            assert grant.can_declare_charge
            assert not grant.can_shoot
            assert payload == {"battle_round": 1}
