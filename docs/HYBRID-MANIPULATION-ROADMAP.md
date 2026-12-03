# Mesh manipulation parity plan

Reference: OrcaSlicer Prepare tools, Cutting Tool and Mesh Boolean documentation. Independent implementation; no slicer code copied.

- Cut / Connect: existing planar cut; plug and socket, loose dowels, round/triangle/square/hexagon profiles, axial rotation, integral plug taper (implemented experimental); next snap-fit, dovetail, per-connector placement and editing, arbitrary plane orientation, cut-face alignment and keep-as-parts versus independent bodies.
- Transform: translate, rotate, uniform/nonuniform scale, mirror, lay on face, alignment, per-body transforms that retain edit replay.
- Modify: mesh union, subtract, intersect, selected region cut/extrude, split and separate, repair winding and holes, protected smoothing, measured reduction and refinement; texture-preserving GLB topology operations.
- Emboss: raised/recessed impressions using existing positioned STL tool bodies (implemented experimental). Retain source snapshots and optional tool suppression. Native solid tools, sketch/profile, text/SVG and surface projection remain future work; no separate generic primitive toolbar. Negative modifiers are real geometry, not slicer process settings.
- Verification: stable IDs, exact source retention, explicit save only, volatile undo, fit/clearance tests, material and topology checks. Experimental controls only when executable. Native CAD remains the primary December 4 beta gate.

## December 4 beta stabilization directive
After the bounded Emboss slice, suspend feature expansion in the hybrid lane until the beta is shipped. Prioritize green exact-head CI, integration conflicts, source retention, explicit save/reopen, usable native modeling and verified Windows bootstrap installation. Disable any broken experimental controls without removing compatible document replay. No snap-fit/dovetail or advanced mesh work may delay release. Coordinate with independent verifier; no direct main commits or premature merge.
