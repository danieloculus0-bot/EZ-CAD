"""Objective geometric fidelity of a reconstruction against a known reference.

Measurement only. The candidate is never repaired, smoothed, refit or deformed.
The only transform applied is an explicit similarity (or rigid) transform solved
from labelled corresponding landmarks, and its residual is reported. Distances
are exact point-to-triangle distances, signed with angle-weighted pseudonormals,
so "excess" (candidate outside the reference) and "missing" material are told
apart. A report is only as meaningful as its reference: use synthetic shapes with
known geometry or an independently measured physical reference.
"""
import numpy as np
from scipy.spatial import cKDTree

MAX_FACES = 250_000
MAX_SAMPLES = 200_000


def _mesh(mesh, name):
    if not hasattr(mesh, 'faces') or not mesh.is_volume:
        raise ValueError(f'{name} must be a closed positive-volume triangle mesh')
    if not 4 <= len(mesh.faces) <= MAX_FACES or not np.isfinite(mesh.vertices).all():
        raise ValueError(f'{name} exceeds the native face budget or is not finite')
    return mesh


def _labelled(points, name, minimum=1):
    if not isinstance(points, dict) or not minimum <= len(points) <= 512:
        raise ValueError(f'Invalid {name} landmark dictionary')
    out = {}
    for k, p in points.items():
        p = np.asarray(p, dtype=float)
        if not isinstance(k, str) or not k or len(k) > 64 or p.shape != (3,) or not np.isfinite(p).all() or np.max(abs(p)) > 1e6:
            raise ValueError(f'Invalid {name} landmark coordinate')
        out[k] = p
    return out


def similarity_transform(source, target, labels=None, allow_scale=True):
    """Least-squares x -> s R x + t from labelled correspondences (Umeyama), no reflection."""
    src = _labelled(source, 'source'); dst = _labelled(target, 'target')
    labels = sorted(set(src) & set(dst)) if labels is None else list(labels)
    if len(labels) < 3 or len(set(labels)) != len(labels) or any(k not in src or k not in dst for k in labels):
        raise ValueError('Alignment needs three or more distinct labels present in both landmark sets')
    a = np.array([src[k] for k in labels]); b = np.array([dst[k] for k in labels])
    ac, bc = a.mean(0), b.mean(0); x, y = a-ac, b-bc
    sx = np.linalg.svd(x, compute_uv=False); sy = np.linalg.svd(y, compute_uv=False)
    if sx[1] <= 1e-6*max(sx[0], 1e-12) or sy[1] <= 1e-6*max(sy[0], 1e-12):
        raise ValueError('Alignment landmarks are collinear')
    u, d, vt = np.linalg.svd(y.T@x/len(a))
    e = np.ones(3)
    if np.linalg.det(u)*np.linalg.det(vt) < 0:
        e[-1] = -1
    R = u@np.diag(e)@vt
    s = float(np.sum(d*e)/np.mean(np.sum(x**2, axis=1))) if allow_scale else 1.
    if not np.isfinite(s) or s <= 0:
        raise ValueError('Degenerate alignment scale')
    t = bc-s*R@ac
    err = np.linalg.norm(s*a@R.T+t-b, axis=1)
    return {'scale': s, 'rotation': R.tolist(), 'translation': t.tolist(), 'labels': labels,
            'allow_scale': bool(allow_scale), 'residual_rms': float(np.sqrt(np.mean(err**2))),
            'residual_max': float(err.max())}


def apply_transform(transform, points):
    p = np.asarray(points, dtype=float)
    return transform['scale']*p@np.asarray(transform['rotation']).T+np.asarray(transform['translation'])


