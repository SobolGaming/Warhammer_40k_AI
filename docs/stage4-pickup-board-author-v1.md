# Original pickup-layout submission brief v1

## Board geometry

- Author an original 44 by 60 inch 11th-edition Strike Force board. Use the
  bottom-left origin, with X along the 44-inch edge and Y along the 60-inch edge.
- Supply exact player edges, deployment polygons, territories, no-man's-land
  boundaries, terrain-area polygons, terrain classes, and physical feature
  placements. Use the supported stock footprint templates and feature presets.
- Declare objective roles and counts. Put each objective reference point in
  its declared terrain area and link the complete group of physical areas.
  Include both home objectives and at least one non-home terrain objective.
  Check the geometry and deployment boundaries against the 11th-edition rules.

## Mission and provenance

- Record the attacker and defender Force Dispositions and both directional
  Primary mission IDs. Identify the July Event Companion mission import and
  the linked terrain ruleset profile 'core-v2-phase14a-ca2026-27'. Use fixed
  Secondaries.
- Credit the author and record the date, original published source or dated
  handoff, and any parent diagrams or reused geometry. Distinguish original
  placements from published rules and stock template references. Disclose any
  prior board or transformed copy in the source reference.

## Submission format

Submit an immutable UTF-8 JSON release with schema
'stage4-pickup-layout-release-v2'. Include the release ID, author,
source reference, ruleset profile, mission import SHA-256, and complete
records sorted by unique record ID. Each record contains its ID, the two
dispositions, the two Primary mission IDs, and the complete canonical
battlefield layout payload. The layout/source ID for each record is
'stage4-pickup-layout:<release-id>:<record-id>'. Preserve the exact release
bytes and supply their SHA-256. Give any revision a new release ID.
