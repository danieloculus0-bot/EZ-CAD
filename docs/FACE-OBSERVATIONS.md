# Optional local facial observation provider

EZ-CAD's independent geometry solver accepts reviewed 2D landmarks. The optional
MediaPipe Face Landmarker provider supplies up to 478 candidate positions per
single-face image; it is not a mesh generator or a source of calibrated depth.
Official API and model links:
https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker
https://developers.google.com/edge/api/mediapipe/python/mp/tasks/vision/FaceLandmarkerOptions

The local operator must independently provision and review licensing for the
runtime and model bundle. Set EZCAD_FACE_LANDMARK_MODEL to its absolute .task
path and EZCAD_FACE_LANDMARK_SHA256 to the expected SHA-256 from the reviewed
artifact. No runtime or weights are bundled, downloaded automatically, or
required for normal CAD. The configured digest detects file changes; it does
not by itself prove publisher authenticity. Dependency and model license
review, version lock and real inference acceptance are required before shipping.

POST /api/multiview operation human_detect with allow_estimate=true and 1–12
base64 PNG/JPEG images, normalized orientation. Returns source hashes,
dimensions, candidate pixel positions keyed by landmark ID, and status. Images
with multiple faces or no detected face return no candidates. Predicted
relative z is discarded. Candidate positions may include occluded locations.

Operation human_reviewed_landmarks takes cameras, candidates and selected
(three to twelve per-view lists of actually visible landmark IDs), optional
max_error_px. It passes reviewed positions to the existing triangulator.
Coordinates must match the undistorted calibration frame. No automatic
undistortion is performed by this endpoint; undistort images before detection
or transform reviewed points consistently. It never auto-selects all
landmarks or compares identity across faces. Use returned geometry only
for the selected subject's reconstruction.

Current acceptance: deterministic coordinate conversion and selection contract
tests; actual model inference and real subject accuracy not yet verified.
No image history or identity profile persistence.
