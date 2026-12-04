# Competitive beta release acceptance

Scope: general-purpose CAD, manufacturing drawings, inspection, hybrid geometry,
local generation and human reconstruction. CAM and FEA are explicitly deferred.
Targets: 9.5 overall, 9.1 human. These are owner development objectives, not
scores computed from test counts.

## Evidence tiers

1. Source snapshots: run the pinned lane manifest before consolidation.
2. Integrated: run the same gate on one clean release revision without the
   snapshot manifest. A source pass does not qualify the merged release.
3. Installed: require Windows installer, drawing snap, approved FAIR and actual
   local neural inference receipts on the exact release commit.
4. Competitive: perform matched tasks in both applications and independently
   measure the outputs. Never claim competitor parity on synthetic tests alone.

Run from the root of a checkout with CAD dependencies, Node and Playwright:
```sh
python -m tools.competitive_gate --snapshot-manifest tools/competitive-source-snapshots.json --output receipts/source.json
python -m tools.competitive_gate --output receipts/integrated.json
```
A lane can be run with `--lane`. Missing, skipped, failed, timed-out or
mutating tracked-tree cases are not passes. Per-lane CI receipts are separate;
do not aggregate different revisions as if they were one integrated candidate.
The manifest pins source heads at the time of the final polish; refresh and
review it if another agent commits before consolidation.

## Identical-task benchmarks

| Workstream | Comparator | Matched task / acceptance evidence |
|---|---|---|
| Parametric solids | FreeCAD | Build and reopen the bearing assembly's housing; change the driving plate width to 3.25 in. Preserve downstream hole/feature intent. STEP material comparison, body count, dimensions and regeneration success. Also test native surfaces, split, offset, extrusion extents, reinforcement and Boolean history. |
| Sketches | SolveSpace | Fully constrain a 10 x 5 mm rectangle, edit dimensions, drag a remaining free entity, test conflicting constraints, coincident endpoint closure and linked geometry. Compare residuals, degrees of freedom and edit success. |
| Usability | Inventor | Create sketch, dimension, extrude, edit and undo/redo; open two documents, save a renamed copy, reopen and check original unchanged. Record command count, elapsed time, failed commands and keyboard navigation on comparable hardware. |
| Sheet metal | Fusion | Use the imperial two-bend fixture (76.2 x 50.8 mm root, 1.524 mm thickness, +90 and -45 degrees, separate radii/K factors). Compare calculated developed length, hole diameter, bend center lines, bend deduction, flat area and DXF units. No partial exports. |
| Assemblies | Inventor | Bearing assembly motion, coupled revolute/slider travel, negative ratios, closed loop and reachable/unreachable IK. Compare joint positions and sampled interference volumes. Sampled scans do not certify continuous swept clearance. |
| Drawings | Inventor | Same housing drawing with associative dimensions, section/detail/break views, stacked tolerances, GD&T, BOM and balloons. Compare characteristic count, drawing dimensions, view and annotation positions and native reopen. |
| Mesh manipulation | OrcaSlicer / Blender | Cut, connect, repair, negative volume and mesh-to-solid conversion on the same closed geometry. Compare topology, body count, material delta and sampled surface deviation; do not silently fit a generic analytic shape. |
| Model generation | Tripo3D | Same rights-cleared image sets of simple, concave and high-detail objects; geometry only. Use identical normalization, an independent reference mesh where available, measured F-score, Chamfer and local runtime. Actual local inference receipt required. |
| Human reconstruction | Tripo3D | Same authorized photos with independent reference scan, fixed alignment landmarks and held-out views/landmarks. Report facial and body region errors, topology, visibility, print integrity and reconstructed vs inferred coverage. Keep photos and reference scans local. |
| Mechanical reverse engineering | Fusion / FreeCAD | Same dimensioned plate, shaft, flange, vector drawings and product photos. Compare editable native feature tree, reviewed dimensions, pattern counts, solids, STEP material and successful regeneration. Do not substitute a mesh or assume unknown dimensions. |
| FAIR | Commercial inspection | Same synthetic drawing and independently enumerated characteristic manifest. Verify 100% explicit characteristic coverage, zero invented actuals, exact displayed limits and units, traceable balloons and owner-approved FAIR engine. |

Suggested initial numerical comparison criteria for manufactured solids:
0.01 mm maximum bounding coordinate deviation, at most 0.001 symmetric
material fraction, matching solid count. These are benchmark fixture criteria,
not universal customer tolerances. Use the drawing's specified tolerance if
stricter or more appropriate. For human/organic references, choose the tolerance
and alignment before reconstruction and publish region-level errors; no universal
threshold can certify a person's likeness.

## Actual geometry comparator

Export both matched CAD tasks as STEP in the same coordinates. For mesh
comparison use explicitly aligned STL, PLY or OBJ in mm. No automatic alignment
or rescaling is allowed in this comparator.

```sh
python -m tools.compare_reference --kind step --candidate ezcad.step --reference competitor.step --tolerance-mm 0.01 --material-fraction 0.001 --output receipts/step.json
python -m tools.compare_reference --kind mesh --candidate ezcad.stl --reference scan.stl --tolerance-mm 1 --min-fscore 0.95 --samples 5000 --output receipts/mesh.json
```

A geometry match is not an overall competitor score. Export provenance,
identical inputs, independent measurements, workflow usability and installation
acceptance remain necessary. CAM and FEA never affect the beta score.

## Release handoff

Do not consolidate a stale source snapshot and call it this polish pass. Include
the final source commits for each changed lane. Review overlap with existing
consolidation batch, preserve both sides of shared file edits, and rerun the
single-revision gate plus installed acceptance. Do not promote main or publish
a Windows build before the owner authorizes the release.
