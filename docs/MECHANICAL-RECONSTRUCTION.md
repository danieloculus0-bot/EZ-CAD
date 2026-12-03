# Mechanical reconstruction from product images

Separate native mechanical reconstruction from organic mesh inference. Default to editable B-rep components for dimensioned manufactured parts; use meshes for freeform surfaces and hybrid documents for mixed objects.

## Initial executable contract

The `mechanical_assembly_plan` operation accepts a source PNG/JPEG and a reviewed structured plan: measurement IDs with value, explicit inch/mm units, observed/inferred/assumed basis and evidence note; part definitions referencing those IDs; instance placements referencing reviewed measurements, explicit rotations and placement evidence. The initial compiler supports rectangular plates with through holes, cylinders and tubes. It emits independent native sketch/extrude/hole feature trees, separate component instances, BOM counts, source hash, dimensional evidence, bounds and interference results. Each solid must pass exact kernel volume validation. No mesh-to-solid triangle conversion. No source image persistence. Native assembly export uses the existing STEP path.

This compiler does not read annotations automatically. "Observed" is caller-reviewed evidence, not verified OCR. Current placements are fixed, not automatically inferred joints. Component quantities and dimensions remain reviewable. Initial end-to-end synthetic test covers three distinct solids, STEP reload, parametric width edit, no interference and missing-data rejection; execution is pending CI.

## Next implementation sequence

1. Dimensioned image interpretation: OCR dimension candidates with bounding boxes, unit and arrow/extension-line association; separate annotations from object contours, retain original evidence. Cross-view scale consistency and user correction. Never assume perspective pixels give exact dimensions.
2. Part separation and feature hypotheses: silhouettes, edges, axes, planes, circles, extrusions, revolutions, hole patterns, chamfers, fillets, sheet-metal bends, repeated components. Fit analytic surfaces and rank native construction candidates by reprojection residual and dimensional constraints.
3. Compile feature graphs and repeated parts into native components. Infer proposed mates, joint axes and clearances only with evidence; retain explicit uncertain alternatives and missing hidden details. Extend the existing part compiler, not the kernel.
4. Validate projected outlines from all source views, annotated dimensions, solid validity, interference, BOM and STEP round trip. Report inferred dimensions rather than inventing precision or tolerances.
5. Add a dedicated Mechanical / Organic / Hybrid generator choice with review-before-insert. Retain geometry-only, explicit-save-only and offline-first requirements.

Benchmark a synthetic dimensioned assembly plus permitted real product reference photos against independent CAD geometry. No parity claims until measured.

## Local dimension OCR candidates

`mechanical_dimensions` accepts a PNG/JPEG with the existing source field. Uses locally installed Tesseract English traineddata, discovered on PATH or configured by absolute `EZCAD_TESSERACT` executable path. No bundled binaries, new pip dependency, cloud calls or persistent source copies. Input and TSV use stdin/stdout with a 25-second timeout. Returns OCR text, pixel bounding box, minimum word confidence, source hash, normalized inches/mm/cm, fractional dimensions, diameter/radius and repeated diameter quantity candidates. Unknown units and dual-unit disagreements require review; no automatic manufacturing tolerance or feature assignment. Local Tesseract 5.5.0 test recognized all three synthetic annotations (25.4 mm, 1.5 in, 12.5 without units); 1.5 in had minimum word confidence 0 and still required review. Three local tests passed, including parser and TSV grouping. Not a real product photo, rotated label coverage, automatic OCR installation, or verified feature association. Next: dimension line/extension/leader association and projection-based part hypotheses.
