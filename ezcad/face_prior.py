"""Subject face shape and cameras from sparse, uncontrolled photographs.

A handful of selfies or casual photos is the common case. They seldom span
enough viewing directions for silhouettes, and the head usually turns under
fixed room lighting, which defeats photo-consistency. What every photo does
provide is a dense facial landmark set (MediaPipe face mesh, 468 points)
with a monocular *relative depth* estimate per point.

This module turns that into geometry that is specific to the subject:

1. Subject template: the per-photo 3D landmark predictions are aligned by
   generalized Procrustes (similarity) and averaged. Averaging over views
   and poses cancels much of each single-view prediction error. Scale is
   taken from MediaPipe's canonical face model, which is approximately
   metric; it is reported as an estimate, never as verified scale.
2. Joint fit: all 468 points in every photo, one pose per photo and one
   shared focal length (one phone), are bundle-adjusted with robust
   reprojection error plus a weak pull toward the template. Where several
   photos agree, the subject's own geometry wins over the template; where
   only one does, the template keeps depth plausible.
3. Photos whose landmarks cannot be reprojected consistently are rejected
   and the rest refit.
4. The fitted points form an open face surface (canonical topology) that
   can bound a visual hull from the front, as the cranial envelope does
   from the back.

The canonical face topology is MediaPipe's canonical_face_model.obj
(Apache-2.0, see licenses/). No identity model, no learned shape space.
"""
from pathlib import Path
import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import lil_matrix

N = 468
_TOPOLOGY = None
# Face-oval points follow the visible silhouette and slide with head pose;
# they are not fixed anatomical correspondences across photos.
CONTOUR = (10, 21, 54, 58, 67, 93, 103, 109, 127, 132, 136, 148, 149, 150, 152, 162, 172, 176, 234, 251, 284, 288,
           297, 323, 332, 338, 356, 361, 365, 377, 378, 379, 389, 397, 400, 454)
CONTOUR_WEIGHT = .25


def topology():
    """Canonical face vertices (cm, approximately metric) and triangles."""
    global _TOPOLOGY
    if _TOPOLOGY is None:
        v, f = [], []
        for line in (Path(__file__).parent/'data'/'mediapipe_canonical_face_model.obj').read_text().splitlines():
            row = line.split()
            if row and row[0] == 'v':v.append([float(x) for x in row[1:4]])
            elif row and row[0] == 'f':f.append([int(x.split('/')[0])-1 for x in row[1:4]])
        v = np.asarray(v); f = np.asarray(f)
        if v.shape != (N, 3) or f.shape != (898, 3):raise ValueError('Unexpected canonical face topology')
        _TOPOLOGY = v, f
    return _TOPOLOGY


def _similarity(src, dst, reflect=False):
    a = src.mean(0); b = dst.mean(0); A = src-a; B = dst-b
    U, S, Vt = np.linalg.svd(B.T@A); D = np.eye(3)
    if not reflect and np.linalg.det(U@Vt) < 0:D[2, 2] = -1
    R = U@D@Vt; s = np.trace(np.diag(S)@D)/np.sum(A*A)
    return s, R, b-s*R@a


def subject_template(shapes):
    """Generalized Procrustes mean of per-photo 3D landmark predictions, in mm.

    ``shapes``: list of (468, 3) arrays in a right-handed camera-like frame
    (image x right, y down, depth away from the camera), any common scale.
    """
    shapes = [np.asarray(s, float)[:N] for s in shapes]
    if len(shapes) < 1 or any(s.shape != (N, 3) or not np.isfinite(s).all() for s in shapes):
        raise ValueError('Supply one finite 468-point landmark shape per photo')
    mean = shapes[0]-shapes[0].mean(0)
    for _ in range(8):
        aligned = []
        for s in shapes:
            k, R, t = _similarity(s, mean); aligned.append(k*s@R.T+t)
        new = np.mean(aligned, 0); new -= new.mean(0); new /= np.sqrt(np.mean(np.sum(new**2, 1)))
        if np.allclose(new, mean/np.sqrt(np.mean(np.sum(mean**2, 1))), atol=1e-7):break
        mean = new
    spread = np.sqrt(np.mean([np.sum((a-np.mean(aligned, 0))**2, 1) for a in aligned], 0))
    # Physical scale from the canonical model (cm -> mm). Mirroring is
    # allowed only to measure scale; the subject's handedness is kept.
    canon, _ = topology()
    k, _, _ = _similarity(mean, canon*10, reflect=True)
    return mean*k, {'views': len(shapes), 'scale_source': 'mediapipe_canonical_face_model',
                    'scale_verified': False, 'per_point_spread_mm': spread*k}


