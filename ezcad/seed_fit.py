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


def neck_keep(X, neck_mm=110., neck_radius=72., margin=0.):
    """Head plus neck; the unmeasured shoulders are cut away. The allowed
    radius about the neck axis widens smoothly from the neck (25 mm below the
    chin) to the full head (35 mm above it), so the jaw and ears are kept and
    the collar and trapezius are not."""
    up, _, fwd = head_axes(X); chin = X[CHIN]@up; axis = X[[234, 454]].mean(0)+12.*fwd
    def keep(p):
        h = p@up-chin; a = p-axis; r = np.linalg.norm(a-np.outer(a@up, up), axis=1)
        s = np.clip((h+25.)/60., 0, 1); limit = neck_radius+margin+s*s*(3-2*s)*400.
        return (h > -(neck_mm-margin)) & (r < limit)
    return keep


def views_from_masks(masks, projections, X, neck_mm=110., neck_radius=72.):
    """ANATOMY/BACKGROUND labels from subject masks. Subject pixels whose ray
    passes the neck axis where the solid is cropped (shoulders, chest) are
    UNKNOWN: the seed is cut there, the photographs are not. Ray geometry
    only, so close selfie cameras need no clipping."""
    up, _, fwd = head_axes(X); axis = X[[234, 454]].mean(0)+12.*fwd
    keep = neck_keep(X, neck_mm, neck_radius, margin=8.)
    out = []
    for m, P in zip(masks, projections):
        P = np.asarray(P, float); lab = np.where(m, ANATOMY, 0).astype(np.int8)
        ys, xs = np.nonzero(m)
        if len(xs):
            C = -np.linalg.solve(P[:, :3], P[:, 3])
            d = np.linalg.solve(P[:, :3], np.stack([xs, ys, np.ones_like(xs)]).astype(float)).T
            d /= np.linalg.norm(d, axis=1, keepdims=True)
            # Closest point on each ray to the vertical neck axis.
            w0 = C-axis; b = d@up; dd = w0@up; e = d@w0
            t = np.maximum((b*dd-e)/np.maximum(1-b*b, 1e-9), 0.)
            lab[ys[~keep(C+t[:, None]*d)], xs[~keep(C+t[:, None]*d)]] = UNKNOWN
        out.append({'projection': P, 'label': lab})
    return out


def seed_labels(views, seed_aligned, keep, near=15.):
    """Fill missing labels for views given as {'projection', 'mask'}: subject
    pixels where the visible aligned seed surface lies outside the crop
    (its shoulders, chest) become UNKNOWN."""
    v = np.asarray(seed_aligned.vertices); f = np.asarray(seed_aligned.faces)
    outside = ~keep(v[f].mean(1))
    out = []
    for view in views:
        if 'label' in view:out.append(view); continue
        P = np.asarray(view['projection'], float); m = np.asarray(view['mask'], bool)
        lab = views_from_masks([m], [P], view['X'])[0]['label'] if 'X' in view else np.where(m, ANATOMY, 0).astype(np.int8)
        n = P[2, :3]/np.linalg.norm(P[2, :3]); dz = P[2, 3]/np.linalg.norm(P[2, :3])
        front = (v@n+dz)[f].min(1) > near                   # faces wholly in front of the camera
        sub = trimesh.Trimesh(v, f[front], process=False)
        try:
            ids = _render_ids(sub, P, m.shape); hit = ids >= 0
            fid = np.flatnonzero(front)[ids[hit]]
            shoulder = np.zeros(m.shape, bool); shoulder[hit] = outside[fid]
            head = np.zeros(m.shape, bool); head[hit] = ~outside[fid]
            # The seed's shoulders are often narrower than the photo's: grow
            # the shoulder region outward, never over the seed's head/neck.
            r = max(3, int(.03*max(m.shape)))
            grown = cv2.dilate(shoulder.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*r+1, 2*r+1))).astype(bool)
            lab[m & (shoulder | (grown & ~head))] = UNKNOWN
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


