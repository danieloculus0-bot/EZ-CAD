"""Geometry, assembly, motion and manufacturing verification.

Every check returns PASS, FAIL, UNVERIFIED or NOT APPLICABLE with the
measured evidence. Nothing here is inferred from documentation: each status
comes from an executed computation on the actual B-rep or its tessellation.
Calculated flexure results are labelled CALCULATED (beam theory), never
"physically validated".
"""
import copy
import math
import os
import tempfile
import time

import numpy as np

from ..kernel import rebuild
from ..motion import Assembly
from .native import digest

PASS, FAIL, UNVERIFIED, NA = 'PASS', 'FAIL', 'UNVERIFIED', 'NOT APPLICABLE'
VOL_TOL = 1e-3          # mm^3: touching faces are not interference
CONTACT_MM = 0.005      # lumps thinner than this in every direction are face contact
MESH_TOL = 0.05         # mm^3: mesh-Boolean overlap that overrides an empty exact result
MESH_SLIVER = 0.06      # mm: mean lump thickness below which a mesh overlap is chord-error noise (tessellation 0.02 mm)


class ShapeCache:
    def __init__(self):
        self.cache = {}

    def __call__(self, doc):
        key = digest(doc)
        if key not in self.cache:
            self.cache[key] = rebuild(doc)
        return self.cache[key]


def check(cid, name, status, **evidence):
    row = {'id': cid, 'check': name, 'status': status}
    row.update(evidence)
    return row


# ---------------------------------------------------------------------- part level

def brep_checks(cid, shape):
    from OCP.BRepCheck import BRepCheck_Analyzer
    out = []
    ok = BRepCheck_Analyzer(shape.wrapped).IsValid()
    out.append(check(f'{cid}:brep', 'B-rep solid validity', PASS if ok else FAIL, component=cid,
                     volume_mm3=shape.Volume(), solids=len(shape.Solids())))
    n = len(shape.Solids())
    out.append(check(f'{cid}:bodies', 'Single connected solid body', PASS if n == 1 else FAIL, component=cid, solid_count=n))
    try:
        from OCP.BOPAlgo import BOPAlgo_ArgumentAnalyzer
        an = BOPAlgo_ArgumentAnalyzer()
        an.SetShape1(shape.wrapped)
        an.SelfInterMode = True
        an.Perform()
        bad = an.HasFaulty()
        out.append(check(f'{cid}:selfint', 'Self-intersection (OCCT argument analyzer)', FAIL if bad else PASS, component=cid))
    except Exception as exc:  # pragma: no cover - depends on OCP build
        out.append(check(f'{cid}:selfint', 'Self-intersection (OCCT argument analyzer)', UNVERIFIED, component=cid, error=str(exc)))
    return out


def mesh_of(shape, tol=0.02):
    import trimesh
    verts, tris = shape.tessellate(tol, 0.2)
    v = np.array([p.toTuple() for p in verts])
    m = trimesh.Trimesh(v, np.array(tris), process=True)
    m.merge_vertices()
    return m


def mesh_checks(cid, shape, rules):
    out = []
    m = mesh_of(shape)
    wt = bool(m.is_watertight)
    out.append(check(f'{cid}:watertight', 'Watertight tessellated mesh', PASS if wt else FAIL, component=cid,
                     triangles=int(len(m.faces)), winding_consistent=bool(m.is_winding_consistent), euler=int(m.euler_number)))
    parts = m.split(only_watertight=False)
    out.append(check(f'{cid}:mesh_components', 'Connected mesh components', PASS if len(parts) == 1 else FAIL,
                     component=cid, count=len(parts)))
    if rules and 'min_wall_mm' in rules:
        out.append(wall_thickness(cid, m, rules['min_wall_mm']))
    return out, m


def wall_thickness(cid, mesh, minimum, samples=4000, seed=7):
    """Sampled inward ray thickness. Reports raw minimum and 2nd percentile."""
    import trimesh
    pts, fi = trimesh.sample.sample_surface(mesh, samples, seed=seed)
    normals = mesh.face_normals[fi]
    origins = pts - normals * 1e-4
    try:
        loc, idx_ray, _ = mesh.ray.intersects_location(origins, -normals, multiple_hits=False)
    except Exception as exc:
        return check(f'{cid}:wall', 'Minimum wall thickness (sampled rays)', UNVERIFIED, component=cid, error=str(exc))
    if not len(idx_ray):
        return check(f'{cid}:wall', 'Minimum wall thickness (sampled rays)', UNVERIFIED, component=cid, note='no ray hits')
    d = np.linalg.norm(loc - pts[idx_ray], axis=1)
    d = d[d > 1e-3]
    p2 = float(np.percentile(d, 2))
    status = PASS if p2 >= 0.95 * minimum else FAIL
    return check(f'{cid}:wall', 'Minimum wall thickness (sampled rays)', status, component=cid,
                 required_mm=minimum, p2_mm=round(p2, 3), raw_min_mm=round(float(d.min()), 3), samples=int(len(d)),
                 method='inward ray from 4000 surface samples; 2nd percentile compared (raw minimum includes edge-adjacent rays)')


