"""Seed-first human reconstruction: start from a single-image neural mesh
(local TripoSR), then modify it with multi-view evidence.

The neural seed supplies what sparse photographs cannot measure: hair volume,
ear and brow structure, the unseen back. The evidence pipeline then corrects
what one image gets wrong: metric scale, face placement (face-prior points),
crown height/depth/breadth and outline (multi-view silhouettes).

All geometry stays local. Nothing here calls a network service.

Stages
  1. ``project`` / ``render`` the coloured seed from its front (mirror-checked)
     and ``correspondence`` maps detected face landmarks to barycentric points.
  2. ``similarity`` puts the seed in the evidence frame (mm).
  3. ``solidify`` rebuilds a closed, evenly sampled solid (seed marching-cubes
     output has slivers and open boundaries) and crops it below the neck.
  4. ``anatomical_fit.coarse_fit`` warps the face onto the evidence points.
  5. ``crown_fit`` searches crown height/depth/breadth above the hairline by
     multi-view silhouette agreement, with a lift that starts at zero value and
     zero slope at the hairline (no ledge on the forehead).
  6. ``anatomical_fit.refine`` render-compare-deform for the remaining outline.
"""
import numpy as np
import cv2
import trimesh
from scipy import ndimage
from scipy.spatial import cKDTree

from .anatomical_fit import (ANATOMY, UNKNOWN, landmark_points, _similarity,
                             coarse_fit, refine, _render_ids)

# TripoSR output frame: subject faces +x, z up. Rows are camera right, up and
# forward (away from the camera). A true (unmirrored) view has det == -1.
TRIPOSR_VIEW = np.array([[0., 1., 0.], [0., 0., 1.], [-1., 0., 0.]])
HAIRLINE = (10, 109, 338, 67, 297)      # MediaPipe forehead-top points
CHIN = 152


def _check_view(view):
    view = np.asarray(view, float)
    if view.shape != (3, 3) or not np.allclose(view@view.T, np.eye(3), atol=1e-6):
        raise ValueError('View must be an orthonormal 3x3 rotation')
    if np.linalg.det(view) > 0:
        raise ValueError('View is mirrored: rows must be right, up, forward (det -1)')
    return view


def project(vertices, view=TRIPOSR_VIEW, size=1024, center=None, scale=None):
    """Orthographic pixel coordinates (x right, y down) and forward depth."""
    view = _check_view(view); v = np.asarray(vertices, float)
    center = v.mean(0) if center is None else np.asarray(center, float)
    q = (v-center)@view.T
    if scale is None:scale = .9*size/max(np.ptp(q[:, :2], axis=0).max(), 1e-12)
    uv = np.column_stack([size/2+scale*q[:, 0], size/2-scale*q[:, 1]])
    return uv, q[:, 2], (center, scale)


def render(mesh, view=TRIPOSR_VIEW, size=1024):
    """Flat vertex-colour render (RGB uint8) and per-pixel face ids."""
    v = np.asarray(mesh.vertices, float); f = np.asarray(mesh.faces)
    uv, depth, _ = project(v, view, size)
    try:col = np.asarray(mesh.visual.vertex_colors)[:, :3].astype(float)
    except (AttributeError, IndexError):col = np.full((len(v), 3), 180.)
    fc = col[f].mean(1)
    rgb = np.full((size, size, 3), 90, np.uint8); ids = np.full((size, size), -1, np.int32)
    pts = np.round(uv*16).astype(np.int32)
    for k in np.argsort(-depth[f].mean(1)):       # far to near
        cv2.fillConvexPoly(rgb, pts[f[k]], tuple(int(c) for c in fc[k]), cv2.LINE_8, 4)
        cv2.fillConvexPoly(ids, pts[f[k]], (int(k),), cv2.LINE_8, 4)
    return rgb, ids, uv


