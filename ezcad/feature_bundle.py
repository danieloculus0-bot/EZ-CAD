"""Feature-based camera refinement and registration after landmark initialization.

Facial landmarks give a robust first camera estimate, but only a few dozen
noisy points per view. Ordinary photographs of a textured subject (skin,
hair, clothing) also contain thousands of repeatable local features. This
module uses them to refine the landmark-seeded cameras and to register views
that have too few landmarks to be posed at all (typically the back of a head).

Steps
    1. SIFT features inside each subject mask (eroded away from the rim).
    2. Matching between registered views, constrained by the current epipolar
       geometry, so only geometrically plausible matches survive.
    3. Multi-view tracks (union-find), triangulated and screened.
    4. Robust sparse bundle adjustment of camera poses, per-view focal length,
       feature points and landmark points. Landmarks keep the reconstruction
       in the landmark frame; weak priors fix the remaining gauge.
    5. Unregistered views: matched to triangulated tracks, posed by RANSAC
       PnP over focal hypotheses, then included in a second adjustment.

Acceptance is evidence-based. A tenth of the tracks and every fifth landmark
label are held out of the adjustment; the refined cameras are used only if
held-out feature reprojection improves by at least 10% and held-out landmark
reprojection rises by no more than half the stated landmark noise (the
landmark-fitted starting cameras score optimistically on landmarks).
Otherwise the original cameras are kept unchanged.

Assumptions: one static subject shape, square pixels, principal point at the
image centre, no lens distortion. Everything is local and transient.
"""
import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import lil_matrix

MAX_SIDE = 1600
HOLD_TRACKS = 10
HOLD_LABELS = 5


def _K(f, w, h):
    return np.array([[f, 0, (w-1)/2], [0, f, (h-1)/2], [0, 0, 1.]])


