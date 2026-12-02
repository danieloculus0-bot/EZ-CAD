# Engineering workspace requirements

Owner direction: Inventor-familiar parametric CAD with original implementation, local-first operation, US customary default display units, and optional advanced tools. Do not ship speculative functionality as implemented.

## Native drawings (.EZdwg)

A versioned drawing document stores sheet size, units, projection convention, referenced native part/assembly identity and revision, view definitions, annotations, styles, title block, and explicit update state. Native drawing history is not a DWG file. Preserve geometry and annotation associations; flag broken references, never silently attach dimensions to a different edge.

Release sequence:
1. ANSI A/B/C/D/E and ISO sheet templates, portrait/landscape, third-angle default and selectable first-angle projection, base views, aligned projected views, auxiliary and isometric views, independent view scales, sheet scale, hidden-line display, placement and labels. Exact OCCT hidden-line projection, not a viewport screenshot.
2. Full/half/offset section views, cutting-plane arrows, hatch by component/material, detail views with independent scale, broken views and breakout sections. Preserve true measurement values across drawing breaks.
3. Associative linear, angular, radial, diameter, ordinate and baseline dimensions; tolerances, fits, GD&T, datums, centerlines/marks, hole and thread callouts, weld symbols, surface finish symbols, notes and revision tables. US drawing practice by default; selectable standards and precision.
4. Assembly exploded views, balloons, BOM/parts lists, linked title-block properties, multiple sheets, sheet revision and update workflow.
5. Vector PDF and DXF exchange. DWG import/export requires a separately evaluated, properly licensed implementation and real round-trip verification; do not rename DXF or SVG to DWG or claim native DWG support until verified.

Acceptance: known geometry with analytically checkable projections; view scales measured on exported sheets; section hatching and cut direction; broken and detail view dimensions; regeneration after source edits; missing source and topology-change behavior; correct third/first-angle arrangement; independent DXF/DWG reader round trip where supported. Keep the existing basic A3 SVG projection until replaced by the validated drawing workspace.

## Parameters, properties and programmable assemblies

A parameter table with persistent d0/d1/... identifiers, explicit names, units and equations; detect circular, missing and incompatible dependencies. Native model dimensions use canonical mm/degrees; presentation defaults to inches. Store equations and resolved dimensions separately. No implicit resizing when changing display units.

iProperties-like metadata: part number, description, material/density, mass, center of gravity, revision, author, custom typed properties and assembly occurrence/BOM metadata. Separate measured, calculated and user-entered values.

Later automation workspace: a visual rule editor and a restricted typed local scripting API for parameter updates, joint drives, feature suppression, component configuration, validation, property updates and export. Rules declare triggers, dependencies, bounded execution, inputs/outputs and permissions. Preview proposed changes, transactional commit/rollback, clear diagnostics, no default arbitrary shell/network access. Reuse existing local assembly motion solver and native feature history. BEAN uses the same typed API rather than GUI automation or simulated geometry.

Acceptance: parameter-driven assembly configurations, motion and interference tests, BOM/property regeneration, cycle/error handling, undo/redo, document persistence, repeatable offline execution and export. Do not claim full Inventor iLogic/iProperties compatibility.

## Release order
Complete and verify current imperial/dimensional input, feature controls, parameters and installer batch first. Next prioritize the drawing workspace. Expand assembly rules and properties after drawing foundation, sharing the same native parameter model. Avoid repeated full installer downloads for tiny changes; verified incremental updater is a separate deliverable.

### Local AI terminal

The existing `python -m ezcad.agent` interface takes versioned JSON on stdin and returns JSON on stdout, with no network or GUI required. New operations: capabilities (discover commands), parameters (inspect names/equations and evaluated values), edit_model (prepare a bounded model revision).

Example discovery request: `{"version":1,"operation":"capabilities"}`.

For edit_model, supply the native model, its expected_sha256 (canonical document SHA from inspection), and 1–32 changes. The initial commands are set_parameter (name/equation), suppress_feature (id/suppressed), and append_feature (feature). Invalid geometry, dependency cycles and stale revisions reject the entire candidate. Response includes the candidate model, new SHA, measured geometry and committed=false. The caller decides whether to save it. Existing inspect, verify, motion and export operations remain available.

The next GUI layer should be a dockable terminal using this same contract, with discoverable commands, model preview, explicit Apply, undo history and readable errors. A simple WHEN / IF / SET / MOVE / SUPPRESS rule editor can compile into these typed operations. Do not require ordinary designers to write JSON or scripts.

## One-click automatic ballooning

Two independent commands in the drawing workspace: **Auto Balloon Inspection** and **Auto Balloon BOM**. Both use editable, deterministic placement with leader routing and collision checks; preserve manual placement overrides when regenerating. No obligation to learn a separate programming system.

Inspection mode:
- Native drawing dimensions, tolerances, hole/thread callouts, GD&T feature-control frames, surface finish, weld symbols and selected manufacturing/inspection notes become candidate characteristics, with persistent characteristic IDs separate from visible balloon numbers.
- Repeated-feature quantities retain their required inspection count. Reference/basic dimensions and title/revision-block text are excluded by default or explicitly classified; basic dimensions remain associated with their applicable GD&T controls. Unclassified notes and ambiguous candidates go to review, not silent omission.
- Sequential numbering by sheet and reading order, configurable start and number style, manual add/remove/reorder, stable IDs across revisions. Preserve unchanged characteristic numbers by default; flag added/changed/deleted characteristics and never silently renumber released inspection records.
- Generate editable characteristic register: sheet, view, balloon number, source annotation ID, verbatim requirement, nominal, limits/tolerance where unambiguous, units, quantity, inspection method (user-entered), result and disposition (blank until measured). Export CSV/XLSX and ballooned vector PDF when drawing export is available. No fabricated measurements, pass results, or claim of AS9102 compliance without separate verification.
- Link to the existing EZ FAIR workflow through a documented characteristic-register schema. Imported PDF/vector and raster/OCR ballooning are separate later input adapters; preserve original source bytes and explicitly flag extraction uncertainty.

BOM mode:
- Generate parts list from actual assembly occurrence data, including active rectangular/circular pattern copies, excluding suppressed occurrences. Group by verified part identity/configuration, not filename or geometry resemblance. Resolve missing identity and conflicting part properties before consolidation.
- Assign stable item numbers, quantity, part number, description and available material/revision metadata. Balloon leaders attach to visible component occurrences in selected assembly views; identical part occurrences share BOM item number. Support one balloon per item or per occurrence, exploded views, selective views and manual overrides.
- Maintain item numbering and quantities when assembly changes. Detect orphaned leaders, occluded parts and unresolved placement; distinguish parts not visible in selected views from unballooned visible parts.
- Inspection and BOM numbering namespaces are independent, including on a shared drawing sheet. Both provide preview and an explicit completeness report before release.

Acceptance: repeated holes and feature-control frames, multi-sheet numbering, revision stability, collision/leader layout, excluded title-block content, manually corrected characteristics, patterned/suppressed assembly occurrences, identical geometry with different part identity, hidden components, BOM quantities, exported annotation/row correspondence, and no silent omissions. Implement when associative drawing annotation and view infrastructure is available; this section is a requirement, not a claim of completed functionality.
