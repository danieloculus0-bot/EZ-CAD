"""Multi-view photo-consistency refinement of a closed silhouette envelope.

The visual hull can only be too large: silhouettes never reveal concavities
such as eye sockets, the nasal-cheek junction or the inside of an ear. This
module treats the hull as a conservative starting envelope and searches,
for every surface vertex, along its (smoothed) normal for the depth at which
all photographs that see it agree.

Evidence per vertex
    * the reference view is the most frontal unoccluded view;
    * up to four source views at 4–50 degrees from the reference;
    * a 7x7 tangent-plane patch is projected into each view and compared by
      zero-mean normalised cross-correlation (exposure and gain invariant);
    * the score at a depth is the mean of the two best source correlations,
      so one occluded or specular source cannot veto or fabricate a match.

A vertex counts as observed only if the best score is high, clearly better
than the alternatives along the search line, not at the search boundary,
and its reference patch has texture. Offsets are then fused by a
confidence-weighted, robust Laplacian solve over the mesh. Vertices without
nearby evidence stay on the hull and are reported as inferred, never as
observed. Inward carving is allowed up to ``search_in`` (a fraction of the
envelope extent); outward correction is limited to ``search_out`` because a silhouette envelope is
only exceeded through camera error.

Everything is local and transient. No learned model and no template.
"""
import cv2
import numpy as np
import trimesh
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import spsolve

PATCH = 7


def _center(P):
    return -np.linalg.solve(P[:, :3], P[:, 3])


def _depth_buffer(mesh, P, shape, limit=800):
    """Approximate per-pixel nearest-surface depth (face-mean depth, painter order)."""
    h, w = shape; s = min(1., limit/max(h, w))
    A = np.array([[s, 0, (s-1)/2], [0, s, (s-1)/2], [0, 0, 1.]]); Q = A@P
    v = np.asarray(mesh.vertices); f = np.asarray(mesh.faces)
    q = v@Q[:, :3].T+Q[:, 3]; z = q[:, 2]
    if np.any(z <= 0):
        raise ValueError('Surface behind a refinement camera')
    uv = q[:, :2]/z[:, None]; depth = z[f].mean(1)
    C = _center(P); front = np.flatnonzero(np.einsum('ij,ij->i', mesh.face_normals, C-mesh.triangles_center) > 0)
    order = front[np.argsort(-depth[front])]
    buf = np.full((max(1, round(h*s)), max(1, round(w*s))), np.inf, np.float32)
    fixed = np.round(uv*16).astype(np.int32)
    for k in order:
        cv2.fillConvexPoly(buf, fixed[f[k]], (float(depth[k]),), lineType=cv2.LINE_8, shift=4)
    return buf, Q


def _visible(points, normals, P, buf, Q, mask, tolerance_mm):
    q = points@Q[:, :3].T+Q[:, 3]; z = q[:, 2]; uv = q[:, :2]/z[:, None]
    h, w = buf.shape; x = np.rint(uv[:, 0]).astype(int); y = np.rint(uv[:, 1]).astype(int)
    inside = (x >= 0) & (x < w) & (y >= 0) & (y < h)
    ok = np.zeros(len(points), bool)
    ok[inside] = z[inside] <= buf[y[inside], x[inside]]+tolerance_mm
    ray = _center(P)-points; ray /= np.linalg.norm(ray, axis=1, keepdims=True)
    cos = np.einsum('ij,ij->i', normals, ray)
    # Stay away from silhouette rims, where patches straddle the background.
    q = points@P[:, :3].T+P[:, 3]; px = q[:, :2]/q[:, 2:]
    mh, mw = mask.shape; xi = np.clip(np.rint(px[:, 0]).astype(int), 0, mw-1); yi = np.clip(np.rint(px[:, 1]).astype(int), 0, mh-1)
    return ok & (cos > .25) & mask[yi, xi], cos, ray


def _select(vis, cos, rays, max_sources=4, min_deg=4., max_deg=50.):
    """Per vertex: reference = most frontal visible view, then angular sources."""
    n, m = vis.shape
    slots = np.full((n, 1+max_sources), -1, int)
    score = np.where(vis, cos, -np.inf)
    ref = np.argmax(score, axis=1); has = np.isfinite(score[np.arange(n), ref])
    slots[has, 0] = ref[has]
    r0 = rays[ref, np.arange(n)]
    angle = np.degrees(np.arccos(np.clip(np.einsum('vni,ni->vn', rays, r0), -1, 1))).T
    eligible = vis & (angle >= min_deg) & (angle <= max_deg); eligible[np.arange(n), ref] = False
    order = np.argsort(-np.where(eligible, cos, -np.inf), axis=1)
    for k in range(min(max_sources, m)):
        pick = order[:, k]; ok = eligible[np.arange(n), pick] & has
        slots[ok, 1+k] = pick[ok]
    return slots


