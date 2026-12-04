"""Deterministic geometric acceptance for generated meshes.

This module compares a reconstructed (candidate) triangle mesh with a reference
mesh and reports geometric fidelity, completeness, topology, scale status and
runtime. It never runs a neural model itself and never claims real-weight
results; callers supply the candidate (or a ``generate`` callable to time).

Pipeline, in this exact order (all steps documented in the report):

1. **Scale normalization** (``scale``), applied about the candidate's surface
   centroid so it does not move the centroid:

   * ``'none'``: physical units are kept. Required for a physical-scale verdict.
   * ``'rms_radius'``: candidate scaled so the RMS distance of its surface from
     its area-weighted centroid equals the reference's. Rotation invariant and
     computed exactly from the triangles (no sampling).
   * ``'longest_extent'``: candidate scaled so its longest axis-aligned extent
     equals the reference's. This mirrors EZ-CAD's mesh-insertion convention
     (``size_mm`` is the longest extent) but depends on the input orientation.

2. **Rigid alignment** (``alignment``):

   * ``'none'``: compare in the supplied frames.
   * ``'centroid'``: translate candidate area-weighted surface centroid onto the
     reference's.
   * ``'axes'``: ``'centroid'`` plus a search over the 24 proper signed-axis
     rotations (no reflections) about the centroid, ranked by symmetric Chamfer
     on a *separate* ranking sample set; ties go to the first rotation in a
     fixed enumeration order with identity first.
   * ``'axes_icp'``: ``'axes'`` followed by a fixed-iteration rigid
     point-to-point ICP (Kabsch, no scale, no reflection) on the ranking
     samples.

   Reference-assisted alignment is a diagnostic: it removes pose error a user
   would fix by hand when inserting a mesh, and must not be read as predicted
   pose accuracy.

3. **Surface deviation**: ``samples`` points are drawn on each surface by
   area-weighted barycentric sampling with fixed PCG64 seeds (independent of the
   ranking samples). Each sample's *exact* Euclidean distance to the other
   triangle surface is computed (point-to-triangle, pruned with a KD-tree using
   a provably safe bound; no rtree/embree dependency). Reported:

   * ``chamfer_l1_mm``: mean of the two directed mean distances.
   * ``chamfer_rms_mm``: square root of the mean of the two directed mean
     squared distances.
   * ``hausdorff_mm``: larger of the two directed sample maxima. Because only
     samples are queried this is a lower bound on the true Hausdorff distance.
   * ``hausdorff_p95_mm``: larger of the two directed 95th percentiles.
   * ``coverage``: at each threshold tau, ``completeness`` (fraction of
     reference samples within tau of the candidate, i.e. recall), ``accuracy``
     (fraction of candidate samples within tau of the reference, precision) and
     their harmonic mean ``f_score``.

   Distances are in reference units (millimetres for the synthetic corpus).

4. **Topology** of the candidate *as supplied* (no repair, merge or mutation):
   watertightness, winding consistency, face-connected component count,
   boundary and non-manifold edge counts, degenerate faces, Euler number,
   area, and volume when the mesh is a positive closed volume.

5. **Physical scale status**: the RMS-radius ratio candidate/reference is
   always measured before normalization. With ``scale='none'`` the status is
   ``physical_match`` when the ratio is within ``scale_tolerance`` of 1, else
   ``physical_mismatch``. With any normalization it is
   ``normalized_not_physical`` and ``physical_scale_verified`` is False.

6. **Runtime**: :func:`benchmark` times a caller-supplied generator with
   ``time.perf_counter`` (wall clock) and repeats it to check output
   determinism. Timings are kept outside the deterministic ``metrics`` block,
   whose canonical JSON digest (``metrics_sha256``) is reproducible.

The synthetic reference corpus (:func:`corpus`) is built here from analytic
formulas (not from library mesh generators), so it is frozen in code; its
fingerprints are pinned in ``CORPUS_FINGERPRINTS`` and checked by tests.
"""
import hashlib
import io
import json
import math
import statistics
import time

import numpy as np
import trimesh

METHOD_VERSION = 1
DEFAULT_SAMPLES = 4096
MAX_SAMPLES = 50_000
MAX_INPUT_BYTES = 256_000_000
MAX_FACES = 2_000_000
RANKING_SAMPLES = 1024
ICP_ITERATIONS = 30
# Fixed seeds: candidate/reference evaluation samples and independent ranking
# samples used only to choose an alignment.
SEEDS = {'candidate': 1_204_001, 'reference': 1_204_002,
         'rank_candidate': 1_204_003, 'rank_reference': 1_204_004}