def _surface_voxels(V, F, lo, pitch, shape, batch_points=2_000_000):
    """Mark every voxel a triangle passes through: a barycentric lattice per
    triangle at <= half-voxel spacing, in bounded batches (fixed memory)."""
    G = np.zeros(shape, bool); tri = V[F]
    edge = np.max(np.linalg.norm(tri-np.roll(tri, 1, axis=1), axis=2), axis=1)
    k = np.maximum(np.ceil(edge/(.5*pitch)).astype(int), 1)
    for kk in np.unique(k):
        i, j = np.meshgrid(np.arange(kk+1), np.arange(kk+1), indexing='ij'); keep = i+j <= kk
        b = np.column_stack([i[keep], j[keep], kk-i[keep]-j[keep]]).astype(np.float32)/kk
        group = np.flatnonzero(k == kk); per = max(1, batch_points//len(b))
        for start in range(0, len(group), per):
            t = tri[group[start:start+per]].astype(np.float32)          # (m, 3, 3)
            pts = np.einsum('pc,mcd->mpd', b, t).reshape(-1, 3)
            ix = np.floor((pts-lo)/pitch).astype(np.int32)
            ok = ((ix >= 0) & (ix < np.asarray(shape))).all(1)
            G[tuple(ix[ok].T)] = True
    return G


def solidify(mesh, pitch=2., keep=None, max_voxels=40_000_000, seed=0):
    """Closed, evenly sampled solid from an open or sliver-ridden seed.

    keep(points) -> bool mask crops the solid (e.g. below the neck). Vertex
    colours are carried over by nearest seed vertex."""
    from skimage.measure import marching_cubes
    capped = _cap(mesh); lo = capped.bounds[0]-3*pitch
    n = np.ceil((capped.bounds[1]+3*pitch-lo)/pitch).astype(int)
    if np.prod(n) > max_voxels:raise ValueError('Solidify grid too large; raise the pitch')
    # Gap-free surface voxels: subdivide triangles to half a voxel and mark
    # every vertex (random surface sampling can leave one-voxel gaps, and a
    # single gap turns the flood fill into a hollow shell).
    G = _surface_voxels(np.asarray(capped.vertices, float), np.asarray(capped.faces), lo, pitch, n)
    shell = int(G.sum())
    for closing in (1, 2, 3):
        F = ndimage.binary_fill_holes(ndimage.binary_closing(G, iterations=closing))
        # A closed head encloses many times its shell voxels; a leak barely more.
        if F.sum() > 2.5*shell:break
    else:raise ValueError('Seed surface does not enclose a volume')
    G = F
    solidify.last = {'shell_voxels': shell, 'filled_voxels': int(G.sum()), 'fill_ratio': float(G.sum()/max(shell, 1)), 'closing': closing}
    if keep is not None:
        # Test only filled voxels (a full-grid coordinate array costs GBs).
        idx = np.nonzero(G); inside = keep(np.column_stack(idx)*pitch+lo)
        G[tuple(i[~inside] for i in idx)] = False
    lab, k = ndimage.label(G)
    if not k:raise ValueError('Seed has no enclosed volume')
    G = lab == np.argmax(np.bincount(lab.ravel())[1:])+1
    vv, ff, _, _ = marching_cubes(ndimage.gaussian_filter(G.astype(np.float32), .9), .5)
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
    if len(params) == 3:sv, sz, sx = params; sb = sz
    else:sv, sz, sb, sx = params
    v = np.asarray(vertices, float); d = v-base
    h = d@up; s = np.clip(h/ramp, 0, 1); w = s*s*(3-2*s)
    above = v[(h > -ramp/4) & (h < ramp/4)]
    axis = above.mean(0) if len(above) else base        # head axis at the hairline
    a = v-axis; ar = a@right; af = a@fwd
    depth = np.where(af >= 0, sz-1, sb-1)          # front and back of the axis
    return v+w[:, None]*((sx-1)*ar[:, None]*right+(depth*af)[:, None]*fwd)+((sv-1)*h*w)[:, None]*up


def crown_fit(mesh, X, views, keep=None, ramp=40., steps=(.08, .04, .02, .01), bounds=(.8, 1.5), split_depth=True, proxy=None, search=None):
    """Coordinate search of crown scales by mean IoU: height, front depth,
    back depth (when split_depth) and breadth. The scales are global, so the
    search may run on a coarse ``proxy`` of the same surface and the result is
    applied to ``mesh``."""
    up, right, fwd = head_axes(X); base = X[list(HAIRLINE)].mean(0)
    names = ('height', 'front_depth', 'back_depth', 'breadth') if split_depth else ('height', 'depth', 'breadth')
    active = [k for k, nm in enumerate(names) if search is None or nm in search]
    search_mesh = mesh if proxy is None else proxy
    def make(p, target=search_mesh):
        return trimesh.Trimesh(crown_deform(np.asarray(target.vertices), base, up, right, fwd, p, ramp), target.faces, process=False)
    def score(p):
        r = np.sort(silhouette_iou(make(p), views, keep)); r = r[~np.isnan(r)]
        # One inconsistent photo (hair moved, strong tilt) must not drive the
        # crown: drop the worst view when there are enough.
        return float(np.mean(r[1:] if len(r) >= 6 else r))
    p = np.ones(4 if split_depth else 3); best = score(p); start = best; evals = 1
    for step in steps:
        improved = True
        while improved:
            improved = False
            for k in active:
                for sgn in (1, -1):
                    q = p.copy(); q[k] += sgn*step
                    if not bounds[0] <= q[k] <= bounds[1]:continue
                    s = score(q); evals += 1
                    if s > best+1e-4:p, best, improved = q, s, True
    out = make(p, mesh)
    return out, {**{k: float(x) for k, x in zip(names, p)}, 'searched': [names[k] for k in active],
                 'iou_before': start, 'iou_after': best, 'evaluations': evals, 'ramp_mm': ramp,
                 'objective': 'mean IoU without the single worst view (>= 6 views)',
                 'searched_on': 'proxy' if proxy is not None else 'mesh', 'search_faces': int(len(search_mesh.faces))}


FACE_OVAL = (10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377,
             152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109)


def face_detail(mesh, X, ramp=12., noise_steps=4, broad_steps=60, broad_weight=.5, eye_setback=3., samples=3_000_000):
    """Anatomical face detail on the seed, geometry only.

    The CC0 anatomical base (with landmark-placed eyeballs) is warped onto the
    same measured face points as the seed; inside the face oval the seed moves
    along its normals toward that surface: all of the fine detail (eyelids,
    lip edges, nostrils) and ``broad_weight`` of the broader shape difference,
    so the person's measured cheeks and jaw from the seed survive. Falls off to
    zero over ``ramp`` mm at the oval. Returns (mesh, receipt)."""
    import scipy.sparse as sps
    import manifold3d as mf
    from matplotlib.path import Path as MPath
    from .anatomical_fit import load_base, head_region
    from .accessory_fit import eyeballs
    from .cranial_prior import frame
    base, bcorr, _ = load_base(); B, _ = coarse_fit(base, bcorr, X, head_region(base.vertices))
    fr = frame({str(i): X[i] for i in range(len(X))}); balls, _ = eyeballs(X, fr)
    def man(m):return mf.Manifold(mf.Mesh(np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.uint32)))
    src = man(B)
    for b in balls:b.apply_translation(-np.asarray(fr['z'])*eye_setback); src = src+man(b)
    o = src.to_mesh(); S = trimesh.Trimesh(np.asarray(o.vert_properties)[:, :3], np.asarray(o.tri_verts), process=False)
    up, right, fwd = head_axes(X); ears = X[[234, 454]].mean(0)
    plane = lambda p:np.c_[p@right, p@up]
    outline = plane(X[list(FACE_OVAL)]); oval = MPath(outline)
    v = np.asarray(mesh.vertices); n = mesh.vertex_normals
    inside = oval.contains_points(plane(v)) & ((v-ears)@fwd > 0)
    edge = np.vstack([np.linspace(outline[i], outline[(i+1) % len(outline)], 20) for i in range(len(outline))])
    s_ = np.clip(cKDTree(edge).query(plane(v))[0]/ramp, 0, 1); w = np.where(inside, s_*s_*(3-2*s_), 0.)
    sp, fi = trimesh.sample.sample_surface(S, samples, seed=0); sn = S.face_normals[fi]
    near = ((sp-ears)@fwd > -10) & oval.contains_points(plane(sp), radius=-30)
    sp, sn = sp[near], sn[near]; idx = np.flatnonzero(w > 0)
    dd, j = cKDTree(sp).query(v[idx]); q, nq = sp[j], sn[j]
    den = np.einsum('ij,ij->i', n[idx], nq)
    off = np.einsum('ij,ij->i', q-v[idx], nq)/np.where(np.abs(den) > .3, den, np.inf)
    ok = (dd < 10) & np.isfinite(off) & (np.abs(off) < 8)
    disp = np.zeros(len(v)); disp[idx[ok]] = off[ok]; wv = np.zeros(len(v)); wv[idx[ok]] = w[idx][ok]
    e = mesh.edges_unique
    A = sps.coo_matrix((np.ones(2*len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(len(v),)*2).tocsr()
    Wm = sps.diags(1/np.maximum(np.asarray(A.sum(1)).ravel(), 1))@A
    def smooth(x, k):
        for _ in range(k):x = .5*x+.5*(Wm@x)
        return x
    disp = smooth(disp, noise_steps); low = smooth(disp, broad_steps)
    final = broad_weight*low+(disp-low)
    out = trimesh.Trimesh(v+(wv*final)[:, None]*n, mesh.faces, process=False)
    flips = int((np.einsum('ij,ij->i', out.face_normals, mesh.face_normals) <= 0).sum())
    if flips:   # hold back any folded neighbourhood
        bad = np.unique(mesh.faces[np.einsum('ij,ij->i', out.face_normals, mesh.face_normals) <= 0])
        vv = np.asarray(out.vertices).copy(); vv[bad] = v[bad]; out = trimesh.Trimesh(vv, mesh.faces, process=False)
    moved = np.abs(wv*final)[wv > 0]
    return out, {'source': 'CC0 anatomical base + landmark eyeballs, warped to the measured face points',
                 'face_vertices': int((w > 0).sum()), 'moved_mm_p50': float(np.percentile(moved, 50)) if len(moved) else 0.,
                 'moved_mm_p95': float(np.percentile(moved, 95)) if len(moved) else 0., 'folds_held': flips,
                 'broad_weight': broad_weight, 'note': 'Face fine detail is anatomical, placed by measurements; not photo-measured relief.'}


def plausibility(mesh, corr):
    """Is the neural seed a head, or a relief? Very dark, noisy or blurred
    photographs make single-image engines output a face on a slab. Measured
    above the ears in the seed's own landmark frame."""
    v = np.asarray(mesh.vertices); P = landmark_points(v, np.asarray(mesh.faces), corr)
    up, right, fwd = head_axes(P); ear = P[[234, 454]].mean(0); top = v[(v-ear)@up > 0]
    facew = float(np.linalg.norm(P[454]-P[234]))
    if len(top) < 100 or facew <= 0:return False, {'reason': 'no cranium above the ears'}
    ratio = float(np.ptp(top@fwd)/max(np.ptp(top@right), 1e-9)); behind = float(-((top-ear)@fwd).min()/facew)
    ok = ratio >= 1. and behind >= .6
    return ok, {'depth_to_breadth': ratio, 'behind_ear_depth_face_widths': behind,
                'accepted': ok, 'rule': 'depth/breadth >= 1.0 and behind-ear depth >= 0.6 face widths'}


def anatomical_seed(X):
    """Fallback seed: the CC0 anatomical base warped onto the measured face
    points (no neural engine). Returns (mesh, corr)."""
    from .anatomical_fit import load_base, head_region
    base, corr, _ = load_base(); warped, _ = coarse_fit(base, corr, X, head_region(base.vertices))
    return warped, corr


def flat_base(mesh, X, height_below_chin):
    """Cut the neck with an exact plane perpendicular to head-up, so the
    print stands on a true flat face. Returns (mesh, receipt)."""
    import manifold3d as mf
    up, _, _ = head_axes(X); offset = float(X[CHIN]@up-height_below_chin)
    M = mf.Manifold(mf.Mesh(np.asarray(mesh.vertices, np.float32), np.asarray(mesh.faces, np.uint32)))
    cut = M.trim_by_plane(up.tolist(), offset)
    if cut.is_empty() or cut.status() != mf.Error.NoError:raise ValueError('Flat base cut failed')
    out = cut.to_mesh(); res = trimesh.Trimesh(np.asarray(out.vert_properties)[:, :3], np.asarray(out.tri_verts), process=False)
    base = res.vertices@up < offset+1e-3
    area = float(res.area_faces[(base[res.faces].all(1))].sum())
    return res, {'plane_below_chin_mm': float(height_below_chin), 'base_area_mm2': area,
                 'watertight': bool(res.is_watertight)}


def fit(seed, seed_corr, X, views, neck_mm=110., pitch=1.4, refine_iterations=8, ramp=40., face_budget=240_000, neck_radius=72., refine_smooth=None, detail=True):
    """Full seed-first modification. seed: neural mesh in its own frame;
    seed_corr: landmark correspondence on it; X: evidence face points (mm);
    views: [{'projection', 'label'}] or [{'projection', 'mask'}] (labels
    then come from the subject mask and the aligned seed). Returns (mesh, receipt)."""
    import time
    from .face_prior import CONTOUR
    clock = [time.perf_counter()]; timing = {}
    def lap(name):clock.append(time.perf_counter()); timing[name] = round(clock[-1]-clock[-2], 2)
    w = np.ones(len(X), bool); w[list(CONTOUR)] = False
    aligned, r_sim = similarity(seed, seed_corr, X, w)
    if not r_sim['proper_rotation']:raise ValueError('Seed alignment needs a reflection; landmarks are mirrored')
    up, _, _ = head_axes(X); chin = X[CHIN]@up
    keep_solid = neck_keep(X, neck_mm, neck_radius)
    views = seed_labels([{**v, 'X': X} if 'label' not in v else v for v in views], aligned, neck_keep(X, neck_mm, neck_radius, margin=8.))
    P = landmark_points(np.asarray(aligned.vertices), np.asarray(aligned.faces), seed_corr)
    if aligned.is_watertight:
        # Exact plane cut below the neck first: a full-body seed (anatomical
        # fallback) or a long torso would otherwise need a huge voxel grid.
        try:aligned, _ = flat_base(aligned, X, neck_mm+20.)
        except ValueError:pass
    # Native CAD triangle budget: choose the finest voxel pitch that fits
    # (faces scale ~ pitch^-2), never decimate.
    best_solid = None; tried = []
    for _ in range(4):
        solid = solidify(aligned, pitch, keep_solid); tried.append((round(pitch, 3), len(solid.faces)))
        if len(solid.faces) <= face_budget and (best_solid is None or len(solid.faces) > len(best_solid[1].faces)):
            best_solid = (pitch, solid, dict(solidify.last))
        if .9*face_budget <= len(solid.faces) <= face_budget:break
        pitch = max(pitch*np.sqrt(len(solid.faces)/(.96*face_budget)), .75)
    if best_solid is None:raise ValueError('Seed solid exceeds the triangle budget')
    pitch, solid = best_solid[:2]
    fill = best_solid[2]
    lap('solidify')
    corr, transfer_mm = transfer(P, solid)
    region = np.asarray(solid.vertices)@up > chin-(neck_mm-5)
    warped, r_coarse = coarse_fit(solid, corr, X, region); lap('coarse_fit')
    keep_eval = neck_keep(X, neck_mm-10, neck_radius, margin=-2.)
    proxy_solid = solidify(aligned, max(3.5, pitch), keep_solid)
    proxy_corr, _ = transfer(P, proxy_solid, samples=500_000)
    proxy, _ = coarse_fit(proxy_solid, proxy_corr, X, np.asarray(proxy_solid.vertices)@up > chin-(neck_mm-5))
    # Fewer than three views cannot see crown depth: keep the seed's own depth.
    few = len(views) < 3
    crowned, r_crown = crown_fit(warped, X, views, keep_eval, ramp, proxy=proxy,
                                 search=('height', 'breadth') if few else None); lap('crown_fit')
    # Refine moves only above the neck cut, with displacement smoothing that
    # spans ~20 mm whatever the pitch: outline correction, not new bumps.
    region = np.asarray(crowned.vertices)@up > chin-(neck_mm-25)
    smooth = (20./pitch)**2 if refine_smooth is None else refine_smooth
    final, r_ref = refine(crowned, corr, X, views, region, iterations=refine_iterations, step=1., smooth=smooth); lap('refine')
    r_detail = None
    if detail:final, r_detail = face_detail(final, X); lap('face_detail')
    final, r_base = flat_base(final, X, neck_mm-8.); lap('flat_base')
    per_view = silhouette_iou(final, views, keep_eval); lap('score')
    return final, {'method': 'seed_first_neural_then_evidence', 'timing_s': timing,
                   'similarity': r_sim, 'solid': {'pitch_mm': pitch, 'pitch_search': tried, 'volume_mm3': float(solid.volume), 'fill': fill, 'vertices': int(len(solid.vertices)),
                   'watertight': bool(solid.is_watertight), 'landmark_transfer_max_mm': transfer_mm},
                   'coarse': r_coarse, 'crown': r_crown, 'refine': {**{k: v for k, v in r_ref.items() if k != 'mean_known_pixel_iou'}, 'smooth': smooth},
                   'flat_base': r_base, 'face_detail': r_detail, 'per_view_iou': [None if np.isnan(x) else round(float(x), 4) for x in per_view],
                   'mean_iou': float(np.nanmean(per_view)), 'watertight': bool(final.is_watertight),
                   'correspondence': corr,
                   'limitations': 'Unseen regions come from the single-image seed and are not measured. '
                                  'Crown scaling is a 3-parameter silhouette fit, not hair thickness.'}
