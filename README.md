# EZ-CAD 0.2.0

Free, open-source, local-first parametric CAD. Original graphite/lime BEAN-style ribbon, Inventor-style mouse navigation and exact Open CASCADE boundary representation through CadQuery. MIT source; dependencies retain their own licenses. No Autodesk code, accounts, CAM, PDM, Vault or simulation.

## Start

Clone the repository, install 64-bit Python 3.12, and double-click START-WINDOWS.bat. Linux: sh start-linux.sh. First launch installs pinned CadQuery dependencies; subsequent launches can work offline. Keep the console open while modeling. Manual: install requirements.txt in a venv, then python -m ezcad. The server listens only on 127.0.0.1:8765. Use --port 8766 if needed.

## Workflow

- Create a rectangle, circle, ellipse, rounded slot or closed polyline on XY, XZ or YZ with an optional plane offset. Click to sketch or enter exact dimensions; finish the sketch.
- Select a sketch, then Extrude, Revolve, Sweep or Loft; choose Join or Cut.
- Sweep uses an ordered list of local XYZ path coordinates in mm. The first point must be [0,0,0]; the first segment follows the sketch normal. The path origin is the rectangle/circle center or polygon sketch origin. Example: [[0,0,0],[0,0,40],[40,0,40]]. Miter and round corner transitions are available; the resulting solid is rebuilt by OCCT, not mesh deformation.
- Fillet/chamfer by direction-based edge selectors; shell top or bottom. Double-click tree features to edit, suppress or delete; invalid regeneration keeps the last valid model.
- Wheel zoom, middle mouse pan, Shift+middle orbit, double middle fit. Hold F2/F3/F4 while left dragging for pan/zoom/orbit. Ctrl+S saves; Ctrl+Z undoes; Ctrl+Shift+Z redoes.
- Save/open native .ezcad JSON; export STEP, STL, selected-sketch DXF or projected SVG. Geometry properties are calculated by the CAD kernel.

- Use **3D Path** to create a named polyline or interpolating spline in local XYZ coordinates. In Sweep, select that named path; edits regenerate dependent sweeps. First segment must follow the profile normal. The path coordinates are relative to the profile, not absolute world coordinates.
- Create at least two sketches on different offsets; use **Loft** to choose ordered sections, smooth or ruled surfaces, and join or cut.

## Current scope

Initial functional prototype, not Inventor parity. Numeric sketch dimensions, not full geometric constraints. Sweep accepts inline paths or a reusable 3D Path feature, with polyline or smooth spline interpolation. Paths are numerical, not drawn graphically. Loft accepts two or three ordered sketch references in the interface (up to 12 in the kernel). No full assemblies, sheet metal, patterns, STEP import, face-based sketches or associative dimensioned drawing sheets. The viewport renders tessellated geometry; the kernel and STEP exports retain exact solids.

## Verification

Run python -m unittest discover -s tests -v. Linux and Windows CI is configured; check Actions for results. Local geometry tests (21/21) passed, including analytic extrusion, cut, revolve, shell, sweep volume and invalid paths, and STEP round-trip. Exact remote checkout and Windows behavior require separate CI verification.