ALIGNMENTS = ('none', 'centroid', 'axes', 'axes_icp')
SCALES = ('none', 'rms_radius', 'longest_extent')
DEGENERATE_AREA = 1e-12
# Provisional acceptance gates, relative to the reference bounding-box
# diagonal. They are calibrated only on synthetic perturbations; they must be
# recalibrated with real-weight generator runs before being treated as a
# product bar.
DEFAULT_CRITERIA = {
    'max_chamfer_l1_fraction': 0.01,
    'max_hausdorff_fraction': 0.05,
    'coverage_threshold_fraction': 0.01,
    'min_completeness': 0.90,
    'min_accuracy': 0.90,
    'require_watertight': True,
    'max_components': 1,
    'require_physical_scale': False,
}


# ---------------------------------------------------------------------------
# Frozen synthetic reference corpus (analytic shapes, Z-up, millimetres)
# ---------------------------------------------------------------------------

def _mesh(vertices, faces):
    return trimesh.Trimesh(vertices=np.asarray(vertices, dtype=np.float64),
                           faces=np.asarray(faces, dtype=np.int64), process=False)


def make_box(extents=(100.0, 60.0, 40.0)):
    """Axis-aligned box centred in XY, base on Z=0; outward CCW winding."""
    x, y, z = (float(v) for v in extents)
    v = [[-x/2, -y/2, 0], [x/2, -y/2, 0], [x/2, y/2, 0], [-x/2, y/2, 0],
         [-x/2, -y/2, z], [x/2, -y/2, z], [x/2, y/2, z], [-x/2, y/2, z]]
    f = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
         [2, 3, 7], [2, 7, 6], [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5]]
    return _mesh(v, f)


def make_uv_sphere(radius=50.0, n_lon=128, n_lat=64, center=(0.0, 0.0, 0.0)):
    """Latitude/longitude sphere with poles; vertices lie on the sphere."""
    r = float(radius)
    verts = [[0.0, 0.0, r]]
    for i in range(1, n_lat):
        theta = math.pi * i / n_lat
        st, ct = math.sin(theta), math.cos(theta)
        for j in range(n_lon):
            phi = 2 * math.pi * j / n_lon
            verts.append([r * st * math.cos(phi), r * st * math.sin(phi), r * ct])
    verts.append([0.0, 0.0, -r])
    south = len(verts) - 1

    def ring(i, j):
        return 1 + (i - 1) * n_lon + (j % n_lon)
    faces = []
    for j in range(n_lon):
        faces.append([0, ring(1, j), ring(1, j + 1)])
    for i in range(1, n_lat - 1):
        for j in range(n_lon):
            a, b = ring(i, j), ring(i, j + 1)
            c, d = ring(i + 1, j), ring(i + 1, j + 1)
            faces.append([a, c, d])
            faces.append([a, d, b])
    for j in range(n_lon):
        faces.append([south, ring(n_lat - 1, j + 1), ring(n_lat - 1, j)])
    v = np.asarray(verts) + np.asarray(center, dtype=np.float64)
    return _mesh(v, faces)


def make_cylinder(radius=30.0, height=80.0, sections=128):
    """Closed polygonal cylinder about Z, base on Z=0."""
    r, h = float(radius), float(height)
    verts = [[0.0, 0.0, 0.0], [0.0, 0.0, h]]
    for z in (0.0, h):
        for j in range(sections):
            phi = 2 * math.pi * j / sections
            verts.append([r * math.cos(phi), r * math.sin(phi), z])

    def bottom(j):
        return 2 + (j % sections)

    def top(j):
        return 2 + sections + (j % sections)
    faces = []
    for j in range(sections):
        faces.append([0, bottom(j + 1), bottom(j)])
        faces.append([1, top(j), top(j + 1)])
        faces.append([bottom(j), bottom(j + 1), top(j + 1)])
        faces.append([bottom(j), top(j + 1), top(j)])
    return _mesh(verts, faces)


def make_torus(major=40.0, minor=12.0, n_major=128, n_minor=48):
    """Closed genus-1 torus about Z, centred at Z=minor (resting on Z=0)."""
    R, r = float(major), float(minor)
    verts = []
    for i in range(n_major):
        u = 2 * math.pi * i / n_major
        for j in range(n_minor):
            w = 2 * math.pi * j / n_minor
            rho = R + r * math.cos(w)
            verts.append([rho * math.cos(u), rho * math.sin(u), r + r * math.sin(w)])

    def idx(i, j):
        return (i % n_major) * n_minor + (j % n_minor)
    faces = []
    for i in range(n_major):
        for j in range(n_minor):
            a, b = idx(i, j), idx(i + 1, j)
            c, d = idx(i + 1, j + 1), idx(i, j + 1)
            faces.append([a, b, c])
            faces.append([a, c, d])
    return _mesh(verts, faces)