def _closest_on_triangles(p, a, b, c):
    """Vectorized closest point on triangle (Ericson). Region: 0 face, 1-3 vertex a,b,c, 4 ab, 5 bc, 6 ca."""
    n = len(p); out = np.empty((n, 3)); region = np.full(n, -1)
    dot = lambda u, v: np.einsum('ij,ij->i', u, v)
    ab, ac, ap = b-a, c-a, p-a
    d1, d2 = dot(ab, ap), dot(ac, ap)
    bp = p-b; d3, d4 = dot(ab, bp), dot(ac, bp)
    cp = p-c; d5, d6 = dot(ab, cp), dot(ac, cp)
    vc = d1*d4-d3*d2; vb = d5*d2-d1*d6; va = d3*d6-d5*d4
    def assign(mask, code, value):
        mask = mask & (region < 0)
        region[mask] = code; out[mask] = value[mask] if value.ndim == 2 else value
        return mask
    with np.errstate(divide='ignore', invalid='ignore'):
        assign((d1 <= 0) & (d2 <= 0), 1, a)
        assign((d3 >= 0) & (d4 <= d3), 2, b)
        v = d1/(d1-d3); assign((vc <= 0) & (d1 >= 0) & (d3 <= 0), 4, a+v[:, None]*ab)
        assign((d6 >= 0) & (d5 <= d6), 3, c)
        w = d2/(d2-d6); assign((vb <= 0) & (d2 >= 0) & (d6 <= 0), 6, a+w[:, None]*ac)
        w = (d4-d3)/((d4-d3)+(d5-d6)); assign((va <= 0) & (d4-d3 >= 0) & (d5-d6 >= 0), 5, b+w[:, None]*(c-b))
        denom = va+vb+vc
        v = vb/denom; w = vc/denom
        assign(np.ones(n, bool), 0, a+v[:, None]*ab+w[:, None]*ac)
    bad = ~np.isfinite(out).all(axis=1)
    if bad.any():  # zero-area triangle: nearest of its vertices
        cand = np.stack([a[bad], b[bad], c[bad]], 1)
        k = np.argmin(np.linalg.norm(cand-p[bad, None], axis=2), axis=1)
        out[bad] = cand[np.arange(len(k)), k]; region[bad] = k+1
    return out, region


