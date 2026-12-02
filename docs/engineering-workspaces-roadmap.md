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
