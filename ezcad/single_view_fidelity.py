"""Deterministic reference-based fidelity metrics for single-image reconstruction.

Compare a candidate mesh with a known reference mesh that is already expressed
in the same coordinate frame and unit (for example both passed through the CAD
Mesh Body normalization). The functions never fit, scale, repair or mutate
either mesh; alignment is the caller's explicit responsibility and must be
reported alongside the numbers.

Measurements
- Surface: exact point-to-triangle distances from deterministic,
  area-weighted surface samples in both directions. Reports accuracy
  (candidate to reference), completeness (reference to candidate), Chamfer-L1
  (mean of both means), the sampled Hausdorff bound, F-score at explicit
  distance thresholds (Knapitsch et al. 2017; Tatarchenko et al. 2019), and
  oriented plus unoriented normal consistency.
- Silhouettes: exact pixel-centre coverage rasterization of both meshes from
  fixed orthographic cameras sharing one framing; reports IoU, pixel
  precision/recall, area ratio and symmetric boundary distance.

Only NumPy, SciPy and trimesh are required, so the same code runs in the CAD
environment and in the separate TripoSR acceptance environment.
"""
import math

import numpy as np

METHOD = 'single_view_fidelity_v1'
MAX_FACES = 1_000_000
DEFAULT_THRESHOLDS_MM = (1.0, 2.0, 5.0)
# Name, yaw degrees, elevation degrees. The camera sits along
# (cos el cos yaw, cos el sin yaw, sin el) from the framing centre, with CAD Z up.
DEFAULT_VIEWS = (
    ('front', -90.0, 0.0),
    ('right', 0.0, 0.0),
    ('top', -90.0, 90.0),
    ('iso_045', 45.0, 30.0),
    ('iso_135', 135.0, 30.0),
    ('iso_225', 225.0, 30.0),
    ('iso_315', 315.0, 30.0),
)
LIMITATIONS = ('Reference-based measurement in the supplied shared frame; no pose, scale or '
               'shape fitting. Surface distances use deterministic random surface samples '
               'with exact point-to-triangle distance, so Hausdorff is a sampled lower bound. '
               'Orthographic silhouettes ignore interior cavities that are not visible as '
               'through-holes. Not a physical-accuracy or neural-quality certification.')


def _check_mesh(mesh, name):
    vertices = np.asarray(getattr(mesh, 'vertices', ()), dtype=float)
    faces = np.asarray(getattr(mesh, 'faces', ()), dtype=np.int64)
    if vertices.ndim != 2 or vertices.shape[1:] != (3,) or faces.ndim != 2 or faces.shape[1:] != (3,):
        raise ValueError(f'{name} must be a triangle mesh')
    if not 1 <= len(faces) <= MAX_FACES:
        raise ValueError(f'{name} must have 1–{MAX_FACES:,} triangles')
    if not np.isfinite(vertices).all() or faces.min() < 0 or faces.max() >= len(vertices):
        raise ValueError(f'{name} has non-finite vertices or invalid face indices')
    area = float(mesh.area)
    if not math.isfinite(area) or area <= 0:
        raise ValueError(f'{name} has no measurable surface area')
    return vertices, faces


def _check_samples(samples):
    if type(samples) is not int or not 256 <= samples <= 20000:
        raise ValueError('Sample count must be an integer from 256 to 20,000')
    return samples


def _check_thresholds(thresholds):
    values = tuple(thresholds)
    if not 1 <= len(values) <= 8 or any(type(t) not in (int, float) or not math.isfinite(t) or t <= 0 for t in values):
        raise ValueError('Use 1–8 positive finite F-score thresholds')
    if len(set(values)) != len(values):
        raise ValueError('F-score thresholds must be unique')
    return tuple(sorted(float(t) for t in values))


