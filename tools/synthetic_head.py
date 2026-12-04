"""Synthetic parametric head and exact multi-camera capture, for fidelity benchmarks.

Everything here is generated analytically in code: a smooth implicit head-like
solid (cranium, face, nose, chin, cheeks, brow, asymmetric ears, neck, and real
eye-socket concavities), surface landmarks with known 3D positions, and pinhole
cameras with known intrinsics and poses. No face model, template, scan or photo
of any person is used, and no result on this shape says anything about real
photographs.

Run as a script to print an end-to-end fidelity report of the human photo
pipeline on this synthetic subject:

    python -m tools.synthetic_head
"""
import numpy as np
import cv2
import trimesh
from skimage.measure import marching_cubes

# label -> seed point (mm); snapped to the closest point on the generated surface.
# x: subject's left, y: up, z: facing direction.
LANDMARK_SEEDS = {
    'nose_tip': (0, -24, 115), 'nasion': (0, 6, 102), 'subnasale': (0, -36, 100),
    'chin': (0, -92, 80), 'forehead': (0, 50, 108), 'crown': (0, 112, 10),
    'chin_l': (22, -86, 68), 'chin_r': (-22, -86, 68),
    'eye_inner_l': (17, 2, 92), 'eye_inner_r': (-17, 2, 92),
    'eye_outer_l': (46, 2, 80), 'eye_outer_r': (-46, 2, 80),
    'brow_inner_l': (20, 22, 98), 'brow_inner_r': (-20, 22, 98),
    'brow_outer_l': (50, 20, 78), 'brow_outer_r': (-50, 20, 78),
    'forehead_l': (40, 52, 90), 'forehead_r': (-40, 52, 90),
    'cheek_l': (50, -14, 74), 'cheek_r': (-50, -14, 74),
    'alar_l': (14, -28, 96), 'alar_r': (-14, -28, 96),
    'temple_l': (68, 30, 40), 'temple_r': (-68, 30, 40),
    'jaw_l': (56, -62, 20), 'jaw_r': (-56, -62, 20),
    'ear_top_l': (80, 24, -8), 'ear_top_r': (-80, 20, -8),
    'ear_lobe_l': (78, -28, -6), 'ear_lobe_r': (-78, -32, -6),
    'tragus_l': (72, -4, 8), 'tragus_r': (-72, -8, 8),
    'mouth_l': (24, -56, 82), 'mouth_r': (-24, -56, 82),
    'lip_upper': (0, -46, 96), 'lip_lower': (0, -62, 92),
}
MOBILE = ('mouth_l', 'mouth_r', 'lip_upper', 'lip_lower')
STABLE = tuple(k for k in LANDMARK_SEEDS if k not in MOBILE)


def _ellipsoid(p, c, r):
    q = (p-np.asarray(c, float))/np.asarray(r, float)
    k0 = np.linalg.norm(q, axis=-1); k1 = np.linalg.norm(q/np.asarray(r, float), axis=-1)
    return k0*(k0-1)/np.maximum(k1, 1e-9)


def _smin(a, b, k):
    h = np.clip(.5+.5*(b-a)/k, 0, 1)
    return b*(1-h)+a*h-k*h*(1-h)


def head_field(p):
    """Approximate signed distance (mm), negative inside."""
    d = _ellipsoid(p, (0, 20, -10), (76, 92, 98))
    for c, r, k in (((0, -20, 22), (62, 70, 72), 10), ((0, -68, 42), (40, 26, 34), 10),
                    ((0, -8, 88), (10, 24, 14), 4), ((0, -22, 98), (9, 9, 9), 3),
                    ((38, -20, 55), (24, 20, 20), 8), ((-38, -20, 55), (24, 20, 20), 8),
                    ((30, 14, 74), (22, 8, 10), 5), ((-30, 14, 74), (22, 8, 10), 5),
                    ((74, -2, -8), (9, 26, 15), 3), ((-74, -6, -8), (9, 26, 15), 3)):
        d = _smin(d, _ellipsoid(p, c, r), k)
    # Neck: vertical capped cylinder.
    q = p-np.array([0, -110, -12.])
    radial = np.hypot(q[..., 0], q[..., 2])-48; axial = abs(q[..., 1])-55
    neck = np.minimum(np.maximum(radial, axial), 0)+np.hypot(np.maximum(radial, 0), np.maximum(axial, 0))
    d = _smin(d, neck, 12)
    # Eye sockets: genuine concavities that silhouettes cannot reveal.
    for x in (31, -31):
        e = _ellipsoid(p, (x, 4, 82), (14, 11, 12))
        h = np.clip(.5-.5*(d+e)/4, 0, 1)
        d = d*(1-h)-e*h+4*h*(1-h)
    return d


