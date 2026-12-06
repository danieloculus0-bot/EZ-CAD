# Historical PR #1 disposition (2026-12-04)

Compared historical tip 446f1da936f840a7f9d2478aba75310836d12e95 with integrated candidate 7eb5caadf21c2185ce5b11e98eb4e5b4418be62e. The historical branch has 124 divergent commits, 57 changed paths, 40 absent paths and 17 differing paths. Do not merge it wholesale. Path absence is not proof of feature absence; findings are source-level, not installed acceptance.

| Historical capability / paths | Disposition |
| --- | --- |
| bundled_fair, bundled_cam, workspace_worker, workspaces and tests | Superseded integration architecture: retain approved FAIR source lock, current workbenches, CAM review and experimental FEA handoff. Never restore old bundled copies. |
| sketch_reference, feature_controls and related docs/tests | Modern datum, sketch_projection, solid_edge_projection, region constraints, native extrusion/chamfer and parameter tests exist. Compare individual unsupported options rather than replacing the kernel. |
| photo_prepare, mesh_components, mesh_refine, mesh_repair and corresponding tests/tools | Modern photo_conditioning, hybrid_components, hybrid_refinement, hybrid_repair and other specialized modules exist. Port only missing regressions; do not replace current generation. |
| accept_cad_import, stl_roundtrip | Current mocked insertion regression is not real-weight CAD export evidence. Restore exact artifact SHA, scale, grounding, document preservation, STL reopen, volume and component-count checks. STL repair is separate; never silently substitute or repair the artifact in this gate. |
| interchange, test_interchange, native-interchange-v1 | Historical EZpt/EZasm and STEP/IGES/BREP import contracts lack an identically named current module. Selective port requires modern feature-schema and imperial-default compatibility tests; native STEP export or faceted conversion is not equivalent to arbitrary external CAD import. |
| component_pattern | Current hardware bolt patterns exist, but general associative component occurrence patterns need separate native-motion/BOM integration review. |
| spacemouse, test_spacemouse | Dedicated historical HID reader absent; recover optional device integration and prove physical hardware operation separately. |
| mold, test_mold | Dedicated two-piece negative mold with cavity volume conservation absent; existing emboss and hybrid cut are not equivalent. Recover selectively. |
| surface_recognition | Native surface inspection exists; compare recognition workflow before claiming parity. |
| viewport-render, engineering-workspaces-roadmap, test_parameter_terminal | Review rendering controls, typed terminal and rule editing against current UI/API; historical roadmap is not proof of implementation. |
| Shared application, UI, workflow, dependency and README files | Keep current consolidated versions. Reconcile only concrete verified omissions. |

Historical PR remains preserved for selective ports. No source images or proprietary fixtures included. No numerical parity or beta acceptance claim.
