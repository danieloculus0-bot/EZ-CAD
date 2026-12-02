<div align="center">
<img src="assets/ezcad.svg" width="96" alt="EZ-CAD launcher">

# EZ-CAD

**Mechanical design. Without the overhead.**

Open-source, local-first parametric CAD by BEAN Engineering.

[![DOWNLOAD EZ-CAD FOR WINDOWS](https://img.shields.io/badge/DOWNLOAD-EZ--CAD%20FOR%20WINDOWS%20x64-bcf36b?style=for-the-badge&logo=windows&logoColor=black)](https://github.com/danieloculus0-bot/EZ-CAD/releases)

[Windows downloads and releases](https://github.com/danieloculus0-bot/EZ-CAD/releases) · [Build status](https://github.com/danieloculus0-bot/EZ-CAD/actions/workflows/windows-installer.yml) · [Browser preview](https://danieloculus0-bot.github.io/EZ-CAD/)

![License](https://img.shields.io/badge/license-MIT-bcf36b?style=flat-square) ![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-27343c?style=flat-square) ![Geometry](https://img.shields.io/badge/geometry-Open%20CASCADE-27343c?style=flat-square)

</div>

## Download EZ-CAD for Windows (64-bit)

**[Get the Windows installer from GitHub Releases](https://github.com/danieloculus0-bot/EZ-CAD/releases)**

Choose **EZ-CAD-Setup-x64.exe** under the latest published Windows preview's Assets. The executable bundles the CAD runtime, launcher, Start menu shortcut and uninstaller. No separate Python installation is needed. A SHA-256 checksum accompanies each published installer. Builds are published only after the bundled runtime tests, installation, installed geometry smoke test and uninstallation pass. Until a release completes, see [Windows installer build status](https://github.com/danieloculus0-bot/EZ-CAD/actions/workflows/windows-installer.yml). The installer is unsigned; optional neural model runtimes and weights are separate.

## Design in your browser. Build locally.

The GitHub Pages preview uses the actual EZ-CAD interface with a reduced client-side mesh engine. Try the editable plate and circular bore, create a convex profile, extrude, edit features and export STL. The browser preview is not the exact desktop B-rep kernel; desktop-only commands are identified in the ribbon. Publication depends on successful Pages deployment.

### Windows installer

A native launcher and Inno Setup packaging workflow build a self-contained x64 Windows installer with Python, CAD dependencies, Start menu shortcut, optional desktop shortcut, and uninstaller. No separate Python installation is intended for the packaged app. Successful main-branch builds publish the standalone executable and checksum in GitHub Releases. Development builds remain in Actions artifacts. The installer is not code-signed. Neural image reconstruction weights remain separate.

Free, open-source, local-first parametric CAD. Original graphite/lime BEAN-style ribbon, Inventor-style mouse navigation and exact Open CASCADE boundary representation through CadQuery. MIT source; dependencies retain their own licenses. No Autodesk code or accounts. Optional manufacturing workspaces are separated from core CAD commands. No PDM or Vault.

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

- Auto Sketch: load PNG/JPEG, select XY/XZ/YZ and offset, calibrate the full image width in mm, choose foreground polarity or transparency, and detect contours. Select one connected profile including its inner loops; review the source image beneath the editable line geometry. Drag outer or inner vertices, Finish Sketch, then Extrude. Disconnected profiles are selectable individually. Automatic curve fitting recognizes circles and ellipses, attempts arcs and B-splines, and preserves simplified straight segments and sharp corners. Native curve fits are checked against sampled source contours within the chosen pixel tolerance; unsuccessful fits retain polylines. Anchor edits invalidate the affected curve fit. The fit tolerance is not a dimensional accuracy certification. Embedded original image bytes are retained for images up to 1 MB; larger images are available during the current session only. Source images are never replaced by the trace mask.
- PDF to CAD: read vector rectangular, circular and closed polyline outlines, show numbered candidates, select an outer contour and optional cutouts, specify outer width and extrusion thickness, generate native sketches and solids. This is a calibrated, single-profile extrusion workflow, not arbitrary multi-view GD&T interpretation. Raster-only pages are not automatically reconstructed in this release.
- Image to Mesh: export a GLB textured reference plane containing the original PNG/JPEG bytes unchanged. This preserves the photograph, not full 3D anatomy. Neural reconstruction is explicitly optional and estimates hidden geometry; it cannot guarantee exact likeness. The local TripoSR adapter requires a separately installed compatible runtime, cached dependencies and weights: environment variables EZCAD_TRIPOSR_ROOT, EZCAD_TRIPOSR_PYTHON, and EZCAD_TRIPOSR_WEIGHTS. It makes no remote inference calls and does not request background removal. Neural reconstruction has not been exercised with real weights in this release. GLB export is separate from native parametric CAD.
- The local Python generation API is `ezcad.generation.execute(request)`; operations include status, auto_sketch, pdf_inspect, pdf_model, photo_reference and photo_mesh. Inputs are bounded base64 source bytes; results include source hashes. Do not commit source photographs or proprietary drawings to the repository.

Verification: 55 local unit tests passed, including native contour extrusion, PDF cutout volume, exact embedded photo bytes and rejection of implicit estimated reconstruction. The local browser Auto Sketch workflow passed through the actual Python kernel using the test bridge. Exact GitHub checkout and Windows CI are separate verification gates.

## Auto Sketch curve fitting

Automatic smoothing is enabled by default. Circle and ellipse tests produce native CAD edges; rounded and organic outlines can produce B-splines. Sharp corners and inner contours are retained. The fitter checks sampled contour deviation, and a fallback remains editable line geometry if fitting fails. See `ezcad/contour_fit.py`.

### Insert Image (manual tracing)

On the Sketch or Model Generation ribbon choose **Insert Image**. Select a PNG or JPEG, plane, offset, width in mm and opacity. Insert it before starting geometry or into an active sketch. The image stays centered on the sketch origin and retains its aspect ratio; it does not become solid geometry. Draw with the normal sketch tools or select **Auto Sketch**, which reuses the inserted source and width without another file selection. Edit Image and Remove Image are available in sketch properties. The original bytes are embedded for images up to approximately 1 MB; larger references are session-only. The browser preview supports manual image placement in a secure context; neural generation and automatic contour detection still require the desktop kernel. Local browser-bridge regression passed for placement, manual sketch transition, original byte persistence and source reuse. Exact remote Windows/browser verification is pending.

## Hybrid mesh modeling

Import GLB or STL through Model Generation > Import Mesh, or use Insert Mesh Body after the local TripoSR adapter produces a GLB. The original mesh bytes are embedded in the editable document. Set the longest physical dimension, orientation, and translation in Mesh Body properties. GLB Y-up is converted to CAD Z-up; placement defaults to centered XY and grounded Z. Limits: one active mesh body, 8 MB source, 250,000 triangles. Native sketch and solid features remain independently editable.

**Add Base** makes a circular or rectangular sketch and extrusion at the bottom of the mesh, with configurable dimensions and overlap. **Combine Mesh** offers Union or Subtract CAD solid from mesh; separate-body mode does not pretend overlapping bodies are fused. The preferred Boolean engine is Manifold3D, with a bounded OCCT faceted fallback for single-shell meshes of at most 2,000 triangles. A union must produce one connected positive-volume watertight body. No Blender or STEP conversion is required as a user workflow.

GLB separate-body exports retain the source scene/materials; vertex colors are supported in the viewport. Combined mesh exports are geometry-only. STL/OBJ require a combined result when both mesh and CAD solids exist. Export Original Mesh retains the exact imported bytes. STEP export is deliberately unavailable for hybrid geometry. Native solids can still export normal STEP when the mesh is suppressed.

Local verification: editable base, positive-volume connected union, subtraction, separate GLB bodies, reopened watertight STL, and source integrity passed using the OCCT fallback. Vertex-color preview and GLB round-trip also passed. Manifold3D, the real neural weights, and remote Windows/UI execution remain unverified. The public static browser demo does not run mesh Booleans or neural inference.

## Sheet Metal

Create a dedicated part using **Face**, then append **Flange** features. Up to twelve straight full-width bends support signed angles from 1 to 165 degrees, inside radii, thickness and per-bend K-factor. Panel lengths are tangent-to-edge dimensions. **Tab**, **Slot**, **Hole**, and **Cut** create editable panel features; rectangular Cut provides the rectangular mating opening for a tab. **Unfold** displays the developed blank and **Refold** restores the formed view without changing feature history. **Flat Pattern** provides dimensions, blank area and a bend table, including bend allowance and developed centerline positions.

Development uses BA = abs(angle in radians) × (inside radius + K × thickness). Tabs and cutouts are transferred to their corresponding planar regions. Cut-only DXF is the default and exports native lines, circles and arcs, with no bend lines. A separate DXF option includes BEND_UP and BEND_DOWN layers. Legacy single-bend models retain their previous export and now support unfolded viewing. New native sheet metal documents are dedicated to sheet-specific features.

Verified locally: five unit tests cover exact folded volume, developed length and area, opposite-direction bends, bend edits, tab/slot cutout preservation, native DXF entities and rejection of invalid tabs/cuts. Limitations: straight serial full-width bends only; rectangular base, no arbitrary imported-solid unfolding, partial edge flanges, bend relief, hems, corner treatment or associative mating-part tab/slot creation yet. No springback or tooling simulation. Browser demo does not execute the native sheet kernel; remote UI and Windows verification pending.

### Real TripoSR inference acceptance

The optional engine setup is in `tools/setup_triposr.py`. It uses a separate Python 3.11 environment, pinned upstream source, the official checkpoint with a verified published SHA-256, and a cached DINO tokenizer configuration. Installation requires Internet access, Git and native build tools; after successful setup EZ-CAD discovers the default engine registration automatically. CPU or CUDA inference runs offline with no paid API. The original image bytes are retained and automatic background removal is disabled.

The [real inference acceptance workflow](https://github.com/danieloculus0-bot/EZ-CAD/actions/workflows/triposr-acceptance.yml) provisions the runtime, reconstructs the pinned upstream chair example with actual weights, validates finite 3D geometry, reports mesh topology and source/output hashes, and publishes GLB/STL and a receipt. It fails if the inferred mesh exceeds native import limits or is not a closed positive volume. The separate mock/component tests are not evidence of real neural inference. A successful acceptance result has not yet been observed. STL output uses reconstructed coordinates, not calibrated physical dimensions; set physical size in Mesh Body before fabrication.

### Multi-View Reconstruction (photo sets and video)

The Model Generation ribbon now includes a separate **Multi-View Reconstruction** workflow. Supply 8–48 overlapping PNG/JPEG images (48 MB combined, 10 MB each), or a local MP4/MOV/AVI/MKV/WebM video (64 MB, at most three minutes). Inspect Views samples 8–48 uniformly spaced candidate frames with OpenCV, removes exact duplicate decoded frames, and reports timestamps, sharpness and hashes. The original files are not changed. This inspection is independent of the optional reconstruction engine.

For reconstruction, install a CUDA-enabled COLMAP executable on the local system, available on PATH or specified by EZCAD_COLMAP. The adapter performs feature detection, exhaustive matching, sparse camera registration, image undistortion, dense stereo, fusion and Poisson surface meshing. At least six and at least 60% of the accepted views must register in one model. The output GLB is validated for finite, nondegenerate triangle geometry, with camera coverage, topology, source hashes and artifact checksum in a downloadable receipt. Native mesh insertion is available within the existing 8 MB/250,000 triangle import limits; larger supported results can export GLB up to 32 MB. Scale and orientation need user calibration. No paid API is called.

For a person, keep the subject still in one pose and move the camera around them. The reconstruction assumes a static scene; ordinary motion, occlusion, changing reflections, plain clothing and moving backgrounds can reduce quality. The first implementation reconstructs the shared scene, not a segmented/rigged human body. It does not retouch a face or body, but surface estimation cannot guarantee identical likeness or recover unseen features exactly. No generative identity replacement is performed. Vertex colors/textures and watertightness depend on actual reconstruction output; no promise of a printable mesh until validated.

Local component verification: video extraction returned 12 distinct sampled frames with matching PNG digests and an unchanged original-video digest; invalid sample count rejected. Full CUDA-enabled COLMAP execution, photo-set regression on exact remote checkout, and browser/Windows integration remain unverified. The static GitHub Pages demo does not execute photogrammetry.

## SpaceMouse navigation (development)

Open **SpaceMouse** in the desktop workspace header, enable native input, close the settings panel and focus the viewport. The Windows package includes HIDAPI; no vendor SDK redistribution or device writes are required. The initial allowlist covers selected SpaceNavigator, SpacePilot, SpaceExplorer, SpaceMouse Pro, Compact, Wireless and Enterprise VID/PID layouts. Other receivers, Bluetooth variants and device-specific buttons are not assumed supported. The first supported multi-axis HID interface is selected. Adjust pan, zoom and rotation speed, dead zone, range, six axis inversions and horizon lock; use Zero center with the cap released. Button 1/2 mappings are optional and initially disabled. Sketch mode only pans/zooms. Input expires on loss of focus, disconnect or stale reports, and idle readers close automatically. Settings are session-only. If the vendor driver prevents direct access or generates duplicate commands, leave button mappings disabled and inspect its per-application settings. The hosted demo has no native HID endpoint. Physical device testing and official 3DxWare certification remain outstanding.

## Integrated EZ FAIR and EZ CAM

Both manufacturing modules share the EZ-CAD ribbon and theme. The installer includes the original MIT-licensed EZ FAIR Excel template writer and neutral form, plus the EZ CAM facing planner and sampled stock preview. EZ FAIR supports manually entered, reviewed requirements and private XLSX templates; measurements are blank. Full existing PDF extraction and balloon generation are available through an optional installed EZ FAIR Python environment (`EZCAD_FAIR_PYTHON`, absolute path to its interpreter); PyMuPDF and Tesseract are not bundled. Native associative drawing ballooning remains under development. EZ CAM uses the current exact native single solid, stock and tool settings, preview playback and review-only JSON export. No machine-ready controller output. See docs/manufacturing-workspaces.md.