def head_mesh(spacing=2.):
    lo, hi = np.array([-100, -175, -125.]), np.array([100, 125, 125.])
    axes = [np.arange(a, b+spacing/2, spacing) for a, b in zip(lo, hi)]
    grid = np.stack(np.meshgrid(*axes, indexing='ij'), -1)
    field = head_field(grid)
    v, f, _, _ = marching_cubes(field, 0., spacing=(spacing,)*3, gradient_direction='descent', allow_degenerate=False)
    mesh = trimesh.Trimesh(v+lo, f, process=True)
    if not mesh.is_volume:
        raise RuntimeError('synthetic head is not a closed volume')
    return mesh


def landmarks(mesh):
    from ezcad.human_fidelity import SurfaceIndex
    labels = list(LANDMARK_SEEDS)
    _, _, closest, _ = SurfaceIndex(mesh).query(np.array([LANDMARK_SEEDS[k] for k in labels], float))
    return {k: p for k, p in zip(labels, closest)}


def regions(truth):
    """Named spherical evaluation regions centred on ground-truth landmarks (mm)."""
    t = truth
    return {'nose': {'center_mm': t['nose_tip'].tolist(), 'radius_mm': 22.},
            'eye_socket_l': {'center_mm': [31., 4, 82+12], 'radius_mm': 16.},
            'eye_socket_r': {'center_mm': [-31., 4, 82+12], 'radius_mm': 16.},
            'mouth_chin': {'center_mm': ((t['lip_lower']+t['chin'])/2).tolist(), 'radius_mm': 25.},
            'cheek_l': {'center_mm': t['cheek_l'].tolist(), 'radius_mm': 20.},
            'ear_l': {'center_mm': t['tragus_l'].tolist(), 'radius_mm': 28.},
            'ear_r': {'center_mm': t['tragus_r'].tolist(), 'radius_mm': 28.},
            'forehead': {'center_mm': t['forehead'].tolist(), 'radius_mm': 30.},
            'crown': {'center_mm': t['crown'].tolist(), 'radius_mm': 35.},
            'back_of_head': {'center_mm': [0., 20, -108], 'radius_mm': 45.}}


def surface_normals(mesh, points):
    from ezcad.human_fidelity import SurfaceIndex
    labels = list(points)
    _, _, _, face = SurfaceIndex(mesh).query(np.array([points[k] for k in labels], float))
    return {k: mesh.face_normals[f] for k, f in zip(labels, face)}


def look_at(center, target=(0, -20, 10), up=(0, 1, 0)):
    C = np.asarray(center, float); z = np.asarray(target, float)-C; z /= np.linalg.norm(z)
    x = np.cross(z, up); x /= np.linalg.norm(x); y = np.cross(z, x)
    R = np.stack([x, y, z])
    return R, -R@C


def ring(yaws=(-70, -50, -30, -15, 0, 15, 30, 50, 70), pitches=(0,), extra=((-40, 20), (40, 20), (0, 22), (-25, -15), (25, -15)), distance=650.):
    out = []
    for pitch in pitches:
        for yaw in yaws:
            out.append((yaw, pitch))
    out.extend(extra)
    centers = []
    for yaw, pitch in out:
        a, b = np.radians(yaw), np.radians(pitch)
        centers.append(np.array([0, -20, 10])+distance*np.array([np.sin(a)*np.cos(b), np.sin(b), np.cos(a)*np.cos(b)]))
    return centers