def correspondence(mesh, detector, view=TRIPOSR_VIEW, size=1024):
    """Barycentric face-landmark correspondence on the seed.

    detector(rgb) -> (N, 2) pixel landmarks or None. Returns ((faces, bary), receipt)."""
    rgb, ids, uv = render(mesh, view, size)
    L = detector(rgb)
    if L is None:raise ValueError('No face detected on the seed render')
    L = np.asarray(L, float); f = np.asarray(mesh.faces)
    faces = np.zeros(len(L), int); bary = np.zeros((len(L), 3)); missing = 0
    for j, (x, y) in enumerate(L):
        xi, yi = int(np.clip(round(x), 0, size-1)), int(np.clip(round(y), 0, size-1))
        k = ids[yi, xi]
        if k < 0:missing += 1; bary[j] = (1, 0, 0); continue
        a, b, c = uv[f[k]]
        T = np.array([[a[0]-c[0], b[0]-c[0]], [a[1]-c[1], b[1]-c[1]]])
        try:l = np.linalg.solve(T, [x-c[0], y-c[1]])
        except np.linalg.LinAlgError:l = np.array([1/3, 1/3])
        w = np.clip([l[0], l[1], 1-l.sum()], 0, 1); faces[j] = k; bary[j] = w/max(w.sum(), 1e-12)
    if missing > .05*len(L):raise ValueError('Seed landmarks fall off the mesh')
    return (faces, bary), {'landmarks': int(len(L)), 'off_mesh': int(missing)}


def candidate_views():
    """TripoSR's front first, then every other axis-aligned unmirrored view."""
    out = [TRIPOSR_VIEW]; axes = np.eye(3)
    for i in range(3):
        for si in (1, -1):
            for j in range(3):
                if j == i:continue
                for sj in (1, -1):
                    right, up = si*axes[i], sj*axes[j]; fwd = -np.cross(right, up)
                    V = np.stack([right, up, fwd])
                    if not any(np.allclose(V, o) for o in out):out.append(V)
    return out


def find_correspondence(mesh, detector, size=1024):
    """Try candidate views until the detector finds a face on the seed."""
    for k, view in enumerate(candidate_views()):
        try:
            corr, receipt = correspondence(mesh, detector, view, size)
            return corr, {**receipt, 'view_rows': view.tolist(), 'views_tried': k+1}
        except ValueError:continue
    raise ValueError('No face found on the seed from any axis-aligned view')


def views_from_masks(masks, projections, X, neck_mm=150.):
    """ANATOMY/BACKGROUND labels from subject masks; the body below the neck
    crop is UNKNOWN (the seed is cut there, the photos are not)."""
    up, right, fwd = head_axes(X); plane = X[CHIN]-up*(neck_mm-10)
    def box(lo, hi, half):
        b = trimesh.creation.box(extents=(2*half, 2*half, hi-lo))
        T = np.eye(4); T[:3, :3] = np.column_stack([right, fwd, up]); T[:3, 3] = plane+up*(lo+hi)/2
        b.apply_transform(T); return b
    below = box(-260., 0., 170.)
    above = box(0., 260., 120.)
    out = []
    for m, P in zip(masks, projections):
        P = np.asarray(P, float); lab = np.where(m, ANATOMY, 0).astype(np.int8)
        try:
            b = _render_ids(below, P, m.shape) >= 0; a = _render_ids(above, P, m.shape) >= 0
            lab[b & ~a] = UNKNOWN
        except ValueError:pass
        out.append({'projection': P, 'label': lab})
    return out


def similarity(mesh, corr, X, weights=None):
    """Similarity transform of the seed onto evidence points X (mm)."""
    v = np.asarray(mesh.vertices, float); f = np.asarray(mesh.faces)
    P = landmark_points(v, f, corr); w = np.ones(len(X), bool) if weights is None else weights
    s, R, t = _similarity(P[w], X[w]); out = mesh.copy(); out.vertices = s*v@R.T+t
    rms = float(np.sqrt(np.mean(np.sum((s*P@R.T+t-X)**2, 1))))
    return out, {'scale': float(s), 'landmark_rms': rms, 'proper_rotation': bool(np.linalg.det(R) > 0)}


def _cap(mesh):
    """Fan-cap open boundary loops so a voxel fill is closed."""
    v = np.asarray(mesh.vertices); f = np.asarray(mesh.faces); V = [v]; cap = []
    if len(trimesh.grouping.group_rows(mesh.edges_sorted, require_count=1)):
        for ent in mesh.outline().entities:
            p = ent.points; c = len(v)+len(V)-1; V.append(v[p].mean(0)[None])
            cap += [[a, b, c] for a, b in zip(p[:-1], p[1:])]
    return trimesh.Trimesh(np.vstack(V), np.r_[f, np.array(cap, int).reshape(-1, 3)], process=False)


