"""Isolated December review of a weapon-attributed model return via generic hooks."""

import json
from dataclasses import replace
from hashlib import sha256

from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import (
    DestructionAttackKind,
    ModelDestructionAttribution,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.healing import HealingEffect, resolve_healing_until_blocked
from warhammer40k_core.engine.healing_geometry import (
    healing_opposing_player_id,
    healing_phase_start_model_ids,
)
from warhammer40k_core.engine.lifecycle_destruction_prevalidation import (
    SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.model_destruction_cause_authority import (
    ModelDestructionCauseKind,
    consumed_model_destruction_cause_authority_for_event,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_destroyed_hooks import (
    ModelDestroyedContext,
    UnitDestroyedHookBinding,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_great_unclean_v1008,
    mfm_2026_12,
)

_PAGE = "faction-app:chaos-daemons:datasheet:great-unclean-one"
_GUO = "000001130"
_PLAGUEBEARERS = "000001132"
_BELL = _GUO + ":doomsday-bell"
_RULE = _GUO + ":reverberating-summons"
_PDF = "f260c49b87bb07bc0e11c42aa8dcf6bdfffd5dab9e938742bab011d20a80a834"
_SOURCE = "review:gw-2026-12-09:chaos-daemons:p66:" + _PDF + ":reverberating-summons"
_OPERATIVE = (
    "Reverberating Summons: Each time a model is destroyed by this weapon, you "
    'can select one friendly \nPlaguebearers unit within 12" of the bearer and r'
    "eturn 1 destroyed Plaguebearer model to that unit."
)
_OBSERVATION = "c01ed2cba07f8ba4d05eb382f1fbefd36bfabd63912225201bdc3d0c360b62fe"
_PROFILE = "7c3213ee514e5d887470c4d44ef1c96c2061ea859d7b5b67ce5ffebae7e29898"


def _canonical_bell_profile(profile_id: str) -> bool:
    # Hash the equipped card definition. The attack pool can also carry grants
    # such as Epic Challenge, which are specific to that activation.
    _, weapons, _ = chaos_daemons_great_unclean_v1008.component()
    profiles = [
        p
        for weapon in weapons
        if weapon.wargear_id == _BELL
        for p in weapon.weapon_profiles
        if p.profile_id == profile_id
    ]
    return (
        len(profiles) == 1
        and profiles[0].source_ids == (_PAGE,)
        and sha256(
            json.dumps(profiles[0].to_payload(), sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        == _PROFILE
    )


class WeaponKillReturn:
    source_id = _SOURCE

    def binding(self) -> UnitDestroyedHookBinding:
        return UnitDestroyedHookBinding(
            hook_id=_RULE,
            source_id=self.source_id,
            model_candidate_handler=self.candidates,
            model_result_handler=self.apply_result,
        )

    def _offer(self, ctx: ModelDestroyedContext) -> DecisionRequest | None:
        event = ctx.event
        attr = ModelDestructionAttribution.from_model_destroyed_payload(event.payload)
        prov = attr.destruction_provenance
        profile = prov.source_weapon_profile
        if (
            profile is None
            or profile.profile_id != _BELL + ":standard"
            or prov.attack_kind is not DestructionAttackKind.MELEE
        ):
            return None
        state = ctx.state
        cause = consumed_model_destruction_cause_authority_for_event(state=state, event=event)
        actor = attr.destroying_player_id
        source = attr.source_model_instance_id
        unit_id = attr.source_rules_unit_instance_id
        data = cause.producer_context
        if (
            cause.cause_kind is not ModelDestructionCauseKind.ATTACK_DAMAGE
            or source is None
            or unit_id is None
            or data.get("attacker_player_id") != actor
            or data.get("attacking_unit_instance_id") != unit_id
            or data.get("attack_context_id") != prov.attack_context_id
            or data.get("source_phase") != ctx.phase.value
            or _PAGE not in profile.source_ids
            or not cause.source_authority_finalized
            or cause.parent_cause_ids
            or attr.attacking_model_instance_id != source
            or attr.attacking_unit_instance_id != unit_id
            or ModelDestructionAttribution.from_model_destroyed_payload(
                data.get("destruction_attribution")
            )
            != attr
        ):
            raise GameLifecycleError("Reverberating Summons lost its attack authority.")
        owner = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
        model = owner.model_by_id(source)
        component = owner.component_unit_for_model(source)
        if (
            owner.owner_player_id != actor
            or model.datasheet_id != _GUO
            or component.datasheet_source_ids != (_PAGE,)
            or _BELL not in model.wargear_ids
            or not _canonical_bell_profile(profile.profile_id)
            or not any(
                a.ability_id == _RULE
                and a.source_wargear_id == _BELL
                and a.source_id == self.source_id
                and a.effect_description == _OPERATIVE
                for a in component.datasheet_abilities
            )
            or sha256(_OPERATIVE.encode()).hexdigest()
            != "4ed0078ed7759f67241964fba059fe5f0fe8426a6c3c65ef5901ac805a954913"
            or not any(
                o.source_id == _PAGE and o.source_observation_sha256 == _OBSERVATION
                for o in mfm_2026_12.source_audit().observations
            )
            or "Doomsday bell\nREVERBERATING SUMMONS\nLETHAL HITS\n6\n2+\n7\n-1\n2\n"
            not in mfm_2026_12.faction_package()
            .source_catalog.source_text_by_id(_PAGE)
            .raw_text.split("\nSTATS\n")[0]
        ):
            raise GameLifecycleError("Reverberating Summons bearer drifted.")
        bearer = next(
            (
                m
                for m in placed_alive_geometry_models_for_rules_unit(
                    state=state, unit_instance_id=unit_id
                )
                if m.model_id == source
            ),
            None,
        )
        if bearer is None:
            return None
        board = state.battlefield_state
        if board is None:
            raise GameLifecycleError("Reverberating Summons requires the battlefield.")
        choices: list[DecisionOption] = []
        for unit in placed_alive_rules_unit_views(state=state):
            if unit.owner_player_id != actor or not any(
                c.unit.datasheet_id == _PLAGUEBEARERS for c in unit.living_components
            ):
                continue
            ids = sorted(
                m.model_instance_id
                for m in unit.own_models
                if m.datasheet_id == _PLAGUEBEARERS
                and not m.is_alive
                and m.model_instance_id in board.removed_model_ids
            )
            if not ids or not any(
                bearer.range_to(m) <= 12
                for m in placed_alive_geometry_models_for_rules_unit(
                    state=state, unit_instance_id=unit.unit_instance_id
                )
            ):
                continue
            choices.append(
                DecisionOption(
                    "return:" + unit.unit_instance_id,
                    "Return one Plaguebearer to " + unit.unit_instance_id,
                    validate_json_value(
                        {"target": unit.unit_instance_id, "eligible_revival_model_ids": ids}
                    ),
                )
            )
        if not choices:
            return None
        return DecisionRequest(
            request_id="reverberating-summons:template",
            decision_type=SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE,
            actor_id=actor,
            payload={
                "model_destroyed_event_id": event.event_id,
                "cause_id": cause.cause_id,
                "attack_context_id": prov.attack_context_id,
                "source_model_instance_id": source,
                "source_rule_id": self.source_id,
                "source_weapon_profile_id": profile.profile_id,
            },
            options=(
                DecisionOption("decline", "Decline Reverberating Summons"),
                *sorted(choices, key=lambda o: o.option_id),
            ),
        )

    def candidates(self, ctx: ModelDestroyedContext) -> tuple[TimingRuleCandidate, ...]:
        offer = self._offer(ctx)
        if offer is None:
            return ()
        if any(
            r.request.decision_type == offer.decision_type and r.request.payload == offer.payload
            for r in ctx.decisions.records
        ):
            return ()
        return (
            timing_candidate_for_request(
                template=offer,
                participant_id=f"{self.source_id}:{ctx.event.event_id}",
                source_rule_id=self.source_id,
                requirement=SequencingRequirement.OPTIONAL,
                label="Reverberating Summons",
                next_request_id=ctx.state.next_decision_request_id,
                participant_payload=offer.payload,
            ),
        )

    def apply_result(self, ctx: ModelDestroyedContext, decision: DecisionRecord) -> None:
        template = self._offer(ctx)
        if (
            template is None
            or decision.request != replace(template, request_id=decision.request.request_id)
            or decision.result.actor_id != template.actor_id
            or template.actor_id is None
        ):
            raise GameLifecycleError("Reverberating Summons choice lost its source.")
        selected = decision.result.selected_option_id
        if selected == "decline":
            return
        choice = next((o.payload for o in template.options if o.option_id == selected), None)
        if not isinstance(choice, dict) or not isinstance(choice["target"], str):
            raise GameLifecycleError("Invalid Reverberating Summons target.")
        unit = rules_unit_view_by_id(state=ctx.state, unit_instance_id=choice["target"])
        actor = template.actor_id
        effect = HealingEffect(
            effect_id=f"{self.source_id}:{ctx.event.event_id}:{decision.result.result_id}",
            source_rule_id=self.source_id,
            target_unit_instance_id=unit.unit_instance_id,
            amount=1,
            selection_actor_player_id=actor,
            opposing_player_id=healing_opposing_player_id(state=ctx.state, player_id=actor),
            phase_start_model_ids=healing_phase_start_model_ids(
                state=ctx.state, decisions=ctx.decisions, rules_unit=unit
            ),
            source_context={
                "source_kind": "reverberating_summons",
                "destruction": template.payload,
                "decision_request_id": decision.request.request_id,
                "decision_result_id": decision.result.result_id,
                "revive_destroyed_models_only": True,
                "revive_model_full_health": True,
                "eligible_revival_model_ids": choice["eligible_revival_model_ids"],
            },
        )
        resolve_healing_until_blocked(
            state=ctx.state,
            decisions=ctx.decisions,
            ruleset_descriptor=ctx.state.runtime_ruleset_descriptor(),
            effect=effect,
        )