def closest_surface(points, mesh, max_pairs=2_000_000):
    """Exact unsigned distance from each point to the triangle surface.

    Returns (distance, closest_point, triangle_index). Candidate triangles are
    pruned conservatively: the nearest vertex distance U is an upper bound on
    the surface distance, and a triangle with circumscribing centroid radius R
    can only be closer than U if its centroid lies within U + R. Triangles are
    grouped by radius class so large and small facets are both pruned tightly.
    """
    from scipy.spatial import cKDTree
    from trimesh.triangles import closest_point
    points = np.asarray(points, dtype=float)
    if points.ndim != 2 or points.shape[1:] != (3,) or not len(points) or not np.isfinite(points).all():
        raise ValueError('Expected finite N x 3 query points')
    vertices, faces = _check_mesh(mesh, 'Surface')
    triangles = vertices[faces]
    centroids = triangles.mean(axis=1)
    radii = np.sqrt(((triangles - centroids[:, None, :]) ** 2).sum(axis=2).max(axis=1))
    used = np.unique(faces)
    upper = cKDTree(vertices[used]).query(points)[0]
    # Radius classes by powers of two, relative to the largest radius.
    top = float(radii.max())
    if top <= 0:
        classes = [np.arange(len(faces))]
        class_radius = [0.0]
    else:
        level = np.floor(np.log2(np.maximum(radii, top * 2.0 ** -40) / top)).astype(int)
        classes, class_radius = [], []
        for value in np.unique(level):
            ids = np.flatnonzero(level == value)
            classes.append(ids)
            class_radius.append(float(radii[ids].max()))
    trees = [cKDTree(centroids[ids]) for ids in classes]
    best = np.full(len(points), np.inf)
    nearest = np.zeros((len(points), 3))
    index = np.full(len(points), -1, dtype=np.int64)
    slack = 1e-9 * max(1.0, float(np.abs(vertices).max()))
    for ids, tree, r in zip(classes, trees, class_radius):
        # Query in bounded point chunks to cap pair memory.
        start = 0
        while start < len(points):
            stop = min(len(points), start + 512)
            hits = tree.query_ball_point(points[start:stop], upper[start:stop] + r + slack)
            counts = np.fromiter((len(h) for h in hits), dtype=np.int64, count=stop - start)
            if counts.sum() > max_pairs and stop - start > 1:
                # Dense chunk: keep only the prefix that fits the pair budget
                # (always at least one point); the rest is queried next pass.
                fit = int(np.searchsorted(np.cumsum(counts), max_pairs, side='right'))
                stop = start + max(1, fit)
                hits = hits[:stop - start]
                counts = counts[:stop - start]
            if counts.sum():
                owner = np.repeat(np.arange(start, stop), counts)
                tri = ids[np.concatenate([np.asarray(h, dtype=np.int64) for h in hits if len(h)])]
                q = closest_point(triangles[tri], points[owner])
                d = np.sqrt(((q - points[owner]) ** 2).sum(axis=1))
                # Deterministic per-point minimum: sort by owner, distance, triangle id.
                order = np.lexsort((tri, d, owner))
                owner, d, tri, q = owner[order], d[order], tri[order], q[order]
                first = np.flatnonzero(np.r_[True, owner[1:] != owner[:-1]])
                o = owner[first]
                better = (d[first] < best[o]) | ((d[first] == best[o]) & (tri[first] < index[o]))
                o = o[better]
                best[o] = d[first][better]
                nearest[o] = q[first][better]
                index[o] = tri[first][better]
            start = stop
    if (index < 0).any() or not np.isfinite(best).all():
        raise ValueError('Surface distance query failed')
    return best, nearest, index


def _directed(src_points, src_normals, dst_mesh, thresholds):
    distance, _, tri = closest_surface(src_points, dst_mesh)
    normals = np.asarray(dst_mesh.face_normals, dtype=float)[tri]
    cosine = np.clip((src_normals * normals).sum(axis=1), -1.0, 1.0)
    return distance, cosine, {
        'mean_mm': float(distance.mean()),
        'rms_mm': float(np.sqrt((distance ** 2).mean())),
        'median_mm': float(np.median(distance)),
        'p95_mm': float(np.percentile(distance, 95)),
        'max_mm': float(distance.max()),
        'within_threshold_fraction': {f'{t:g}': float(np.mean(distance <= t)) for t in thresholds},
    }