def solidify(mesh, pitch=2., keep=None, max_voxels=40_000_000, seed=0):
    """Closed, evenly sampled solid from an open or sliver-ridden seed.

    keep(points) -> bool mask crops the solid (e.g. below the neck). Vertex
    colours are carried over by nearest seed vertex."""
    from skimage.measure import marching_cubes
    capped = _cap(mesh); lo = capped.bounds[0]-3*pitch
    n = np.ceil((capped.bounds[1]+3*pitch-lo)/pitch).astype(int)
    if np.prod(n) > max_voxels:raise ValueError('Solidify grid too large; raise the pitch')
    count = int(min(8_000_000, max(200_000, 12*capped.area/pitch**2)))
    pts, _ = trimesh.sample.sample_surface(capped, count, seed=seed)
    G = np.zeros(n, bool); G[tuple(np.floor((pts-lo)/pitch).astype(int).T)] = True
    G = ndimage.binary_fill_holes(ndimage.binary_closing(G, iterations=1))
    if keep is not None:
        G &= keep(np.indices(G.shape).reshape(3, -1).T*pitch+lo).reshape(G.shape)
    lab, k = ndimage.label(G)
    if not k:raise ValueError('Seed has no enclosed volume')
    G = lab == np.argmax(np.bincount(lab.ravel())[1:])+1
    vv, ff, _, _ = marching_cubes(ndimage.gaussian_filter(G.astype(float), .9), .5)
    out = trimesh.Trimesh(vv*pitch+lo, ff[:, ::-1], process=True)
    trimesh.smoothing.filter_taubin(out, iterations=10)
    if out.volume < 0:out.invert()
    try:
        col = np.asarray(mesh.visual.vertex_colors)[:, :3]
        _, nn = cKDTree(np.asarray(mesh.vertices)).query(out.vertices)
        out.visual.vertex_colors = np.c_[col[nn], np.full(len(nn), 255)]
    except (AttributeError, IndexError):pass
    return out


def transfer(points, mesh, samples=2_000_000, seed=0):
    """Barycentric correspondence of 3D points on a new mesh (nearest sample)."""
    pts, fi = trimesh.sample.sample_surface(mesh, samples, seed=seed)
    d, j = cKDTree(pts).query(points); tri = fi[j]
    bary = trimesh.triangles.points_to_barycentric(mesh.triangles[tri], pts[j])
    return (tri, bary), float(d.max())


def head_axes(X):
    """Up (chin -> forehead), right, forward axes from face points, sign-checked."""
    up = X[list(HAIRLINE)].mean(0)-X[CHIN]; up /= np.linalg.norm(up)
    right = X[454]-X[234]; right -= up*(right@up); right /= np.linalg.norm(right)
    fwd = np.cross(right, up)      # nose direction for a right-handed frame
    if (X[1]-X[[234, 454]].mean(0))@fwd < 0:fwd = -fwd
    return up, right, fwd


def silhouette_iou(mesh, views, keep=None):
    """Per-view IoU of the rendered (cropped) mesh with ANATOMY labels."""
    v = np.asarray(mesh.vertices); f = np.asarray(mesh.faces)
    if keep is not None:
        k = keep(v); sub = trimesh.Trimesh(v, f[k[f].all(1)], process=False); sub.remove_unreferenced_vertices()
    else:sub = mesh
    out = []
    for view in views:
        lab = view['label']
        try:model = _render_ids(sub, np.asarray(view['projection'], float), lab.shape) >= 0
        except ValueError:out.append(np.nan); continue
        known = lab != UNKNOWN; t = lab == ANATOMY
        out.append(float((model & t & known).sum()/max(((model | t) & known).sum(), 1)))
    return np.array(out)


def crown_deform(vertices, base, up, right, fwd, params, ramp=40.):
    """Scale height/depth/breadth above the hairline plane through ``base``.

    Lift g(h) = (sv-1) h w(h) and lateral scaling weighted by w(h), with w a
    smoothstep over ``ramp`` mm: zero value and slope at the hairline."""
    sv, sz, sx = params; v = np.asarray(vertices, float); d = v-base
    h = d@up; s = np.clip(h/ramp, 0, 1); w = s*s*(3-2*s)
    above = v[(h > -ramp/4) & (h < ramp/4)]
    axis = above.mean(0) if len(above) else base        # head axis at the hairline
    a = v-axis; ar = a@right; af = a@fwd
    return v+w[:, None]*((sx-1)*ar[:, None]*right+(sz-1)*af[:, None]*fwd)+((sv-1)*h*w)[:, None]*up


