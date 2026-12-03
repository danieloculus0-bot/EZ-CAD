# High-detail export (experimental)
The local TripoSR path has an explicit geometry-only export mode at 384³ grid
resolution, with a one-million-triangle ceiling and 32 MB intermediate GLB
budget. This is a ceiling, not a guaranteed generated resolution. It does not
change the 250,000-triangle/8 MB native CAD editing contract. For meshes above
the editing limit, the Lewiner isosurface is exported without decimation or
the existing subvoxel refinement pass. Closed positive-volume output is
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