def render(mesh, points, K, R, t, size, normals=None, min_cos=.17):
    """Binary silhouette and the visible (unoccluded, front-facing) landmark pixels.

    `normals` maps landmark labels to their true surface normals (computed once
    per capture); visibility always uses the true surface, never a displaced point.
    """
    w, h = size
    v = np.asarray(mesh.vertices); f = np.asarray(mesh.faces)
    cam = v@R.T+t
    if np.any(cam[:, 2] <= 1):
        raise ValueError('mesh behind camera')
    uv = cam[:, :2]/cam[:, 2:]*[K[0, 0], K[1, 1]]+K[:2, 2]
    C = -R.T@t
    front = np.einsum('ij,ij->i', mesh.face_normals, C-mesh.triangles_center) > 0
    mask = np.zeros((h, w), np.uint8)
    fixed = np.round(uv*16).astype(np.int32)
    for tri in f[front]:
        cv2.fillConvexPoly(mask, fixed[tri], 1, lineType=cv2.LINE_8, shift=4)
    tri = mesh.triangles[front]
    normals = surface_normals(mesh, points) if normals is None else normals
    obs = {}
    for k, p in points.items():
        ray = p-C; depth = np.linalg.norm(ray); ray /= depth
        if normals[k]@(-ray) < min_cos:
            continue
        # Moller-Trumbore against all front faces: anything hit clearly before p occludes it.
        e1, e2 = tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0]
        pv = np.cross(ray, e2); det = np.einsum('ij,ij->i', e1, pv)
        ok = abs(det) > 1e-12
        inv = np.where(ok, 1/np.where(ok, det, 1), 0)
        tv = C-tri[:, 0]; u = np.einsum('ij,ij->i', tv, pv)*inv
        qv = np.cross(tv, e1); vv = (qv@ray)*inv; dist = np.einsum('ij,ij->i', e2, qv)*inv
        hit = ok & (u >= 0) & (vv >= 0) & (u+vv <= 1) & (dist > 0) & (dist < depth-1.)
        if hit.any():
            continue
        q = K@(R@p+t)
        obs[k] = q[:2]/q[2]
    return mask.astype(bool), obs


def capture(mesh, truth, focal=1000., size=(600, 800), centers=None, noise_px=0., seed=0, expressive=(), expression_mm=None):
    """Known-camera capture. Views in `expressive` observe displaced mobile landmarks."""
    w, h = size
    K = np.array([[focal, 0, (w-1)/2], [0, focal, (h-1)/2], [0, 0, 1.]])
    rng = np.random.default_rng(seed)
    shift = {} if expression_mm is None else {k: np.asarray(v, float) for k, v in expression_mm.items()}
    views = []; normals = surface_normals(mesh, truth)
    for i, C in enumerate(ring() if centers is None else centers):
        R, t = look_at(C)
        pts = {k: p+shift.get(k, 0)*(i in expressive) for k, p in truth.items()}
        mask, obs = render(mesh, pts, K, R, t, size, normals)
        if mask[0].any() or mask[-1].any() or mask[:, 0].any() or mask[:, -1].any():
            raise ValueError('synthetic silhouette clipped')
        exact = {k: q.copy() for k, q in obs.items()}
        obs = {k: (q+rng.normal(0, noise_px, 2)).tolist() for k, q in obs.items()}
        views.append({'K': K, 'R': R, 't': t, 'P': K@np.column_stack([R, t]), 'mask': mask,
                      'observations': obs, 'exact': exact, 'center': np.asarray(C, float)})
    return views


def png(mask, shade=0):
    import base64, io
    from PIL import Image
    rgba = np.zeros(mask.shape+(4,), np.uint8)
    yy, xx = np.indices(mask.shape)
    rgba[..., 0] = 90+shade; rgba[..., 1] = (xx*7+yy*3) % 200; rgba[..., 2] = 120
    rgba[..., 3] = mask*255
    f = io.BytesIO(); Image.fromarray(rgba, 'RGBA').save(f, format='PNG')
    return base64.b64encode(f.getvalue()).decode()


def exact_camera_report(views, truth):
    """Ground-truth cameras in the auto_bootstrap report shape, to isolate the surface stage."""
    return {'fixed_anchors': {k: p.tolist() for k, p in truth.items() if k in STABLE},
            'camera_estimates': [{'view': i, 'accepted': True, 'intrinsics': v['K'].tolist()} for i, v in enumerate(views)],
            'views': [{'view': i, 'accepted': True, 'projection': v['P'].tolist()} for i, v in enumerate(views)]}


def split_alignment(labels):
    """Every other sorted label aligns; the rest are held out as independent checks."""
    labels = sorted(labels)
    return labels[::2], labels[1::2]


def _evaluate(mesh, anchors, reference, truth, views, align, allow_scale):
    from ezcad.human_fidelity import evaluate
    return evaluate(mesh, reference, anchors, truth, align, allow_scale, regions(truth), 20000, (1., 2., 5.),
                    [v['P'].tolist() for v in views], [{k: q.tolist() for k, q in v['exact'].items()} for v in views])


