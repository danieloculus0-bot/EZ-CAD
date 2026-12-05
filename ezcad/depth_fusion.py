"""Per-view depth maps fused into a signed distance field, then re-extracted.

The normal-search refinement (``photo_refine``) moves the vertices of a
fixed mesh. That is robust but cannot represent detail finer than its
triangles, and fine meshes fold. This stage instead:

1. Raycasts the coarse surface into every calibrated view (depth, normal).
2. For a grid of pixels per reference view, sweeps depth hypotheses along
   the pixel ray around the coarse depth. Each hypothesis is a small plane
   tilted to the coarse surface normal; the reference patch is fixed and is
   compared by ZNCC with up to four angular source views where the coarse
   surface is visible. Score = mean of the best two sources.
3. Keeps confident, distinctive, sub-sample-refined depths that at least two
   other views' depth maps reproduce within tolerance (multi-view geometric
   consistency).
4. Fuses them into a truncated signed distance field on a fine grid,
   weighted by confidence and viewing angle. The coarse surface contributes
   a weak prior everywhere, so unobserved regions keep the coarse geometry
   and are labelled inferred rather than observed.
5. Extracts the zero level set with marching cubes, keeps the main closed
   component and simplifies to the face budget.

A fresh surface is extracted, so there are no folds. Everything is local and
transient; nothing here is learned or template-based.
"""
import cv2
import numpy as np
import trimesh
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes

GRID = 5            # patch samples per side
SPACING = 1.5       # minimum patch sample spacing, reference pixels


def _rays(P, uv):
    M = P[:, :3]; C = -np.linalg.solve(M, P[:, 3])
    d = np.linalg.solve(M, np.c_[uv, np.ones(len(uv))].T).T
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    if (P[2]@np.r_[C+d[0], 1.]) < (P[2]@np.r_[C, 1.]):d = -d
    return C, d


def _id_buffer(mesh, P, shape):
    h, w = shape; v = np.asarray(mesh.vertices); f = np.asarray(mesh.faces)
    q = v@P[:, :3].T+P[:, 3]
    if np.any(q[:, 2] <= 0):raise ValueError('Surface behind a fusion camera')
    uv = q[:, :2]/q[:, 2:]; depth = q[f, 2].mean(1)
    C = -np.linalg.solve(P[:, :3], P[:, 3])
    front = np.flatnonzero(np.einsum('ij,ij->i', mesh.face_normals, C-mesh.triangles_center) > 0)
    order = front[np.argsort(-depth[front])]
    ids = np.full((h, w), -1, np.int32); fixed = np.round(uv*16).astype(np.int32)
    for k in order:
        cv2.fillConvexPoly(ids, fixed[f[k]], (int(k),), lineType=cv2.LINE_8, shift=4)
    return ids


def _cast(mesh, P, ids, uv):
    """Ray length to the coarse surface and its face normal at pixels uv."""
    h, w = ids.shape; x = np.clip(np.rint(uv[:, 0]).astype(int), 0, w-1); y = np.clip(np.rint(uv[:, 1]).astype(int), 0, h-1)
    face = ids[y, x]; C, d = _rays(P, uv)
    lam = np.full(len(uv), np.nan); n = np.zeros((len(uv), 3))
    ok = face >= 0
    fn = mesh.face_normals[face[ok]]; a = mesh.vertices[mesh.faces[face[ok], 0]]
    den = np.einsum('ij,ij->i', fn, d[ok])
    good = den < -1e-3
    lam_ok = np.full(ok.sum(), np.nan); lam_ok[good] = np.einsum('ij,ij->i', fn[good], a[good]-C)/den[good]
    lam[ok] = lam_ok; n[ok] = fn
    return lam, n, d, C