def roundtrip(cid, shape):
    import cadquery as cq
    import trimesh
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, cid + '.step')
        cq.exporters.export(cq.Workplane().add(shape), p, exportType='STEP')
        back = cq.importers.importStep(p).val()
        dv = abs(back.Volume() - shape.Volume()) / max(shape.Volume(), 1e-9)
        ok = back.isValid() and dv < 1e-4
        out.append(check(f'{cid}:step_rt', 'STEP export and reimport', PASS if ok else FAIL, component=cid,
                         relative_volume_change=dv, valid=bool(back.isValid())))
        s = os.path.join(tmp, cid + '.stl')
        cq.exporters.export(cq.Workplane().add(shape), s, exportType='STL', tolerance=0.02, angularTolerance=0.2)
        m = trimesh.load(s)
        ok = bool(m.is_watertight)
        out.append(check(f'{cid}:stl_rt', 'STL export and reload (watertight)', PASS if ok else FAIL, component=cid,
                         triangles=int(len(m.faces)), volume_mm3=float(m.volume) if ok else None))
    return out


# ---------------------------------------------------------------------- assembly level

class _BB:
    def __init__(self, lo, hi):
        self.xmin, self.ymin, self.zmin = (float(v) for v in lo)
        self.xmax, self.ymax, self.zmax = (float(v) for v in hi)
        self.xlen, self.ylen, self.zlen = self.xmax - self.xmin, self.ymax - self.ymin, self.zmax - self.zmin


class MeshLump:
    """Minimal shape-like wrapper for a mesh Boolean result (fallback path)."""

    def __init__(self, mesh):
        self.mesh = mesh

    def Volume(self):
        return float(abs(self.mesh.volume))

    def Area(self):
        return float(self.mesh.area)

    def BoundingBox(self):
        return _BB(*self.mesh.bounds)

    def Solids(self):
        parts = self.mesh.split(only_watertight=False) if len(self.mesh.faces) else []
        return [MeshLump(p) for p in parts] if len(parts) > 1 else [self]

    def translate(self, v):
        m = self.mesh.copy()
        m.apply_translation(v)
        return MeshLump(m)


_MESH = {}
_POSE = {}      # id(posed OCCT shape) -> (base shape, 3x4 rigid transform)


def _manifold(shape):
    """Manifold for a shape; posed copies reuse their base tessellation."""
    import manifold3d as mf
    base, M = _POSE.get(id(shape.wrapped), (shape, None))
    key = id(base.wrapped)
    if key not in _MESH:
        m = mesh_of(base, 0.02)
        _MESH[key] = (mf.Manifold(mf.Mesh(vert_properties=np.asarray(m.vertices, dtype=np.float32),
                                          tri_verts=np.asarray(m.faces, dtype=np.uint32))), base)
    man = _MESH[key][0]
    return man.transform(M) if M is not None else man


def pose_with_matrices(asm, overrides):
    """Posed shapes plus registration of their rigid transforms for mesh reuse."""
    from ..motion import move
    from ..mechanisms import point_world
    frames, _ = asm.frames(overrides)
    posed = {}
    for fid, part in asm.parts.items():
        steps = frames[fid]
        o = point_world([0, 0, 0], steps)
        cols = [point_world(e, steps) - o for e in ([1, 0, 0], [0, 1, 0], [0, 0, 1])]
        M = np.column_stack(cols + [o]).astype(np.float64)
        sh = move(part[0], steps)
        _POSE[id(sh.wrapped)] = (part[0], M)
        posed[fid] = sh
    return posed