def crown_fit(mesh, X, views, keep=None, ramp=40., steps=(.08, .04, .02, .01), bounds=(.8, 1.5)):
    """Coordinate search of crown (height, depth, breadth) scales by mean IoU."""
    up, right, fwd = head_axes(X); base = X[list(HAIRLINE)].mean(0); v0 = np.asarray(mesh.vertices)
    def make(p):
        return trimesh.Trimesh(crown_deform(v0, base, up, right, fwd, p, ramp), mesh.faces, process=False)
    def score(p):return float(np.nanmean(silhouette_iou(make(p), views, keep)))
    p = np.ones(3); best = score(p); start = best; evals = 1
    for step in steps:
        improved = True
        while improved:
            improved = False
            for k in range(3):
                for sgn in (1, -1):
                    q = p.copy(); q[k] += sgn*step
                    if not bounds[0] <= q[k] <= bounds[1]:continue
                    s = score(q); evals += 1
                    if s > best+1e-4:p, best, improved = q, s, True
    out = make(p)
    try:out.visual.vertex_colors = mesh.visual.vertex_colors
    except (AttributeError, ValueError):pass
    return out, {'height': float(p[0]), 'depth': float(p[1]), 'breadth': float(p[2]),
                 'iou_before': start, 'iou_after': best, 'evaluations': evals, 'ramp_mm': ramp}


def fit(seed, seed_corr, X, views, neck_mm=150., pitch=2., refine_iterations=8, ramp=40., face_budget=240_000):
    """Full seed-first modification. seed: neural mesh in its own frame;
    seed_corr: landmark correspondence on it; X: evidence face points (mm);
    views: [{'projection', 'label'}]. Returns (mesh, receipt)."""
    from .face_prior import CONTOUR
    w = np.ones(len(X), bool); w[list(CONTOUR)] = False
    aligned, r_sim = similarity(seed, seed_corr, X, w)
    if not r_sim['proper_rotation']:raise ValueError('Seed alignment needs a reflection; landmarks are mirrored')
    up, _, _ = head_axes(X); chin = X[CHIN]@up
    keep_solid = lambda p:p@up > chin-neck_mm
    P = landmark_points(np.asarray(aligned.vertices), np.asarray(aligned.faces), seed_corr)
    solid = solidify(aligned, pitch, keep_solid)
    for _ in range(3):       # native CAD triangle budget: coarsen, do not decimate
        if len(solid.faces) <= face_budget:break
        pitch *= 1.05*np.sqrt(len(solid.faces)/face_budget); solid = solidify(aligned, pitch, keep_solid)
    if len(solid.faces) > face_budget:raise ValueError('Seed solid exceeds the triangle budget')
    corr, transfer_mm = transfer(P, solid)
    region = np.asarray(solid.vertices)@up > chin-(neck_mm-5)
    warped, r_coarse = coarse_fit(solid, corr, X, region)
    keep_eval = lambda p:p@up > chin-(neck_mm-10)
    crowned, r_crown = crown_fit(warped, X, views, keep_eval, ramp)
    region = np.asarray(crowned.vertices)@up > chin-(neck_mm-5)
    final, r_ref = refine(crowned, corr, X, views, region, iterations=refine_iterations, step=1.)
    try:final.visual.vertex_colors = crowned.visual.vertex_colors
    except (AttributeError, ValueError):pass
    per_view = silhouette_iou(final, views, keep_eval)
    return final, {'method': 'seed_first_neural_then_evidence',
                   'similarity': r_sim, 'solid': {'pitch_mm': pitch, 'vertices': int(len(solid.vertices)),
                   'watertight': bool(solid.is_watertight), 'landmark_transfer_max_mm': transfer_mm},
                   'coarse': r_coarse, 'crown': r_crown, 'refine': {k: v for k, v in r_ref.items() if k != 'mean_known_pixel_iou'},
                   'per_view_iou': [None if np.isnan(x) else round(float(x), 4) for x in per_view],
                   'mean_iou': float(np.nanmean(per_view)), 'watertight': bool(final.is_watertight),
                   'correspondence': corr,
                   'limitations': 'Unseen regions come from the single-image seed and are not measured. '
                                  'Crown scaling is a 3-parameter silhouette fit, not hair thickness.'}
