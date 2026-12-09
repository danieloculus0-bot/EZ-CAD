# Sheet metal: formed STEP → flat pattern (issue #81, P0)

Branch: `claude/sheet-metal-step-unfold` · Module: `ezcad/sheet_unfold.py` ·
Tests: `tests/test_sheet_unfold.py` (+ independent fixtures in
`tests/sheet_step_fixtures.py`).

This is reverse development: a formed, constant-thickness part arrives as an
anonymous STEP B-rep (inch or mm, no feature history) and leaves as an exact
blank with bend lines in DXF and in a native associative `.ezflat` document.
Nothing is projected, sliced or meshed. This is the same job SolidWorks
handles with *Insert Bends / Convert to Sheet Metal → Flatten → Export DXF*,
and Inventor with *Convert to Sheet Metal → Unfold*.

## What is implemented and qualified

| Capability | State | Evidence |
|---|---|---|
| STEP import (inch / mm), unit detection, STL/mesh rejected; multi-body files list their bodies and develop the one chosen (`body` setting, or click a face in the GUI) | Done | `test_issue_reference_inch_enclosure_bend`, `test_multiple_bodies_require_choice_then_develop`, `test_not_step_and_mesh_rejected` |
| Stationary face: automatic (largest plane), by index, or by persistent signature (centre/normal/area) | Done | `test_fixed_face_choice_does_not_change_blank`, document reopen |
| Sheet-side skin by G1 (tangent) traversal; thickness walls, holes and reliefs separated automatically | Done | all development tests |
| Thickness by ray casting through material from every skin face (3×3 samples each) | Done | `test_variable_thickness` |
| Cylindrical bends: axis, inside radius (concave/convex side), angle 0–<360° (hems, 270° curls), UP/DOWN | Done | bracket, U, Z, hem, curl, arbitrary orientation |
| Tangent bend-to-bend S-curves (no flat between bends, parallel axes) | Done | `test_tangent_s_curve_without_flat_between_bends` |
| **Conical bends** (tapered bends; building block of lofted rectangle-to-round transitions): exact development onto the K-offset neutral cone (apex shift d·cot α, flat angle ψ·sin α); per-bend K | Done | `test_conical_bend_exact_development` (both sides, area to 1e-5 mm², β to 1e-7°) |
| Exporter encodings: planes/cylinders/cones written as B-spline surfaces (≤1e-6 mm from canonical) and lines/arcs written as B-spline curves are recognised exactly; bend orientation is independent of the surface parametrisation | Done | `ExporterEncodings` (identical to 1e-5 mm² / 1e-8 mm) |
| Performance: 542-face enclosure with 504 holes: STEP read 4.5 s (OCC), recognition incl. hole analysis 1.8 s, development + verification 0.5 s | Measured | manual benchmark |
| **Sharp inside corners (R=0, solid-modelled parts)**: opt-in `sharp_bend_radius`; concave sharp line edges join walls; inside-mold-line development flat = ΣL_in + BA − 2R·tan(θ/2); sharp or radius-t outer corners proven by corner-volume accounting; automatically develops from the inner side when an outer face is chosen; refuses radii whose strip would go negative | Done | `SharpCorners` |
| **Countersunk / chamfered / tapered holes** in planar walls: exact cavity volume (side faces + caps sewn into a solid); DXF cuts the through profile and puts the surface profile on a `COUNTERSINK` layer with a NEAR/FAR SIDE note; correct from any stationary face | Done | `TaperedHoles` |
| **Forming features** (dimples, embosses, louver footprints): detected as islands (a loop with material on its normal line); refused by default (`forming_feature`); opt-in `forming: "footprint"` keeps the footprint as flat material, draws the tool mark on a `FORM` layer, and keeps the volume proof via footprint-prism intersection; tangent-blended forms are excluded from the developable skin | Done | `FormingFeatures` |
| **General developable bends** (variable-radius / elliptic bends, oblique-cone and ruled transition patches): accepted only when the surface is straight along one parameter and its Gaussian curvature is ~0; unrolled strip by strip (≤0.1° turning per strip) on the K-offset neutral surface, with the inside side decided locally; reported as `approximate` with measured `max_strain` (refused above 0.1 %) and minimum inside radius | Done | `test_variable_radius_elliptic_bend_is_developed_and_labelled_approximate` (width within 1e-5 mm of the analytic offset-curve length, from all four walls) |
| **Issue case C: rectangle-to-round transition** (rounded 6×4 in bottom, R1.25 in top, 4 in rise, 14 ga, seam gap; inch STEP): planar triangles + oblique-cone ruled corners developed into one blank | Done | `test_issue_case_c_rectangle_to_round_transition`: area = solid volume/t to 1e-6, outline perimeter = mean of the two sides' boundary lengths to 1e-4, same blank from either side |
| Split cylinder faces merged into one bend; a bend line interrupted by a cut-out is ONE bend (one allowance, one K) drawn as several centre-line segments | Done | `test_holes_slots_and_window_across_bend_preserved` |
| BA = θ(R + K t); global K; bend tables with exact BA rows, **bend-deduction rows** (BA = 2(R+t)tan(θ/2) − BD), gauge-specific K rows and R/T-interpolated K; **CSV import** (`bend_table_csv`; comma/semicolon/tab, flexible headers, BOM-safe; GUI "Load…"); per-bend K or BA override | Done | `test_per_bend_override_and_bend_table`, `test_bend_table_csv_deduction_k_and_rt`, `test_k_factor_variation_changes_blank_exactly` |
| Bend deduction and outside setback reported (θ < 180°) | Done | bracket test |
| Holes, slots, cut-outs, reliefs and windows crossing bends preserved; lines/arcs/circles exact, general curves sampled | Done | cut-out test (exact area) |
| Multi-axis parts (4-flange enclosure with corner reliefs) | Done | `test_multi_axis_enclosure_with_corner_reliefs` |
| Closed loops detected; rip/seam by edge index; rip candidates listed in preview | Done | `test_closed_loop_requires_rip` |
| Refusals: variable thickness, R=0 sharp bends, forming or nondevelopable features, extra bodies, flat overlap, disconnected blank, bend-to-bend without a flat | Done (first four tested) | `RefusesInaccurateBlanks` |
| Proofs before output: volume = t × mid-surface area (0.2 %), opposite-side area (0.5 %), developed outline area = exact developed area (0.5 %), no overlapping material | Done | built into `recognize` / `flatten` |
| DXF: `CUT`, `BEND_UP`/`BEND_DOWN` centre lines, optional `BEND_TANGENT`, `BEND_NOTES` ("UP 90.0° R0.125""); $INSUNITS in/mm; staged, re-read and verified before replacing the target | Done | `DxfAndDocument` |
| CAM-ready option `closed_contours`: cut geometry chained into closed LWPOLYLINE loops with exact arc bulges (circles stay circles); refuses to write open contours; loop count = 1 + cut-outs (the GUI defaults to it) | Done | `test_closed_contours_for_cam` |
| Native `.ezflat` document: embedded original STEP (SHA-256 guarded, never modified), settings, result; reopen, change K and regenerate | Done | `test_native_document_save_reopen_and_edit` |
| Native round trip: fold with EZ-CAD `sheetmetal.build`, STEP, unfold → same developed length, area, BA, directions as the native flat pattern | Done | `NativeRoundTrip` |
| **Assembly batch**: `develop_all` / CLI `--all-bodies` / GUI "All bodies → zip": every body developed with one STEP parse; non-sheet bodies reported with their reason; zip of closed-contour DXFs + JSON summary | Done | `test_multiple_bodies_require_choice_then_develop` |
| HTTP API `POST /api/sheet-unfold` (`recognize`, `develop`, `regenerate`, `dxf`) | Done | `HttpRoute` |
| CLI `python -m ezcad.sheet_unfold part.step -k .44 --units in --document part.ezflat` | Done | manual |

Every expected value in the tests is independent arithmetic (for example the
issue's case-A bend: BA = π/2·(.125 + .5·.0747) = .25502 in). The results match
to about 1e-9 in.

## GUI

`http://127.0.0.1:<port>/sheet-unfold` (served by the local app; new file
`ezcad/sheet_unfold.html`, so no edits to shared `index.html`/`workshop.js`):
- open a formed STEP or a saved `.ezflat`
- shaded, orbitable formed-part view; click a planar face to make it stationary
- K, output units, sharp-corner radius, forming mode and rip edges
- *Recognize* shows thickness, faces, bends, the volume proof and every issue
- *Develop* shows the flat preview (cut, bend UP/DOWN, FORM, COUNTERSINK) and
  a bend table where per-bend K is editable
- Flat DXF and Save .ezflat

Verified with Playwright: open → pick face → develop → edit K → DXF, with no
page errors. Still to do: a menu entry in the main window (owner of the shared
shell) and drawing-view integration (#77).

## Not done yet (honest scope)

- **Model-tree integration.** `.ezflat` is a standalone native document. Next
  step: a `sheet_import` feature in the parametric model (#80) that stores the
  source and settings so drawings (#77) can reference the flat view.
- **Twisted bend-to-bend transitions** (tangent cylinders with non-parallel
  axes) and cone→bend chains without a flat between them are refused.
- Ruled patches entered directly from another bend (no flat between them) are
  refused.
  Non-developable lofts (twisted, doubly curved) are refused by the Gaussian
  curvature gate.
- **Tapered holes crossing a bend** and chamfered outer edges (deburr
  chamfers along the outline) are still refused by the volume proof.
- **Louvers (lanced forms)**: footprint mode keeps the footprint as material,
  but the lance cut is not yet put on the CUT layer; tooling defines it.
  Forming features that cross a bend are refused.
- **Sharp-cornered closed boxes** (corner seams where sharp walls meet each
  other) are refused (`sharp_corner_seam`). Needs a corner-treatment rule
  (which wall owns the t×t corner: butt, overlap or gap) plus vertex-cube
  accounting. The same corner-treatment model is needed for #81's Closed
  Corner feature, so build it once in the shared kernel.
- Batch mode develops every body with automatic stationary faces; per-body
  face choice and overrides need the single-body workflow.
- **Selective unfold / refold** of formed STEP (keep some bends formed).
  Planned: the forward-feature graph (P0 list in #81) will reuse `_Plane` /
  `_Bend` maps.
- **Forward feature set** from #81 (flanges on any edge, miter/contour, jog,
  closed corner, hem variants, lofted bend, forming library). These belong to
  the forward modeler. Target architecture: a persistent face/edge/bend graph
  whose flatten step *is* this module, so forward and reverse share one
  development kernel.

## Settings units

Length-valued settings (`sharp_bend_radius`, bend-table `radius` /
`thickness` / `allowance`, per-bend `allowance` overrides) use the **output
units** (`output_units`, which defaults to the STEP file's unit), the same
units as the report and the DXF.

## Algorithm notes (for review)

1. Faces are indexed by `TopExp.MapShapes` order, which is deterministic for
   a given file. Edge→face ancestry comes from `MapShapesAndAncestors`.
2. Tangency is tested at 3 points per edge with orientation-aware normals
   (`BRepGProp_Face`), within 0.5°.
3. Development is a breadth-first spanning tree from the stationary plane.
   Planes map rigidly. A bend maps (z along the axis, φ from the entry tangent
   line) to (z, φ·BA/θ). Orientation into the bend comes from the cylinder
   face's own UV range, so bends over 180° work. Exit planes continue the
   frame. Every non-tree tangent edge is re-mapped from both sides to detect
   loops.
4. Flat outline = sheet-side edges not shared with another sheet-side face
   (rip edges count from both sides). The overlap proof compares the sum of
   the developed face areas with the area of their union.
