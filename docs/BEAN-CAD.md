# Local geometry reasoning contract

Run `python -m ezcad.agent < examples/verify-block.json` in the isolated CAD Python environment. No browser, API key, subscription, cloud inference, or HTTP port. Input is the same native version-1 document used by the graphical UI, wrapped in a version-1 request. Supported operations:

- inspect: exact B-rep volume, area, bounds, center and topology counts.
- verify: explicit expected bounds, volume, area or solid count plus absolute tolerances. Exit 2 means numerical criteria failed; 1 means malformed input or invalid geometry; 0 means success.
- interference: pairwise solid intersection volumes for assemblies of 2–30 placed components; touching without positive volume is not reported as interference.
- export: STEP, STL, A3 SVG or single-bend flat DXF. Requires caller-selected --output-dir; filenames derived from canonical document SHA-256. Output includes artifact SHA-256 and size.

BEAN can use this deterministic local capability to create a candidate native feature history, inspect it, check independently specified expectations and export it. Do not treat model validity or matching dimensions as proof of design suitability. User-reviewed requirements remain independent of generated geometry. No arbitrary Python execution or raw shell arguments in requests. A caller should run this with a subprocess timeout and a dedicated artifact directory. The API is not yet registered in BEAN Core's live planner.

## Contabo

`/opt/bean-cad/current/.venv/bin/python -m ezcad.agent` is the intended installed invocation. The private deployment uses a pinned public EZ-CAD commit and isolated venv, verifies tests and example before changing the current symlink. It never restarts BEAN or exposes a public listener.

## Motion-driven assemblies

Each component may have a parent ID (an earlier active component) and a `joint` object with `kind` (`fixed`, `revolute`, `slider`), normalized `axis` XYZ, `pivot` XYZ, `min`, `max`, and `value`. Zero-pose placement and joint coordinates are in the parent's frame. Roots are grounded; old assemblies without joints remain fixed. Revolute values are degrees; slider values are mm. In the GUI, edit a component and select its parent and joint, then use Drive joint for transient slider/playback and sampled interference checks. Apply pose persists the joint value in the native file.

For the headless contract use `operation: motion_scan`, `driver: component_id`, `start`, `end`, `samples` (2–101) and optional `volume_tolerance_mm3`. Returns the sampled positions, component centers, exact positive intersection volumes and explicit `passed`. This is rigid-body tree forward kinematics, not a closed-loop constraint solver, force/dynamics simulation or continuous collision detection. Other joints hold their saved positions during a scan.

Verification: 41 local geometry/API tests passed, and the local motion browser smoke test passed using the test bridge to the real Python kernel. Exact GitHub checkout and Windows CI remain separate.