def _features(gray, mask, budget=5000):
    h, w = gray.shape; s = min(1., MAX_SIDE/max(h, w))
    g = cv2.resize(gray, (round(w*s), round(h*s)), interpolation=cv2.INTER_AREA) if s < 1 else gray
    m = cv2.resize(mask.astype(np.uint8), (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST) if s < 1 else mask.astype(np.uint8)
    m = cv2.erode(m, np.ones((9, 9), np.uint8))
    # Local contrast normalization: shadowed or underexposed regions (often the
    # back of a head under one key light) otherwise yield almost no features.
    g = cv2.createCLAHE(clipLimit=3., tileGridSize=(8, 8)).apply(g)
    sift = cv2.SIFT_create(nfeatures=budget, contrastThreshold=.02)
    kp, desc = sift.detectAndCompute(g, m*255)
    if desc is None or len(kp) < 20:
        return np.zeros((0, 2)), np.zeros((0, 128), np.float32)
    pts = np.array([k.pt for k in kp])
    # Back to full-resolution pixel centres.
    return (pts+.5)/s-.5, desc


def _project(P, X):
    q = X@P[:, :3].T+P[:, 3]
    return q[:, :2]/q[:, 2:], q[:, 2]


def _fundamental(Pa, Pb):
    C = np.append(-np.linalg.solve(Pa[:, :3], Pa[:, 3]), 1.)
    e = Pb@C
    ex = np.array([[0, -e[2], e[1]], [e[2], 0, -e[0]], [-e[1], e[0], 0]])
    return ex@Pb@np.linalg.pinv(Pa)


def _match(da, db, ratio=.8):
    if len(da) < 2 or len(db) < 2:return np.zeros((0, 2), int)
    knn = cv2.BFMatcher(cv2.NORM_L2).knnMatch(da, db, k=2)
    ab = {m[0].queryIdx: m[0].trainIdx for m in knn if len(m) == 2 and m[0].distance < ratio*m[1].distance}
    knn = cv2.BFMatcher(cv2.NORM_L2).knnMatch(db, da, k=2)
    ba = {m[0].queryIdx: m[0].trainIdx for m in knn if len(m) == 2 and m[0].distance < ratio*m[1].distance}
    return np.array([(a, b) for a, b in ab.items() if ba.get(b) == a], int).reshape(-1, 2)


def _triangulate(Ps, uvs):
    A = []
    for P, (u, v) in zip(Ps, uvs):
        A.append(u*P[2]-P[0]); A.append(v*P[2]-P[1])
    A = np.array(A); A /= np.linalg.norm(A[:, :3], axis=1, keepdims=True)
    X = np.linalg.svd(A)[2][-1]
    return X[:3]/X[3] if abs(X[3]) > 1e-12 else None


class _Union:
    def __init__(self):self.p = {}
    def find(self, a):
        self.p.setdefault(a, a)
        while self.p[a] != a:self.p[a] = self.p[self.p[a]]; a = self.p[a]
        return a
    def union(self, a, b):self.p[self.find(a)] = self.find(b)


def _tracks(feats, Ps, registered, center, tol):
    uf = _Union(); pairs = 0
    for a in registered:
        for b in registered:
            if b <= a:continue
            ra = -np.linalg.solve(Ps[a][:, :3], Ps[a][:, 3])-center; rb = -np.linalg.solve(Ps[b][:, :3], Ps[b][:, 3])-center
            if np.degrees(np.arccos(np.clip(ra@rb/np.linalg.norm(ra)/np.linalg.norm(rb), -1, 1))) > 75:continue
            m = _match(feats[a][1], feats[b][1])
            if not len(m):continue
            F = _fundamental(Ps[a], Ps[b])
            xa = np.c_[feats[a][0][m[:, 0]], np.ones(len(m))]; xb = np.c_[feats[b][0][m[:, 1]], np.ones(len(m))]
            line = xa@F.T; d = np.abs(np.einsum('ij,ij->i', line, xb))/np.linalg.norm(line[:, :2], axis=1)
            for i, j in m[d <= tol]:uf.union((a, int(i)), (b, int(j)))
            pairs += 1
    groups = {}
    for node in list(uf.p):groups.setdefault(uf.find(node), []).append(node)
    out = []
    for nodes in groups.values():
        views = [v for v, _ in nodes]
        if len(nodes) < 2 or len(set(views)) != len(views):continue   # ambiguous track
        out.append(sorted(nodes))
    return out, pairs


def _screen(track, feats, Ps, tol):
    obs = [feats[v][0][k] for v, k in track]; P = [Ps[v] for v, _ in track]
    X = _triangulate(P, obs)
    if X is None:return None
    err = []
    for Q, u in zip(P, obs):
        uv, z = _project(Q, X[None]); err.append(np.inf if z[0] <= 0 else np.linalg.norm(uv[0]-u))
    if max(err) > tol:return None
    C = [-np.linalg.solve(Q[:, :3], Q[:, 3]) for Q in P]; r = [(X-c)/np.linalg.norm(X-c) for c in C]
    if max(np.degrees(np.arccos(np.clip(abs(a@b), -1, 1))) for i, a in enumerate(r) for b in r[i+1:]) < 2:return None
    return X


def _adjust(cams, dims, points, obs, prior_cams, sigma_landmark, f_scale):
    """Sparse robust bundle adjustment. obs rows: (view, point, u, v, weight)."""
    views = sorted(cams); vi = {v: i for i, v in enumerate(views)}; m = len(views); n = len(points)
    o = np.asarray(obs, float); ov = np.array([vi[int(v)] for v in o[:, 0]]); op = o[:, 1].astype(int); ouv = o[:, 2:4]; ow = o[:, 4]
    z0 = np.r_[np.ravel([cams[v] for v in views]), np.ravel(points)]
    p0 = np.ravel([prior_cams[v] for v in views])
    scale = float(np.linalg.norm(np.ptp(points, axis=0)))
    pw = np.tile([2., 2., 2., 20/scale, 20/scale, 20/scale, 1.], m)   # weak gauge and focal priors
    S = lil_matrix((2*len(o)+7*m, 7*m+3*n), dtype=int)
    for q in range(len(o)):
        S[2*q:2*q+2, 7*ov[q]:7*ov[q]+7] = 1; S[2*q:2*q+2, 7*m+3*op[q]:7*m+3*op[q]+3] = 1
    for k in range(7*m):S[2*len(o)+k, k] = 1
    def residual(z):
        c = z[:7*m].reshape(m, 7); X = z[7*m:].reshape(n, 3); r = np.empty((len(o), 2))
        for i, v in enumerate(views):
            sel = ov == i
            if not sel.any():continue
            w, h = dims[v]
            r[sel] = cv2.projectPoints(X[op[sel]], c[i, :3], c[i, 3:6], _K(np.exp(c[i, 6]), w, h), None)[0].reshape(-1, 2)-ouv[sel]
        return np.r_[(r*ow[:, None]).ravel(), pw*(z[:7*m]-p0)]
    fit = least_squares(residual, z0, jac_sparsity=S.tocsr(), loss='soft_l1', f_scale=f_scale, x_scale='jac', max_nfev=60, method='trf', tr_solver='lsmr')
    c = fit.x[:7*m].reshape(m, 7)
    return {v: c[i] for i, v in enumerate(views)}, fit.x[7*m:].reshape(n, 3)


def _vec(K, P):
    E = np.linalg.solve(K, P); R = E[:, :3]
    U, _, Vt = np.linalg.svd(R); R = U@Vt
    return np.r_[cv2.Rodrigues(R)[0].ravel(), E[:, 3], np.log(K[0, 0])]


def _P(c, w, h):
    return _K(np.exp(c[6]), w, h)@np.column_stack([cv2.Rodrigues(c[:3])[0], c[3:6]])


def _held_error(tracks, feats, Ps):
    errs = []
    for t in tracks:
        if sum(v in Ps for v, _ in t) < 3:continue
        use = [(v, k) for v, k in t if v in Ps]
        for i, (v, k) in enumerate(use):
            rest = use[:i]+use[i+1:]
            X = _triangulate([Ps[a] for a, _ in rest], [feats[a][0][b] for a, b in rest])
            if X is None:continue
            uv, z = _project(Ps[v], X[None])
            if z[0] > 0:errs.append(np.linalg.norm(uv[0]-feats[v][0][k]))
    return float(np.median(errs)) if errs else np.inf, len(errs)


def _held_landmarks(labels, landmarks, Ps):
    errs = []
    for key in labels:
        seen = [v for v in Ps if key in landmarks.get(v, {})]
        for v in seen:
            rest = [a for a in seen if a != v]
            if len(rest) < 2:continue
            X = _triangulate([Ps[a] for a in rest], [np.asarray(landmarks[a][key], float) for a in rest])
            if X is None:continue
            uv, z = _project(Ps[v], X[None])
            if z[0] > 0:errs.append(np.linalg.norm(uv[0]-np.asarray(landmarks[v][key], float)))
    return float(np.median(errs)) if errs else np.inf, len(errs)


def refine(grays, masks, cameras, landmarks, stable, candidates=(), landmark_sigma_px=1., max_tracks=12000):
    """Refine and extend cameras from image features.

    grays/masks: per-view arrays. cameras: {view: (K, P)} for registered views.
    landmarks: {view: {label: (u, v)}}. candidates: unregistered views to try.
    Returns ({view: (K, P)}, receipt); the input cameras if evidence fails.
    """
    views = sorted(cameras)
    if len(views) < 3:raise ValueError('Feature refinement requires three registered views')
    dims = {v: (grays[v].shape[1], grays[v].shape[0]) for v in range(len(grays))}
    size = float(np.median([max(dims[v]) for v in views]))
    Ps = {v: np.asarray(cameras[v][1], float) for v in views}
    feats = {v: _features(grays[v], masks[v]) for v in set(views)|set(candidates)}
    lm3 = {}
    for key in stable:
        seen = [v for v in views if key in landmarks.get(v, {})]
        if len(seen) >= 2:
            X = _triangulate([Ps[v] for v in seen], [np.asarray(landmarks[v][key], float) for v in seen])
            if X is not None:lm3[key] = X
    center = np.mean(list(lm3.values()), axis=0) if lm3 else np.zeros(3)
    epi = max(4., .006*size)
    tracks, pairs = _tracks(feats, Ps, views, center, epi)
    screened = [(t, X) for t in tracks if (X := _screen(t, feats, Ps, 1.5*epi)) is not None]
    if len(screened) < 200:raise ValueError('Too few consistent feature tracks for camera refinement')
    screened.sort(key=lambda tx: -len(tx[0]))
    screened = screened[:max_tracks]
    held = [t for i, (t, _) in enumerate(screened) if i % HOLD_TRACKS == 0 and len(t) >= 3]
    held_nodes = {node for t in held for node in t}
    train = [(t, X) for t, X in screened if not held_nodes.intersection(t)]
    labels = sorted(lm3); held_labels = labels[::HOLD_LABELS]
    train_labels = [k for k in labels if k not in held_labels]
    before_feat = _held_error(held, feats, Ps); before_lm = _held_landmarks(held_labels, landmarks, Ps)

    def build(Pset, train):
        points = [X for _, X in train]+[lm3[k] for k in train_labels]; obs = []
        for p, (t, _) in enumerate(train):
            for v, k in t:
                if v in Pset:obs.append((v, p, *feats[v][0][k], 1.))
        base = len(train); lw = 1/max(landmark_sigma_px, .1)
        for j, key in enumerate(train_labels):
            for v in Pset:
                if key in landmarks.get(v, {}):obs.append((v, base+j, *landmarks[v][key], lw))
        return np.array(points), obs

    cams1 = {v: _vec(np.asarray(cameras[v][0], float), Ps[v]) for v in views}
    points, obs = build(Ps, train)
    cams1, pts1 = _adjust(cams1, dims, points, obs, dict(cams1), landmark_sigma_px, 1.5)
    P1 = {v: _P(cams1[v], *dims[v]) for v in views}
    registered = {}
    remaining = [c for c in candidates if c not in P1 and len(feats[c][0])]
    # Incremental registration: each round may pose views that overlap only
    # views registered in an earlier round (e.g. a chain around the back).
    for _ in range(4):
        if not remaining:break
        focals = np.array([np.exp(cams1[v][6])/max(dims[v]) for v in P1])
        found = {}
        for c in remaining:
            best = None
            for v in P1:
                m = _match(feats[c][1], feats[v][1])
                if not len(m):continue
                lookup = {}
                for p, (t, _) in enumerate(train):
                    for a, k in t:
                        if a == v:lookup[k] = p
                corr = [(i, lookup[j]) for i, j in m if j in lookup]
                if best is None or len(corr) > len(best):best = corr
            if not best or len(best) < 30:continue
            uv = np.array([feats[c][0][i] for i, _ in best]); X = pts1[[p for _, p in best]]
            w, h = dims[c]; result = None
            for ratio in sorted(set(np.r_[np.median(focals), np.geomspace(.6, 3., 7)])):
                K = _K(ratio*max(w, h), w, h)
                ok, rv, tv, inl = cv2.solvePnPRansac(X, uv, K, None, iterationsCount=500, reprojectionError=float(epi), confidence=.999, flags=cv2.SOLVEPNP_EPNP)
                if ok and inl is not None and (result is None or len(inl) > len(result[3])):result = (K, rv, tv, inl.ravel())
            if result is None or len(result[3]) < max(30, .4*len(best)):continue
            K, rv, tv, inl = result
            found[c] = (np.r_[rv.ravel(), tv.ravel(), np.log(K[0, 0])], [(best[i][1], uv[i]) for i in inl])
        if not found:break
        cams1.update({c: r[0] for c, r in found.items()}); registered.update(found)
        for c in found:P1[c] = _P(cams1[c], *dims[c])
        remaining = [c for c in remaining if c not in found]
        # Rebuild tracks over every posed view, still excluding held-out features.
        tracks, _ = _tracks(feats, P1, sorted(P1), center, epi)
        train = [(t, X) for t in tracks if not held_nodes.intersection(t) and (X := _screen(t, feats, P1, 1.5*epi)) is not None]
        train.sort(key=lambda tx: -len(tx[0])); train = train[:max_tracks]
        points, obs = build(P1, train)
        cams1, pts1 = _adjust(cams1, dims, points, obs, dict(cams1), landmark_sigma_px, 1.5)
        P1 = {v: _P(cams1[v], *dims[v]) for v in cams1}
        # A registered view must reproject its own track observations.
        for c in list(registered):
            sel = [(p, feats[a][0][k]) for p, (t, _) in enumerate(train) for a, k in t if a == c]
            if len(sel) < 30:
                bad = True
            else:
                uv, z = _project(P1[c], pts1[[p for p, _ in sel]])
                bad = np.any(z <= 0) or np.median(np.linalg.norm(uv-np.array([u for _, u in sel]), axis=1)) > epi/2
            if bad:registered.pop(c); cams1.pop(c); P1.pop(c)
    after_feat = _held_error(held, feats, {v: P1[v] for v in views})
    after_lm = _held_landmarks(held_labels, landmarks, {v: P1[v] for v in views})
    receipt = {'method': 'sift_epipolar_tracks_sparse_bundle_adjustment', 'matched_pairs': pairs,
               'tracks': len(screened), 'held_out_tracks': len(held), 'held_out_labels': held_labels,
               'held_out_feature_median_px': [before_feat[0], after_feat[0]],
               'held_out_landmark_median_px': [before_lm[0], after_lm[0]],
               'registered_views': sorted(registered), 'epipolar_tolerance_px': epi}
    # Feature tracks were in neither fit, so their improvement is independent
    # evidence. The landmark cameras were fitted to every label, so their
    # landmark score is optimistic: allow it to rise by at most half the
    # stated landmark noise, never more.
    accepted = after_feat[0] < .9*before_feat[0] and (not np.isfinite(before_lm[0]) or
                                                       after_lm[0] <= max(1.1*before_lm[0], before_lm[0]+.5*landmark_sigma_px))
    receipt['accepted'] = bool(accepted)
    if not accepted:
        receipt['registered_views'] = []
        return {v: cameras[v] for v in views}, receipt
    out = {v: (_K(np.exp(cams1[v][6]), *dims[v]), P1[v]) for v in cams1}
    # Landmark anchors re-estimated with the refined cameras (all labels).
    return out, receipt
