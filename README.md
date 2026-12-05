<div align="center">
<img src="assets/ezcad.svg" width="96" alt="EZ-CAD launcher">

# EZ-CAD

**Mechanical design. Without the overhead.**

Open-source, local-first mechanical CAD, reconstruction and manufacturing tools by BEAN Engineering.

Design editable solids, assemble mechanisms, create production drawings, inspect parts and reconstruct geometry from reference images in one consistent desktop workspace.

[![DOWNLOAD EZ-CAD FOR WINDOWS](https://img.shields.io/badge/DOWNLOAD-EZ--CAD%20FOR%20WINDOWS%20x64-bcf36b?style=for-the-badge&logo=windows&logoColor=black)](https://github.com/danieloculus0-bot/EZ-CAD/releases)

[Windows downloads](https://github.com/danieloculus0-bot/EZ-CAD/releases) · [Build status](https://github.com/danieloculus0-bot/EZ-CAD/actions) · [Browser preview](https://danieloculus0-bot.github.io/EZ-CAD/)

![License](https://img.shields.io/badge/license-MIT-bcf36b?style=flat-square) ![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-27343c?style=flat-square)

</div>

## Download for Windows (64-bit)

Choose a published release in [GitHub Releases](https://github.com/danieloculus0-bot/EZ-CAD/releases).

- **EZ-CAD-Bootstrap.exe:** the standalone, user-controlled installation and update program, available in releases that include bootstrap assets. It verifies package digests, stages a complete installation, checks its health, and retains the previous version for rollback.
- **EZ-CAD-Setup-x64.exe:** the full offline CAD installer. Includes the launcher, bundled Python, CAD dependencies, shortcuts and uninstaller.
- Both executables are unsigned. SHA-256 receipts verify asset integrity, not publisher identity. Optional AI engines and weights are separate downloads.
- For the BETA, use the full offline installer from a qualified `windows-beta-*` release. Development previews are not approved beta releases. The integrated beta is still undergoing qualification; see the [consolidation record](https://github.com/danieloculus0-bot/EZ-CAD/pull/51) and [current Windows build status](https://github.com/danieloculus0-bot/EZ-CAD/actions/workflows/windows-installer.yml). A source commit is not a published installer.

The [hosted bootstrap development preview](https://github.com/danieloculus0-bot/EZ-CAD/releases/tag/bootstrap-preview-feb685672466) passed a fresh public HTTPS installation on Windows. The two-release hosted incremental update remains a separate future-release acceptance gate, not a BETA blocker.

## Design locally

EZ-CAD uses exact Open CASCADE boundary representation through CadQuery. The desktop application serves its own browser-based interface on loopback; it does not require a cloud CAD account. Dimensions default to inches; the native geometry kernel stores millimetres.

Start a 2D sketch, enter dimensions or draw a profile, finish the sketch, then extrude or revolve. Edit the feature history and regenerate geometry. Save explicitly to preserve a project. Export native STEP or suitable manufacturing/mesh formats.

| Workspace | Capabilities in the integrated beta candidate |
| --- | --- |
| Parametric CAD | Sketches, constraints, formulas, extrude, revolve, sweep, loft, holes, fillets, chamfers, shell, patterns, mirror, native solid scaling, feature history, STEP/STL/3MF and sketch DXF |
| Sheet metal | Face, serial full-width flanges, tabs, slots, cuts, bend allowance, flat-pattern DXF |
| Assemblies and motion | Component placement, revolute/slider joints, coupling, motion analysis, gears |
| Drawings | Orthographic/isometric views, dimension placement and snapping, tolerances, GD&T, BOM balloons, section/detail/break tools, vector/PDF drawing workflows |
| EZ FAIR | Integrated inspection reporting, including the native drawing-to-FAI workflow |
| EZ CAM (early) | Local facing setup and toolpath preview; not full production CAM |
| EZ FEA (early) | Local rectangular cantilever beam calculation with deflection, bending stress and reaction; STEP snapshot and optional external Gmsh/CalculiX solver handoff |
| Model generation | Auto Sketch, vector PDF-to-CAD, local single-image neural reconstruction, multi-view assessment and reconstruction, reviewed engineering-dimension inference and native assembly planning |
| Hybrid geometry (experimental) | Imported meshes, native CAD additions, independent body targeting, mesh editing and Boolean operations |

The desktop uses a shared compact ribbon, document tabs, model/workflow browser, properties and status areas across modeling, drawings and integrated workbenches. Exact installed-build UI qualification is still pending.

The static [browser preview](https://danieloculus0-bot.github.io/EZ-CAD/) has a reduced client-side mesh engine. It is not the desktop B-rep kernel and does not perform neural inference.

## Local AI reconstruction

AI reconstruction is a core development direction, not an abandoned feature. The generator estimates geometry; it does not claim to recover unseen surfaces or guarantee exact likeness or dimensional accuracy.

- Single-image TripoSR: optional local Python 3.11 inference environment, pinned source and official checksum-verified weights. Provision once with `tools/setup_triposr.py`; inference uses local files, without a paid inference API.
- Auto background removal is the default for neural reconstruction. Original source bytes are not overwritten. Explicitly saved CAD documents can embed source geometry; generation does not automatically save projects.
- Multi-view: photo sets and video frames, camera registration, calibrated silhouettes and local dense reconstruction.
- **Human Reconstruction (core BETA feature):** head and whole-body modes; body mode requires a reviewed same-pose photo set and the local 33-point Pose Landmarker Full model. Body geometry follows the observed outer surface, including clothing where present; the solver does not remove clothing or substitute unseen anatomy. Body-specific grid allocation concentrates samples on the observed subject, with a full-bounds fallback. Available from the Model Generation ribbon: 3–48 photographs, explicit compatible surface views, local pose estimates, silhouette fusion and supported dense stereo. Geometry-only output, preview, native insertion and explicit GLB export. Real-world likeness accuracy is not yet established. COLMAP requires a compatible separately installed engine; full CUDA photogrammetry remains separately unverified.
- Mechanical reconstruction: reviewed dimensions, calibration and engineering nominal proposals support native editable part and assembly plans. Fully automatic reverse engineering of arbitrary product photos remains a development goal.
- Advanced mesh editing and alternative TripoSG inference remain experimental. Native mesh insertion currently limits individual source meshes to 8 MB and 250,000 triangles. High-detail export has a separate budget.

### Human Reconstruction setup
Windows packages include local MediaPipe and ONNX Runtime. In Human Reconstruction, click **Install local human models** to download the pinned Face Landmarker, Pose Landmarker Full and U2Net assets (about 189 MB total) from their original publishers. No photos are sent; the downloaded weights are checksum-verified and cached separately from CAD documents. Source installations can also configure a local MediaPipe Face Landmarker runtime and a checksum-verified `.task` model. Set `EZCAD_FACE_LANDMARK_MODEL` to the absolute model path and `EZCAD_FACE_LANDMARK_SHA256` to its verified SHA-256; install MediaPipe in the Python interpreter actually running EZ-CAD. Automatic foreground segmentation also requires local `rembg` and the verified U2Net weights from the TripoSR setup. Transparent PNGs or matching binary PNG masks work without the foreground runtime. The ribbon panel reports runtime readiness; no photo is uploaded or saved automatically. The new first-run provisioning workflow requires installed-Windows qualification.

### Model-first reconstruction research

Development is exploring a coarse-to-fine anatomical model-first approach: fit a coherent deformable base to silhouettes and landmarks, then refine against multiview evidence; use separate accessory geometry where supported. This is ongoing branch research, not a verified feature of the current public installer. Photographic likeness and hidden-surface accuracy remain unqualified.

## Ecosystem

EZ-CAD is a standalone engineering application and a modular engine intended for the Axiom distributable manufacturing toolkit. BEAN is the underlying cognitive platform; the long-term objective is to expose validated computational functions to both people and local AI without requiring GUI automation or mandatory online inference. These broader integrations are in development, not a requirement for using EZ-CAD.

## Verification

Run `python -m unittest discover -s tests -v` and the browser smoke suites listed in [.github/workflows/ci.yml](.github/workflows/ci.yml).

Evidence from the integrated candidate `d967114f9ad6`, December 4, 2026:

- [Windows and Linux CAD / browser CI](https://github.com/danieloculus0-bot/EZ-CAD/actions/runs/47340059662): passed.
- [Native drawing FAIR verification](https://github.com/danieloculus0-bot/EZ-CAD/actions/runs/47340059686) and [drawing snapping](https://github.com/danieloculus0-bot/EZ-CAD/actions/runs/47340059749): passed.
- [Real CPU neural inference](https://github.com/danieloculus0-bot/EZ-CAD/actions/runs/47340059638): passed actual official-weight chair inference at 128, 192, 256 and 384 grid resolutions; closed-volume and import-limit gates passed. The same run exercised a matched synthetic engineering flange. Mesh topology alone does not establish physical reconstruction accuracy.
- [Hosted bootstrap baseline](https://github.com/danieloculus0-bot/EZ-CAD/actions/runs/47340023073): published assets and fresh Windows HTTPS installation passed for earlier main commit `feb685672466`.
- Exact current-main installer, unified workspace browser/installed UI, installed neural roundtrip, Windows-local inference, real-photo quality and hosted incremental update require their own acceptance evidence. Check the live release PR rather than assuming the results above apply to later commits.

## Source installation

Use 64-bit Python 3.12 in a virtual environment. Clone the repository, install the package with `python -m pip install .`, and launch with `python -m ezcad`. Windows and Linux start scripts are also provided. The desktop server binds to `127.0.0.1:8765`; use `--port` to select another local port.

## Known limitations and development

Stable topological naming after upstream geometry changes remains incomplete; ambiguous references are rejected rather than silently reassigned. General sketch constraint UI, arbitrary sheet metal unfolding, closed-loop assembly constraints, full associative drafting and full CAM remain incomplete. The integrated FEA beam mode is limited to its stated geometry and loading assumptions; general FEA requires the separately installed solver. Native STEP export does not represent arbitrary hybrid mesh bodies. Photographic reconstruction is estimated rather than metrologically certified.

Detailed development notes:

- [Model generator roadmap](docs/MODEL-GENERATOR-ROADMAP.md)
- [Mechanical reconstruction](docs/MECHANICAL-RECONSTRUCTION.md)
- [High-detail export](docs/HIGH-DETAIL-EXPORT.md)
- [Hybrid geometry](docs/HYBRID-MANIPULATION-ROADMAP.md)
- [FAIR integration](docs/FAIR-ENGINE.md)
- [Incremental Windows installer](docs/INCREMENTAL-INSTALLER.md)
- [Mechanism capabilities](docs/BEAN-CAD.md)
- [Historical implementation notes](docs/HISTORICAL-WORKFLOW-NOTES.md) (older snapshots, not current release claims)

MIT-licensed first-party source. Dependencies retain their own license terms. Do not commit confidential drawings, private photographs, generated private models or customer files.

### Anatomical reference fitting (developer preview)

The full-body API can accept an explicitly authorized local reference mesh via `anatomical_prior`, with matching source landmarks and independent holdouts. Its target landmarks come only from the current capture. An accepted fit is returned separately as an estimated candidate; the observed surface is unchanged even if the reference fails. Reference geometry does not establish hidden anatomical truth. No reference model is bundled yet. MakeHuman core assets are a candidate CC0 source (https://www.makehumancommunity.org/mpfb/faq/build_other_chargen.html); do not redistribute SMPL-X research-only weights without a separate license. Any eventual asset must be pinned, licensed, geometry-qualified and mapped to the supported landmark topology before use.

**Pinned anatomical reference:** MakeHuman HM08 core mesh, CC0-1.0, source commit `a8bc2d54ff0ac92e78ff71431b1023eda42bf482`. Local model setup retrieves a 1.75 MB asset with SHA-256 and Git blob verification. EZ-CAD independently parses body quads and extracts approximate shoulder/elbow/wrist/hip/knee/ankle centers from named helper groups; helper geometry is excluded. Full-body mode offers an opt-in separate estimated reference candidate. No MakeHuman program logic is copied; real subject fit and correspondence accuracy still require qualification.
