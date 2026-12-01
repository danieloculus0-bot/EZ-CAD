# EZ-CAD 0.3.0

Free, open-source, local-first parametric CAD. Original graphite/lime BEAN-style ribbon, Inventor-style mouse navigation and exact Open CASCADE boundary representation through CadQuery. MIT source; dependencies retain their own licenses. No Autodesk code, accounts, CAM, PDM, Vault or simulation.

## Start

Clone the repository, install 64-bit Python 3.12, and double-click START-WINDOWS.bat. Linux: sh start-linux.sh. First launch installs pinned CadQuery dependencies; subsequent launches can work offline. Keep the console open while modeling. Manual: install requirements.txt in a venv, then python -m ezcad. The server listens only on 127.0.0.1:8765. Use --port 8766 if needed.

## Workflow

The task-oriented ribbon defaults to **3D Model**. Start with **Start 2D Sketch**, choose a plane, draw a closed profile, and click **Finish Sketch**. The ribbon switches automatically between Sketch and 3D Model. **Extrude** creates your first solid. The **Modify** tab groups drilling, fillets, chamfers, hollowing and patterns; **Sheet Metal**, **Assembly & Motion**, and **Drawings & Export** contain the corresponding workflows. **All Tools** retains direct access to the entire command set. The ribbon retains standard CAD command names, with enlarged engineering illustrations that highlight the affected geometry. Search matches CAD terms and descriptive synonyms. Hover or focus a tool to see its purpose and any missing prerequisites. The guidance strip suggests a next action from the current document state. Help explains navigation and editing. 


- Create a rectangle, circle, ellipse, rounded slot or closed polyline on XY, XZ or YZ with an optional plane offset. Click to sketch or enter exact dimensions; finish the sketch.
- Select a sketch, then Extrude, Revolve, Sweep or Loft; choose Join or Cut.
- Sweep uses an ordered list of local XYZ path coordinates in mm. The first point must be [0,0,0]; the first segment follows the sketch normal. The path origin is the rectangle/circle center or polygon sketch origin. Example: [[0,0,0],[0,0,40],[40,0,40]]. Miter and round corner transitions are available; the resulting solid is rebuilt by OCCT, not mesh deformation.
- Fillet/chamfer by direction-based edge selectors; shell top or bottom. Double-click tree features to edit, suppress or delete; invalid regeneration keeps the last valid model.
- Wheel zoom, middle mouse pan, Shift+middle orbit, double middle fit. Hold F2/F3/F4 while left dragging for pan/zoom/orbit. Ctrl+S saves; Ctrl+Z undoes; Ctrl+Shift+Z redoes.
- Save/open native .ezcad JSON; export STEP, STL, selected-sketch DXF or projected SVG. Geometry properties are calculated by the CAD kernel.

- Use **3D Path** to create a named polyline or interpolating spline in local XYZ coordinates. In Sweep, select that named path; edits regenerate dependent sweeps. First segment must follow the profile normal. The path coordinates are relative to the profile, not absolute world coordinates.
- Create at least two sketches on different offsets; use **Loft** to choose ordered sections, smooth or ruled surfaces, and join or cut.

## Extended tools

- Hole: drilled, counterbore, countersink, tapped nominal drill (thread dimensions retained, no helical geometry).
- Linear and circular feature patterns and mirror repeat the source's join or cut tool.
- Visible edge selection for fillet/chamfer and face selection for shell. Geometry references reject ambiguous or changed selections rather than silently choosing a different edge.
- Closed polyline sketch constraint solver: fixed vertex, horizontal, vertical, length, parallel, perpendicular, equal. Edit JSON constraints in sketch properties; vertex indices start at 0. The current sketch preview displays original points, not solver results.
- 3D Path: numerical XYZ or graphical XZ-plane drawing, selectable as a sweep source.
- Sheet metal: single exact 90° flange, tangent-length dimensions, inside radius, thickness and K factor. Flat DXF for one unmodified flange.
- Insert native part documents in a new empty document and place by XYZ translation/rotation. Parent-child revolute and slider joints, rigid placement, coupling, sampled interference checks and motion playback are supported. General closed-loop assembly mates remain incomplete.
- A3 drawing SVG with top/front/right/isometric projections and overall dimensions. Reference drawing, not a full associative drafting system. No manual dimension placement or PDF yet.

## Verification and remaining scope

Run `python -m unittest discover -s tests -v`. The locally exercised geometry/API suite totals 49 tests. Local browser regression covers sketch sessions, workshop features, motion, gear generation and the task-oriented ribbon. See docs/BEAN-CAD.md for mechanism capabilities and scope. Remote CI must verify the exact checkout and Windows. Still incomplete: general sketch constraint UI, stable topological naming after geometry changes, physical threads, face-based sketch planes, arbitrary sheet metal bends/unfolding, assembly mates and interference, associative engineering drawings, STEP import and PDF export.

## Model Generation and Auto Sketch

The Model Generation ribbon contains **Auto Sketch**, **PDF to CAD**, and **Image to Mesh**. Auto Sketch is also available from the Sketch tab.

- Auto Sketch: load PNG/JPEG, select XY/XZ/YZ and offset, calibrate the full image width in mm, choose foreground polarity or transparency, and detect contours. Select one connected profile including its inner loops; review the source image beneath the editable line geometry. Drag outer or inner vertices, Finish Sketch, then Extrude. Disconnected profiles are selectable individually. Curves are approximated by line segments at the selected simplification tolerance, not inferred as exact CAD arcs. Embedded original image bytes are retained for images up to 1 MB; larger images are available during the current session only. Source images are never replaced by the trace mask.
- PDF to CAD: read vector rectangular, circular and closed polyline outlines, show numbered candidates, select an outer contour and optional cutouts, specify outer width and extrusion thickness, generate native sketches and solids. This is a calibrated, single-profile extrusion workflow, not arbitrary multi-view GD&T interpretation. Raster-only pages are not automatically reconstructed in this release.
- Image to Mesh: export a GLB textured reference plane containing the original PNG/JPEG bytes unchanged. This preserves the photograph, not full 3D anatomy. Neural reconstruction is explicitly optional and estimates hidden geometry; it cannot guarantee exact likeness. The local TripoSR adapter requires a separately installed compatible runtime, cached dependencies and weights: environment variables EZCAD_TRIPOSR_ROOT, EZCAD_TRIPOSR_PYTHON, and EZCAD_TRIPOSR_WEIGHTS. It makes no remote inference calls and does not request background removal. Neural reconstruction has not been exercised with real weights in this release. GLB export is separate from native parametric CAD.
- The local Python generation API is `ezcad.generation.execute(request)`; operations include status, auto_sketch, pdf_inspect, pdf_model, photo_reference and photo_mesh. Inputs are bounded base64 source bytes; results include source hashes. Do not commit source photographs or proprietary drawings to the repository.

Verification: 55 local unit tests passed, including native contour extrusion, PDF cutout volume, exact embedded photo bytes and rejection of implicit estimated reconstruction. The local browser Auto Sketch workflow passed through the actual Python kernel using the test bridge. Exact GitHub checkout and Windows CI are separate verification gates.
