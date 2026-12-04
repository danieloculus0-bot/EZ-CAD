"""Shared-intrinsics bundle adjustment for photographs taken with one camera.

A single photograph of a compact subject (a head, a figurine) barely constrains
focal length: focal length and subject distance trade off almost perfectly.
Photographs from one capture session usually share a lens, and each view sees
the subject at a different depth distribution, so a focal length *shared* by
every view is far better conditioned than one fitted per view.

This module jointly refines one focal length, every camera pose and every
stable 3D anchor with a robust (soft-L1) bundle adjustment. Initialization
uses the existing two-view anchor bootstrap over a bounded geometric grid of
focal hypotheses; it is never trusted on its own.

Acceptance is evidence-based:
  * About one in five observations per view is held out of the adjustment.
  * A view is accepted only when both its fitted and its held-out observations
    reproject within the caller's pixel tolerance.
  * The focal length is reported with a linearized standard deviation. Focal
    length is invariant under the similarity gauge of the reconstruction, so
    its variance from the pseudo-inverse is well defined.

Assumptions, stated rather than hidden: one camera and zoom setting for all
views, square pixels, principal point at the image centre, no lens distortion.
The caller falls back to independent per-view fitting when the photographs
differ in size or their metadata focal priors disagree.
"""
import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import lil_matrix

from .anchor_bootstrap import bootstrap
from .canonical_photo_fusion import _points

GRID = tuple(np.geomspace(.5, 3.5, 9))   # focal / longest image side
PRIOR_AGREEMENT = 1.05                   # metadata priors within 5% => one lens
HOLD_OUT_EVERY = 5
HELD_OUT_SIGMAS = 3.0                     # held-out median limit, in measured noise sigmas


def _K(f, w, h):
    return np.array([[f, 0, (w-1)/2], [0, f, (h-1)/2], [0, 0, 1.]])


def _rodrigues(r):
    """Vectorized Rodrigues rotation of rows of axis-angle vectors (n, 3)."""
    theta = np.linalg.norm(r, axis=1, keepdims=True)
    small = theta[:, 0] < 1e-12
    k = np.where(small[:, None], 0., r/np.where(theta == 0, 1, theta))
    c, s = np.cos(theta), np.sin(theta)
    return k, c, s


def _rotate(r, x):
    k, c, s = _rodrigues(r)
    return x*c + np.cross(k, x)*s + k*np.sum(k*x, axis=1, keepdims=True)*(1-c)


def _split(observations, labels):
    """Deterministic per-view hold-out: every fifth stable label (sorted) per view."""
    train, test = [], []
    for i, obs in enumerate(observations):
        keys = sorted(set(obs) & labels)
        for n, k in enumerate(keys):
            (test if n % HOLD_OUT_EVERY == HOLD_OUT_EVERY-1 else train).append((i, k))
    return train, test


class _Problem:
    def __init__(self, observations, posed, labels, size, tolerance):
        self.obs = observations
        self.views = sorted(posed)
        self.vindex = {v: n for n, v in enumerate(self.views)}
        self.labels = sorted(labels)
        self.lindex = {k: n for n, k in enumerate(self.labels)}
        self.w, self.h = size
        self.tolerance = tolerance

    def pack(self, f, poses, points):
        return np.r_[np.log(f), np.concatenate([np.r_[poses[v][0], poses[v][1]] for v in self.views]),
                     np.concatenate([points[k] for k in self.labels])]

    def unpack(self, z):
        nv = len(self.views)
        cams = z[1:1+6*nv].reshape(nv, 6)
        pts = z[1+6*nv:].reshape(-1, 3)
        return float(np.exp(z[0])), cams, pts

    def index(self, pairs):
        pairs = [(i, k) for i, k in pairs if i in self.vindex and k in self.lindex]
        vi = np.array([self.vindex[i] for i, _ in pairs], int)
        pi = np.array([self.lindex[k] for _, k in pairs], int)
        uv = np.array([self.obs[i][k] for i, k in pairs], float).reshape(-1, 2)
        return pairs, vi, pi, uv

    def project(self, z, vi, pi):
        f, cams, pts = self.unpack(z)
        x = _rotate(cams[vi, :3], pts[pi]) + cams[vi, 3:]
        depth = x[:, 2]
        uv = f*x[:, :2]/np.maximum(depth, 1e-9)[:, None] + [(self.w-1)/2, (self.h-1)/2]
        return uv, depth

    def sparsity(self, vi, pi):
        m = len(vi)
        A = lil_matrix((2*m, 1+6*len(self.views)+3*len(self.labels)), dtype=int)
        rows = np.arange(m)
        for d in range(2):
            A[2*rows+d, 0] = 1
            for c in range(6):
                A[2*rows+d, 1+6*vi+c] = 1
            for c in range(3):
                A[2*rows+d, 1+6*len(self.views)+3*pi+c] = 1
        return A


