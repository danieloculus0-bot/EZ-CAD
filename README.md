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