def _corpus_specs():
    box, sph, cyl, tor = (100.0, 60.0, 40.0), 50.0, (30.0, 80.0), (40.0, 12.0)
    return {
        'box_100x60x40': dict(
            build=lambda: make_box(box),
            analytic_volume_mm3=box[0] * box[1] * box[2],
            analytic_area_mm2=2 * (box[0] * box[1] + box[0] * box[2] + box[1] * box[2]),
            discretization_rel_tol=1e-12, genus=0,
            description='Axis-aligned box; exact polyhedron'),
        'sphere_r50': dict(
            build=lambda: make_uv_sphere(sph),
            analytic_volume_mm3=4 / 3 * math.pi * sph ** 3,
            analytic_area_mm2=4 * math.pi * sph ** 2,
            discretization_rel_tol=2e-3, genus=0,
            description='UV sphere 128x64, vertices on the analytic sphere'),
        'cylinder_r30_h80': dict(
            build=lambda: make_cylinder(*cyl),
            analytic_volume_mm3=math.pi * cyl[0] ** 2 * cyl[1],
            analytic_area_mm2=2 * math.pi * cyl[0] * (cyl[0] + cyl[1]),
            discretization_rel_tol=1e-3, genus=0,
            description='128-sided closed cylinder'),
        'torus_R40_r12': dict(
            build=lambda: make_torus(*tor),
            analytic_volume_mm3=2 * math.pi ** 2 * tor[0] * tor[1] ** 2,
            analytic_area_mm2=4 * math.pi ** 2 * tor[0] * tor[1],
            discretization_rel_tol=5e-3, genus=1,
            description='128x48 torus, non-convex genus 1'),
    }


# Pinned digests of the corpus (vertices rounded to 1e-6 mm + face indices).
CORPUS_FINGERPRINTS = {
    'box_100x60x40':
        '4765fa989c85011521bc6d8e3ef8f4e8a84f4a40e68105bd983fab4c8e94db4f',
    'sphere_r50':
        '8f5c254b34a70dd260a6ba362665b7c3c9e1695c5e4bb9a79f36a01f45e2f8ce',
    'cylinder_r30_h80':
        'f20f32c5ba534f3a4815f92f47ad0f26afb46fb2bb029ba20bf208a0a4273b46',
    'torus_R40_r12':
        '1ef5bcf163bd37656caf625c37923c80e22b6edd864ddbb94d403638d6346946',
}


def corpus():
    """Return the frozen synthetic reference corpus as name -> entry dicts."""
    out = {}
    for name, spec in _corpus_specs().items():
        mesh = spec['build']()
        out[name] = {'name': name, 'mesh': mesh,
                     'analytic_volume_mm3': spec['analytic_volume_mm3'],
                     'analytic_area_mm2': spec['analytic_area_mm2'],
                     'discretization_rel_tol': spec['discretization_rel_tol'],
                     'genus': spec['genus'], 'description': spec['description'],
                     'units': 'millimeter', 'fingerprint': mesh_fingerprint(mesh)}
    return out


def mesh_fingerprint(mesh):
    """Stable digest of geometry: vertices rounded to 1e-6, then face indices."""
    v = np.round(np.asarray(mesh.vertices, dtype=np.float64) * 1e6).astype('<i8')
    f = np.asarray(mesh.faces, dtype='<i8')
    h = hashlib.sha256()
    h.update(np.asarray(v.shape, dtype='<i8').tobytes())
    h.update(v.tobytes())
    h.update(np.asarray(f.shape, dtype='<i8').tobytes())
    h.update(f.tobytes())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def load_mesh(data, file_type, gltf_to_cad=True):
    """Load bytes into one triangle mesh without fetching external resources.

    Vertices are merged (``process=True``), as EZ-CAD mesh insertion does. GLB
    is rotated from glTF Y-up to CAD Z-up by default, matching
    :func:`ezcad.hybrid.load_body`; no scale or centring is applied.
    """
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError('Mesh bytes required')
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError('Mesh exceeds the benchmark byte budget')
    file_type = str(file_type).lower().lstrip('.')
    if file_type not in ('glb', 'stl', 'obj', 'ply', '3mf'):
        raise ValueError('Benchmark accepts GLB, STL, OBJ, PLY or 3MF')
    if file_type == '3mf':
        from .threemf import read_3mf
        parts = [trimesh.Trimesh(vertices=v, faces=f, process=False) for v, f in read_3mf(bytes(data))]
    else:
        scene = trimesh.load_scene(io.BytesIO(bytes(data)), file_type=file_type,
                                   allow_remote=False, process=False)
        parts = scene.dump()
    if not parts or any(not isinstance(p, trimesh.Trimesh) for p in parts):
        raise ValueError('Expected triangle mesh geometry')
    if sum(len(p.faces) for p in parts) > MAX_FACES:
        raise ValueError('Mesh exceeds the benchmark triangle budget')
    m = trimesh.util.concatenate(parts)
    m = trimesh.Trimesh(vertices=m.vertices, faces=m.faces, process=True)
    if file_type == 'glb' and gltf_to_cad:
        m.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
    return m