def surface_metrics(candidate, reference, samples=4096, thresholds_mm=DEFAULT_THRESHOLDS_MM, seeds=(101, 211)):
    """Bidirectional exact sample-to-surface comparison of two aligned meshes."""
    import trimesh
    samples = _check_samples(samples)
    thresholds = _check_thresholds(thresholds_mm)
    if len(seeds) != 2 or any(type(s) is not int or s < 0 for s in seeds):
        raise ValueError('Provide two non-negative integer sampling seeds')
    _check_mesh(candidate, 'Candidate')
    _check_mesh(reference, 'Reference')
    a, fa = trimesh.sample.sample_surface(candidate, samples, seed=seeds[0])
    b, fb = trimesh.sample.sample_surface(reference, samples, seed=seeds[1])
    na = np.asarray(candidate.face_normals, dtype=float)[fa]
    nb = np.asarray(reference.face_normals, dtype=float)[fb]
    da, ca, accuracy = _directed(a, na, reference, thresholds)
    db, cb, completeness = _directed(b, nb, candidate, thresholds)
    fscore = {}
    for t in thresholds:
        precision = float(np.mean(da <= t))
        recall = float(np.mean(db <= t))
        fscore[f'{t:g}'] = {'precision': precision, 'recall': recall,
                            'f_score': 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)}
    return {
        'samples_per_surface': samples,
        'sampling_seeds': list(seeds),
        'distance': 'exact point-to-triangle from area-weighted surface samples',
        'accuracy_candidate_to_reference': accuracy,
        'completeness_reference_to_candidate': completeness,
        'chamfer_l1_mm': (accuracy['mean_mm'] + completeness['mean_mm']) / 2,
        'chamfer_l2_mm2': float(((da ** 2).mean() + (db ** 2).mean()) / 2),
        'hausdorff_sampled_mm': max(accuracy['max_mm'], completeness['max_mm']),
        'f_score': fscore,
        'thresholds_mm': list(thresholds),
        # Unoriented consistency is the usual metric; the oriented value
        # exposes inverted winding or inside-out surfaces.
        'normal_consistency': float((np.abs(ca).mean() + np.abs(cb).mean()) / 2),
        'normal_consistency_oriented': float((ca.mean() + cb.mean()) / 2),
    }


def view_basis(yaw_deg, elevation_deg):
    """Right-handed orthographic basis: image right, image up, toward camera."""
    for value in (yaw_deg, elevation_deg):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError('View angles must be finite numbers')
    if not -90 <= elevation_deg <= 90:
        raise ValueError('Elevation must be within ±90 degrees')
    az, el = math.radians(yaw_deg), math.radians(elevation_deg)
    forward = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
    right = np.array([-math.sin(az), math.cos(az), 0.0])
    up = np.cross(forward, right)
    return right, up / np.linalg.norm(up), forward


def framing(*meshes, margin=1.1):
    """One shared orthographic window that contains every mesh from any direction."""
    if type(margin) not in (int, float) or not 1 <= margin <= 4:
        raise ValueError('Framing margin must be 1–4')
    if not meshes:
        raise ValueError('Framing needs at least one mesh')
    first = np.asarray(meshes[0].bounds, dtype=float)
    center = first.mean(axis=0)
    radius = max(float(np.sqrt(((np.asarray(m.vertices, dtype=float) - center) ** 2).sum(axis=1)).max()) for m in meshes)
    if not math.isfinite(radius) or radius <= 0:
        raise ValueError('Framing requires a non-degenerate mesh')
    return {'center_mm': center.tolist(), 'window_mm': 2 * radius * margin}


def render_silhouette(mesh, yaw_deg, elevation_deg, center_mm, window_mm, size_px, max_candidates=4_000_000):
    """Exact orthographic pixel-centre coverage mask (row 0 at the image top)."""
    vertices, faces = _check_mesh(mesh, 'Mesh')
    if type(size_px) is not int or not 16 <= size_px <= 2048:
        raise ValueError('Silhouette size must be 16–2048 pixels')
    if type(window_mm) not in (int, float) or not math.isfinite(window_mm) or window_mm <= 0:
        raise ValueError('Silhouette window must be positive')
    center = np.asarray(center_mm, dtype=float)
    if center.shape != (3,) or not np.isfinite(center).all():
        raise ValueError('Silhouette centre must be a finite 3D point')
    right, up, _ = view_basis(yaw_deg, elevation_deg)
    rel = vertices - center
    scale = size_px / window_mm
    x = (rel @ right + window_mm / 2) * scale
    y = (window_mm / 2 - rel @ up) * scale
    tx, ty = x[faces], y[faces]
    area2 = (tx[:, 1] - tx[:, 0]) * (ty[:, 2] - ty[:, 0]) - (tx[:, 2] - tx[:, 0]) * (ty[:, 1] - ty[:, 0])
    # Edge-on triangles cover no area; their outline belongs to adjacent faces.
    keep = np.abs(area2) > 1e-12 * max(1.0, size_px) ** 2
    tx, ty, area2 = tx[keep], ty[keep], area2[keep]
    x0 = np.clip(np.ceil(tx.min(axis=1) - .5), 0, size_px).astype(np.int64)
    x1 = np.clip(np.floor(tx.max(axis=1) - .5), -1, size_px - 1).astype(np.int64)
    y0 = np.clip(np.ceil(ty.min(axis=1) - .5), 0, size_px).astype(np.int64)
    y1 = np.clip(np.floor(ty.max(axis=1) - .5), -1, size_px - 1).astype(np.int64)
    w = np.maximum(x1 - x0 + 1, 0)
    h = np.maximum(y1 - y0 + 1, 0)
    n = w * h
    mask = np.zeros((size_px, size_px), dtype=bool)
    live = np.flatnonzero(n)
    total = np.cumsum(n[live])
    start = 0
    while start < len(live):
        base = total[start - 1] if start else 0
        stop = max(start + 1, int(np.searchsorted(total, base + max_candidates, side='right')))
        ids = live[start:stop]
        counts = n[ids]
        tri = np.repeat(ids, counts)
        offsets = np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts)
        px = x0[tri] + offsets % w[tri]
        py = y0[tri] + offsets // w[tri]
        cx, cy = px + .5, py + .5
        ax, ay = tx[tri], ty[tri]
        inv = 1.0 / area2[tri]
        l0 = ((ax[:, 1] - cx) * (ay[:, 2] - cy) - (ax[:, 2] - cx) * (ay[:, 1] - cy)) * inv
        l1 = ((ax[:, 2] - cx) * (ay[:, 0] - cy) - (ax[:, 0] - cx) * (ay[:, 2] - cy)) * inv
        l2 = 1.0 - l0 - l1
        inside = (l0 >= -1e-9) & (l1 >= -1e-9) & (l2 >= -1e-9)
        mask[py[inside], px[inside]] = True
        start = stop
    return mask


