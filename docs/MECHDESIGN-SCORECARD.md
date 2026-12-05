# Mechanical design engine: benchmark evidence and scorecard

Run: `python tools/mechdesign_benchmarks.py OUT` on branch `claude/mechanical-design-engine` (Linux container, Python 3.13, CadQuery 2.8.0 / OCP, 2 CPU cores), December 5, 2026. Every count below is an executed check on generated geometry. Installed Windows desktop qualification has **not** been done.

| # | Request (abridged) | Units | Parts | PASS | FAIL | UNVERIFIED | N/A | Gen+verify | Package |
|---|---|---|---|---|---|---|---|---|---|
| A | 90 mm toilet: seat and lid, spring flush lever, snaps, hollow tank, cover, flange, bolts, drain; PLA | mm | 11 | 161 | 0 | 2 | 0 | 104 s | 48 files |
| B | Bench vise: 2.5 in jaws, lead screw, rails, T-handle; PLA | in | 4 | 65 | 0 | 0 | 0 | 258 s | 25 files |
| C | Snap-fit enclosure, 70 × 50 mm PCB, bosses, USB-C, DC jack, cable routing; PETG | in¹ | 2 | 36 | 0 | 1 | 1 | 4 s | 18 files |
| D | 3-joint robotic linkage, limits, M3 fasteners; PLA | in | 7 | 98 | 0 | 0 | 3 | 25 s | 33 files |
| E | Modular 120 mm fume extractor, plenum, cartridges, gasket; Bambu A1 mini | mm | 14 | 176 | 0 | 1 | 5 | 13 s | 58 files, 8 plates |
| F | **Unseen:** 3 × 2 × 1.25 in hinged box, lid opens 110°, snap latch, 2 dividers; PETG | in | 3 | 51 | 0 | 1 | 0 | 3 s | 22 files |
| G | **Unsupported:** desk lamp | — | — | — | — | — | — | — | Reported as unsupported; no geometry invented |

¹ Benchmark C was run before the metric-detection fix (a metric dimension written as "70 x 50 mm PCB" is now detected as metric). Geometry is unaffected, because the PCB size was parsed in mm either way.

The UNVERIFIED rows are deliberate. Spring, snap and gasket behaviour is *calculated*, not physically tested, and the toilet has no reference image for silhouette comparison.

Package read-back: every manifest SHA-256 matches. Every 3MF plate reloads, with every object watertight and purchased parts excluded. Every assembly STEP reimports with one solid per component.

## What the verification and correction loop actually found and fixed

These were real defects found by executed checks during development, not hypothetical ones:

- seat hinge web crossing the pin path (12.9 mm³)
- lever inner hub cutting the tank side wall
- tapered-extrude cavity corners colliding with the cover lip
- feathered split-snap prong edges below two perimeters
- 0.3 mm gasket-groove skins
- a 431 mm³ shoulder pedestal inside a link's swept volume
- OCCT returning **empty** Booleans for helical solids (now cross-checked by mesh Boolean)
- OCCT helix phase drift with length (now an absolute-grid thread)
- self-interfering faces in overlapped thread turns
- coupled joints excluded from moving-pair checks

Geometry-derived decisions made by the engine:

- toilet lid 90° (contact with tank cover at 91.5°) and seat 89° (rests on the open lid)
- linkage limits −60.5°/+102° and ±129° for each joint
- vise screw direction chosen by testing both directions against the modeled threads
- T-handle travel limited by its knobs
- extractor intake duct split into 2 segments with 3 dowels located on the real seam section

## Scores (10-point, evidence only)

| Category | Score | Evidence and gaps |
|---|---|---|
| Engineering requirement interpretation | 7.0 | Units, fractions, materials, process, printer, feature words. Explicit, inferred and uncertain are kept separate in every design record. The parser is deterministic keyword and pattern matching, not language understanding. |
| Dimensional accuracy | 9.0 | Stated dimensions verified within 0.05 mm (toilet height 90.000; enclosure footprint; vise jaw width). |
| Native solid geometry integrity | 9.0 | 0 FAIL across 6 designs: B-rep validity, single solid, self-interference, watertightness, STEP/STL round trip. |
| Parametric editability | 7.5 | Native EZpt histories open in the normal editor with features, rollback and named parameters. Design-level edits regenerate only changed parts. Few dimensions per part are bound as named parameters, and editing one part in the GUI does not propagate to its mating parts. |
| Mechanical functionality | 8.0 | Joints, screw coupling with verified thread meshing, snap flex depth equal to the designed undercut, physical stops, beam calculations. Physical behaviour is untested; motion is sampled, not continuous. |
| Assembly intelligence | 8.5 | Geometry-derived limits and thread direction, fit classification, elastic contacts restricted by region, segmentation with dowels on the real seam section. |
| Manufacturing feasibility | 7.0 | FDM is strong: walls, orientation, support area, build volume, segmentation, material rules. CNC and sheet-metal rule sets exist but no benchmark exercises them. |
| Comparative refinement | 6.0 | Toilet rule set measured on geometry, silhouette IoU with side-by-side output, refinement with rollback (round bowl 1.055 → 1.211; 8 mechanism parts untouched; 161/0 functional). Rules exist for one archetype only, and no real photograph has been tested. |
| Export reliability | 9.0 | 204 files across 6 packages, checksummed manifests, 3MF and STEP read back. |
| User experience | 6.5 | GUI panel tested live: generate, requirements and parameters tables, parameter edit, open the EZasm in the editor, open a part's history. No progress bar for runs of several minutes, no in-panel preview, untested on installed Windows. |
| Generalization to unfamiliar designs | 5.5 | The unseen hinged box works through generic generators, with the explicit 110° limit kept and a physical stop synthesised. Objects outside the five composers need an AI provider or manual `part.*` commands. |
| BEAN and programmatic interoperability | 8.5 | `agent.py` operation, JSON-lines CLI, HTTP route, receipts, rollback, undo/redo, schemas, validated provider plans, all tested. Not yet registered in BEAN Core's live planner. |

**The 8.5 target is met in 5 of 12 categories.** The shortfalls are real: generalization beyond the built-in composers, realism against real images, CNC and sheet-metal demonstration, and GUI polish.