def _tangent(normals):
    a = np.where(np.abs(normals[:, :1]) < .9, [[1., 0, 0]], [[0., 1, 0]])
    u = np.cross(normals, a); u /= np.linalg.norm(u, axis=1, keepdims=True)
    return u, np.cross(normals, u)


def _sample(img, uv):
    flat = uv.reshape(-1, 2).astype(np.float32)
    rows = int(np.ceil(len(flat)/16384)); pad = rows*16384-len(flat)
    flat = np.vstack([flat, np.full((pad, 2), -10, np.float32)]).reshape(rows, 16384, 2)
    out = cv2.remap(img, flat[..., 0], flat[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan)
    return out.ravel()[:len(uv.reshape(-1, 2))].reshape(uv.shape[:-1])


def _search(points, normals, slots, images, projections, offsets, footprint, distinct, chunk=3000):
    """ZNCC cost volume along each normal; returns best offset and diagnostics."""
    n = len(points); K = len(offsets)
    u, w = _tangent(normals)
    g = (np.arange(PATCH)-(PATCH-1)/2)
    gu, gw = [a.ravel() for a in np.meshgrid(g, g, indexing='ij')]
    best = np.full(n, np.nan); peak = np.full(n, -1.); margin = np.zeros(n); texture = np.zeros(n); edge = np.zeros(n, bool)
    for start in range(0, n, chunk):
        sl = slice(start, min(n, start+chunk)); m = sl.stop-sl.start
        spacing = 1.25*footprint[sl]
        base = points[sl][:, None, None, :]-offsets[None, :, None, None]*normals[sl][:, None, None, :]
        X = base+(gu[None, None, :, None]*u[sl][:, None, None, :]+gw[None, None, :, None]*w[sl][:, None, None, :])*spacing[:, None, None, None]
        vals = np.full((m, slots.shape[1], K, PATCH*PATCH), np.nan, np.float32)
        for v, (img, P) in enumerate(zip(images, projections)):
            hit = np.argwhere(slots[sl] == v)
            if not len(hit):continue
            q = X[hit[:, 0]]@P[:, :3].T+P[:, 3]
            uv = q[..., :2]/q[..., 2:]
            vals[hit[:, 0], hit[:, 1]] = _sample(img, uv)
        z = vals-np.nanmean(vals, axis=-1, keepdims=True)
        sd = np.sqrt(np.nanmean(z*z, axis=-1))
        zn = z/np.maximum(sd, 1e-6)[..., None]
        ncc = np.nanmean(zn[:, :1]*zn[:, 1:], axis=-1)              # (m, sources, K)
        ncc[~np.isfinite(ncc)] = -1
        ncc = np.sort(ncc, axis=1)[:, -2:].mean(1) if ncc.shape[1] >= 2 else ncc[:, 0]
        k = np.argmax(ncc, axis=1); r = np.arange(m)
        top = ncc[r, k]
        # Distinctiveness: best against the best value a patch-width away
        # (a ~6 mm patch on a head gives a broad correlation peak).
        far = np.abs(offsets[None, :]-offsets[k][:, None]) >= distinct
        alt = np.where(far, ncc, -1).max(1)
        # Parabolic sub-sample refinement.
        km, kp = np.clip(k-1, 0, K-1), np.clip(k+1, 0, K-1)
        a, b, c = ncc[r, km], top, ncc[r, kp]
        den = a-2*b+c; d = np.where((k > 0) & (k < K-1) & (den < -1e-9), .5*(a-c)/np.where(den < -1e-9, den, -1), 0)
        step = offsets[1]-offsets[0]
        best[sl] = offsets[k]+np.clip(d, -.5, .5)*step; peak[sl] = top; margin[sl] = top-alt
        texture[sl] = np.nan_to_num(sd[r, 0, k]); edge[sl] = (k == 0) | (k == K-1)
    return best, peak, margin, texture, edge


def _laplacian(mesh):
    e = mesh.edges_unique; n = len(mesh.vertices)
    A = coo_matrix((np.ones(2*len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
    return diags(np.asarray(A.sum(1)).ravel())-A, A


def _regularize(L, target, weight, smooth=3., prior=.02, scale_mm=1., iterations=3):
    """Confidence-weighted robust smoothing; unsupported vertices relax to the envelope."""
    w = weight.copy(); value = np.zeros_like(target)
    for _ in range(iterations):
        A = diags(w+prior)+smooth*L
        value = spsolve(A.tocsc(), w*np.nan_to_num(target))
        r = np.where(weight > 0, np.abs(value-np.nan_to_num(target)), 0)
        w = weight/(1+(r/scale_mm)**2)
    return value


# Search ranges as fractions of the envelope's longest extent, so metric and
# relative (unscaled) reconstructions behave identically. For a ~277 mm head
# and neck these are 16 mm inward, 2 mm outward, 0.5 mm steps.
SEARCH_IN, SEARCH_OUT, STEP, DISTINCT = .058, .0072, .0018, .011


def refine(mesh, views, search_in=SEARCH_IN, search_out=SEARCH_OUT, step=STEP, edge_mm=None, passes=8,
           min_ncc=.5, min_margin=.05, min_texture=2., face_budget=250000, smooth=1.):
    """Refine a closed envelope from calibrated photographs.

    ``views``: list of dicts with ``gray`` (uint8 HxW), ``mask`` (bool HxW)
    and ``projection`` (3x4, world units to pixels, undistorted). Search
    ranges are fractions of the envelope extent. Returns (mesh, receipt).
    Raises ValueError if evidence is insufficient.
    """
    if not mesh.is_volume:raise ValueError('Refinement requires a closed positive-volume envelope')
    if not 3 <= len(views) <= 48:raise ValueError('Refinement requires 3–48 calibrated photographs')
    if not 0 < step <= .01 or not 0 < search_in <= .15 or not 0 <= search_out <= .05:raise ValueError('Invalid refinement search range')
    unit = float(max(mesh.extents))
    search_in_mm, search_out_mm, step_mm = search_in*unit, search_out*unit, step*unit
    images = []; projections = []; masks = []
    for v in views:
        g = np.asarray(v['gray']); m = np.asarray(v['mask'], bool); P = np.asarray(v['projection'], float)
        if g.ndim != 2 or g.shape != m.shape or P.shape != (3, 4) or not np.isfinite(P).all():raise ValueError('Invalid refinement view')
        # Mild blur suppresses JPEG blocking and sensor noise before correlation.
        images.append(cv2.GaussianBlur(g.astype(np.float32), (0, 0), .8)); projections.append(P)
        masks.append(cv2.erode(m.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool))
    out = mesh.copy()
    extent = float(max(out.extents))
    edge_mm = edge_mm or extent/110
    if len(out.faces) > face_budget:raise ValueError('Envelope exceeds refinement face budget')
    # Conforming midpoint subdivision (no T-junctions) down to the detail scale.
    while out.edges_unique_length.mean() > 1.2*edge_mm and 4*len(out.faces) <= face_budget:
        out = out.subdivide()
    if not out.is_volume:raise ValueError('Subdivision broke the closed envelope')
    # Volume-preserving Taubin relaxation removes the marching-cubes staircase
    # and its sliver triangles, whose normals are too unstable to displace.
    trimesh.smoothing.filter_taubin(out, lamb=.5, nu=.53, iterations=6)
    if not out.is_volume:raise ValueError('Envelope relaxation failed')
    receipts = []
    L, A = _laplacian(out)
    total = np.zeros(len(out.vertices))
    # Bounded increments: each pass moves at most ~half an edge, then normals,
    # visibility and evidence are recomputed. Deep concavities form gradually
    # instead of folding the surface in one large step.
    max_move = .5*edge_mm
    ranges = [(search_out_mm, search_in_mm)]*min(passes, 2)+[(search_out_mm, .5*search_in_mm)]*max(0, passes-2)
    observed = np.zeros(len(out.vertices), bool)
    for out_mm, in_mm in ranges:
        smoothed = out.copy(); trimesh.smoothing.filter_taubin(smoothed, iterations=10)
        normals = np.asarray(smoothed.vertex_normals); points = np.asarray(out.vertices)
        vis = np.zeros((len(views), len(points)), bool); cos = np.zeros_like(vis, float); rays = np.zeros((len(views), len(points), 3))
        for i, (P, m) in enumerate(zip(projections, masks)):
            buf, Q = _depth_buffer(out, P, m.shape)
            vis[i], cos[i], rays[i] = _visible(points, normals, P, buf, Q, m, max(.0072*unit, 2*edge_mm))
        slots = _select(vis.T, cos.T, rays)
        enough = (slots[:, 0] >= 0) & ((slots[:, 1:] >= 0).sum(1) >= 2)
        slots[~enough] = -1
        # Patch spacing follows the reference view's pixel footprint.
        footprint = np.ones(len(points))
        idx = np.flatnonzero(enough)
        for i, P in enumerate(projections):
            sel = idx[slots[idx, 0] == i]
            if len(sel):
                # For P = s*K[R|t]: focal = |P0 x P2| / |P2|^2, depth = q_z / |P2|.
                n2 = np.linalg.norm(P[2, :3]); focal = np.linalg.norm(np.cross(P[0, :3], P[2, :3]))/n2**2
                q = points[sel]@P[:, :3].T+P[:, 3]
                footprint[sel] = q[:, 2]/n2/focal
        offsets = np.arange(-out_mm, in_mm+step_mm/2, step_mm)
        best = np.full(len(points), np.nan); peak = np.full(len(points), -1.); margin = np.zeros(len(points)); texture = np.zeros(len(points)); edge = np.ones(len(points), bool)
        if len(idx):
            b, p, mg, tx, ed = _search(points[idx], normals[idx], slots[idx], images, projections, offsets, footprint[idx], DISTINCT*unit)
            best[idx], peak[idx], margin[idx], texture[idx], edge[idx] = b, p, mg, tx, ed
        good = enough & np.isfinite(best) & (peak >= min_ncc) & (margin >= min_margin) & (texture >= min_texture) & ~edge
        weight = np.where(good, np.clip((peak-min_ncc)/(1-min_ncc), .05, 1)*np.clip(margin/.2, .1, 1), 0.)
        offset = _regularize(L, np.where(good, best, 0.), weight, smooth, scale_mm=.0036*unit)
        offset = np.clip(offset, -out_mm, in_mm)
        # Envelope rule: cumulative outward motion stays within search_out_mm.
        offset = np.maximum(offset, -search_out_mm-total)
        offset = np.clip(offset, -max_move, max_move)
        base = np.asarray(out.vertices); fn = out.face_normals.copy(); accepted = 0.
        frozen = np.zeros(len(points), bool)
        for factor in (1., .5, .25):
            trial_offset = offset.copy()
            for _ in range(12):
                trial = out.copy(); trial.vertices = base-factor*trial_offset[:, None]*normals
                flipped = np.einsum('ij,ij->i', trial.face_normals, fn) < .2
                if not flipped.any():break
                # Relax motion around faces that would fold toward their
                # neighbours' mean; never accept a step that changes
                # surface orientation.
                bad = np.unique(out.faces[flipped])
                ring = np.unique(np.r_[bad, out.edges_unique[np.isin(out.edges_unique, bad).any(1)].ravel()])
                mean = (A@trial_offset)/np.maximum(np.asarray(A.sum(1)).ravel(), 1)
                trial_offset[ring] = .5*trial_offset[ring]+.5*mean[ring]
                trial_offset[bad] *= .5
            else:
                # A few stubborn folds: hold a growing neighbourhood on the
                # envelope instead of discarding the whole step.
                hold = np.unique(out.faces[flipped])
                for _ in range(4):
                    hold = np.unique(np.r_[hold, out.edges_unique[np.isin(out.edges_unique, hold).any(1)].ravel()])
                    trial_offset[hold] = 0
                    trial = out.copy(); trial.vertices = base-factor*trial_offset[:, None]*normals
                    flipped = np.einsum('ij,ij->i', trial.face_normals, fn) < .2
                    if not flipped.any():break
            if flipped.any() or not trial.is_volume:continue
            frozen = np.abs(trial_offset-offset) > .25
            out = trial; offset = trial_offset; accepted = factor; break
        if accepted:total += accepted*offset
        observed |= good
        receipts.append({'search_mm': [-float(out_mm), float(in_mm)], 'vertices': len(points), 'frozen_vertices': int(frozen.sum()),
                         'candidate_vertices': int(enough.sum()), 'supported_vertices': int(good.sum()),
                         'accepted_step': accepted, 'median_inward_mm': float(np.median(offset[good])) if good.any() else 0.,
                         'max_inward_mm': float(offset.max()), 'max_outward_mm': float(-offset.min())})
        if not accepted:break
        # Converged: nothing supported still wants to move appreciably.
        # Most supported vertices are usually already right, so test the
        # fraction that still wants to move, not a percentile of all of them.
        if good.any() and np.mean(np.abs(offset[good]) > .25*max_move) < .002:break
    if not observed.any() or not receipts[0]['accepted_step']:
        raise ValueError('Insufficient consistent multi-view photographic evidence')
    # Observed = evidence within two rings; everything else is inferred.
    _, A = _laplacian(out)
    near = observed.astype(float)
    for _ in range(2):near = np.maximum(near, (A@near > 0).astype(float))
    status = np.where(near > 0, 'observed', 'inferred')
    return out, {'method': 'multi_view_normal_search_zncc_robust_laplacian', 'passes': receipts,
                 'units': 'reconstruction units (millimetres only when cameras are metric)',
                 'input_triangles': len(mesh.faces), 'refined_triangles': len(out.faces), 'edge_mm': float(edge_mm),
                 'observed_vertex_fraction': float((status == 'observed').mean()),
                 'inferred_vertex_fraction': float((status == 'inferred').mean()),
                 'mean_inward_mm': float(total.mean()), 'max_inward_mm': float(total.max()), 'max_outward_mm': float(-total.min()),
                 'vertex_evidence': status, 'physical_accuracy_verified': False,
                 'limitations': 'Calibrated undistorted views of one static shape; Lambertian texture assumed; '
                                'unsupported regions remain on the silhouette envelope and are labelled inferred.'}
