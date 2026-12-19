import type { ParameterizedSubmission } from "../contract.js";
import publishedNestedStratagemSubmission from "../../../../contracts/examples/decisions/parameterized/stratagem_target_binding.json" with {
  type: "json",
};

// JSON imports widen string literals. Bind the published constants, then assign
// the actual example fields to the generated submission type with no cast.
const publishedSchemaVersion = publishedNestedStratagemSubmission.schema_version;
const publishedProposalKind =
  publishedNestedStratagemSubmission.payload.proposal.proposal_kind;
if (publishedSchemaVersion !== "parameterized-submission-v2-weapon-instances") {
  throw new Error("Published Stratagem example schema_version drifted.");
}
if (publishedProposalKind !== "stratagem_target_binding") {
  throw new Error("Published Stratagem example proposal_kind drifted.");
}

const publishedNestedStratagemIsGeneratedSubmission: ParameterizedSubmission = {
  actor_id: publishedNestedStratagemSubmission.actor_id,
  payload: {
    proposal: {
      catalog_record:
        publishedNestedStratagemSubmission.payload.proposal.catalog_record,
      context: publishedNestedStratagemSubmission.payload.proposal.context,
      effect_selection:
        publishedNestedStratagemSubmission.payload.proposal.effect_selection,
      proposal_kind: publishedProposalKind,
      target_binding:
        publishedNestedStratagemSubmission.payload.proposal.target_binding,
    },
  },
  result_id: publishedNestedStratagemSubmission.result_id,
  schema_version: publishedSchemaVersion,
};
void publishedNestedStratagemIsGeneratedSubmission;
