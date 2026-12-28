from dataclasses import replace

import pytest

from warhammer40k_core.core.model_keywords import ModelKeywordAssignment
from warhammer40k_core.engine.transport_keyword_eligibility import (
    ModelCapacity,
    allows_model,
    slots_for_model,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.linked_companions_v1008 import (
    companion_rule,
)


@pytest.mark.parametrize(("slug", "expected"), [("grimnyr", 1), ("brokhyr-iron-master", 3)])
def test_dependent_passenger_cost_keeps_profile_and_source_scope(slug: str, expected: int) -> None:
    owner = "40k-app:v1008:leagues-of-votann/units/" + slug
    sheet = "draft-sheet:" + owner
    rule = companion_rule(sheet, (owner,))
    assert rule is not None
    assert len(rule.linked) == expected
    policy = ModelCapacity("INFANTRY", 2, "ARTILLERY", ("CHARACTER",))
    for role in rule.linked:
        linked = ModelKeywordAssignment(
            datasheet_id=sheet,
            model_profile_id=role,
            keywords=("INFANTRY",),
            faction_keywords=("LEAGUES OF VOTANN",),
            source_ids=(owner,),
        )
        assert slots_for_model(None, linked) == 0
        assert slots_for_model(policy, linked) == 0
        assert not allows_model(policy, linked, required=("VEHICLE",), allowed=(), excluded=())
        assert not allows_model(policy, linked, required=(), allowed=(), excluded=("INFANTRY",))
        principal = replace(linked, model_profile_id=rule.principal)
        assert slots_for_model(None, principal) == 1
        assert slots_for_model(policy, principal) == 2
        assert slots_for_model(None, replace(linked, datasheet_id="test:other")) == 1
        with pytest.raises(ValueError, match="source identity"):
            slots_for_model(None, replace(linked, source_ids=("test:other",)))
