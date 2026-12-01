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

## Gears and mechanisms

**Gear Generator:** create an editable `gear` feature using `teeth`, `pitch_system` (module or dp), `pitch_size`, `pressure_angle` (default 20°), `width`, `bore`, and optional `backlash` (tooth thickness reduction, mm). External spur gears only, 12–160 teeth; spline-interpolated involute flanks and true circular tip/root arcs. Radial root transitions approximate the cutter-generated root; undercut warnings are advisory. This is not a gear-rating or manufacturing tolerance certification. Gear pair calculator gives nominal center distance and external gear ratio; not automatic assembly alignment.

**Joint coupling:** a moving joint can add `coupling:{kind,source,sign,offset,...}`, with source an earlier active revolute joint. Gear requires driver_teeth/driven_teeth; ratio requires ratio; rack requires pitch_radius (mm); screw requires lead (mm per revolution). Gear ratio reverses external gear rotation by default. Sign reverses the selected convention. Dependent joints cannot be driven independently; all joint limits remain enforced.

Headless operations (version 1):
- gear_dimensions: gear object; returns nominal diameters and undercut risk.
- gear_pair: gear and mate objects; returns nominal center distance and angular ratio.
- fourbar: parameters with ground, crank, coupler, rocker (mm), angle (degrees), branch (+1/-1). Analytic planar closure calculation, not yet a closed-loop solid assembly mate.
- inverse_kinematics: model and parameters {tip,point,target,joints,tolerance}; local bounded point-position solution, not orientation IK or global reachability proof.
- motion_sequence: model and parameters {keyframes:[{time,joints:{component_id:value}}],samples_per_segment,tolerance}; linearly interpolated positions and sampled exact intersections. No dynamics.
- swept_envelope: model and parameters {component,poses:[{component_id:value}],obstacles:[component_id],tolerance}; B-rep union of 2–25 sampled component poses, exact overlap volumes against stationary obstacles. May miss between-sample collisions; no continuous swept solid guarantee.

The Mechanisms panel uses JSON parameters with starter examples; dedicated graphical linkage placement and keyframe editing remain future UI work. Local tests: 49 geometry/API tests and gear/fourbar browser smoke passed using the bridge to the local Python kernel. Exact remote checkout and Windows remain unverified.