def mesh_common(a, b):
    """Independent mesh Boolean. Lumps thinner than MESH_SLIVER (2·V/A) are
    tessellation noise between surfaces that are really separated by less
    than the chord error, and are discarded."""
    import trimesh
    r = (_manifold(a) ^ _manifold(b)).to_mesh()
    v, f = np.asarray(r.vert_properties)[:, :3], np.asarray(r.tri_verts)
    if not len(f):
        return 0.0, None
    m = trimesh.Trimesh(v, f, process=True)
    keep = [p for p in m.split(only_watertight=False) if p.area > 0 and 2 * abs(p.volume) / p.area > MESH_SLIVER]
    if not keep:
        return 0.0, None
    m = trimesh.util.concatenate(keep)
    return float(sum(abs(p.volume) for p in keep)), MeshLump(m)


def occt_common(a, b):
    """Exact Boolean common; returns (shape, ok). ``ok`` False if OCCT reports it did not finish."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    import cadquery as cq
    op = BRepAlgoAPI_Common(a.wrapped, b.wrapped)
    op.Build()
    if not op.IsDone():
        return None, False
    return cq.Shape.cast(op.Shape()), True


STATS = {'occt': 0, 'mesh_fallback': 0, 'occt_silent_empty_caught': 0}


def pair_overlap(a, b):
    x, y = a.BoundingBox(), b.BoundingBox()
    if any(getattr(x, k + 'max') <= getattr(y, k + 'min') or getattr(y, k + 'max') <= getattr(x, k + 'min') for k in 'xyz'):
        return 0.0, None
    inter, ok = occt_common(a, b)
    v = inter.Volume() if ok else float('nan')
    if not ok or not math.isfinite(v):
        STATS['mesh_fallback'] += 1
        v, inter = mesh_common(a, b)
    elif v <= VOL_TOL:
        # OCCT can return an empty common for helical/complex inputs without
        # flagging an error. Cross-check zero results with an independent mesh Boolean.
        mv, minter = mesh_common(a, b)
        if mv > MESH_TOL:
            STATS['occt_silent_empty_caught'] += 1
            v, inter = mv, minter
    else:
        STATS['occt'] += 1
    if v > VOL_TOL and inter is not None:
        # Seated faces (lid on rim) produce zero-thickness lumps: contact, not interference.
        lumps = [s for s in inter.Solids() if min(s.BoundingBox().xlen, s.BoundingBox().ylen, s.BoundingBox().zlen) > CONTACT_MM]
        if not lumps:
            return 0.0, None
        if len(lumps) != len(inter.Solids()):
            if isinstance(lumps[0], MeshLump):
                import trimesh
                inter = MeshLump(trimesh.util.concatenate([l.mesh for l in lumps]))
            else:
                import cadquery as cq
                inter = cq.Compound.makeCompound(lumps)
            v = sum(s.Volume() for s in lumps)
    return max(v, 0.0), (inter if v > VOL_TOL else None)


def _intent(design, a, b):
    for f in design.fits:
        if {f['a'], f['b']} == {a, b} and f['kind'] == 'press':
            return 'press', f
    for c in design.compliant:
        if {c['a'], c['b']} == {a, b}:
            return 'compliant', c
    return None, None


def _inside(bb, region, tol=0.05):
    x0, y0, z0, x1, y1, z1 = region
    return (bb.xmin >= x0 - tol and bb.ymin >= y0 - tol and bb.zmin >= z0 - tol and
            bb.xmax <= x1 + tol and bb.ymax <= y1 + tol and bb.zmax <= z1 + tol)


def classify(design, a, b, volume, inter, posed_parent=None):
    kind, rec = _intent(design, a, b)
    if kind == 'press':
        return 'intended press fit'
    if kind == 'compliant':
        regions = rec.get('regions')
        if not regions or inter is None:
            return 'intended elastic contact'
        # Every overlapping lump must lie inside a declared flexure region
        # (regions are in the frame of component ``frame`` at the current pose).
        lumps = inter.Solids() or [inter]
        frame = rec.get('frame_offset')
        for lump in lumps:
            bb = lump.BoundingBox()
            if frame:
                bb = lump.translate(tuple(-v for v in frame)).BoundingBox()
            if not any(_inside(bb, r) for r in regions):
                return 'unintended interference'
        return 'intended elastic contact'
    return 'unintended interference'


def coupled_to(design, driver):
    out, changed = {driver}, True
    while changed:
        changed = False
        for c in design.components:
            src = (c['joint'].get('coupling') or {}).get('source')
            if src in out and c['id'] not in out:
                out.add(c['id'])
                changed = True
    return out - {driver}


def build_assembly(design, cache, widen=None):
    doc = design.assembly_document()
    if widen:
        widen = dict(widen)
        for d in list(widen):
            for k in coupled_to(design, d):
                widen.setdefault(k, (-1e5, 1e5))
        for f in doc['features']:
            if f['id'] in widen and f.get('joint'):
                lo, hi = widen[f['id']]
                f['joint']['min'], f['joint']['max'] = lo, hi
    return Assembly(doc, cache)


def joint_of(design, cid):
    return design.get(cid)['joint']


def descendants(design, root):
    """Everything that moves when ``root`` moves: tree children and coupled joints."""
    out = {root}
    changed = True
    while changed:
        changed = False
        for c in design.components:
            src = (c['joint'].get('coupling') or {}).get('source')
            if (c['parent'] in out or src in out) and c['id'] not in out:
                out.add(c['id'])
                changed = True
    return out


def resolve_hold(design, hold):
    vals = {}
    for k, v in hold.items():
        j = joint_of(design, k)
        vals[k] = j['max'] if v == 'max' else j['min'] if v == 'min' else float(v)
    return vals


def interference_at(design, asm, overrides, moving=None):
    posed = pose_with_matrices(asm, overrides)
    for c in design.compliant:
        if c.get('regions') and c.get('frame'):
            rest = _rest_center(design, asm, c['frame'])
            cur = posed[c['frame']].Center()
            c['frame_offset'] = (cur.x - rest[0], cur.y - rest[1], cur.z - rest[2])
    hits = []
    ids = list(posed)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if moving is not None and a not in moving and b not in moving:
                continue
            v, inter = pair_overlap(posed[a], posed[b])
            if v > VOL_TOL:
                row = {'a': a, 'b': b, 'volume_mm3': round(v, 4), 'class': classify(design, a, b, v, inter)}
                if inter is not None and row['class'] == 'intended elastic contact':
                    # Penetration depth per lump: its smallest bounding extent.
                    depths = [min(l.BoundingBox().xlen, l.BoundingBox().ylen, l.BoundingBox().zlen) for l in (inter.Solids() or [inter])]
                    row['overlap_extent_mm'] = [round(max(depths), 3)]
                hits.append(row)
    return hits, posed


_REST = {}


def _rest_center(design, asm, cid):
    key = (id(asm), cid)
    if key not in _REST:
        _REST[key] = asm.pose()[cid].Center().toTuple()
    return _REST[key]


def press_expectation(design, a, b, posed):
    """Press-fit overlap must stay a thin annulus: bounded by fit × contact area."""
    v, inter = pair_overlap(posed[a], posed[b])
    if inter is None:
        return check(f'fit:{a}:{b}', f'Press fit {a}↔{b}', FAIL, note='no designed interference found', volume_mm3=v)
    _, rec = _intent(design, a, b)
    area = inter.Area()
    thickness = 2 * v / max(area, 1e-9)
    nominal = rec['nominal_radial_mm']
    ok = thickness <= 2.5 * nominal + 0.02
    return check(f'fit:{a}:{b}', f'Press fit {a}↔{b}', PASS if ok else FAIL, volume_mm3=round(v, 4),
                 effective_interference_mm=round(thickness, 4), nominal_radial_mm=nominal)


def clearance_fit(design, a, b, posed, nominal, region=None):
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    import cadquery as cq
    sa = posed[a]
    if region:
        x0, y0, z0, x1, y1, z1 = region
        sa = sa.intersect(cq.Solid.makeBox(x1 - x0, y1 - y0, z1 - z0, cq.Vector(x0, y0, z0)))
        if sa.Volume() <= 0:
            return check(f'fit:{a}:{b}', f'Clearance {a}↔{b}', UNVERIFIED, note='measurement region is empty')
    d = BRepExtrema_DistShapeShape(sa.wrapped, posed[b].wrapped)
    d.Perform()
    if not d.IsDone():
        return check(f'fit:{a}:{b}', f'Clearance {a}↔{b}', UNVERIFIED)
    v, _ = pair_overlap(posed[a], posed[b])
    gap = d.Value()
    ok = v <= VOL_TOL and gap >= nominal - 0.05
    return check(f'fit:{a}:{b}', f'Clearance {a}↔{b}', PASS if ok else FAIL, measured_min_gap_mm=round(gap, 4),
                 nominal_radial_mm=nominal, overlap_mm3=round(v, 5), measured_on='fitted feature region' if region else 'whole part')


def scan_motion(design, cache, motion, samples=None):
    driver = motion['driver']
    j = joint_of(design, driver)
    start = motion['start'] if motion['start'] is not None else j['min']
    end = j['min'] if motion['end'] == 'min' else (motion['end'] if motion['end'] is not None else j['max'])
    n = samples or motion['samples']
    asm = build_assembly(design, cache)
    hold = resolve_hold(design, motion['hold'])
    moving = descendants(design, driver)
    frames, unintended, compliant_depth = [], [], 0.0
    for i in range(n):
        q = start + (end - start) * i / (n - 1)
        ov = dict(hold)
        ov[driver] = q
        hits, _ = interference_at(design, asm, ov, moving)
        bad = [h for h in hits if h['class'] == 'unintended interference']
        for h in hits:
            if h['class'] == 'intended elastic contact' and h.get('overlap_extent_mm'):
                compliant_depth = max(compliant_depth, min(h['overlap_extent_mm']))
        frames.append({'value': round(q, 4), 'interferences': hits})
        unintended += [dict(h, value=q) for h in bad]
    limits = [c.get('design_deflection_mm') for c in design.compliant
              if c.get('design_deflection_mm') and (c['a'] in moving or c['b'] in moving)]
    over = bool(limits) and compliant_depth > max(limits) + 0.1
    status = PASS if not unintended and not over else FAIL
    if over:
        unintended.append({'note': 'elastic overlap deeper than the designed flexure deflection',
                           'measured_mm': compliant_depth, 'designed_mm': max(limits)})
    return check(f'motion:{motion["name"]}', f'Motion envelope: {motion["name"]}', status, driver=driver,
                 range=[start, end], samples=n, hold=hold, unintended=unintended[:6],
                 max_compliant_overlap_mm=round(compliant_depth, 3), frames=frames,
                 method='rigid-body poses sampled across the range; exact B-rep intersection volume per moving pair')


def stop_check_min(design, cache, driver, hold=None):
    j = joint_of(design, driver)
    beyond = max(4.0, 0.04 * (j['max'] - j['min']))
    asm = build_assembly(design, cache, widen={driver: (j['min'] - 30 - beyond, j['max'])})
    ov = resolve_hold(design, hold or {})
    ov[driver] = j['min'] - beyond
    hits, _ = interference_at(design, asm, ov, descendants(design, driver))
    stops = [h for h in hits if h['class'] == 'unintended interference']
    return check(f'stop_min:{driver}', f'Mechanical stop below {driver} limit', PASS if stops else UNVERIFIED, limit=j['min'],
                 probe=j['min'] - beyond, stopped_by=[(h['a'], h['b']) for h in stops],
                 note=None if stops else 'Lower limit enforced by the joint definition only')


def stop_check(design, cache, driver, beyond=None, hold=None):
    """Does a physical feature stop the joint just beyond its travel limit?

    The probe goes 4° (or 4 % of the range for long multi-turn/slide joints)
    past the limit, so a coupled screw moves its nut a measurable distance.
    """
    j = joint_of(design, driver)
    hi = j['max']
    if beyond is None:
        beyond = max(4.0, 0.04 * (j['max'] - j['min']))
    asm = build_assembly(design, cache, widen={driver: (j['min'] - 30 - beyond, hi + 30 + beyond)})
    ov = resolve_hold(design, hold or {})
    ov[driver] = hi + beyond
    hits, _ = interference_at(design, asm, ov, descendants(design, driver))
    stops = [h for h in hits if h['class'] == 'unintended interference']
    status = PASS if stops else UNVERIFIED
    return check(f'stop:{driver}', f'Mechanical stop beyond {driver} limit', status, limit=hi, probe=hi + beyond,
                 stopped_by=[(h['a'], h['b']) for h in stops],
                 note=None if stops else 'Travel limit is enforced by the joint definition only; no physical stop found')


def find_first_collision(design, cache, driver, lo, hi, hold=None, step=None, resolution=None):
    """Coarse scan then bisection for the first unintended collision.

    Step and resolution scale with the travel (≤ 40 coarse samples), so a
    multi-turn screw is searched as efficiently as a 120° hinge.
    """
    span = abs(hi - lo)
    step = step or max(4.0, span / 40.0)
    resolution = resolution or max(0.25, span / 2000.0)
    jd = joint_of(design, driver)
    asm = build_assembly(design, cache, widen={driver: (min(lo, hi, jd['min']), max(lo, hi, jd['max']))})
    base = resolve_hold(design, hold or {})
    moving = descendants(design, driver)

    def bad(q):
        ov = dict(base)
        ov[driver] = q
        hits, _ = interference_at(design, asm, ov, moving)
        return [h for h in hits if h['class'] == 'unintended interference']

    # Search from ``lo`` toward ``hi`` (either direction).
    sgn = 1 if hi >= lo else -1
    q, prev = lo, lo
    if bad(lo):
        return lo, bad(lo)
    while (hi - q) * sgn > 0:
        q = q + sgn * step
        q = min(q, hi) if sgn > 0 else max(q, hi)
        if bad(q):
            a, b = prev, q
            while abs(b - a) > resolution:
                m = (a + b) / 2
                if bad(m):
                    b = m
                else:
                    a = m
            return b, bad(b)
        prev = q
    return None, []


# ---------------------------------------------------------------------- manufacturing

ORIENTATIONS = {'+Z up': (0, 0, 0), 'upside down': (180, 0, 0), '+Y down': (90, 0, 0), '-Y down': (-90, 0, 0),
                '+X down': (0, -90, 0), '-X down': (0, 90, 0)}


def orient(shape, rot):
    s = shape
    for ax, a in zip(((1, 0, 0), (0, 1, 0), (0, 0, 1)), rot):
        if a:
            s = s.rotate((0, 0, 0), ax, a)
    bb = s.BoundingBox()
    return s.translate((-bb.center.x, -bb.center.y, -bb.zmin))


def overhang(mesh, max_deg=45, bed_tol=0.05):
    n = mesh.face_normals
    a = mesh.area_faces
    zmin = mesh.bounds[0][2]
    on_bed = mesh.triangles[:, :, 2].max(1) <= zmin + bed_tol
    down = n[:, 2] < -math.cos(math.radians(90 - max_deg))
    need = down & ~on_bed
    return float(a[need].sum()), float(a[on_bed & (n[:, 2] < -0.99)].sum())


def best_orientation(shape, build, rules):
    import trimesh
    best = None
    for name, rot in ORIENTATIONS.items():
        s = orient(shape, rot)
        bb = s.BoundingBox()
        fits = bb.xlen <= build[0] and bb.ylen <= build[1] and bb.zlen <= build[2]
        fits_rot = bb.ylen <= build[0] and bb.xlen <= build[1] and bb.zlen <= build[2]
        m = mesh_of(s, 0.05)
        sup, bed = overhang(m, rules.get('max_overhang_deg', 45))
        score = sup + 0.02 * bb.zlen * 10 - 0.05 * bed
        row = {'orientation': name, 'rotation_deg': list(rot), 'fits': fits or fits_rot, 'support_area_mm2': round(sup, 1),
               'bed_contact_mm2': round(bed, 1), 'height_mm': round(bb.zlen, 2), 'footprint_mm': [round(bb.xlen, 2), round(bb.ylen, 2)]}
        if (fits or fits_rot) and (best is None or score < best[0]):
            best = (score, row)
    return best[1] if best else None


def fdm_checks(design, cid, shape):
    ctx = design.context
    out = []
    if design.get(cid)['print'].get('printed') is False:
        out.append(check(f'{cid}:fdm', 'Manufacturing checks', NA, component=cid, note='Purchased part (reference geometry)'))
        return out, None
    if ctx.get('process') != 'fdm':
        out.append(check(f'{cid}:fdm', 'FDM printability', NA, component=cid))
        return out, None
    prn, rules = ctx['printer'], ctx['rules']
    hint = design.get(cid)['print'].get('orientation', 'auto')
    o = best_orientation(shape, prn['build_mm'], rules)
    if o is None:
        out.append(check(f'{cid}:build', 'Fits printer build volume', FAIL, component=cid, printer=prn['name'],
                         build_mm=prn['build_mm']))
        return out, None
    out.append(check(f'{cid}:build', 'Fits printer build volume', PASS, component=cid, printer=prn['name'],
                     orientation=o['orientation'], height_mm=o['height_mm'], footprint_mm=o['footprint_mm']))
    sup = o['support_area_mm2']
    out.append(check(f'{cid}:supports', 'Support requirement analysis (overhang > 45°)', PASS, component=cid,
                     supports_required=sup >= 1.0, support_area_mm2=sup, orientation=o['orientation'],
                     note='Downward-facing area above the bed in the least-support orientation; short bridges may print unsupported'))
    mat = ctx['material']
    got = design.get(cid)['document'].get('metadata', {}).get('material')
    if ctx.get('material_explicit'):
        ok, need = got == mat, mat
    else:
        from .manufacturing import MATERIALS
        ok, need = got in MATERIALS and MATERIALS[got]['process'] == 'fdm', 'any FDM material (none specified; choice disclosed)'
    out.append(check(f'{cid}:material', 'Material as specified', PASS if ok else FAIL, component=cid, material=got, required=need))
    return out, o


# ---------------------------------------------------------------------- top level

def verify(design, motion=True, roundtrips=True, walls=True, progress=None):
    t0 = time.time()
    cache = ShapeCache()
    rows, orient_rows = [], {}
    rules = design.context.get('rules', {}) if walls else {}
    shapes = {}
    for c in design.components:
        try:
            s = cache(c['document'])
        except Exception as exc:
            rows.append(check(f"{c['id']}:rebuild", 'Native feature rebuild', FAIL, component=c['id'], error=str(exc)))
            continue
        shapes[c['id']] = s
        rows.append(check(f"{c['id']}:rebuild", 'Native feature rebuild (every Boolean valid)', PASS, component=c['id'],
                          features=len(c['document']['features'])))
        rows += brep_checks(c['id'], s)
        mrows, _ = mesh_checks(c['id'], s, rules)
        rows += mrows
        if roundtrips:
            rows += roundtrip(c['id'], s)
        frows, o = fdm_checks(design, c['id'], s)
        rows += frows
        if o:
            orient_rows[c['id']] = o
        if progress:
            progress(c['id'])
    # Assembly at rest.
    asm = build_assembly(design, cache)
    hits, posed = interference_at(design, asm, {})
    bad = [h for h in hits if h['class'] == 'unintended interference']
    rows.append(check('asm:rest', 'Assembly interference (assembled position)', PASS if not bad else FAIL,
                      unintended=bad, intended=[h for h in hits if h['class'] != 'unintended interference']))
    for f in design.fits:
        if f['a'] not in posed or f['b'] not in posed:
            continue
        if f['kind'] == 'press':
            rows.append(press_expectation(design, f['a'], f['b'], posed))
        elif f['kind'] in ('clearance', 'slip'):
            rows.append(clearance_fit(design, f['a'], f['b'], posed, f['nominal_radial_mm'], f.get('measure_region_mm')))
    # Motion envelopes and stops.
    if motion:
        for m in design.motions:
            rows.append(scan_motion(design, cache, m))
            if m.get('end') == 'min':
                rows.append(stop_check_min(design, cache, m['driver'], hold=m['hold']))
            elif m.get('expect_stop_beyond', True):
                rows.append(stop_check(design, cache, m['driver'], hold=m['hold']))
            else:
                rows.append(check(f"stop:{m['driver']}", f"Mechanical stop beyond {m['driver']} limit", NA,
                                  note='Open-ended travel by design (e.g. lift-off lid)'))
    else:
        rows.append(check('motion', 'Motion envelope', UNVERIFIED, note='motion scan skipped by caller'))
    # Calculations.
    for c in design.calcs:
        if 'root_strain' not in c and 'strain' not in c:
            continue   # informational record (e.g. boss sizing), not a flexure calculation
        rows.append(check(f"calc:{c['id']}", f"Flexure calculation: {c['id']}", PASS if c.get('passed') else FAIL,
                          basis='CALCULATED', strain=round(c.get('root_strain', c.get('strain', 0)), 5),
                          allowable=c.get('allowable_strain'), detail={k: v for k, v in c.items() if k not in ('id',)}))
    for c in design.compliant:
        rows.append(check(f"physical:{c['calc']}", f"Physical spring/flexure behaviour: {c['calc']}", UNVERIFIED,
                          note='Beam calculation only; requires a printed physical test'))
    # Requirement-driven geometric probes.
    for p in getattr(design, 'probes', []):
        rows.append(run_probe(design, p, shapes, posed))
    # Dimensions.
    for d in getattr(design, 'dimension_checks', []):
        rows.append(run_dimension(d, posed))
    # Specification-level requirements (units, material, process).
    rows += spec_checks(design)
    # Completeness.
    rows += completeness(design, shapes)
    counts = {k: sum(1 for r in rows if r['status'] == k) for k in (PASS, FAIL, UNVERIFIED, NA)}
    return {'design': design.name, 'revision': design.revision, 'checks': rows, 'counts': counts,
            'print_orientations': orient_rows, 'seconds': round(time.time() - t0, 1)}


def run_probe(design, p, shapes, posed):
    import cadquery as cq
    if p['type'] == 'clear_path':
        s = posed[p['component']]
        a, b = np.array(p['start'], float), np.array(p['end'], float)
        L = float(np.linalg.norm(b - a))
        cyl = cq.Solid.makeCylinder(p['radius'], L, cq.Vector(*a), cq.Vector(*((b - a) / L)))
        v = s.intersect(cyl).Volume()
        return check(f"probe:{p['id']}", p['name'], PASS if v <= VOL_TOL else FAIL, blocked_volume_mm3=round(v, 4),
                     probe_radius_mm=p['radius'], requirement=p.get('requirement'))
    if p['type'] == 'cavity':
        s = shapes[p['component']]
        box = s.BoundingBox()
        solid_v = s.Volume()
        hull_v = mesh_of(s, 0.1).convex_hull.volume
        void = hull_v - solid_v
        return check(f"probe:{p['id']}", p['name'], PASS if void >= p['min_void_mm3'] else FAIL,
                     void_estimate_mm3=round(void, 1), required_mm3=p['min_void_mm3'], requirement=p.get('requirement'),
                     method='convex-hull volume minus solid volume')
    return check(f"probe:{p['id']}", p['name'], UNVERIFIED, note='unknown probe type')


def run_dimension(d, posed):
    import cadquery as cq
    parts = [posed[k] for k in d.get('components', posed)]
    bb = cq.Compound.makeCompound(parts).BoundingBox()
    actual = {'x': bb.xlen, 'y': bb.ylen, 'z': bb.zlen}[d['axis']]
    ok = abs(actual - d['value_mm']) <= d.get('tolerance_mm', 0.05)
    return check(f"dim:{d['id']}", d['name'], PASS if ok else FAIL, expected_mm=d['value_mm'], actual_mm=round(actual, 4),
                 tolerance_mm=d.get('tolerance_mm', 0.05), requirement=d.get('requirement'))


def spec_checks(design):
    rows = []
    reqs = {r['id']: r for r in design.requirements}
    units = {c['document'].get('units') for c in design.components}
    rows.append(check('spec:units', 'Native documents use the design unit', PASS if units == {design.units} else FAIL,
                      requirement='S-units', document_units=sorted(units), design_units=design.units))
    mats = {c['id']: c['document'].get('metadata', {}).get('material') for c in design.components
            if c['print'].get('printed') is not False}
    if design.context.get('material_explicit'):
        wrong = {k: v for k, v in mats.items() if v != design.context['material']}
        rows.append(check('spec:material', f"All components in {design.context['material']} (no substitution)",
                          PASS if not wrong else FAIL, requirement='S-material', mismatched=wrong))
    else:
        wrong = {}
        rows.append(check('spec:material', 'Materials (none specified by user; engine choices disclosed)', PASS,
                          requirement='S-material', materials=sorted(set(mats.values()))))
    if 'S-material_scope' in reqs:
        rows.append(check('spec:material_scope', 'Material applies to every component', PASS if not wrong else FAIL,
                          requirement='S-material_scope', components=len(mats)))
    rows.append(check('spec:process', f"Manufacturing rules applied for {design.context['process']}",
                      PASS if design.context.get('rules') else FAIL, requirement='S-process', rules=design.context.get('rules')))
    return rows


def completeness(design, shapes):
    rows = []
    missing = [c['id'] for c in design.components if c['id'] not in shapes]
    rows.append(check('complete:components', 'All planned components generated', PASS if not missing else FAIL, missing=missing))
    ids = {c['id'] for c in design.components}
    orphans = [c['id'] for c in design.components if c['parent'] and c['parent'] not in ids]
    rows.append(check('complete:tree', 'Assembly tree references valid parents', PASS if not orphans else FAIL, orphans=orphans))
    unmapped = []
    for r in design.requirements:
        if r['kind'] != 'explicit':
            continue
        if r['id'].startswith('S-'):
            continue   # specification-level: verified by spec checks, not by a component
        if not any(r['id'] in c['requirements'] for c in design.components):
            unmapped.append(r['id'])
    rows.append(check('complete:requirements', 'Every explicit requirement maps to generated geometry',
                      PASS if not unmapped else FAIL, unmapped=unmapped))
    unresolved = [r for r in design.requirements if r['kind'] == 'uncertain']
    rows.append(check('complete:uncertain', 'Unresolved uncertainties', PASS if not unresolved else UNVERIFIED,
                      items=[r['text'] for r in unresolved]))
    return rows
