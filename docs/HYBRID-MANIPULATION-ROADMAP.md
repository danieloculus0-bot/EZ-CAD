# Mesh manipulation parity plan

Reference: OrcaSlicer Prepare tools, Cutting Tool and Mesh Boolean documentation. Independent implementation; no slicer code copied.

- Cut / Connect: existing planar cut; plug and socket, loose dowels, round/triangle/square/hexagon profiles, axial rotation, integral plug taper (implemented experimental); next snap-fit, dovetail, per-connector placement and editing, arbitrary plane orientation, cut-face alignment and keep-as-parts versus independent bodies.
- Transform: translate, rotate, uniform/nonuniform scale, mirror, lay on face, alignment, per-body transforms that retain edit replay.
- Modify: mesh union, subtract, intersect, selected region cut/extrude, split and separate, repair winding and holes, protected smoothing, measured reduction and refinement; texture-preserving GLB topology operations.
- Emboss: user-facing name for positive/negative geometry impression (raised or recessed), including the existing negative/mold concept. Retain any legacy serialization keys. Support existing body or sketch/profile, text/SVG and depth/offset; no separate generic primitive toolbar. Negative modifiers are real geometry, not slicer process settings.
- Verification: stable IDs, exact source retention, explicit save only, volatile undo, fit/clearance tests, material and topology checks. Experimental controls only when executable. Native CAD remains the primary December 4 beta gate.
