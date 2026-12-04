# High-detail export (experimental)
The local TripoSR path has an explicit geometry-only export mode at 384³ grid
resolution, with a one-million-triangle ceiling and 32 MB intermediate GLB
budget. This is a ceiling, not a guaranteed generated resolution. It does not
change the 250,000-triangle/8 MB native CAD editing contract. For meshes above
the editing limit, the Lewiner isosurface receives bounded-batch subvoxel
refinement, with the original closed mesh retained if topology/volume gates fail.
No decimation is applied. Closed positive-volume output is
required. No claim that the higher triangle ceiling improves neural fidelity.

With the existing local runtime and weights installed/configured, run from the
repository root:

```sh
python -m tools.export_high_detail input.png output.stl --size-in 5 --allow-estimate
```

Specify the longest extent in inches or mm; STL uses mm. The export is explicit
and refuses overwrite. The only persistent user-content output is the named
STL. Geometry is scaled to the specified extent and oriented Z-up with its base
at zero. The receipt goes to stdout. Actual above-native-limit neural inference
and browser/installer integration still need verification. No UI button yet.

## Experimental adaptive density sampling

Add `--adaptive-field` to the explicit export command to reduce density queries near the isosurface. The output grid remains 384³. Coarse cells with threshold-near observations are refined with a halo; every represented crossing cell must use exact samples, or the remaining full lattice is evaluated. The receipt reports actual queries and fallback. The heuristic can miss isolated features that never intersect coarse probes; uniform sampling remains the default and is recommended for maximum evidence coverage. No claim of neural inference speedup or equal real-photo detail until measured.

The adaptive option now independently audits inactive coarse cells at eight quarter-cell locations and expands refinement around newly discovered crossings. This is a heuristic, not a guarantee: features between all probes can still be missed. The receipt records audit queries, audited cells and newly discovered cells. Uniform extraction remains the fidelity-first default.

## Experimental localized detail

Use `--local-detail` to split only edges whose midpoint can be moved toward a bracketed density root within half a grid step. Shared edges are split conformingly, original vertices preserved, and new vertices must improve residual without flipping triangles or changing closure, component count or Euler characteristic. The one-million-face ceiling still applies. This is surface-local refinement, not a new high-resolution volume grid, and cannot recover missing topology. Integrated neural execution remains unverified.