def _as_mesh(value):
    if isinstance(value, trimesh.Trimesh):
        return value
    if isinstance(value, tuple) and len(value) == 2:
        return load_mesh(value[0], value[1])
    if isinstance(value, (bytes, bytearray)) and bytes(value[:4]) == b'glTF':
        return load_mesh(value, 'glb')
    raise ValueError('Provide a Trimesh, GLB bytes, or (bytes, file_type)')


def _check(mesh, label):
    if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces):
        raise ValueError(label + ' mesh is empty')
    if len(mesh.faces) > MAX_FACES:
        raise ValueError(label + ' mesh exceeds the benchmark triangle budget')
    v = np.asarray(mesh.vertices, dtype=np.float64)
    if not np.isfinite(v).all():
        raise ValueError(label + ' mesh has non-finite vertices')
    f = np.asarray(mesh.faces)
    if f.min() < 0 or f.max() >= len(v):
        raise ValueError(label + ' mesh has invalid face indices')
    if not float(mesh.area) > 0:
        raise ValueError(label + ' mesh has no surface area')


# ---------------------------------------------------------------------------
# Exact surface moments, sampling and point-to-surface distance
# ---------------------------------------------------------------------------

def surface_centroid(vertices, faces):
    tri = np.asarray(vertices, dtype=np.float64)[np.asarray(faces)]
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    total = area.sum()
    if not total > 0:
        raise ValueError('Surface has no area')
    return (area[:, None] * tri.mean(axis=1)).sum(axis=0) / total


def rms_radius(vertices, faces, center=None):
    """Exact RMS distance of the surface from ``center`` (default centroid).

    Uses the closed-form triangle second moment
    integral |x|^2 dA = A/12 * (sum |v_i|^2 + |sum v_i|^2).
    """
    v = np.asarray(vertices, dtype=np.float64)
    c = surface_centroid(v, faces) if center is None else np.asarray(center, dtype=np.float64)
    tri = v[np.asarray(faces)] - c
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    second = area / 12 * ((tri ** 2).sum(axis=(1, 2)) + (tri.sum(axis=1) ** 2).sum(axis=1))
    return float(math.sqrt(second.sum() / area.sum()))


def sample_surface(mesh, count, seed):
    """Deterministic area-weighted uniform samples (PCG64, fixed seed)."""
    if type(count) is not int or not 1 <= count <= MAX_SAMPLES:
        raise ValueError('Sample count must be 1-%d' % MAX_SAMPLES)
    tri = np.asarray(mesh.vertices, dtype=np.float64)[np.asarray(mesh.faces)]
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    cdf = np.cumsum(area)
    if not cdf[-1] > 0:
        raise ValueError('Surface has no area')
    rng = np.random.Generator(np.random.PCG64(seed))
    pick = np.minimum(np.searchsorted(cdf / cdf[-1], rng.random(count), side='right'), len(area) - 1)
    r1, r2 = rng.random(count), rng.random(count)
    s = np.sqrt(r1)
    w = np.stack([1 - s, s * (1 - r2), s * r2], axis=1)
    return np.einsum('ni,nij->nj', w, tri[pick])