def _sample(img, uv):
    flat = uv.reshape(-1, 2).astype(np.float32); n = len(flat)
    rows = int(np.ceil(n/16384)); pad = rows*16384-n
    flat = np.vstack([flat, np.full((pad, 2), -10, np.float32)]).reshape(rows, 16384, 2)
    out = cv2.remap(img, flat[..., 0], flat[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan)
    return out.ravel()[:n].reshape(uv.shape[:-1])


def _zncc(a, b):
    a = a-np.nanmean(a, -1, keepdims=True); b = b-np.nanmean(b, -1, keepdims=True)
    num = np.nanmean(a*b, -1); den = np.sqrt(np.nanmean(a*a, -1)*np.nanmean(b*b, -1))
    return np.where(den > 1e-6, num/np.maximum(den, 1e-6), -1)


def _depth_map(ref, mesh, images, masks, Ps, ids, step_px, search, step, sources, min_ncc, spacing=SPACING, distinct=None, chunk=3000):
    P = Ps[ref]; img = images[ref]; h, w = img.shape
    ys, xs = np.mgrid[step_px//2:h:step_px, step_px//2:w:step_px]
    keep = masks[ref][ys, xs]
    uv = np.c_[xs[keep], ys[keep]].astype(float)
    lam0, n, d, C = _cast(mesh, P, ids[ref], uv)
    ok = np.isfinite(lam0); uv, lam0, n, d = uv[ok], lam0[ok], n[ok], d[ok]
    g = (np.arange(GRID)-(GRID-1)/2)*spacing; gx, gy = [a.ravel() for a in np.meshgrid(g, g)]
    offsets = np.arange(-search, search+step/2, step); K = len(offsets)
    out_lam = np.full(len(uv), np.nan); out_conf = np.zeros(len(uv))
    for s0 in range(0, len(uv), chunk):
        sl = slice(s0, min(len(uv), s0+chunk)); m = sl.stop-sl.start
        pu = uv[sl][:, None, :]+np.stack([gx, gy], -1)[None]                     # (m, G, 2)
        _, pd = _rays(P, pu.reshape(-1, 2)); pd = pd.reshape(m, -1, 3)
        refv = _sample(img, pu)                                                    # (m, G)
        X = C+(lam0[sl][:, None]+offsets[None])[..., None]*d[sl][:, None, :]       # (m, K, 3)
        nn = n[sl]
        t = np.einsum('mi,mki->mk', nn, X-C)[:, :, None]/np.einsum('mi,mgi->mg', nn, pd)[:, None, :]
        Y = C+t[..., None]*pd[:, None, :, :]                                       # (m, K, G, 3)
        scores = []
        for s in sources:
            Q = Ps[s]; q = Y@Q[:, :3].T+Q[:, 3]; suv = q[..., :2]/q[..., 2:]
            # Visibility of the coarse point in this source.
            c = X[:, K//2]; qc = c@Q[:, :3].T+Q[:, 3]; cuv = qc[:, :2]/qc[:, 2:]
            hh, ww = ids[s].shape
            xi = np.clip(np.rint(cuv[:, 0]).astype(int), 0, ww-1); yi = np.clip(np.rint(cuv[:, 1]).astype(int), 0, hh-1)
            lam_s, _, _, Cs = _cast(mesh, Q, ids[s], cuv)
            vis = np.isfinite(lam_s) & (np.abs(np.linalg.norm(c-Cs, axis=1)-lam_s) < 2*search) & masks[s][yi, xi]
            val = _sample(images[s], suv)
            sc = _zncc(np.broadcast_to(refv[:, None, :], val.shape), val)
            sc[~vis] = np.nan; scores.append(sc)
        S = np.stack(scores, 1)                                                     # (m, src, K)
        valid = np.isfinite(S).sum(1)
        S = np.where(np.isfinite(S), S, -2); S = np.sort(S, 1)[:, -2:].mean(1)      # best two
        S[valid < 2] = -2
        k = np.argmax(S, 1); r = np.arange(m); best = S[r, k]
        far = np.abs(offsets[None]-offsets[k][:, None]) > (distinct or 3*step)
        margin = best-np.where(far, S, -2).max(1)
        km, kp = np.clip(k-1, 0, K-1), np.clip(k+1, 0, K-1); a, b, c2 = S[r, km], best, S[r, kp]
        den = a-2*b+c2; sub = np.where((k > 0) & (k < K-1) & (den < -1e-9), .5*(a-c2)/np.where(den < -1e-9, den, -1), 0)
        texture = np.nanstd(refv, 1)
        good = (best >= min_ncc) & (margin >= .03) & (k > 0) & (k < K-1) & (texture >= 2)
        out_lam[sl] = np.where(good, lam0[sl]+(offsets[k]+np.clip(sub, -.5, .5)*step), np.nan)
        out_conf[sl] = np.where(good, best, 0)
    return {'uv': uv, 'lam': out_lam, 'conf': out_conf, 'dir': d, 'center': C, 'step_px': step_px}


def _consistent(maps, Ps, shapes, tol):
    """Keep depths that at least two other views' depth maps reproduce."""
    lookup = []
    for dm, (h, w) in zip(maps, shapes):
        grid = np.full(((h+dm['step_px']-1)//dm['step_px'], (w+dm['step_px']-1)//dm['step_px']), np.nan)
        gi = (dm['uv']//dm['step_px']).astype(int); grid[gi[:, 1], gi[:, 0]] = dm['lam']; lookup.append(grid)
    for i, dm in enumerate(maps):
        X = dm['center']+dm['lam'][:, None]*dm['dir']; support = np.zeros(len(X), int)
        for j, other in enumerate(maps):
            if j == i:continue
            q = X@Ps[j][:, :3].T+Ps[j][:, 3]; uv = q[:, :2]/q[:, 2:]
            gi = np.floor(uv/other['step_px']).astype(int); grid = lookup[j]
            inside = np.isfinite(uv).all(1) & (gi[:, 0] >= 0) & (gi[:, 1] >= 0) & (gi[:, 0] < grid.shape[1]) & (gi[:, 1] < grid.shape[0])
            lam = np.full(len(X), np.nan); lam[inside] = grid[gi[inside, 1], gi[inside, 0]]
            _, d = _rays(Ps[j], np.where(inside[:, None], uv, 0))
            Y = other['center']+lam[:, None]*d
            support += (np.linalg.norm(X-Y, axis=1) < tol)
        dm['lam'] = np.where(support >= 2, dm['lam'], np.nan)
        dm['support'] = support
    return maps


def fuse(mesh, views, voxel=None, search=None, face_budget=240000, max_side=1600, relax=20, field_sigma=.8):
    """Refine a closed coarse surface from calibrated photos via depth-map SDF fusion.

    ``views``: dicts with ``gray``, ``mask`` and ``projection`` (as photo_refine).
    Returns (mesh, receipt) or raises ValueError when evidence is insufficient.
    """
    if not mesh.is_volume:raise ValueError('Depth fusion requires a closed coarse surface')
    if not 3 <= len(views) <= 48:raise ValueError('Depth fusion requires 3–48 calibrated views')
    unit = float(max(mesh.extents)); voxel = voxel or unit/220; search = search or max(.011*unit, 2.5*voxel)
    step = search/12; trunc = 3*voxel+search/3
    images, masks, Ps = [], [], []
    for v in views:
        g = np.asarray(v['gray']); m = np.asarray(v['mask'], bool); P = np.asarray(v['projection'], float)
        s = min(1., max_side/max(g.shape))
        if s < 1:
            A = np.array([[s, 0, (s-1)/2], [0, s, (s-1)/2], [0, 0, 1.]]); P = A@P
            g = cv2.resize(g, (round(g.shape[1]*s), round(g.shape[0]*s)), interpolation=cv2.INTER_AREA)
            m = cv2.resize(m.astype(np.uint8), (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST).astype(bool)
        images.append(cv2.GaussianBlur(g.astype(np.float32), (0, 0), .7))
        masks.append(cv2.erode(m.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)); Ps.append(P)
    # A strongly relaxed (volume-preserving) coarse surface: its folds and
    # crease flaps must not decide where depth is searched.
    smooth = mesh.copy(); trimesh.smoothing.filter_taubin(smooth, iterations=relax)
    ids = [_id_buffer(smooth, P, im.shape) for P, im in zip(Ps, images)]
    centers = np.array([-np.linalg.solve(P[:, :3], P[:, 3]) for P in Ps]); mid = mesh.centroid
    rays = centers-mid; rays /= np.linalg.norm(rays, axis=1, keepdims=True)
    maps = []
    for i in range(len(Ps)):
        ang = np.degrees(np.arccos(np.clip(rays@rays[i], -1, 1)))
        cand = [j for j in np.argsort(np.abs(ang-20)) if j != i and 6 <= ang[j] <= 50][:4]
        if len(cand) < 2:
            maps.append(None);continue
        footprint = np.linalg.norm(centers[i]-mid)/np.linalg.norm(np.cross(Ps[i][0, :3], Ps[i][2, :3]))*np.linalg.norm(Ps[i][2, :3])**2
        step_px = int(np.clip(round(1.4*voxel/footprint), 1, 4))
        # Patch spans a fixed physical size (about 3 voxels), not fixed pixels.
        spacing = max(SPACING, .75*voxel/footprint)
        maps.append(_depth_map(i, smooth, images, masks, Ps, ids, step_px, search, step, cand, .6, spacing, max(3*step, .6*voxel)))
    used = [i for i, dm in enumerate(maps) if dm is not None]
    if len(used) < 3:raise ValueError('Too few views with angular depth partners')
    _consistent([maps[i] for i in used], [Ps[i] for i in used], [images[i].shape for i in used], 2*voxel)
    samples = int(sum(np.isfinite(maps[i]['lam']).sum() for i in used))
    if samples < 2000:raise ValueError('Insufficient consistent multi-view depth samples')
    # Grid and coarse signed distance (negative inside).
    lo = mesh.bounds[0]-4*trunc; hi = mesh.bounds[1]+4*trunc
    shape = np.ceil((hi-lo)/voxel).astype(int)+1
    if np.prod(shape) > 40_000_000:raise ValueError('Fusion grid exceeds memory budget')
    pts, fidx = trimesh.sample.sample_surface_even(smooth, int(np.clip(smooth.area/(.25*voxel)**2, 2e5, 1.5e6)))
    pn = smooth.face_normals[fidx]; tree = cKDTree(pts)
    axes = [lo[a]+voxel*np.arange(shape[a]) for a in range(3)]
    G = np.stack(np.meshgrid(*axes, indexing='ij'), -1).reshape(-1, 3)
    # Inside/outside from occupancy, not from nearest-sample normals, which
    # flip near creases: mark the surface shell, flood the exterior from the
    # grid border, everything else is interior.
    shell = np.zeros(shape, bool)
    cell = np.clip(np.floor((pts-lo)/voxel+.5).astype(int), 0, shape-1); shell[cell[:, 0], cell[:, 1], cell[:, 2]] = True
    approx = ndimage.distance_transform_edt(~shell).ravel()*voxel
    shell = ndimage.binary_dilation(shell)
    lab, _ = ndimage.label(~shell)
    border = np.unique(np.r_[lab[0].ravel(), lab[-1].ravel(), lab[:, 0].ravel(), lab[:, -1].ravel(), lab[:, :, 0].ravel(), lab[:, :, -1].ravel()])
    outside = np.isin(lab, border[border > 0]).ravel()
    inside = ~outside & ~shell.ravel()
    # Exact distances only in the narrow band that fusion actually uses.
    reach = trunc+search+2*voxel
    cand = np.flatnonzero(approx <= reach+voxel)
    dist = np.full(len(G), np.inf); idx = np.zeros(len(G), int)
    dist[cand], idx[cand] = tree.query(G[cand], distance_upper_bound=reach+voxel, workers=-1)
    near = np.isfinite(dist)
    sign = np.where(outside, 1., np.where(inside, -1., 0.))
    # Only inside the shell itself is the sample normal consulted.
    shellv = sign == 0
    nn = near & shellv
    sign[nn] = np.sign(np.einsum('ij,ij->i', G[nn]-pts[idx[nn]], pn[idx[nn]]))
    sign[shellv & ~near] = 1.
    coarse = sign*np.where(near, dist, np.maximum(approx, reach))
    # Depth-map TSDF in the band.
    band = np.flatnonzero(near & (np.abs(coarse) <= trunc+search))
    num = np.zeros(len(band)); den = np.zeros(len(band)); B = G[band]
    for i in used:
        dm = maps[i]; P = Ps[i]; h, w = images[i].shape; sp = dm['step_px']
        grid = np.full(((h+sp-1)//sp, (w+sp-1)//sp), np.nan); conf = np.zeros_like(grid)
        gi = (dm['uv']//sp).astype(int); grid[gi[:, 1], gi[:, 0]] = dm['lam']; conf[gi[:, 1], gi[:, 0]] = dm['conf']
        q = B@P[:, :3].T+P[:, 3]; uv = q[:, :2]/q[:, 2:]
        g = np.floor(uv/sp).astype(int)
        inside = (q[:, 2] > 0) & (g[:, 0] >= 0) & (g[:, 1] >= 0) & (g[:, 0] < grid.shape[1]) & (g[:, 1] < grid.shape[0])
        lam = np.full(len(B), np.nan); cf = np.zeros(len(B))
        lam[inside] = grid[g[inside, 1], g[inside, 0]]; cf[inside] = conf[g[inside, 1], g[inside, 0]]
        r = np.linalg.norm(B-dm['center'], axis=1)
        sdf = lam-r                                   # positive: voxel in front of the observed surface
        use = np.isfinite(sdf) & (sdf > -trunc)
        wgt = cf[use]
        num[use] += wgt*np.clip(sdf[use], -trunc, trunc); den[use] += wgt
    prior = .05
    fused = coarse.copy()
    fused[band] = (num+prior*np.clip(coarse[band], -trunc, trunc))/(den+prior)
    observed = np.zeros(len(G), bool); observed[band] = den > .5
    field = fused.reshape(shape)
    if field_sigma:
        # Suppress per-sample depth noise (about a voxel) before extraction.
        field = ndimage.gaussian_filter(np.clip(field, -trunc, trunc), field_sigma)
    v, f, _, _ = marching_cubes(field, 0., spacing=(voxel,)*3, gradient_direction='descent', allow_degenerate=False)
    out = trimesh.Trimesh(v+lo, f, process=True)
    parts = out.split(only_watertight=True)
    if not len(parts):raise ValueError('Fused surface is not closed')
    out = max(parts, key=lambda p: p.volume)
    if out.volume < 0:out.invert()
    if len(out.faces) > face_budget:
        import manifold3d
        man = manifold3d.Manifold(manifold3d.Mesh(np.asarray(out.vertices, np.float32), np.asarray(out.faces, np.uint32)))
        tol = .05*voxel
        while True:
            simple = man.simplify(tol); mm = simple.to_mesh()
            if len(mm.tri_verts) <= face_budget or tol > voxel:break
            tol *= 1.6
        out = trimesh.Trimesh(np.asarray(mm.vert_properties)[:, :3], np.asarray(mm.tri_verts), process=True)
    if not out.is_volume:raise ValueError('Fused surface failed closed-volume check')
    # Evidence label per output vertex: near an observed voxel or not.
    ob = cKDTree(G[observed]) if observed.any() else None
    status = np.full(len(out.vertices), 'inferred', object)
    if ob is not None:
        dv, _ = ob.query(out.vertices, distance_upper_bound=1.5*voxel); status[np.isfinite(dv)] = 'observed'
    return out, {'method': 'plane_sweep_depth_maps_tsdf_fusion', 'voxel': voxel, 'truncation': trunc,
                 'search': search, 'views_with_depth': len(used), 'consistent_depth_samples': samples,
                 'triangles': len(out.faces), 'observed_vertex_fraction': float((status == 'observed').mean()),
                 'vertex_evidence': status, 'units': 'reconstruction units (millimetres only when cameras are metric)',
                 'physical_accuracy_verified': False,
                 'limitations': 'Calibrated undistorted views of one static shape; Lambertian texture assumed; '
                                'regions without consistent depth keep the coarse surface and are labelled inferred.'}