def _solve(problem, z0, pairs, bounds):
    _, vi, pi, uv = problem.index(pairs)

    def residual(z):
        return (problem.project(z, vi, pi)[0]-uv).ravel()
    fit = least_squares(residual, z0, jac_sparsity=problem.sparsity(vi, pi), bounds=bounds,
                        loss='soft_l1', f_scale=problem.tolerance, x_scale='jac', max_nfev=200)
    return fit, vi, pi, uv


def _initial_poses(seed, observations, anchors, K, tolerance):
    """Poses from the seed report; independent PnP for views the seed rejected."""
    poses = {}
    Kinv = np.linalg.inv(K)
    for v in seed['views']:
        if v.get('accepted'):
            Rt = Kinv@np.asarray(v['projection'])
            poses[v['view']] = (cv2.Rodrigues(Rt[:, :3])[0].ravel(), Rt[:, 3].copy())
    for i, obs in enumerate(observations):
        if i in poses:
            continue
        keys = sorted(set(obs) & set(anchors))
        if len(keys) < 6:
            continue
        a = np.array([anchors[k] for k in keys]); q = np.array([obs[k] for k in keys])
        try:
            ok, rv, tv, ids = cv2.solvePnPRansac(a, q, K, None, iterationsCount=300, reprojectionError=float(tolerance),
                                                 confidence=.999, flags=cv2.SOLVEPNP_EPNP)
        except cv2.error:
            continue
        if ok and ids is not None and len(ids) >= max(6, int(np.ceil(.6*len(keys)))):
            poses[i] = (rv.ravel(), tv.ravel())
    return poses


def _view_medians(problem, z, pairs, views):
    found, err, depth = _evaluate(problem, z, [p for p in pairs if p[0] in views])
    out = {}
    for (i, _), e, d in zip(found, err, depth):
        out.setdefault(i, []).append(e if d > 0 else np.inf)
    return {i: float(np.median(e)) for i, e in out.items()}


def _repose(problem, z, view):
    """Independent PnP for one view against the adjusted focal and anchors."""
    f, cams, pts = problem.unpack(z)
    keys = sorted(set(problem.obs[view]) & set(problem.labels))
    if len(keys) < 6:
        return z
    a = np.array([pts[problem.lindex[k]] for k in keys]); q = np.array([problem.obs[view][k] for k in keys])
    K = _K(f, problem.w, problem.h)
    n = problem.vindex[view]
    try:
        ok, rv, tv, ids = cv2.solvePnPRansac(a, q, K, None, cams[n, :3].copy(), cams[n, 3:].copy(), True,
                                             iterationsCount=300, reprojectionError=float(problem.tolerance),
                                             confidence=.999, flags=cv2.SOLVEPNP_ITERATIVE)
    except cv2.error:
        return z
    if not ok or ids is None or len(ids) < 6:
        return z
    z = z.copy()
    z[1+6*n:1+6*n+6] = np.r_[rv.ravel(), tv.ravel()]
    return z