def _K(f, w, h):
    return np.array([[f, 0, (w-1)/2], [0, f, (h-1)/2], [0, 0, 1.]])


def fit(points, dims, template, focal_prior=None, tolerance=3., prior_weight=.5):
    """Joint cameras and subject landmarks.

    points: {view: (468, 2) pixel array}; dims: {view: (w, h)}.
    Returns ({view: (K, P)}, X (468, 3) mm, receipt).
    """
    views = sorted(points)
    if len(views) < 2:raise ValueError('Face prior fit needs two photographs')
    T = np.ascontiguousarray(np.asarray(template, float))
    size = float(np.median([max(dims[v]) for v in views]))
    f0 = float(focal_prior) if focal_prior else 1.2*size
    rejected = {}
    for _ in range(3):
        cams = []
        for v in views:
            K = _K(f0, *dims[v]); uv = np.ascontiguousarray(np.asarray(points[v], float)[:, :2])
            ok, rv, tv = cv2.solvePnP(T, uv, K, None, flags=cv2.SOLVEPNP_SQPNP)
            if not ok:raise ValueError(f'Initial face pose failed for photo {v}')
            ok, rv, tv = cv2.solvePnP(T, uv, K, None, rv, tv, True, flags=cv2.SOLVEPNP_ITERATIVE)
            cams.append(np.r_[rv.ravel(), tv.ravel()])
        m = len(views)
        obs_v = np.repeat(np.arange(m), N); obs_p = np.tile(np.arange(N), m)
        uv = np.concatenate([np.asarray(points[v], float)[:, :2] for v in views])
        pw = np.ones(N); pw[list(CONTOUR)] = CONTOUR_WEIGHT; ow = np.tile(pw, m)[:, None]
        z0 = np.r_[np.ravel(cams), np.log(f0), T.ravel(), np.zeros(6), 0.]
        npar = len(z0); xo = 6*m+1; so = xo+3*N
        S = lil_matrix((2*len(uv)+3*N+1, npar), dtype=int)
        for q in range(len(uv)):
            S[2*q:2*q+2, 6*obs_v[q]:6*obs_v[q]+6] = 1; S[2*q:2*q+2, 6*m] = 1
            S[2*q:2*q+2, xo+3*obs_p[q]:xo+3*obs_p[q]+3] = 1
        for k in range(N):
            S[2*len(uv)+3*k:2*len(uv)+3*k+3, xo+3*k:xo+3*k+3] = 1; S[2*len(uv)+3*k:2*len(uv)+3*k+3, so:so+6] = 1
        S[-1, 6*m] = 1
        logp = np.log(focal_prior) if focal_prior else np.log(f0)
        fsd = .15 if focal_prior else 1.

        def residual(z):
            c = z[:6*m].reshape(m, 6); f = np.exp(z[6*m]); X = z[xo:so].reshape(N, 3)
            r = np.empty((len(uv), 2))
            for i, v in enumerate(views):
                sel = obs_v == i
                r[sel] = cv2.projectPoints(X, c[i, :3], c[i, 3:], _K(f, *dims[v]), None)[0].reshape(-1, 2)-uv[sel]
            # Template pose is free; its scale is not (it anchors the scale gauge).
            g = z[so:so+7]; A = T@cv2.Rodrigues(g[:3])[0].T+g[3:6]
            return np.r_[(r*ow).ravel(), prior_weight*(X-A).ravel(), tolerance*(z[6*m]-logp)/fsd]
        fit_ = least_squares(residual, z0, jac_sparsity=S.tocsr(), loss='soft_l1', f_scale=tolerance, x_scale='jac', max_nfev=200)
        z = fit_.x; r = residual(z)[:2*len(uv)].reshape(-1, 2)/ow; err = np.linalg.norm(r, axis=1)
        anat = np.tile(pw, m) == 1
        per = {v: float(np.median(err[(obs_v == i) & anat])) for i, v in enumerate(views)}
        worst = max(per, key=per.get)
        # A photo whose landmarks disagree with the rest (expression, a bad
        # detection) is dropped and the others refit, never forced in.
        if per[worst] > 2.5*tolerance and len(views) > 2:
            rejected[worst] = f'median landmark reprojection {per[worst]:.1f}px'
            views = [v for v in views if v != worst];continue
        break
    m = len(views); c = z[:6*m].reshape(m, 6); f = float(np.exp(z[6*m])); X = z[xo:so].reshape(N, 3)
    g = z[so:so+7]; A = T@cv2.Rodrigues(g[:3])[0].T+g[3:6]
    out = {}
    for i, v in enumerate(views):
        K = _K(f, *dims[v]); out[v] = (K, K@np.column_stack([cv2.Rodrigues(c[i, :3])[0], c[i, 3:]]))
    dev = np.linalg.norm(X-A, axis=1)
    return out, X, {'method': 'face_mesh_bundle_adjustment_with_subject_template_prior', 'views': views,
                    'rejected_views': {str(k): v for k, v in rejected.items()}, 'focal_px': f, 'focal_prior_px': focal_prior,
                    'median_reprojection_px': {str(k): float(v) for k, v in per.items() if k in views},
                    'template_deviation_mm': {'median': float(np.median(dev)), 'p95': float(np.percentile(dev, 95))},
                    'units': 'approximate millimetres (canonical-model scale, not verified)'}