class SurfaceIndex:
    """Exact closest-point and inside/outside queries on a closed triangle mesh."""

    def __init__(self, mesh, name='mesh'):
        mesh = _mesh(mesh, name)
        self.v = np.asarray(mesh.vertices, dtype=float); self.f = np.asarray(mesh.faces, dtype=np.int64)
        tri = self.v[self.f]
        self.centroid = tri.mean(1)
        self.radius = np.linalg.norm(tri-self.centroid[:, None], axis=2).max(1)
        self.tree = cKDTree(self.centroid)
        fn = np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0])
        area2 = np.linalg.norm(fn, axis=1)
        fn = np.divide(fn, area2[:, None], out=np.zeros_like(fn), where=area2[:, None] > 0)
        self.face_normal = fn
        # Angle-weighted vertex and summed edge pseudonormals give an exact sign
        # for closed, consistently wound manifolds (Baerentzen and Aanaes).
        vn = np.zeros_like(self.v)
        np.add.at(vn, self.f.ravel(), (np.asarray(mesh.face_angles)[:, :, None]*fn[:, None]).reshape(-1, 3))
        self.vertex_normal = vn
        edges = np.sort(self.f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
        _, inverse = np.unique(edges, axis=0, return_inverse=True)
        inverse = inverse.ravel()
        en = np.zeros((inverse.max()+1, 3)); np.add.at(en, inverse, np.repeat(fn, 3, axis=0))
        self.edge_normal = en[inverse].reshape(-1, 3, 3)

    def _exact(self, points, faces):
        tri = self.v[self.f[faces]]
        return _closest_on_triangles(points, tri[:, 0], tri[:, 1], tri[:, 2])

    def query(self, points, chunk=4096):
        """Return (distance, signed distance positive outside, closest point, face)."""
        points = np.asarray(points, dtype=float)
        if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
            raise ValueError('Query points must be finite 3D coordinates')
        n = len(points); dist = np.empty(n); closest = np.empty((n, 3)); face = np.empty(n, np.int64); region = np.empty(n, np.int64)
        k = min(8, len(self.f)); rmax = float(self.radius.max())
        for s in range(0, n, chunk):
            p = points[s:s+chunk]; m = len(p)
            _, near = self.tree.query(p, k=k)
            near = near.reshape(m, k)
            q, r = self._exact(np.repeat(p, k, axis=0), near.ravel())
            d = np.linalg.norm(q-np.repeat(p, k, axis=0), axis=1).reshape(m, k)
            upper = d.min(1)
            # Any triangle closer than the bound has its centroid within bound + its radius.
            balls = self.tree.query_ball_point(p, upper+rmax+1e-9)
            owner = np.repeat(np.arange(m), [len(x) for x in balls])
            cand = np.fromiter((i for x in balls for i in x), np.int64, len(owner))
            keep = np.linalg.norm(self.centroid[cand]-p[owner], axis=1) <= upper[owner]+self.radius[cand]+1e-9
            owner, cand = owner[keep], cand[keep]
            q, r = self._exact(p[owner], cand)
            d = np.linalg.norm(q-p[owner], axis=1)
            order = np.lexsort((d, owner))
            first = order[np.r_[True, owner[order][1:] != owner[order][:-1]]]
            o = owner[first]
            dist[s+o] = d[first]; closest[s+o] = q[first]; face[s+o] = cand[first]; region[s+o] = r[first]
        normal = np.empty((n, 3))
        on_face = region == 0; normal[on_face] = self.face_normal[face[on_face]]
        vert = (region >= 1) & (region <= 3)
        normal[vert] = self.vertex_normal[self.f[face[vert], region[vert]-1]]
        edge = region >= 4
        normal[edge] = self.edge_normal[face[edge], region[edge]-4]
        side = np.einsum('ij,ij->i', points-closest, normal)
        signed = np.where(side < 0, -dist, dist)
        return dist, signed, closest, face


def sample_surface(mesh, count, seed=0):
    """Deterministic area-uniform surface samples."""
    if type(count) is not int or not 16 <= count <= MAX_SAMPLES:
        raise ValueError(f'Choose 16-{MAX_SAMPLES} surface samples')
    tri = np.asarray(mesh.triangles, dtype=float)
    area = np.asarray(mesh.area_faces, dtype=float)
    if not np.isfinite(area).all() or area.sum() <= 0:
        raise ValueError('Mesh has no measurable surface area')
    rng = np.random.default_rng(seed)
    cdf = np.cumsum(area); faces = np.minimum(np.searchsorted(cdf, rng.random(count)*cdf[-1], side='right'), len(area)-1)
    r1, r2 = np.sqrt(rng.random(count)), rng.random(count)
    t = tri[faces]
    return (1-r1)[:, None]*t[:, 0]+(r1*(1-r2))[:, None]*t[:, 1]+(r1*r2)[:, None]*t[:, 2]


def _stats(d):
    d = np.asarray(d, dtype=float)
    if not len(d):
        return {'samples': 0}
    a = abs(d)
    return {'samples': int(len(d)), 'mean_mm': float(a.mean()), 'rms_mm': float(np.sqrt(np.mean(a**2))),
            'median_mm': float(np.median(a)), 'p90_mm': float(np.percentile(a, 90)),
            'p95_mm': float(np.percentile(a, 95)), 'max_mm': float(a.max())}


def _signed(s):
    s = np.asarray(s, dtype=float)
    if not len(s):
        return {}
    return {'mean_signed_mm': float(s.mean()), 'excess_fraction': float(np.mean(s > 0)),
            'max_excess_mm': float(max(s.max(), 0.)), 'max_missing_mm': float(max(-s.min(), 0.))}


def _regions(regions):
    if regions is None:
        return {}
    if not isinstance(regions, dict) or len(regions) > 64:
        raise ValueError('Supply at most 64 named regions')
    out = {}
    for k, r in regions.items():
        if not isinstance(k, str) or not k or len(k) > 64 or not isinstance(r, dict):
            raise ValueError('Invalid region')
        c = np.asarray(r.get('center_mm'), dtype=float); rad = r.get('radius_mm')
        if c.shape != (3,) or not np.isfinite(c).all() or type(rad) not in (int, float) or not 0 < rad <= 1e5:
            raise ValueError('Region needs a finite center and positive radius')
        out[k] = (c, float(rad))
    return out


def surface_deviation(candidate, reference, samples=20000, tolerances_mm=(1., 2., 5.), regions=None, seed=0):
    """Symmetric surface deviation of candidate from reference, both in the same frame and units.

    Signed values are candidate-minus-reference along the reference outward
    direction: positive means the candidate has excess material there.
    Regions are spheres on the reference surface; candidate samples are assigned
    to the region containing their closest reference point.
    """
    tol = [float(t) for t in tolerances_mm]
    if not 1 <= len(tol) <= 8 or any(not np.isfinite(t) or t <= 0 for t in tol):
        raise ValueError('Choose 1-8 positive tolerances')
    named = _regions(regions)
    ref_index = SurfaceIndex(reference, 'Reference'); cand_index = SurfaceIndex(candidate, 'Candidate')
    cp = sample_surface(candidate, samples, seed); rp = sample_surface(reference, samples, seed+1)
    acc, acc_signed, acc_foot, _ = ref_index.query(cp)
    comp, comp_signed, _, _ = cand_index.query(rp)
    comp_signed = -comp_signed  # reference point outside candidate means missing material
    f_scores = []
    for t in tol:
        precision, recall = float(np.mean(acc <= t)), float(np.mean(comp <= t))
        f_scores.append({'tolerance_mm': t, 'precision': precision, 'recall': recall,
                         'f_score': 0. if precision+recall == 0 else 2*precision*recall/(precision+recall)})
    report = {'accuracy': {**_stats(acc), **_signed(acc_signed)},
              'completeness': {**_stats(comp), **_signed(comp_signed)},
              'chamfer_mean_mm': float((acc.mean()+comp.mean())/2),
              'hausdorff_mm': float(max(acc.max(), comp.max())),
              'f_scores': f_scores,
              'volume_ratio': float(candidate.volume/reference.volume),
              'regions': {}}
    for k, (c, r) in named.items():
        rin = np.linalg.norm(rp-c, axis=1) <= r
        cin = np.linalg.norm(acc_foot-c, axis=1) <= r
        both = np.r_[acc_signed[cin], comp_signed[rin]]
        report['regions'][k] = {'center_mm': c.tolist(), 'radius_mm': r,
            'completeness': {**_stats(comp[rin]), **_signed(comp_signed[rin])},
            'accuracy': {**_stats(acc[cin]), **_signed(acc_signed[cin])},
            'symmetric_rms_mm': float(np.sqrt(np.mean(both**2))) if len(both) else None,
            'mean_signed_mm': float(both.mean()) if len(both) else None}
    return report


def landmark_errors(estimated, truth, alignment_labels=()):
    """Per-landmark 3D error; landmarks used to solve the alignment are reported separately."""
    est = _labelled(estimated, 'estimated'); gt = _labelled(truth, 'truth')
    used = set(alignment_labels)
    rows = {k: float(np.linalg.norm(est[k]-gt[k])) for k in sorted(set(est) & set(gt))}
    def summary(keys):
        e = np.array([rows[k] for k in keys])
        return {'count': len(e)} if not len(e) else {'count': len(e), 'rms_mm': float(np.sqrt(np.mean(e**2))),
                                                     'mean_mm': float(e.mean()), 'max_mm': float(e.max())}
    return {'per_landmark_mm': rows, 'missing': sorted(set(gt)-set(est)),
            'alignment': summary([k for k in rows if k in used]),
            'held_out': summary([k for k in rows if k not in used]), 'all': summary(list(rows))}


def reprojection_errors(points, projections, observations):
    """Pixel error of 3D points through known 3x4 cameras against observed pixels."""
    pts = _labelled(points, 'reprojected')
    if not isinstance(projections, list) or not isinstance(observations, list) or not 1 <= len(projections) == len(observations) <= 48:
        raise ValueError('Supply one observation dictionary per camera')
    views = []; everything = []
    for P, obs in zip(projections, observations):
        P = np.asarray(P, dtype=float)
        if P.shape != (3, 4) or not np.isfinite(P).all() or not isinstance(obs, dict):
            raise ValueError('Invalid camera or observations')
        row = {}
        for k, q in obs.items():
            if k not in pts:
                continue
            h = P[:, :3]@pts[k]+P[:, 3]
            q = np.asarray(q, dtype=float)
            if q.shape != (2,) or not np.isfinite(q).all():
                raise ValueError('Invalid observed pixel')
            row[k] = float(np.linalg.norm(h[:2]/h[2]-q)) if h[2] > 0 else float('inf')
        e = np.array(list(row.values()))
        views.append({'per_landmark_px': row, 'rms_px': float(np.sqrt(np.mean(e**2))) if len(e) else None,
                      'max_px': float(e.max()) if len(e) else None})
        everything.extend(row.values())
    e = np.array(everything)
    return {'views': views, 'rms_px': float(np.sqrt(np.mean(e**2))) if len(e) else None,
            'max_px': float(e.max()) if len(e) else None, 'observations': int(len(e))}


def evaluate(candidate, reference, candidate_landmarks, reference_landmarks, alignment_labels,
             allow_scale=True, regions=None, samples=20000, tolerances_mm=(1., 2., 5.),
             reference_cameras=None, reference_observations=None, seed=0):
    """Align by labelled landmarks only, then measure landmarks, reprojection and surface."""
    transform = similarity_transform(candidate_landmarks, reference_landmarks, alignment_labels, allow_scale)
    moved = candidate.copy()
    M = np.eye(4); M[:3, :3] = transform['scale']*np.asarray(transform['rotation']); M[:3, 3] = transform['translation']
    moved.apply_transform(M)
    est = {k: apply_transform(transform, p) for k, p in _labelled(candidate_landmarks, 'candidate').items()}
    report = {'method': 'landmark_aligned_exact_surface_deviation', 'alignment': transform,
              'landmarks': landmark_errors(est, reference_landmarks, transform['labels']),
              'surface': surface_deviation(moved, reference, samples, tolerances_mm, regions, seed)}
    if reference_cameras is not None:
        report['reprojection'] = reprojection_errors(est, reference_cameras, reference_observations)
    report.update(units='reference_mm', candidate_modified=False,
                  limitations='Fidelity is measured only against the supplied reference geometry and correspondences. '
                              'Landmarks used for alignment have optimistic residuals; held-out landmarks and surface '
                              'deviation are the independent measures. A synthetic reference proves nothing about real photographs.')
    return report


def execute(req):
    """API form: candidate and reference as CAD Mesh Body placements (GLB/STL)."""
    from .hybrid import load_body
    for key in ('candidate', 'reference'):
        body = req.get(key)
        if not isinstance(body, dict) or any(k not in body for k in ('source', 'format', 'size_mm')):
            raise ValueError(f'Supply the {key} mesh with explicit format and size')
    candidate, cand_digest = load_body(req['candidate'])
    reference, ref_digest = load_body(req['reference'])
    samples = req.get('samples', 20000)
    if type(samples) is not int or not 1000 <= samples <= 100_000:
        raise ValueError('Choose 1,000-100,000 surface samples')
    allow_scale = req.get('allow_scale', True)
    if type(allow_scale) is not bool:
        raise ValueError('allow_scale must be boolean')
    report = evaluate(candidate, reference, req.get('candidate_landmarks'), req.get('reference_landmarks'),
                      req.get('alignment_labels'), allow_scale, req.get('regions'), samples,
                      req.get('tolerances_mm', (1., 2., 5.)), req.get('reference_cameras'),
                      req.get('reference_observations'))
    report.update(candidate_sha256=cand_digest, reference_sha256=ref_digest)
    return report