def _boundary(mask):
    from scipy.ndimage import binary_erosion
    return mask & ~binary_erosion(mask, structure=np.ones((3, 3), dtype=bool), border_value=0)


def silhouette_agreement(candidate_mask, reference_mask, pixel_mm=1.0):
    """IoU, pixel precision/recall and symmetric boundary distance of two masks."""
    from scipy.ndimage import distance_transform_edt
    a = np.asarray(candidate_mask)
    b = np.asarray(reference_mask)
    if a.shape != b.shape or a.ndim != 2 or a.dtype != bool or b.dtype != bool:
        raise ValueError('Silhouettes must be equal-shape boolean images')
    if type(pixel_mm) not in (int, float) or not math.isfinite(pixel_mm) or pixel_mm <= 0:
        raise ValueError('Pixel size must be positive')
    if not b.any():
        raise ValueError('Reference silhouette is empty')
    inter = int(np.count_nonzero(a & b))
    union = int(np.count_nonzero(a | b))
    ca, cb = int(np.count_nonzero(a)), int(np.count_nonzero(b))
    result = {'iou': inter / union, 'precision': inter / ca if ca else 0.0, 'recall': inter / cb,
              'area_ratio': ca / cb, 'candidate_px': ca, 'reference_px': cb, 'intersection_px': inter,
              'union_px': union, 'boundary': None,
              'touches_border': bool(a[0].any() or a[-1].any() or a[:, 0].any() or a[:, -1].any()
                                     or b[0].any() or b[-1].any() or b[:, 0].any() or b[:, -1].any())}
    if ca:
        ea, eb = _boundary(a), _boundary(b)
        to_b = distance_transform_edt(~eb)[ea]
        to_a = distance_transform_edt(~ea)[eb]
        both = np.concatenate([to_b, to_a])
        result['boundary'] = {'mean_px': float(both.mean()), 'p95_px': float(np.percentile(both, 95)),
                              'max_px': float(both.max()), 'mean_mm': float(both.mean() * pixel_mm),
                              'p95_mm': float(np.percentile(both, 95) * pixel_mm),
                              'max_mm': float(both.max() * pixel_mm)}
    return result


def _views(views):
    out = []
    for item in views:
        if not isinstance(item, (tuple, list)) or len(item) != 3 or not isinstance(item[0], str) or not 1 <= len(item[0]) <= 64:
            raise ValueError('Each view is (name, yaw_deg, elevation_deg)')
        view_basis(item[1], item[2])
        out.append((item[0], float(item[1]), float(item[2])))
    if not 1 <= len(out) <= 32 or len({v[0] for v in out}) != len(out):
        raise ValueError('Use 1–32 uniquely named views')
    return out