def surface(X):
    import trimesh
    _, f = topology()
    m = trimesh.Trimesh(np.asarray(X, float)[:N], f, process=False)
    return m


def front_field(X, frame_info, margin):
    """Inferred front bound: inside if behind the fitted face surface.

    Evaluated as a height field along the head's forward axis inside the
    face footprint; outside the footprint it never constrains. ``margin``
    (same units) lets photographic silhouettes still decide finer shape.
    """
    from scipy.interpolate import LinearNDInterpolator
    x, y, z = frame_info['x'], frame_info['y'], frame_info['z']
    P = np.asarray(X, float)[:N]
    uv = np.c_[P@x, P@y]; height = P@z
    interp = LinearNDInterpolator(uv, height, fill_value=np.nan)

    def field(points):
        p = np.asarray(points, float)
        h = interp(np.c_[p@x, p@y])
        d = h+margin-p@z
        return np.where(np.isfinite(d), d, np.inf).astype(np.float32)
    return field


def face_solid(X, frame_info, depth):
    """Support field: positive inside a slab of ``depth`` behind the fitted face.

    Used with max() so that silhouette carving from imprecise cameras or
    masks cannot cut creases into a face that many photographs agree on.
    Outside the face footprint it never adds material.
    """
    from scipy.interpolate import LinearNDInterpolator
    x, y, z = frame_info['x'], frame_info['y'], frame_info['z']
    P = np.asarray(X, float)[:N]
    interp = LinearNDInterpolator(np.c_[P@x, P@y], P@z, fill_value=np.nan)

    def field(points):
        p = np.asarray(points, float)
        h = interp(np.c_[p@x, p@y]); d = p@z
        v = np.minimum(h-d, d-(h-depth))
        return np.where(np.isfinite(v), v, -np.inf).astype(np.float32)
    return field
