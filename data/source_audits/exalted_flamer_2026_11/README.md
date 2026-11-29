# Exalted Flamer provisional stock admission

[Source review](source-review-v1.json) pins the July Chaos Daemons datasheet on pages 58–59, its normalized predecessor, the Event Companion oval, and the October MFM cost and Leader allowance. [Derived Monster Mash roster](monster-mash-exalted-flamer-roster-v1.json) replaces 110-point Bloodletters with a 65-point Exalted Flamer, assigns it to the retained Flamers, and keeps Be'lakor as Warlord. The total is 1,950 points. The roster derives from the pinned v995 export and lives with the audit inputs.

The [versioned geometry evidence](../../../src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/chaos_daemons_monster_mash_exalted_2026_11/artifacts/geometry-v1.json) assigns an unverified 50 mm tabletop-to-highest-point height to the stock on-foot sculpt. The original report about a separately based Exalted Flamer gives an approximate value and does not specify the measurement datum or precise mounting. The estimate has unquantified uncertainty. The official 75 x 42 mm oval is separate accepted evidence. The [earlier proposal](geometry-proposal-v1.json) records the prior geometry hold. A reviewed measurement of the same build should supersede this version. The Monster Mash catalog supplies the retained provisional 50 mm Flamer and 55 mm Pyrocaster records with their existing identities.

## Package and admission

1. The layer generator verifies the source-review pins before compiling. Include both `000001126` and `000001125` in the normal bridge selection so the bridge resolves the Leader relation. Apply the July correction that removes the legacy conditional Shadow Legion keyword from Exalted's ordinary datasheet. In the normalized input, the `Datasheets_leader` row uses `leader_id` and `attached_id`.
2. Bind the versioned provisional Exalted geometry to `000001126:exalted-flamer`. Use the Event Companion 75 × 42 mm oval and the reviewed height with its evidence kind, origin and review status. Require the model geometry record on the profile. Require a successful catalog build with zero blocking diagnostics before assembling the versioned package derived from Monster Mash.
3. The package reuses the compiled Monster Mash roster definitions, all other geometry, the Daemonic Incursion detachment and Cavalcade opponent. It adds the reviewed Exalted datasheet and wargear to Daemonic Incursion eligibility. The generated layer pins the retained catalog and the Exalted source and geometry receipts. The released Monster Mash package remains immutable.

## Native verification

1. Load the derived roster with `load_player_army_list`. Use `army_muster_request_from_player_army_list` and October MFM, then start `LocalGameSession` with the strict requests and existing Take and Hold versus Purge the Foe layout. Check the 1,950-point ledger, the exact Be'lakor bearer and absence of an Exalted Enhancement, and the resolved Exalted/Flamers attachment.
2. Through the normal viewer-scoped setup decisions, choose secondaries and complete reserve declarations. Select the canonical attached formation for deployment. Submit a `DeploymentPlacementProposal` using the live request identities and context with one coherent, non-overlapping legal pose for each requested model. Verify the actual placement includes the Exalted oval, two Flamers, and the Pyrocaster, and that the geometry evidence survives the placement.
3. Snapshot `to_persistence_payload()` after placement, restore via `LocalGameSession.from_persistence_payload`, then assert exact payload equality, both viewer projections and authoritative history. Generate a replay artifact from the same session and assert `ReplayRunner.run().reproduced_exactly`. Verify the geometry provenance and canonical formation are preserved across restore and replay.
4. Retain the missing-record control. The source-only build reports `missing_height`. The scenario runner removes the single Exalted geometry record from the strict package config. Native MUSTER_ARMIES must reject it before any `army_mustered` event.
5. Admit the focused tests through the normal selector on the combined #783 base. Rebuild the engine identity and generated artifacts only when the admitted package or runtime changes.

The local reproducible commands check the generated layer and exercise the strict scenario through the public session adapter.

```powershell
uv run --no-sync python -B -m tools.generate_monster_mash_exalted_v995_catalog --check
uv run --no-sync python -B -m tools.run_monster_mash_exalted_deployment
```