def silhouette_metrics(candidate, reference, views=DEFAULT_VIEWS, size_px=384, margin=1.1):
    views = _views(views)
    frame = framing(reference, candidate, margin=margin)
    pixel = frame['window_mm'] / size_px if type(size_px) is int else None
    rows = []
    for name, yaw, elevation in views:
        cm = render_silhouette(candidate, yaw, elevation, frame['center_mm'], frame['window_mm'], size_px)
        rm = render_silhouette(reference, yaw, elevation, frame['center_mm'], frame['window_mm'], size_px)
        rows.append({'view': name, 'yaw_deg': yaw, 'elevation_deg': elevation,
                     **silhouette_agreement(cm, rm, pixel)})
    ious = [r['iou'] for r in rows]
    worst = int(np.argmin(ious))
    return {'projection': 'orthographic', 'coverage': 'exact pixel-centre', 'size_px': size_px,
            'pixel_mm': pixel, **frame, 'views': rows, 'mean_iou': float(np.mean(ious)),
            'min_iou': float(ious[worst]), 'min_iou_view': rows[worst]['view']}


def compare(candidate, reference, samples=4096, thresholds_mm=DEFAULT_THRESHOLDS_MM, views=DEFAULT_VIEWS, size_px=384):
    """Full deterministic report. Neither mesh is modified."""
    before = (np.array(candidate.vertices, copy=True), np.array(reference.vertices, copy=True))
    report = {'method': METHOD,
              'surface': surface_metrics(candidate, reference, samples, thresholds_mm),
              'silhouettes': silhouette_metrics(candidate, reference, views, size_px),
              'alignment': 'caller supplied shared frame; no fitting, scaling or repair',
              'limitations': LIMITATIONS}
    if not (np.array_equal(before[0], candidate.vertices) and np.array_equal(before[1], reference.vertices)):
        raise ValueError('Fidelity measurement modified an input mesh')
    return report


def self_test():
    """Analytic checks runnable in any environment with NumPy, SciPy and trimesh."""
    import trimesh
    # Pixel-aligned box: 1 mm pixels, edges fall between pixel centres.
    box = trimesh.creation.box(extents=[40, 20, 10])
    top = render_silhouette(box, -90, 90, [0, 0, 0], 128, 128)
    assert int(top.sum()) == 800, int(top.sum())
    shifted = box.copy()
    shifted.apply_translation([10, 0, 0])
    moved = render_silhouette(shifted, -90, 90, [0, 0, 0], 128, 128)
    shift_iou = silhouette_agreement(moved, top)['iou']
    assert shift_iou == 0.6, shift_iou
    # Concentric spheres 2 mm apart: exact distances ~2 mm, F-score switches at 2 mm.
    outer = trimesh.creation.icosphere(subdivisions=5, radius=50)
    inner = trimesh.creation.icosphere(subdivisions=5, radius=48)
    s = surface_metrics(inner, outer, 2048)
    assert abs(s['chamfer_l1_mm'] - 2) < .05, s['chamfer_l1_mm']
    assert s['f_score']['1']['f_score'] == 0 and s['f_score']['5']['f_score'] == 1
    assert s['normal_consistency'] > .999 and s['normal_consistency_oriented'] > .999
    same = surface_metrics(outer, outer, 2048)
    assert same['chamfer_l1_mm'] < 1e-9 and same['f_score']['1']['f_score'] == 1
    flipped = outer.copy()
    flipped.invert()
    assert surface_metrics(flipped, outer, 2048)['normal_consistency_oriented'] < -.999
    # Through-bore lost: top-view IoU equals annulus/disc area ratio.
    ring = trimesh.creation.revolve([[12, 0], [40, 0], [40, 8], [12, 8], [12, 0]], sections=256)
    disc = trimesh.creation.revolve([[0, 0], [40, 0], [40, 8], [0, 8], [0, 0]], sections=256)
    report = silhouette_metrics(disc, ring, [('top', -90, 90)], size_px=512)
    expected = (40 ** 2 - 12 ** 2) / 40 ** 2
    assert abs(report['views'][0]['iou'] - expected) < .01, report['views'][0]['iou']
    return {'pixel_aligned_box_px': int(top.sum()), 'shifted_box_iou': shift_iou,
            'sphere_2mm_chamfer_l1_mm': s['chamfer_l1_mm'],
            'sphere_2mm_f_score': {k: v['f_score'] for k, v in s['f_score'].items()},
            'identical_chamfer_l1_mm': same['chamfer_l1_mm'],
            'plugged_bore_top_iou': report['views'][0]['iou'], 'plugged_bore_expected_iou': expected,
            'actual_neural_inference': False}
