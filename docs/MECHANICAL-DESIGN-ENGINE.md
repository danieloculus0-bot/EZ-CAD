# Mechanical design engine (`ezcad.mechdesign`)

Natural-language engineering requests become **native, editable EZ-CAD parts (EZpt) and jointed assemblies (EZasm)**, built through the ordinary OCCT kernel, then verified and corrected. Nothing is a mesh, and no generated code is executed: every operation is a whitelisted native feature (sketch, extrude, revolve, loft, hole, shell, fillet, pattern, mirror and the new `thread` feature) with editable dimensions.

## Pipeline

1. **Interpret** (`interpreter.py`): dimensions with units (mm, cm, in, ft, fractions), material, process, printer, requested features. Metric input gives an mm document; otherwise EZ-CAD's US-customary default applies.
2. **Requirements** (`design.py`): every statement is `explicit` (with source text), `inferred` (with rationale) or `uncertain`.
3. **Parameters**: explicit values are kept. Inferred defaults come from proportions and manufacturing rules, never silent.
4. **Decompose and generate** (`composers/*`, `features.py`, `native.py`): object knowledge lives in composers, which only combine reusable generators (pin hinges and knuckles, cantilever snaps, leaf springs, arcuate guide slots, bosses, D-drive shafts, split-prong snaps, modeled threads, hinge stop tails, gaskets, dowelled segmentation).
5. **Interfaces and joints**: revolute and slider joints, couplings (EZ-CAD's existing `screw` coupling for lead screws), declared press, slip and clearance fits, and declared elastic contacts with design deflections.
6. **Verify** (`verify.py`), with every status computed, never asserted:
   - B-rep validity, single solid, OCCT self-interference analyzer
   - watertight tessellation, connected components, sampled minimum wall thickness against two perimeters
   - STEP export and reimport (volume preserved), STL reload watertight
   - interference at rest and **across sampled motion ranges**, including coupled and child components
   - press-fit magnitude, measured clearance on the fitted feature region
   - elastic overlap depth no deeper than the designed flexure deflection
   - mechanical stop present beyond each travel limit
   - requirement probes (open drain path, tank cavity volume), stated dimensions
   - FDM: best orientation, build-volume fit, support area, material as specified
   - completeness: all components built, valid tree, every explicit requirement mapped to geometry
7. **Correct** (`correct.py`): collisions part-way through travel become physical stops (limit set 1.5° before first contact, found by bisection). Clearances tied to a failing fit are increased. Explicit limits are never relaxed. Every change goes to `design.history`.
8. **Present** (`package.py`): EZpt/EZasm, STEP per part and as an assembly, print-oriented STL, 3MF plates packed for the selected printer, BOM (with purchased items), assembly instructions, inspection report (JSON and Markdown), and closed, open, exploded and sectioned mechanism views **rendered from the B-rep tessellation**.

## Exact-Boolean safety net

OCCT can return an *empty* common for helical solids without reporting an error. `pair_overlap` therefore cross-checks every zero result with an independent manifold3d mesh Boolean. Lumps thinner than 0.06 mm (tessellation noise) or thinner than 5 µm in every direction (seated faces) count as contact. Tests cover this with a deliberately misphased nut.

## Threads

`{"type": "thread"}` (kernel feature, `ezcad/threads.py`): 30° trapezoidal ridge, `join` for a rod or `cut` (with clearance) for a nut. OCCT's helix approximation drifts in phase with requested height, so the ridge is built from one swept turn placed at exact multiples of the pitch on an **absolute axial grid**. Any screw and nut on the same axis mesh, and rotation by θ equals axial translation by pitch·θ/360 (tested: 0.000 mm³ overlap when meshing, >170 mm³ when driven the wrong way). Turns abut exactly and are glued, so the solid has no self-interfering faces. A volume sanity bound rejects silently broken sweeps.

## Editing

`engine.set_parameter(design, name, value)` regenerates only the components whose native documents change. Unrelated components stay byte-identical, and the receipt lists regenerated and unchanged parts. Generated documents open in the normal editor (**Model Generation → Mechanical Design → Open Assembly**) with full feature history, named parameters, undo/redo, joints and assembly tools.

## Realism and refinement (`realism.py`)

Archetype rules are measured on the geometry (for the toilet: handle placement, bowl-mouth elongation, waisted pedestal, flange, bolt caps, tank draft, cover overhang, trapway contour, seat and lid articulation). An optional reference image is compared by normalised silhouette IoU, with a side-by-side CAD | reference | difference image. Refinement changes only cosmetic parameters and is rolled back if functional verification degrades.

## Interfaces

| Client | Entry point |
|---|---|
| GUI | Model Generation ribbon → **Mechanical Design** |
| HTTP (local desktop server) | `POST /api/mechdesign` `{"session": "...", "command": {...}}`. Export folder is chosen by the server |
| BEAN / headless | `python -m ezcad.agent` with `{"version":1,"operation":"mechdesign","commands":[...]}`. Export requires `--output-dir` |
| Scripts and terminal | `python -m ezcad.mechdesign` (JSON lines on stdin) or `--text "..." --export DIR` |

Commands (`commands.list` returns schemas): `design.interpret|generate|summary|set_parameter|verify|realism|refine|export|document`, `part.create|feature|inspect`, `assembly.add_component|inspect`, `session.undo|redo`. Each returns a receipt (`operation, inputs, ok, created, modified, validation, warnings, errors, revision, document_sha256, seconds`). A failed command is rolled back (`rolled_back: true`).

## AI providers (optional)

No AI service is needed. `EZCAD_AI_PROVIDER=ollama|openai_compatible` (with `EZCAD_AI_URL`, `EZCAD_AI_MODEL`, `EZCAD_AI_KEY`) lets a local or external model plan requests that no composer covers. The reply must be JSON choosing an archetype or listing whitelisted commands, and is validated before execution. Model output is never run as code.

## Known limits

- Object knowledge is limited to the composers (`toilet`, `vise`, `linkage`, `enclosure`, `fume_extractor`). Other objects return a clear "no archetype" message unless an AI provider is configured, or can be built with `part.*` commands.
- Spring and snap behaviour is **calculated** (small-deflection beam theory on nominal datasheet values). Physical behaviour is reported UNVERIFIED until a printed part is tested.
- Motion checks sample rigid poses (7–13 per range, plus bisection when locating stops). Collisions between samples can be missed.
- The thread profile is Acme-like, not a certified ISO or UNC form.
- Rule-based realism isn't image understanding. Reference comparison is silhouette-only and needs a clean-background image.
- The `thread` feature edits through the parameter table. A dedicated thread dialog in the feature editor is still to be done.