def scene(spacing=2., noise_px=.3, seed=0, **capture_args):
    reference = head_mesh(spacing); truth = landmarks(reference)
    return reference, truth, capture(reference, truth, noise_px=noise_px, seed=seed, **capture_args)


def run_exact(resolution=64, spacing=2., noise_px=.3, seed=0, prepared=None, coherence=False):
    """Surface stage only, with exact cameras: the silhouette-hull error floor."""
    from ezcad.human_generate import build_surface, _load
    reference, truth, views = prepared or scene(spacing, noise_px, seed)
    rows = _load([png(v['mask'], i) for i, v in enumerate(views)], None)
    report = exact_camera_report(views, truth)
    mesh, stage = build_surface(rows, report, list(range(len(views))), resolution, False, coherence)
    align, _ = split_alignment(report['fixed_anchors'])
    return stage, _evaluate(mesh, report['fixed_anchors'], reference, truth, views, align, False), reference, truth, views


def run_pipeline(resolution=64, spacing=2., noise_px=.3, seed=0, prepared=None):
    """Full local photo pipeline (estimated focal and pose, unpatched), then fidelity."""
    from ezcad.human_generate import execute
    from ezcad.hybrid import load_body
    reference, truth, views = prepared or scene(spacing, noise_px, seed)
    req = {'operation': 'human_generate', 'allow_estimate': True,
           'images': [png(v['mask'], i) for i, v in enumerate(views)],
           'observations': [v['observations'] for v in views],
           'neutral_indices': list(range(len(views))), 'stable_labels': list(STABLE),
           'resolution': resolution, 'dense_detail': False}
    result = execute(req)
    # Reload the exported artifact exactly as CAD insertion would, in the
    # frame of relative_bounds, which is also the frame of alignment_landmarks.
    b = result['relative_bounds']
    body = {'source': result['glb'], 'format': 'glb', 'source_sha256': result['artifact_sha256'],
            'size_mm': result['relative_longest_extent'], 'tx': (b[0][0]+b[1][0])/2,
            'ty': (b[0][1]+b[1][1])/2, 'tz': b[0][2], 'rx': 0, 'ry': 0, 'rz': 0}
    candidate, _ = load_body(body)
    anchors = result['reconstruction']['alignment_landmarks']
    align, _ = split_alignment(anchors)
    return result, _evaluate(candidate, anchors, reference, truth, views, align, True), reference, truth, views


def summary(report):
    s = report['surface']
    return {'alignment_residual_rms_mm': report['alignment']['residual_rms'],
            'held_out_landmarks': report['landmarks']['held_out'],
            'reprojection_rms_px': report['reprojection']['rms_px'],
            'chamfer_mean_mm': s['chamfer_mean_mm'], 'hausdorff_mm': s['hausdorff_mm'],
            'accuracy_mean_signed_mm': s['accuracy']['mean_signed_mm'],
            'reference_outside_candidate_fraction': 1-s['completeness']['excess_fraction'],
            'f_scores': {f['tolerance_mm']: round(f['f_score'], 4) for f in s['f_scores']},
            'volume_ratio': s['volume_ratio'],
            'regions': {k: {'symmetric_rms_mm': r['symmetric_rms_mm'], 'mean_signed_mm': r['mean_signed_mm']}
                        for k, r in s['regions'].items()}}


if __name__ == '__main__':
    import argparse, json
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--resolution', type=int, default=128)
    parser.add_argument('--spacing', type=float, default=2.)
    parser.add_argument('--noise-px', type=float, default=.3)
    parser.add_argument('--seed', type=int, default=0)
    a = parser.parse_args()
    out = {'subject': 'synthetic parametric head (no real person)', 'noise_px': a.noise_px, 'seed': a.seed}
    prepared = scene(a.spacing, a.noise_px, a.seed)
    stage, exact, reference, _, views = run_exact(a.resolution, prepared=prepared)
    out.update(views=len(views), reference_faces=len(reference.faces), exact_cameras=summary(exact))
    try:
        result, estimated, _, _, _ = run_pipeline(a.resolution, prepared=prepared)
        out['estimated_cameras'] = summary(estimated)
        out['estimated_focal_px'] = [round(c['focal_px'], 1) for c in result['reconstruction']['camera_estimates'] if c['accepted']]
        out['true_focal_px'] = float(views[0]['K'][0, 0])
    except ValueError as exc:
        out['estimated_cameras'] = {'failed': str(exc)}
    print(json.dumps(out, indent=1))
