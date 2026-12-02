# EZ-CAD Model Generator roadmap

Owner requirements, 2026-12-01. Dedicated generator development. Target: Tripo3D-class visual and reconstruction quality, with substantially stronger engineering editability. Match quality by evidence, not by copying a proprietary service or claiming comparable quality without tests.

## Execution rules
Advance the highest-priority unfinished dependency-ready milestone in a coherent vertical slice each run. Reuse existing generation, hybrid, contour fitting, multiview and inference modules. Coordinate shared UI/kernel changes with the general CAD track; preserve branch protections and rolling merge limits. Use existing free resources only. No paid API calls or uploading private sources. No automatic saves, hidden source archives, telemetry or persisted prompt/generation history. Session undo/redo and temporary isolated processing are allowed; clean intermediates on completion/failure/cancellation. Persist project contents only through explicit Save, Save As or export. Preserve original source bytes and appearance. No arbitrary subject filtering of legitimate modeling inputs. Default UI dimensions to inches; keep kernel coordinates in millimeters. No placeholder commands, simulated inference presented as real output, or unsupported parity claims.

## Overnight target
Complete as many of G1-G6 as actual testing permits by morning. Prioritize a usable full intake-assess-generate-edit-save slice over many disconnected features. Morning is an aspiration, not a release guarantee.

| ID | Deliverable | Acceptance gate | Baseline status |
|---|---|---|---|
| G1 | Unified intake and assessment | Accept single image, multiple images, video, PDF, text or existing model. Assessment-only does not generate. Review thumbnails, sampled video frames, quality metrics (blur, exposure, duplicates, overlap, registration), remove/select views, control sampling range/count, flag coverage uncertainty, suggest appropriate reconstruction path. Do not infer unseen camera angles without evidence. | Partial multiview inspection |
| G2 | Conversational generation | Prompt plus optional media, dimensions, selected geometry and constraints. Local LLM adapter produces validated typed operation plan, previews assumptions and requests missing measurements only as needed. Structured deterministic workflow remains available without LLM. Prompt-based changes apply to active model or selected region. No arbitrary generated code execution. | Planned |
| G3 | Real generation | Native contour/PDF solid generation; actual image and multiview/video inference when runtimes and weights installed; quality presets, progress, cancel, orientation/scale and preview. Clearly distinguish exact geometry, estimated reconstruction and reference-only planes. | Partial, real inference unverified |
| G4 | Hybrid CAD editing | Insert generated mesh into current .ezcad document; multiple independent bodies, native sketch/extrusion/hole edits, join/cut/intersect, preserve source and unrelated bodies. Test generated body plus two editable solid features, Boolean and re-edit. Failed operation retains prior model. | Partial |
| G5 | Direct mesh editing | Select vertices, edges, faces, regions; transform, extrude, cut, split, fill holes, repair normals, reduce/remesh and feature-preserving smoothing. Validate geometry and keep in-memory undo. Begin with selection/transform/repair. | Planned |
| G6 | Explicit native save/open | Versioned .ezcad round trip of mixed bodies, units, material/texture data, stable IDs and editable feature graph; include references only by explicit choice. No persistent prompt history or auto-recovery. Verify no project/history writes outside explicit Save/export, except scoped ephemeral processing. Reopen then edit both generated region and native feature. | Partial |
| G7 | Native conversion | Fit planes, cylinders, analytic surfaces or bounded faceted B-rep; quantify surface deviation; stitch and validate closed solids; distinguish fitted/faceted/parametric outputs. Native face/feature edits and further solid additions after conversion. STEP only for valid CAD geometry. | Planned |
| G8 | Tripo3D-class quality | High-detail geometry, clean topology, coherent textures, multi-view consistency, adjustable resolution and mesh budgets, segmented parts and editable materials. Benchmark real outputs under comparable input and compute conditions; see protocol below. | Not measured |
| G9 | Release | Windows/Linux tests, browser workflow, offline operation with installed runtime and weights, valid STL/OBJ/GLB and eligible STEP, verified release receipts. | Planned |

## UI
Single Model Generation panel: prompt, optional sources, Assess, view/frame review, recommended method, scale, quality, Generate, preview, Insert into CAD. Assess and Generate are independent actions. Allow text-only modeling. Prompt against active document or selected geometry, preview proposed changes and apply/cancel. No automatically persisted prompt history. Quality options Fast, High, Maximum with actual engine settings and resource estimates. Preserve the existing graphite/lime design.

## Competitive benchmark: Tripo3D
Tripo advertises high-detail models, clean quad/triangle topology, multi-view input, text/image generation, part segmentation, retopology and PBR texturing up to 8K. Use those as target capabilities, not claims about EZ-CAD today.
References:
- https://www.tripo3d.ai/help/getting-started/what-features-does-tripo-have
- https://www.tripo3d.ai/product-doc/model-generation/multi-view-to-3d
- https://www.tripo3d.ai/product-doc/model-generation/image-to-3d
- https://www.tripo3d.ai/product-doc/model-generation/text-to-3d
- https://developers.tripo3d.ai/en/models/texture

Evaluate maintained local/open-weight candidates, actual licenses, Windows/Linux compatibility, VRAM, CPU fallback, quality and inference cost. Improve current pipeline rather than requiring Tripo cloud API. Use local model downloads only where authorized and appropriately licensed; do not use subscription credits. Compare against openly licensed synthetic/public fixtures with known geometry: bracket, curved housing, gear-like detail, thin features, organic figurine, textured object, multi-angle sequence. Fix input views, scale, quality preset and seeds where supported. Record source/model/output hashes, actual model/version and hardware, wall time, peak memory, face count, connected components, manifoldness, dimensional error, bidirectional sampled surface distance, silhouette agreement on held-out views, material/texture consistency, and successful edit/save/reopen. Report unseen geometry uncertainty; texture quality does not substitute for geometry fidelity. Actual Tripo comparison requires legally available matched output; if unavailable report absolute metrics only, no comparative claim. Include high-resolution texture/UV/PBR and mesh-budget controls as supported by chosen engines; do not claim 8K or quad quality merely from resizing or triangulation.

## Acceptance demonstration
Upload a set of photos or a video; assess independently; select useful views; generate an actual model; calibrate size; insert; edit a generated region; add an editable mounting plate and hole; perform a Boolean; explicitly save .ezcad; reopen; change plate dimension and generated region; export valid result. Test unchanged original source and absence of hidden persistent usage history.

## Evidence ledger
Each iteration records milestone ID, status (planned/partial/implemented/verified/blocked), actual code commit, tests and exact CI run, real inference receipt if applicable, measured limitations and next dependency. Do not count mock tests as actual inference or queued CI as pass.

- G1 partial, 2026-12-02: `7359c2c` adds bounded ORB/RANSAC tentative feature links and disconnected groups; `1649a04` adds synthetic regression; `4a33dd7` surfaces counts in the view review. Local isolated function test on OpenCV 4.13.0: translated textured pair 129/130 inliers, 2 isolated views, 3 components across 4 images. Not camera registration, physical overlap, inference or full-suite CI evidence. Exact-head CI pending. Next: selectable video time range and sparse registration evidence; validate real captures.