class SurfaceDistance:
    """Exact unsigned distance from points to a triangle surface.

    The distance to the nearest vertex or triangle centroid (both on the
    surface) is an upper bound ``u``. Any triangle at distance <= ``u`` has
    its centroid within ``u + max_circumradius``, so a centroid KD-tree ball
    query followed by the lower-bound filter ``|q-c| - rho <= u`` keeps every
    triangle that can be closest. Exact point-to-triangle distances are then
    computed for those candidates only. Zero-area triangles are ignored.
    """

    PAIR_BUDGET = 2_000_000

    def __init__(self, mesh):
        from scipy.spatial import cKDTree
        tri = np.asarray(mesh.vertices, dtype=np.float64)[np.asarray(mesh.faces)]
        area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
        tri = tri[area > 0]
        if not len(tri):
            raise ValueError('Surface has no area')
        self.tri = tri
        self.centroid = tri.mean(axis=1)
        self.radius = np.linalg.norm(tri - self.centroid[:, None, :], axis=2).max(axis=1)
        self.rmax = float(self.radius.max())
        self.ctree = cKDTree(self.centroid)
        self.vtree = cKDTree(np.unique(tri.reshape(-1, 3), axis=0))

    def query(self, points, return_points=False):
        q = np.asarray(points, dtype=np.float64)
        dv, iv = self.vtree.query(q)
        dc, ic = self.ctree.query(q)
        use_v = dv <= dc
        upper = np.where(use_v, dv, dc)
        best = np.where(use_v[:, None], self.vtree.data[iv], self.centroid[ic])
        out = upper.copy()
        self._refine(q, np.arange(len(q)), upper, out, best)
        return (out, best) if return_points else out

    def _refine(self, q, index, upper, out, best, chunk=256):
        for start in range(0, len(index), chunk):
            idx = index[start:start + chunk]
            lists = self.ctree.query_ball_point(q[idx], upper[idx] + self.rmax + 1e-9,
                                                return_sorted=False)
            counts = np.fromiter((len(x) for x in lists), dtype=np.int64, count=len(lists))
            if counts.sum() > self.PAIR_BUDGET and len(idx) > 1:
                self._refine(q, idx, upper, out, best, chunk=max(1, chunk // 4))
                continue
            if not counts.sum():
                continue
            pid = np.repeat(idx, counts)
            tid = np.fromiter((t for x in lists for t in x), dtype=np.int64, count=int(counts.sum()))
            lower = np.linalg.norm(q[pid] - self.centroid[tid], axis=1) - self.radius[tid]
            keep = lower <= upper[pid] + 1e-9
            pid, tid = pid[keep], tid[keep]
            if not len(pid):
                continue
            closest = trimesh.triangles.closest_point(self.tri[tid], q[pid])
            dist = np.linalg.norm(closest - q[pid], axis=1)
            # Per query point, the smallest distance (ties: lowest triangle id).
            order = np.lexsort((tid, dist, pid))
            first = np.ones(len(order), dtype=bool)
            first[1:] = pid[order][1:] != pid[order][:-1]
            win = order[first]
            better = dist[win] < out[pid[win]]
            out[pid[win][better]] = dist[win][better]
            best[pid[win][better]] = closest[win][better]


def _directed(dist):
    return {'mean_mm': float(dist.mean()), 'rms_mm': float(math.sqrt(float((dist ** 2).mean()))),
            'median_mm': float(np.median(dist)), 'p95_mm': float(np.percentile(dist, 95)),
            'max_mm': float(dist.max())}


def surface_deviation(candidate, reference, samples=DEFAULT_SAMPLES, thresholds_mm=(1.0,),
                      seeds=(SEEDS['candidate'], SEEDS['reference'])):
    """Symmetric sampled-surface deviation with exact point-to-surface distance."""
    taus = [float(t) for t in thresholds_mm]
    if not taus or any(not math.isfinite(t) or t <= 0 for t in taus):
        raise ValueError('Coverage thresholds must be positive and finite')
    a = sample_surface(candidate, samples, seeds[0])
    b = sample_surface(reference, samples, seeds[1])
    d_ab = SurfaceDistance(reference).query(a)
    d_ba = SurfaceDistance(candidate).query(b)
    ab, ba = _directed(d_ab), _directed(d_ba)
    coverage = []
    for t in taus:
        comp = float(np.mean(d_ba <= t))
        acc = float(np.mean(d_ab <= t))
        coverage.append({'threshold_mm': t, 'completeness': comp, 'accuracy': acc,
                         'f_score': 0.0 if comp + acc == 0 else 2 * comp * acc / (comp + acc)})
    return {'method': 'exact_point_to_triangle_from_seeded_area_samples',
            'samples_per_surface': samples,
            'candidate_to_reference': ab, 'reference_to_candidate': ba,
            'chamfer_l1_mm': (ab['mean_mm'] + ba['mean_mm']) / 2,
            'chamfer_rms_mm': math.sqrt((ab['rms_mm'] ** 2 + ba['rms_mm'] ** 2) / 2),
            'hausdorff_mm': max(ab['max_mm'], ba['max_mm']),
            'hausdorff_p95_mm': max(ab['p95_mm'], ba['p95_mm']),
            'hausdorff_is_sample_lower_bound': True,
            'coverage': coverage}


# ---------------------------------------------------------------------------
# Topology
# ---------------------------------------------------------------------------

def topology(mesh):
    """Topology of the mesh as supplied; nothing is repaired or merged."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    faces = np.asarray(mesh.faces, dtype=np.int64)
    edges = np.sort(faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
    _, inverse, counts = np.unique(edges, axis=0, return_inverse=True, return_counts=True)
    inverse = inverse.reshape(-1)
    n = len(faces)
    # Faces sharing an edge are connected (non-manifold fans included).
    owner = np.repeat(np.arange(n), 3)
    order = np.argsort(inverse, kind='stable')
    se, so = inverse[order], owner[order]
    same = se[1:] == se[:-1]
    graph = coo_matrix((np.ones(int(same.sum())), (so[:-1][same], so[1:][same])), shape=(n, n))
    components = int(connected_components(graph, directed=False)[0]) if n else 0
    tri = np.asarray(mesh.vertices, dtype=np.float64)[faces]
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    used = np.unique(faces)
    watertight = bool(mesh.is_watertight)
    winding = bool(mesh.is_winding_consistent)
    is_volume = bool(mesh.is_volume)
    return {'vertices': int(len(mesh.vertices)), 'referenced_vertices': int(len(used)),
            'triangles': int(n), 'components': components,
            'watertight': watertight, 'winding_consistent': winding,
            'boundary_edges': int(np.count_nonzero(counts == 1)),
            'nonmanifold_edges': int(np.count_nonzero(counts > 2)),
            'degenerate_faces': int(np.count_nonzero(area <= DEGENERATE_AREA)),
            'euler_number': int(len(used) - len(counts) + n),
            'is_volume': is_volume,
            'area_mm2': float(area.sum()),
            'volume_mm3': float(mesh.volume) if is_volume else None}


# ---------------------------------------------------------------------------
# Alignment and scale normalization
# ---------------------------------------------------------------------------

def proper_axis_rotations():
    """The 24 proper signed-axis rotations, identity first, fixed order."""
    from itertools import permutations, product
    out = [np.eye(3)]
    for perm in permutations(range(3)):
        for signs in product((1, -1), repeat=3):
            m = np.eye(3)[list(perm)] * np.array(signs)[:, None]
            if np.linalg.det(m) > 0 and not np.array_equal(m, np.eye(3)):
                out.append(m)
    assert len(out) == 24
    return out


def _kabsch(src, dst):
    cs, cd = src.mean(axis=0), dst.mean(axis=0)
    u, _, vt = np.linalg.svd((src - cs).T @ (dst - cd))
    d = np.sign(np.linalg.det(vt.T @ u.T)) or 1.0
    r = vt.T @ np.diag([1.0, 1.0, d]) @ u.T
    return r, cd - r @ cs


def _transform(vertices, matrix):
    return vertices @ matrix[:3, :3].T + matrix[:3, 3]


def align(candidate, reference, alignment='centroid', scale='none'):
    """Return (aligned Trimesh, 4x4 transform, report). Input is not modified."""
    if alignment not in ALIGNMENTS:
        raise ValueError('Alignment must be one of ' + ', '.join(ALIGNMENTS))
    if scale not in SCALES:
        raise ValueError('Scale must be one of ' + ', '.join(SCALES))
    cv = np.asarray(candidate.vertices, dtype=np.float64)
    cf = np.asarray(candidate.faces)
    rv, rf = np.asarray(reference.vertices, dtype=np.float64), np.asarray(reference.faces)
    cc, rc = surface_centroid(cv, cf), surface_centroid(rv, rf)
    if scale == 'none':
        s = 1.0
    elif scale == 'rms_radius':
        s = rms_radius(rv, rf) / rms_radius(cv, cf)
    else:
        s = float(np.ptp(rv[np.unique(rf)], axis=0).max()) / float(np.ptp(cv[np.unique(cf)], axis=0).max())
    if not math.isfinite(s) or s <= 0:
        raise ValueError('Scale normalization failed')
    # Scale about the candidate centroid so translation is unaffected.
    m = np.eye(4)
    m[:3, :3] *= s
    m[:3, 3] = cc - s * cc
    report = {'alignment': alignment, 'scale_mode': scale, 'scale_factor': s,
              'rotation_search': None, 'icp': None}
    if alignment != 'none':
        t = np.eye(4)
        t[:3, 3] = rc - cc
        m = t @ m
    if alignment in ('axes', 'axes_icp'):
        a = _transform(sample_surface(candidate, RANKING_SAMPLES, SEEDS['rank_candidate']), m)
        b = sample_surface(reference, RANKING_SAMPLES, SEEDS['rank_reference'])
        ref_dist = SurfaceDistance(reference)
        scaled = trimesh.Trimesh(vertices=_transform(cv, m), faces=cf, process=False)
        cand_dist = SurfaceDistance(scaled)
        scores = []
        for r in proper_axis_rotations():
            rot = np.eye(4)
            rot[:3, :3] = r
            rot[:3, 3] = rc - r @ rc
            aa = _transform(a, rot)
            # Candidate surface distances for reference samples: rotate the
            # samples inversely instead of rebuilding the candidate tree.
            bb = (b - rc) @ r + rc
            scores.append(float((ref_dist.query(aa).mean() + cand_dist.query(bb).mean()) / 2))
        best = int(np.argmin(scores))
        rot = np.eye(4)
        rot[:3, :3] = proper_axis_rotations()[best]
        rot[:3, 3] = rc - rot[:3, :3] @ rc
        m = rot @ m
        report['rotation_search'] = {'trials': 24, 'selected_index': best,
                                     'rotation_matrix': rot[:3, :3].tolist(),
                                     'ranking_chamfer_l1_mm': scores[best],
                                     'identity_ranking_chamfer_l1_mm': scores[0],
                                     'ranking_samples_per_surface': RANKING_SAMPLES}
        if alignment == 'axes_icp':
            # Rigid ICP to exact closest surface points (not nearest samples),
            # accepted only if it lowers the symmetric ranking Chamfer.
            a_rot = src = _transform(a, rot)
            total = np.eye(4)
            current = src
            errors = []
            for _ in range(ICP_ITERATIONS):
                dist, target = ref_dist.query(current, return_points=True)
                errors.append(float(dist.mean()))
                r, t = _kabsch(current, target)
                step = np.eye(4)
                step[:3, :3], step[:3, 3] = r, t
                total = step @ total
                current = _transform(src, total)
            refined = total @ m
            final_a = _transform(a_rot, total)
            back_b = _transform(b, np.linalg.inv(total @ rot))
            refined_score = float((ref_dist.query(final_a).mean()
                                   + cand_dist.query(back_b).mean()) / 2)
            accepted = refined_score < scores[best]
            if accepted:
                m = refined
            report['icp'] = {'iterations': ICP_ITERATIONS, 'target': 'exact_closest_surface_point',
                             'initial_mean_mm': errors[0], 'last_iteration_mean_mm': errors[-1],
                             'ranking_chamfer_l1_mm': refined_score, 'accepted': bool(accepted),
                             'determinant': float(np.linalg.det(total[:3, :3]))}
    aligned = trimesh.Trimesh(vertices=_transform(cv, m), faces=cf, process=False)
    report['transform'] = m.tolist()
    return aligned, m, report


# ---------------------------------------------------------------------------
# Evaluation, gates and benchmarking
# ---------------------------------------------------------------------------

def _resolve_reference(reference):
    if isinstance(reference, str):
        entries = corpus()
        if reference not in entries:
            raise ValueError('Unknown corpus reference: ' + reference)
        return entries[reference]
    if isinstance(reference, dict) and isinstance(reference.get('mesh'), trimesh.Trimesh):
        return reference
    if isinstance(reference, trimesh.Trimesh):
        return {'name': None, 'mesh': reference, 'analytic_volume_mm3': None,
                'analytic_area_mm2': None, 'units': None}
    raise ValueError('Reference must be a corpus name, corpus entry or Trimesh')


def _canonical(value):
    if isinstance(value, float):
        return float('%.9g' % value)
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    return value


def metrics_digest(metrics):
    text = json.dumps(_canonical(metrics), sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def evaluate(candidate, reference, *, alignment='centroid', scale='none',
             samples=DEFAULT_SAMPLES, thresholds_mm=None, scale_tolerance=0.01):
    """Compare ``candidate`` with ``reference`` and return a JSON-safe report.

    ``reference`` may be a corpus name (see :func:`corpus`), a corpus entry or a
    Trimesh. ``thresholds_mm`` defaults to 0.5%, 1% and 2% of the reference
    bounding-box diagonal. Neither input mesh is modified.
    """
    started = time.perf_counter()
    candidate = _as_mesh(candidate)
    ref = _resolve_reference(reference)
    rmesh = ref['mesh']
    _check(candidate, 'Candidate')
    _check(rmesh, 'Reference')
    if not (isinstance(scale_tolerance, (int, float)) and 0 < scale_tolerance < 1):
        raise ValueError('Scale tolerance must be between 0 and 1')
    diag = float(np.linalg.norm(np.ptp(np.asarray(rmesh.vertices), axis=0)))
    if thresholds_mm is None:
        thresholds_mm = [0.005 * diag, 0.01 * diag, 0.02 * diag]
    cv0 = np.asarray(candidate.vertices).copy()
    aligned, _, alignment_report = align(candidate, rmesh, alignment, scale)
    deviation = surface_deviation(aligned, rmesh, samples, thresholds_mm)
    ratio = rms_radius(candidate.vertices, candidate.faces) / rms_radius(rmesh.vertices, rmesh.faces)
    if scale == 'none':
        status = 'physical_match' if abs(ratio - 1) <= scale_tolerance else 'physical_mismatch'
    else:
        status = 'normalized_not_physical'
    cand_topo = topology(candidate)
    aligned_topo_volume = float(aligned.volume) if cand_topo['is_volume'] else None
    ref_topo = topology(rmesh)
    volume = {'candidate_aligned_mm3': aligned_topo_volume,
              'reference_mesh_mm3': ref_topo['volume_mm3'],
              'reference_analytic_mm3': ref.get('analytic_volume_mm3'),
              'relative_error_vs_reference_mesh': None,
              'relative_error_vs_analytic': None}
    if aligned_topo_volume is not None and ref_topo['volume_mm3']:
        volume['relative_error_vs_reference_mesh'] = aligned_topo_volume / ref_topo['volume_mm3'] - 1
    if aligned_topo_volume is not None and ref.get('analytic_volume_mm3'):
        volume['relative_error_vs_analytic'] = aligned_topo_volume / ref['analytic_volume_mm3'] - 1
    if not np.array_equal(cv0, np.asarray(candidate.vertices)):
        raise AssertionError('Evaluation modified the candidate mesh')
    metrics = {
        'method_version': METHOD_VERSION,
        'reference': {'name': ref.get('name'), 'fingerprint': mesh_fingerprint(rmesh),
                      'bbox_diagonal_mm': diag, 'units': ref.get('units'),
                      'topology': ref_topo},
        'candidate': {'fingerprint': mesh_fingerprint(candidate), 'topology': cand_topo},
        'alignment': alignment_report,
        'deviation': deviation,
        'volume': volume,
        'physical_scale': {'status': status, 'rms_radius_ratio': ratio,
                           'tolerance': float(scale_tolerance),
                           'physical_scale_verified': status == 'physical_match'},
    }
    return {'metrics': metrics, 'metrics_sha256': metrics_digest(metrics),
            'runtime': {'metric_wall_s': time.perf_counter() - started,
                        'clock': 'time.perf_counter'},
            'actual_neural_inference': False}


def gate(report, criteria=None):
    """Apply acceptance criteria to an :func:`evaluate` report.

    Thresholds expressed as fractions are relative to the reference
    bounding-box diagonal. Returns ``{'passed': bool, 'checks': [...]}``.
    """
    c = {**DEFAULT_CRITERIA, **(criteria or {})}
    m = report['metrics']
    diag = m['reference']['bbox_diagonal_mm']
    dev = m['deviation']
    checks = []

    def add(name, value, limit, ok):
        checks.append({'check': name, 'value': value, 'limit': limit, 'passed': bool(ok)})
    add('chamfer_l1_mm', dev['chamfer_l1_mm'], c['max_chamfer_l1_fraction'] * diag,
        dev['chamfer_l1_mm'] <= c['max_chamfer_l1_fraction'] * diag)
    add('hausdorff_mm', dev['hausdorff_mm'], c['max_hausdorff_fraction'] * diag,
        dev['hausdorff_mm'] <= c['max_hausdorff_fraction'] * diag)
    tau = c['coverage_threshold_fraction'] * diag
    row = min(dev['coverage'], key=lambda r: abs(r['threshold_mm'] - tau))
    if abs(row['threshold_mm'] - tau) > 1e-9 * max(1.0, tau):
        raise ValueError('Report lacks the coverage threshold required by the criteria')
    add('completeness', row['completeness'], c['min_completeness'],
        row['completeness'] >= c['min_completeness'])
    add('accuracy', row['accuracy'], c['min_accuracy'], row['accuracy'] >= c['min_accuracy'])
    topo = m['candidate']['topology']
    if c['require_watertight']:
        add('watertight', topo['watertight'], True, topo['watertight'])
    if c['max_components'] is not None:
        add('components', topo['components'], c['max_components'],
            topo['components'] <= c['max_components'])
    if c['require_physical_scale']:
        ps = m['physical_scale']
        add('physical_scale', ps['status'], 'physical_match', ps['physical_scale_verified'])
    return {'passed': all(x['passed'] for x in checks), 'criteria': c, 'checks': checks}


def benchmark(generate, reference, *, repeats=1, **evaluate_kwargs):
    """Time ``generate()`` ``repeats`` times and evaluate its output.

    ``generate`` returns a Trimesh, GLB bytes, or ``(bytes, file_type)``. All
    runs must yield geometry with the same fingerprint, otherwise the output is
    reported as non-deterministic and the last output is evaluated.
    """
    if type(repeats) is not int or not 1 <= repeats <= 50:
        raise ValueError('Repeats must be 1-50')
    times, prints, mesh = [], [], None
    for _ in range(repeats):
        start = time.perf_counter()
        out = generate()
        times.append(time.perf_counter() - start)
        mesh = _as_mesh(out)
        prints.append(mesh_fingerprint(mesh))
    report = evaluate(mesh, reference, **evaluate_kwargs)
    report['runtime'].update({
        'generator_wall_s': times, 'generator_min_s': min(times),
        'generator_median_s': statistics.median(times), 'generator_max_s': max(times),
        'repeats': repeats, 'deterministic_output': len(set(prints)) == 1,
        'output_fingerprints': prints})
    return report
