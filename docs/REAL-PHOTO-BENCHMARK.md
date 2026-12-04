# Real photographic fidelity benchmark

Run privately from the repository root:

```sh
python -m tools.real_photo_benchmark /path/to/private/capture/manifest.json
```

This is a measurement workflow, not a claim of completed real-person validation. The fixture directory is local and outside the repository. Do not commit capture photos, masks, scan meshes, identifying metadata or reports containing private subject measurements.

## Manifest version 1

- `schema`: 1; `authorized`: true; `independent_scan_reviewed`: true. These are operator declarations, not automatic rights or scan provenance verification.
- `scope`: head or body; `stable_labels`: 12–64 labels used by the corresponding local landmark detector.
- `train`: 3–48 static-pose photo descriptors. Each entry has `photo` and `mask`, each containing a relative `path` and SHA-256 string. Masks must be binary PNGs matching the orientation-normalized image.
- `holdout`: 3–24 distinct photographs with the same descriptors, plus `projection_mm`, a calibrated 3x4 perspective camera in the reference scan's millimetre coordinate frame. Use distinct viewing positions, not re-encoded training images. Undistort photos and masks before preparing camera matrices.
- `scan`: local independent closed PLY/STL/OBJ mesh descriptor with path, sha256, format and explicit positive `unit_to_mm`. Maximum 250,000 triangles. Preserve its frame; do not scale from estimated human height. The scan must represent the same observed outer surface and pose.
- `reference_landmarks_mm`: labelled reference coordinates; `alignment_labels`: at least four non-collinear corresponding labels, leaving at least three measured labels for independent evaluation.
- Optional: `regions_mm` mapping names to center_mm and radius_mm, `samples` (default 10,000), `resolution` (default 128), and `reference_prior` (default false; body only, requires separately provisioned HM08).

Freeze and hash the complete capture before comparing revisions. Use the same manifest and seed across runs. Reference measurements and held-out images/masks/cameras are never passed to the generator. The reconstruction uses supplied masks and automatic local landmarks, not privileged ground-truth camera poses. It does not test automatic segmentation quality.

## Scoring

The original artifact defines a single landmark-based similarity alignment. Every alternative candidate is scored in that same frame without independent fitting. Report symmetric surface deviation, signed missing/excess errors, 1/2/5 mm F-scores, regional errors, held-out landmark error and held-out mask IoU. The similarity scale is estimated, not an absolute-scale validation. Sampled Hausdorff is not the exact continuous Hausdorff distance. Report missing/failed candidates, not only successes. Do not use reference scan or held-out data to select or optimize the output and then call the result independent.

Initial qualification should cover head and whole-body captures, different clothing and genuine anatomical variations, with independently measured reference surfaces and separate held-out views. Include failed reconstructions in the denominator. Separately test uncalibrated casual captures for functional success, not dimensional accuracy.

H3DS (https://github.com/CrisalixSA/h3ds) is a possible structured-light head benchmark only with approved non-commercial research access under its terms. Other captured-image datasets may supply reconstructions derived from the same photographs rather than independent scans; label them as proxy references, not independently measured truth. No dataset is bundled or downloaded by the runner.

## Current status

Synthetic split/score checks are distinct from real photographs. A real-photo result requires a locally authorized capture, independent scan, calibrated evaluation views, and a functioning installed reconstruction runtime. Until then the real-photo benchmark is not run; do not publish a numerical human fidelity claim.