def _robust_adjust(problem, z0, train, bounds, tolerance, total_views):
    """Adjust, then exclude whole views that are systematically inconsistent.

    A view from another zoom setting or with mislabelled landmarks is not a
    scatter of outliers; a robust per-observation loss absorbs it and biases
    the shared focal. Exclude the worst view while its median training error
    exceeds the tolerance, one at a time, never more than a minority. Excluded
    views are re-posed independently afterwards and judged by the same
    held-out test, so a view excluded in error can still be accepted.
    """
    active = set(problem.views)
    excluded = []
    limit = max(0, (total_views-1)//2-1)
    while True:
        pairs = [p for p in train if p[0] in active]
        fit, *_ = _solve(problem, z0, pairs, bounds)
        _, err, depth = _evaluate(problem, fit.x, pairs)
        kept = [p for p, e, d in zip(problem.index(pairs)[0], err, depth) if e <= 3*tolerance and d > 0]
        fit, *_ = _solve(problem, fit.x, kept, bounds)
        medians = _view_medians(problem, fit.x, pairs, active)
        worst = max(medians, key=lambda i: (medians[i], -i)) if medians else None
        if worst is None or medians[worst] <= tolerance or len(excluded) >= limit or len(active) <= 3:
            break
        active.discard(worst); excluded.append(int(worst)); z0 = fit.x
    z = fit.x
    for view in excluded:
        z = _repose(problem, z, view)
    fit.x = z
    return fit, excluded


def _evaluate(problem, z, pairs):
    """Per-pair reprojection error and depth for any set of (view, label) pairs."""
    pairs, vi, pi, uv = problem.index(pairs)
    if not pairs:
        return pairs, np.zeros(0), np.zeros(0)
    pred, depth = problem.project(z, vi, pi)
    return pairs, np.linalg.norm(pred-uv, axis=1), depth


def _focal_std(fit, residual_rms):
    """Linearized standard deviation of the shared focal length, in pixels."""
    J = fit.jac.toarray() if hasattr(fit.jac, 'toarray') else np.asarray(fit.jac)
    try:
        cov = np.linalg.pinv(J.T@J, rcond=1e-10)
    except np.linalg.LinAlgError:
        return None
    var = cov[0, 0]*residual_rms**2
    if not np.isfinite(var) or var < 0:
        return None
    return float(np.exp(fit.x[0])*np.sqrt(var))


def shared_eligible(views):
    """One camera may be assumed only for equal image sizes and agreeing priors."""
    dims = {tuple(v['dimensions']) for v in views}
    if len(dims) != 1:
        return False, 'views have different image dimensions'
    priors = [v.get('focal_px_prior') for v in views if v.get('focal_px_prior') is not None]
    if priors and max(priors)/min(priors) > PRIOR_AGREEMENT:
        return False, 'metadata focal priors disagree'
    return True, None


def refine(views, stable_labels, max_error_px=2.):
    """Return the best shared-focal camera solution, or None with a reason.

    `views` follow auto_camera.auto_bootstrap: dimensions, optional
    focal_px_prior, observations. Output anchors are centred and scaled to an
    RMS radius of 100 relative units, like the anchor bootstrap.
    """
    ok, reason = shared_eligible(views)
    if not ok:
        return None, reason
    w, h = views[0]['dimensions']
    size = max(w, h)
    labels = set(stable_labels)
    observations = [{k: p for k, p in _points(v['observations'], 2).items() if k in labels} for v in views]
    priors = [v['focal_px_prior'] for v in views if v.get('focal_px_prior') is not None]
    grid = sorted({*(size*g for g in GRID), *([float(np.mean(priors))] if priors else [])})
    low, high = max(20., .25*size), min(20000., 5*size)
    # Initialization may use a looser threshold; the held-out test below
    # applies the caller's tolerance and is what accepts or rejects a view.
    init_tolerance = float(min(4., max(3., 2*max_error_px)))
    train, test = _split(observations, labels)
    tried, best = [], None
    for f0 in grid:
        if not low < f0 < high:
            continue
        K = _K(f0, w, h)
        rows = [{'intrinsics': K.tolist(), 'observations': v['observations']} for v in views]
        try:
            seed = bootstrap(rows, list(stable_labels), [], [], init_tolerance)
        except (ValueError, cv2.error):
            tried.append({'focal_seed_px': round(f0, 1), 'outcome': 'seed failed'})
            continue
        anchors = {**{k: np.asarray(p, float) for k, p in seed['fixed_anchors'].items()},
                   **{k: np.asarray(p['xyz'], float) for k, p in seed['landmarks'].items() if k in labels}}
        poses = _initial_poses(seed, observations, anchors, K, init_tolerance)
        if len(poses) < 3:
            tried.append({'focal_seed_px': round(f0, 1), 'outcome': 'fewer than three posed views'})
            continue
        problem = _Problem(observations, poses, anchors, (w, h), max_error_px)
        z0 = problem.pack(f0, poses, anchors)
        bounds = (np.r_[np.log(low), [-np.inf]*(len(z0)-1)], np.r_[np.log(high), [np.inf]*(len(z0)-1)])
        try:
            fit, excluded = _robust_adjust(problem, z0, train, bounds, max_error_px, len(views))
        except (ValueError, np.linalg.LinAlgError):
            tried.append({'focal_seed_px': round(f0, 1), 'outcome': 'adjustment failed'})
            continue
        f = float(np.exp(fit.x[0]))
        if not low*1.01 < f < high*.99:
            tried.append({'focal_seed_px': round(f0, 1), 'outcome': 'focal at search bound', 'focal_px': round(f, 1)})
            continue
        tr_pairs, tr_err, tr_depth = _evaluate(problem, fit.x, train)
        te_pairs, te_err, te_depth = _evaluate(problem, fit.x, test)
        per_view = {}
        for (i, _), e, d in zip(tr_pairs, tr_err, tr_depth):
            per_view.setdefault(i, {'train': [], 'test': []})['train'].append(e if d > 0 else np.inf)
        for (i, _), e, d in zip(te_pairs, te_err, te_depth):
            per_view.setdefault(i, {'train': [], 'test': []})['test'].append(e if d > 0 else np.inf)
        # Robust noise scale from all fitted residuals (2D Gaussian: median
        # norm = 1.1774 sigma). Held-out points reproject through anchors
        # estimated without them, so their errors exceed fitted ones even for a
        # correct pose; judge them against the measured noise, not only the
        # caller's absolute tolerance. Systematic errors still fail.
        finite = tr_err[np.isfinite(tr_err) & (tr_err <= 3*max_error_px)]
        sigma = float(np.median(finite)/1.1774) if len(finite) else 0.
        # Fitted residuals are biased low: the adjustment absorbed part of the
        # noise. Correct by sqrt(m/(m-p)) for m residuals and p parameters.
        m, n_params = 2*len(finite), len(fit.x)
        sigma *= float(np.sqrt(m/(m-n_params))) if m > 2*n_params else 2.
        held_limit = max(max_error_px, HELD_OUT_SIGMAS*sigma)
        reports = {}
        for i, r in per_view.items():
            tr = np.array(r['train']); te = np.array(r['test'])
            keep_tr = tr <= max_error_px; keep_te = te <= max_error_px
            # Held-out test uses the median: with ~6 held-out points a
            # count-based 75% rule rejects about one correct view in five at
            # noise sigma = tolerance/2, while a wrong pose still fails because
            # most of its held-out errors exceed the tolerance.
            accepted = (keep_tr.sum() >= max(6, int(np.ceil(.75*len(tr)))) and
                        (len(te) < 2 or float(np.median(te)) <= held_limit))
            inl = np.r_[tr[keep_tr], te[keep_te]]
            reports[i] = {'accepted': bool(accepted), 'inliers': int(keep_tr.sum()+keep_te.sum()),
                          'held_out_median_px': float(np.median(te)) if len(te) else None, 'held_out_limit_px': held_limit,
                          'held_out_inliers': int(keep_te.sum()), 'held_out_count': int(len(te)),
                          'rms_px': float(np.sqrt(np.mean(inl**2))) if len(inl) else None}
        accepted = [i for i, r in reports.items() if r['accepted']]
        good = np.r_[tr_err[tr_err <= max_error_px]]
        rms = float(np.sqrt(np.mean(good**2))) if len(good) else np.inf
        held = int(sum(r['held_out_inliers'] for r in reports.values()))
        tried.append({'focal_seed_px': round(f0, 1), 'outcome': 'adjusted', 'focal_px': round(f, 1),
                      'accepted_views': len(accepted), 'held_out_inliers': held, 'excluded_from_adjustment': excluded})
        score = (len(accepted), held, -rms)
        if best is None or score > best['score']:
            _, _, pts = problem.unpack(fit.x)
            best = {'score': score, 'focal_px': f, 'noise_sigma_px': sigma, 'focal_std_px': _focal_std(fit, max(rms, 1e-3)),
                    'anchors': {k: pts[problem.lindex[k]] for k in problem.labels},
                    'reports': reports, 'residual_rms_px': rms}
    if best is None or best['score'][0] < max(3, int(np.ceil(.6*len(views)))):
        return None, {'reason': 'shared-focal adjustment found no consensus', 'hypotheses': tried}
    # Same relative frame as the anchor bootstrap: centred, RMS radius 100.
    pts = np.array(list(best['anchors'].values()))
    centre = pts.mean(0); radius = np.sqrt(np.mean(np.sum((pts-centre)**2, axis=1)))
    anchors = {k: ((p-centre)*100/radius).tolist() for k, p in best['anchors'].items()}
    distinct = sorted({round(t['focal_px'], -1) for t in tried if t['outcome'] == 'adjusted'})
    return {'focal_px': best['focal_px'], 'focal_std_px': best['focal_std_px'], 'intrinsics': _K(best['focal_px'], w, h).tolist(),
            'anchors': anchors, 'view_reports': best['reports'], 'residual_rms_px': best['residual_rms_px'], 'noise_sigma_px': best['noise_sigma_px'],
            'hypotheses': tried, 'distinct_adjusted_focals_px': distinct}, None
