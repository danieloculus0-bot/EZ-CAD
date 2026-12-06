"""Reverse sheet-metal development: formed STEP B-rep -> exact flat pattern.

Workflow (issue #81, owner P0 clarification 2026-12-06):

1. Import a formed constant-thickness solid from STEP (inch or mm) without any
   feature history.  The source bytes are never modified; everything below is
   regenerated from (source, settings).
2. Recognise the sheet: starting at a stationary planar face (explicit or
   automatic), walk the *A-side skin* - the set of faces connected to the
   stationary face across tangent-continuous edges.  In a bent sheet the
   planar walls and cylindrical bends of one side form exactly such a skin,
   while thickness walls (edges of the blank, holes, slots, reliefs) meet it
   at sharp edges.  Thickness is measured by ray casting through the material
   from every skin face; coaxial cylinder faces are grouped into bends.
3. Prove the recognition before developing: every sampled ray must find the
   same thickness, the solid volume must equal thickness x mid-surface area,
   the opposite (B-side) faces hit by the rays must account for the B-side
   area, and only planes and cylinders may appear in the skin.  Anything else
   (variable thickness, forming features, sharp R=0 bends, nondevelopable
   surfaces, multiple bodies, closed loops without a rip) is reported and no
   blank is produced.
4. Develop isometrically: planar walls keep their true shape; each bend is
   developed with the neutral-axis allowance BA = |theta| (R_inside + K t)
   using a global K, an optional bend table, or per-bend overrides.  Holes,
   slots, cutouts, reliefs and seams are carried over edge-by-edge (lines,
   arcs and circles stay exact; general curves are sampled).
5. Verify the blank (no overlapping material, closed loops) and emit DXF with
   cut geometry, bend centre lines on BEND_UP / BEND_DOWN layers and bend
   notes, plus a native associative ``.ezflat`` JSON document.

Internally all lengths are millimetres (OpenCascade's import unit).  Output
is in the source unit unless another unit is requested.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import tempfile
from pathlib import Path

import cadquery as cq

MAX_SOURCE = 8_000_000
FORMAT = 'ezcad-flat-pattern'
VERSION = 1
UNIT_MM = {'mm': 1.0, 'in': 25.4}
ANG_TOL = math.radians(0.5)          # tangency / parallelism tolerance


class SheetMetalError(ValueError):
    """Recognition or development refused; ``issues`` lists every finding."""

    def __init__(self, message, issues=None):
        super().__init__(message)
        self.issues = list(issues or [])


# --------------------------------------------------------------------------
# small vector helpers (plain tuples keep the math auditable)
def _v(a):
    return (float(a[0]), float(a[1]), float(a[2]))


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a):
    return math.sqrt(_dot(a, a))


def _unit(a):
    n = _norm(a)
    if n < 1e-12:
        raise SheetMetalError('Degenerate direction in sheet geometry')
    return _mul(a, 1.0 / n)


def _reject(a, axis):
    """Component of ``a`` perpendicular to unit ``axis``."""
    return _sub(a, _mul(axis, _dot(a, axis)))


def _p2(a, b, s=1.0):
    return (a[0] + b[0] * s, a[1] + b[1] * s)


# --------------------------------------------------------------------------
# source handling
def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def detect_step_unit(raw: bytes) -> str:
    """Return 'in' or 'mm' from the STEP length unit declaration."""
    text = raw[:2_000_000].decode('latin-1', 'replace').upper()
    if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", text) or "'INCH'" in text:
        return 'in'
    if re.search(r"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.", text) or 'SI_UNIT(.MILLI.,.METRE.)' in text.replace(' ', ''):
        return 'mm'
    if re.search(r"SI_UNIT\s*\(\s*\$\s*,\s*\.METRE\.", text):
        return 'mm'   # metres: report in mm (OCC converts lengths for us)
    return 'mm'


def load_bodies(raw: bytes):
    """All solids in a STEP file (millimetres), in file order."""
    if not isinstance(raw, (bytes, bytearray)) or not 0 < len(raw) <= MAX_SOURCE:
        raise SheetMetalError('STEP source must be 1 byte to 8 MB')
    if not bytes(raw).lstrip().startswith(b'ISO-10303-21'):
        raise SheetMetalError('Not a STEP file (missing ISO-10303-21 header); formed STEP B-rep is required, not mesh')
    with tempfile.TemporaryDirectory(prefix='ezcad-sheet-') as d:
        p = Path(d) / 'formed.step'
        p.write_bytes(bytes(raw))
        try:
            shapes = cq.importers.importStep(str(p), unit='MM').vals()
        except Exception as exc:
            raise SheetMetalError(f'STEP transfer failed: {exc}') from exc
    return [s for sh in shapes for s in sh.Solids()]


def load_step(raw: bytes, body=None):
    """One valid solid from STEP bytes; ``body`` selects it in multi-body files."""
    solids = load_bodies(raw)
    if body is not None:
        if not isinstance(body, int) or not 0 <= body < len(solids):
            raise SheetMetalError(f'Body {body} does not exist; the STEP contains {len(solids)}', [{'code': 'body_index'}])
        solid = solids[body]
        if not solid.isValid() or solid.Volume() <= 1e-9:
            raise SheetMetalError('Selected body is invalid or has no volume', [{'code': 'invalid_solid'}])
        return solid
    return _load_single(raw, solids)


def _load_single(raw, solids):
    """Read STEP bytes into one valid solid (millimetres)."""
    if len(solids) != 1:
        bodies = []
        for i, b in enumerate(solids):
            bb = b.BoundingBox()
            bodies.append({'body': i, 'volume_mm3': b.Volume(), 'bounds_mm': [bb.xlen, bb.ylen, bb.zlen]})
        raise SheetMetalError(f'STEP contains {len(solids)} bodies; choose one with the "body" setting',
                              [{'code': 'body_count', 'count': len(solids), 'bodies': bodies}])
    solid = solids[0]
    if not solid.isValid() or solid.Volume() <= 1e-9:
        raise SheetMetalError('Imported solid is invalid or has no volume', [{'code': 'invalid_solid'}])
    return solid


# --------------------------------------------------------------------------
# OCC topology helpers
def _topology(solid):
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape, TopTools_IndexedMapOfShape
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    faces = solid.Faces()
    fmap = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(solid.wrapped, TopAbs_FACE, fmap)
    # index faces by their position in the deterministic OCC face map
    ordered = [cq.Face(fmap.FindKey(i)) for i in range(1, fmap.Extent() + 1)]
    emap = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(solid.wrapped, TopAbs_EDGE, TopAbs_FACE, emap)
    edges = []
    for i in range(1, emap.Extent() + 1):
        e = emap.FindKey(i)
        anc = []
        for f in emap.FindFromIndex(i):
            anc.append(fmap.FindIndex(f) - 1)
        edges.append((cq.Edge(e), anc))
    if len(ordered) != len(faces):
        raise SheetMetalError('Inconsistent face topology')
    return ordered, edges


def _adaptor(face):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    return BRepAdaptor_Surface(face.wrapped)


_ANALYTIC = {}
SURF_TOL = 1e-6      # mm: B-spline faces within this of a canonical surface are treated as it


def _analytic(face):
    """(kind, gp geometry) for a face, recognising canonical B-spline faces.

    Some exporters write planes, cylinders and cones as B-spline or swept
    surfaces.  They are recognised only if they deviate from the canonical
    surface by at most SURF_TOL, so the development stays exact.
    """
    key = face.wrapped.__hash__()
    hit = _ANALYTIC.get(key)
    if hit is not None and hit[0].IsSame(face.wrapped):
        return hit[1]
    from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone
    ad = _adaptor(face)
    t = ad.GetType()
    if t == GeomAbs_Plane:
        res = ('plane', ad.Plane())
    elif t == GeomAbs_Cylinder:
        res = ('cylinder', ad.Cylinder())
    elif t == GeomAbs_Cone:
        res = ('cone', ad.Cone())
    else:
        res = (face.geomType().lower(), None)
        try:
            from OCP.GeomConvert import GeomConvert_SurfToAnaSurf
            from OCP.BRep import BRep_Tool
            conv = GeomConvert_SurfToAnaSurf(BRep_Tool.Surface_s(face.wrapped))
            g = conv.ConvertToAnalytical(SURF_TOL)
            if g is not None and conv.Gap() <= SURF_TOL:
                name = type(g).__name__
                if name == 'Geom_Plane':
                    res = ('plane', g.Pln())
                elif name == 'Geom_CylindricalSurface':
                    res = ('cylinder', g.Cylinder())
                elif name == 'Geom_ConicalSurface':
                    res = ('cone', g.Cone())
        except Exception:
            pass
    if len(_ANALYTIC) > 50_000:
        _ANALYTIC.clear()
    _AREA.clear()
    _RULED.clear()
    _ANALYTIC[key] = (face.wrapped, res)
    return res


_RULED = {}


def _ruled(face):
    """Ruling direction ('u' or 'v') of a developable non-canonical face, else None.

    Accepts a face only if it is straight along one parameter (second
    derivative ~0) and its Gaussian curvature vanishes on a 5x5 grid,
    i.e. it can be unrolled onto a plane without stretching.
    """
    key = face.wrapped.__hash__()
    hit = _RULED.get(key)
    if hit is not None and hit[0].IsSame(face.wrapped):
        return hit[1]
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.GeomLProp import GeomLProp_SLProps
    from OCP.BRep import BRep_Tool
    res = None
    try:
        ad = _cached_adaptor(face)
        u0, u1, v0, v1 = face._uvBounds()
        bb = face.BoundingBox()
        L = max(bb.DiagonalLength, 1e-9)
        surf = BRep_Tool.Surface_s(face.wrapped)
        straight_u = straight_v = True
        flat = True
        for i in range(5):
            for j in range(5):
                u = u0 + (u1 - u0) * (i + .5) / 5
                v = v0 + (v1 - v0) * (j + .5) / 5
                p, du, dv, duu, dvv, duv = gp_Pnt(), gp_Vec(), gp_Vec(), gp_Vec(), gp_Vec(), gp_Vec()
                ad.D2(u, v, p, du, dv, duu, dvv, duv)
                # straightness relative to the first derivative scale
                straight_u &= duu.Magnitude() * (u1 - u0) ** 2 <= 1e-6 * L
                straight_v &= dvv.Magnitude() * (v1 - v0) ** 2 <= 1e-6 * L
                pr = GeomLProp_SLProps(surf, u, v, 2, 1e-9)
                if pr.IsCurvatureDefined():
                    flat &= abs(pr.GaussianCurvature()) * L * L <= 1e-4   # sphere cap L/R=0.1 scores 1e-2
        if flat and (straight_u or straight_v):
            res = 'v' if straight_v else 'u'     # parameter that runs ALONG rulings
    except Exception:
        res = None
    if len(_RULED) > 50_000:
        _RULED.clear()
    _RULED[key] = (face.wrapped, res)
    return res


def _surface_kind(face):
    k = _analytic(face)[0]
    if k in ('plane', 'cylinder', 'cone'):
        return k
    return 'ruled' if _ruled(face) else k


def _cone(face):
    """(apex, opening axis, half-angle) of a conical face."""
    c = _analytic(face)[1]
    apex = _v(c.Apex().Coord())
    axis = _unit(_v(c.Axis().Direction().XYZ().Coord()))
    p = _v(face.Center().toTuple())
    if _dot(_sub(p, apex), axis) < 0:
        axis = _mul(axis, -1)
    return (apex, axis, abs(c.SemiAngle()))


def _cyl(face):
    c = _analytic(face)[1]
    ax = c.Axis()
    return (_v(ax.Location().XYZ().Coord()), _unit(_v(ax.Direction().XYZ().Coord())), c.Radius())


_SAS = {}


def _uv(face, p):
    from OCP.ShapeAnalysis import ShapeAnalysis_Surface
    from OCP.BRep import BRep_Tool
    from OCP.gp import gp_Pnt
    key = face.wrapped.__hash__()
    hit = _SAS.get(key)
    if hit is None or not hit[0].IsSame(face.wrapped):
        if len(_SAS) > 50_000:
            _SAS.clear()
        hit = (face.wrapped, ShapeAnalysis_Surface(BRep_Tool.Surface_s(face.wrapped)))
        _SAS[key] = hit
    uv = hit[1].ValueOfUV(gp_Pnt(*p), 1e-7)
    return uv.X(), uv.Y()


_ADAPT = {}


def _cached_adaptor(face):
    key = face.wrapped.__hash__()
    hit = _ADAPT.get(key)
    if hit is None or not hit[0].IsSame(face.wrapped):
        if len(_ADAPT) > 50_000:
            _ADAPT.clear()
        hit = (face.wrapped, _adaptor(face))
        _ADAPT[key] = hit
    return hit[1]


def _point_normal(face, u, v):
    """Point and *outward* (orientation-aware) unit normal at (u, v)."""
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.TopAbs import TopAbs_REVERSED
    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    _cached_adaptor(face).D1(u, v, p, du, dv)
    n = _unit(_cross(_v(du.Coord()), _v(dv.Coord())))
    if face.wrapped.Orientation() == TopAbs_REVERSED:
        n = _mul(n, -1)
    return _v(p.Coord()), n


def _value(face, u, v):
    from OCP.gp import gp_Pnt
    p = gp_Pnt()
    _cached_adaptor(face).D0(u, v, p)
    return _v(p.Coord())


def _interior_samples(face, n=4):
    """Points strictly inside a face (classifier-checked), with normals."""
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.TopAbs import TopAbs_IN
    from OCP.gp import gp_Pnt2d
    u0, u1, v0, v1 = face._uvBounds()
    out = []
    for i in range(n):
        for j in range(n):
            u = u0 + (u1 - u0) * (i + 0.5) / n
            v = v0 + (v1 - v0) * (j + 0.5) / n
            cl = BRepClass_FaceClassifier(face.wrapped, gp_Pnt2d(u, v), 1e-7)
            if cl.State() == TopAbs_IN:
                out.append(_point_normal(face, u, v))
    if not out:  # tiny or awkward face: fall back to centre of mass
        c = _v(face.Center().toTuple())
        u, v = _uv(face, c)
        out.append(_point_normal(face, u, v))
    return out


def _ray_hits(solid, origin, direction, faces, fmap=None):
    """Sorted (distance, face_index) for a ray through the solid."""
    from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
    from OCP.gp import gp_Lin, gp_Pnt, gp_Dir
    inter = BRepIntCurveSurface_Inter()
    inter.Init(solid.wrapped, gp_Lin(gp_Pnt(*origin), gp_Dir(*direction)), 1e-7)
    hits = []
    while inter.More():
        w = inter.W()
        if w > 1e-6:
            f = inter.Face()
            if fmap is not None:
                idx = fmap.FindIndex(f) - 1
            else:
                idx = next((i for i, g in enumerate(faces) if g.wrapped.IsSame(f)), -1)
            hits.append((w, idx))
        inter.Next()
    hits.sort()
    return hits


def _tangent_across(edge, fa, fb):
    """True when faces fa/fb are G1-continuous along ``edge``."""
    pts = [edge.positionAt(t) for t in (0.5, 0.2, 0.8)]   # mid first: early reject
    for p in pts:
        p = _v(p.toTuple())
        na = _point_normal(fa, *_uv(fa, p))[1]
        nb = _point_normal(fb, *_uv(fb, p))[1]
        if _dot(na, nb) < math.cos(ANG_TOL):
            return False
    return True


_AREA = {}


def _area(face):
    """Face area: Gauss integration for analytic faces, adaptive (1e-10)
    integration for B-spline-encoded faces where Gauss points are not exact."""
    key = face.wrapped.__hash__()
    hit = _AREA.get(key)
    if hit is not None and hit[0].IsSame(face.wrapped):
        return hit[1]
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone
    g = GProp_GProps()
    if _cached_adaptor(face).GetType() in (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone):
        BRepGProp.SurfaceProperties_s(face.wrapped, g)
    else:
        BRepGProp.SurfaceProperties_s(face.wrapped, g, 1e-10)
    if len(_AREA) > 50_000:
        _AREA.clear()
    _AREA[key] = (face.wrapped, g.Mass())
    return g.Mass()


def face_signature(face):
    c = face.Center().toTuple()
    p, n = _point_normal(face, *_uv(face, _v(c)))
    return {'kind': _surface_kind(face), 'center': [round(x, 6) for x in c],
            'normal': [round(x, 6) for x in n], 'area': round(_area(face), 6)}


# --------------------------------------------------------------------------
# recognition
def _pick_fixed(faces, fixed):
    planes = [i for i, f in enumerate(faces) if _surface_kind(f) == 'plane']
    if not planes:
        raise SheetMetalError('No planar face to hold stationary', [{'code': 'no_plane'}])
    if fixed in (None, 'auto'):
        # largest plane; ties (both sides of one wall) broken by a geometric
        # rule independent of face order: normal most towards +Z, +Y, +X.
        areas = {i: _area(faces[i]) for i in planes}
        top = max(areas.values())
        cand = [i for i in planes if areas[i] >= top * (1 - 1e-6)]

        def key(i):
            n = _interior_samples(faces[i], 1)[0][1]
            return tuple(round(x, 6) for x in (n[2], n[1], n[0]))
        return max(cand, key=key)
    if isinstance(fixed, dict):
        idx = fixed.get('index')
        sig = fixed.get('signature')
        if isinstance(idx, int) and 0 <= idx < len(faces) and (sig is None or _sig_match(face_signature(faces[idx]), sig)):
            i = idx
        elif sig is not None:
            m = [j for j in planes if _sig_match(face_signature(faces[j]), sig)]
            if len(m) != 1:
                raise SheetMetalError('Stationary face reference no longer resolves to one face', [{'code': 'fixed_face_lost'}])
            i = m[0]
        else:
            raise SheetMetalError('Invalid stationary face reference')
    else:
        i = int(fixed)
    if not 0 <= i < len(faces) or _surface_kind(faces[i]) != 'plane':
        raise SheetMetalError('Stationary face must be a planar face of the formed part', [{'code': 'fixed_not_plane', 'face': i}])
    return i


def _sig_match(a, b, tol=1e-3):
    return (a['kind'] == b['kind'] and all(abs(x - y) <= tol * max(1, abs(y)) for x, y in zip(a['center'], b['center']))
            and all(abs(x - y) <= 1e-4 for x, y in zip(a['normal'], b['normal']))
            and abs(a['area'] - b['area']) <= tol * max(1, b['area']))


def _into_face(face, edge, n):
    """Unit in-plane direction of planar ``face`` perpendicular to ``edge``,
    pointing from the edge into the face (classifier-checked)."""
    a, b = _edge_line(edge)
    d = _unit(_sub(b, a))
    w = _unit(_cross(n, d))
    m = _v(edge.positionAt(0.5).toTuple())
    for eps in (1e-4, 1e-3, 1e-2):
        e = eps * max(1.0, edge.Length())
        if _inside_face(face, _add(m, _mul(w, e))):
            return d, w
        if _inside_face(face, _add(m, _mul(w, -e))):
            return d, _mul(w, -1)
    return d, None


def _sharp_joint(edge, fa, fb):
    """Concave sharp line edge between two planar faces -> joint info or None.

    A concave edge on the sheet surface (the neighbouring wall rises towards
    this face's outward normal) is the inside mold line of a sharp bend.
    Thickness walls (edges, holes, reliefs) always meet the sheet surface at
    convex edges, so they are never mistaken for joints.
    """
    if _surface_kind(fa) != 'plane' or _surface_kind(fb) != 'plane' or edge.geomType() != 'LINE' and _edge_geometry(edge)[0] != 'LINE':
        return None
    m = _v(edge.positionAt(0.5).toTuple())
    na = _point_normal(fa, *_uv(fa, m))[1]
    nb = _point_normal(fb, *_uv(fb, m))[1]
    theta = math.acos(max(-1.0, min(1.0, _dot(na, nb))))
    if not math.radians(1) <= theta <= math.radians(179):
        return None
    d, wb = _into_face(fb, edge, nb)
    d2, wa = _into_face(fa, edge, na)
    if wb is None or wa is None or _dot(na, wb) <= 1e-9:
        return None
    return {'theta': theta, 'dir': d, 'into': {id(fa): wa, id(fb): wb}}


def _edge_index(edges):
    idx = {}
    for i, (e, _) in enumerate(edges):
        idx.setdefault(e.wrapped.__hash__(), []).append(i)

    def find(edge):
        for i in idx.get(edge.wrapped.__hash__(), []):
            if edges[i][0].wrapped.IsSame(edge.wrapped):
                return i
        return None
    return find


def _loop_polygon(wire, origin, e1, e2, n=96):
    from shapely.geometry import Polygon
    pts = []
    for e in wire.Edges():
        k = max(2, n if e.geomType() != 'LINE' else 2)
        for i in range(k):
            p = _v(e.positionAt(i / k).toTuple())
            r = _sub(p, origin)
            pts.append((_dot(r, e1), _dot(r, e2)))
    poly = Polygon(pts)
    return poly if poly.is_valid else poly.buffer(0)


def _island(faces, edges, find, fi, wire, side, skin, b_side, opposite, t, solid, n):
    """Measure a forming feature whose sheet-side loop is ``wire``."""
    from shapely.ops import unary_union
    pl = _analytic(faces[fi])[1]
    o = _v(pl.Location().Coord())
    e1 = _unit(_v(pl.XAxis().Direction().XYZ().Coord()))
    e2 = _cross(n, e1)
    a_poly = _loop_polygon(wire, o, e1, e2)
    b_wires, b_area = [], 0.0
    for bf in opposite.get(fi, ()):
        for w in faces[bf].innerWires():
            bp = _loop_polygon(w, o, e1, e2)
            if bp.intersects(a_poly):
                b_wires.append((bf, w, bp))
    region = set(side)
    for bf, w, _ in b_wires:
        b_area += _area(cq.Face.makeFromWires(w))
        queue = []
        for e in w.Edges():
            ei = find(e)
            for g in edges[ei][1] if ei is not None else ():
                if g not in skin and g not in b_side and g not in region:
                    region.add(g)
                    queue.append(g)
        while queue:
            f = queue.pop()
            for e in faces[f].Edges():
                ei = find(e)
                for g in edges[ei][1] if ei is not None else ():
                    if g not in skin and g not in b_side and g not in region:
                        region.add(g)
                        queue.append(g)
    foot = unary_union([a_poly] + [bp for _, _, bp in b_wires])
    if foot.geom_type != 'Polygon' or foot.interiors:
        raise ValueError('irregular footprint')
    # material inside the footprint prism, limited to the feature's extent
    hs = [0.0, -t]
    for f in region:
        bb = faces[f].BoundingBox()
        for x in (bb.xmin, bb.xmax):
            for y in (bb.ymin, bb.ymax):
                for z in (bb.zmin, bb.zmax):
                    hs.append(_dot(_sub((x, y, z), o), n))
    lo, hi = min(hs) - 1e-3, max(hs) + 1e-3
    ring = [_add(_add(o, _mul(e1, x)), _add(_mul(e2, y), _mul(n, lo))) for x, y in list(foot.exterior.coords)[:-1]]
    face = cq.Face.makeFromWires(cq.Wire.makePolygon([cq.Vector(*p) for p in ring], close=True))
    prism = cq.Solid.extrudeLinear(face, cq.Vector(*_mul(n, hi - lo)))
    inside = solid.intersect(prism).Volume()
    return {'kind': 'island', 'face': fi, 'a_loop': [find(e) for e in wire.Edges()],
            'b_loop': sorted({find(e) for _, w, _ in b_wires for e in w.Edges()}), 'side': sorted(region),
            'a_area': _area(cq.Face.makeFromWires(wire)), 'b_area': b_area, 'footprint_area': foot.area,
            'inside_mm3': inside, 'height_mm': (max(hs), min(hs))}


def _tapered_holes(faces, edges, skin, b_side, kinds, t, solid=None, opposite=None):
    """Countersunk / chamfered / tapered holes in planar sheet walls.

    Returns (holes, issues).  Each hole records the sheet-side loop, the
    opposite-side loop, the exact cavity volume (side faces + two planar
    caps sewn into a solid) and both loop areas.  Straight through holes
    (walls parallel to the sheet normal) are not listed: they need nothing.
    """
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing, BRepBuilderAPI_MakeSolid
    from OCP.TopoDS import TopoDS
    find = _edge_index(edges)
    holes, issues = [], []
    for fi in sorted(skin):
        if kinds[fi] != 'plane':
            continue
        n = _interior_samples(faces[fi], 1)[0][1]
        for wire in faces[fi].innerWires():
            loop = [find(e) for e in wire.Edges()]
            if None in loop:
                continue
            side, queue = set(), []
            for ei in loop:
                for f in edges[ei][1]:
                    if f not in skin and f not in side:
                        side.add(f)
                        queue.append(f)
            # grow the cavity through non-sheet faces until the opposite side
            while queue:
                f = queue.pop()
                for e in faces[f].Edges():
                    ei = find(e)
                    for g in edges[ei][1] if ei is not None else ():
                        if g not in skin and g not in b_side and g not in side:
                            side.add(g)
                            queue.append(g)
            straight = True
            for f in side:
                k = _surface_kind(faces[f])
                if k == 'plane':
                    nf = _v(_analytic(faces[f])[1].Axis().Direction().XYZ().Coord())
                    straight &= abs(_dot(nf, n)) < 1e-7
                elif k == 'cylinder':
                    straight &= abs(abs(_dot(_cyl(faces[f])[1], n)) - 1) < 1e-7
                else:
                    straight = False
            if straight:
                continue
            # forming feature or hole?  A hole has no material on the normal
            # line through its opening; a dimple/emboss/louver does.
            region_faces = set(side)
            probe = None
            if solid is not None:
                pl = _analytic(faces[fi])[1]
                o = _v(pl.Location().Coord())
                e1 = _unit(_v(pl.XAxis().Direction().XYZ().Coord()))
                e2 = _cross(n, e1)
                poly = _loop_polygon(wire, o, e1, e2)
                rp = poly.representative_point()
                start = _add(_add(o, _mul(e1, rp.x)), _add(_mul(e2, rp.y), _mul(n, 1e4)))
                probe = [h for h in _ray_hits(solid, start, _mul(n, -1), faces) if h[1] in region_faces]
            if probe:
                try:
                    holes.append(_island(faces, edges, find, fi, wire, side, skin, b_side, opposite or {}, t, solid, n))
                except Exception:
                    issues.append({'code': 'forming_feature_unresolved', 'face': fi,
                                   'message': 'Forming feature footprint could not be measured'})
                continue
            b_edges = sorted({ei for f in side for e in faces[f].Edges() for ei in [find(e)]
                              if ei is not None and any(g in b_side for g in edges[ei][1])})
            try:
                a_face = cq.Face.makeFromWires(wire)
                b_wire = cq.Wire.assembleEdges([edges[ei][0] for ei in b_edges])
                b_face = cq.Face.makeFromWires(b_wire)
                sew = BRepBuilderAPI_Sewing(1e-6)
                for f in side:
                    sew.Add(faces[f].wrapped)
                sew.Add(a_face.wrapped)
                sew.Add(b_face.wrapped)
                sew.Perform()
                shell = sew.SewedShape()
                cav = cq.Shape.cast(BRepBuilderAPI_MakeSolid(TopoDS.Shell_s(shell)).Shape())
                vol = abs(cav.Volume())
                if vol <= 0 or abs(_dot(_sub(b_face.Center().toTuple(), a_face.Center().toTuple()), n)) > t * 1.001:
                    raise ValueError
            except Exception:
                issues.append({'code': 'irregular_hole', 'face': fi, 'message': 'Tapered hole could not be closed into a cavity'})
                continue
            holes.append({'kind': 'hole', 'face': fi, 'a_loop': loop, 'b_loop': b_edges, 'side': sorted(side),
                          'cavity_mm3': vol, 'a_area': _area(a_face), 'b_area': _area(b_face)})
    return holes, issues


def recognize(solid, fixed_face=None, rips=(), thickness_tol=None, sharp=False, forming=False):
    """Recognise sheet topology.  Returns a dict used by :func:`develop`.

    ``sharp``: also join walls across concave sharp edges (inside R=0); the
    caller supplies the bend radius used to develop them.
    """
    faces, edges = _topology(solid)
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedMapOfShape
    from OCP.TopAbs import TopAbs_FACE
    fmap = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(solid.wrapped, TopAbs_FACE, fmap)
    f0 = _pick_fixed(faces, fixed_face)
    rips = {int(r) for r in rips}
    issues = []

    # thickness from the stationary face
    samples = _interior_samples(faces[f0])
    p, n = samples[0]
    hits = _ray_hits(solid, p, _mul(n, -1), faces, fmap)
    if not hits:
        raise SheetMetalError('Cannot measure thickness at stationary face', [{'code': 'thickness'}])
    t = hits[0][0]
    tol = thickness_tol if thickness_tol is not None else max(1e-4, 2e-3 * t)

    # face adjacency through tangent edges (and sharp joints when enabled)
    adj, tangent_edges, joints = {}, set(), {}
    for ei, (e, anc) in enumerate(edges):
        if len(anc) != 2 or anc[0] == anc[1]:
            continue
        a, b = anc
        if _tangent_across(e, faces[a], faces[b]):
            adj.setdefault(a, []).append((b, ei))
            adj.setdefault(b, []).append((a, ei))
            tangent_edges.add(ei)
        else:
            j = _sharp_joint(e, faces[a], faces[b])
            if j is not None:
                joints[ei] = j
                if sharp:
                    adj.setdefault(a, []).append((b, ei))
                    adj.setdefault(b, []).append((a, ei))
    switched = False
    if sharp and joints and not any(ei in joints for _, ei in adj.get(f0, [])):
        # stationary wall chosen on the outer side: develop from the inner
        # (mold-line) side of the same wall
        opp = hits[0][1]
        if any(ei in joints for _, ei in adj.get(opp, [])):
            f0, switched = opp, True
    # A-side skin by BFS from the stationary face (rips cut the graph)
    skin, order, parent = {f0}, [f0], {f0: None}
    queue = [f0]
    while queue:
        a = queue.pop(0)
        for b, ei in adj.get(a, []):
            if ei in rips or b in skin:
                continue
            if forming and _surface_kind(faces[b]) not in ('plane', 'cylinder', 'cone', 'ruled'):
                continue                      # tangent-blended forming feature: island
            skin.add(b)
            order.append(b)
            parent[b] = (a, ei)
            queue.append(b)

    kinds = {i: _surface_kind(faces[i]) for i in skin}
    bad = [i for i in skin if kinds[i] not in ('plane', 'cylinder', 'cone', 'ruled')]
    if bad:
        issues.append({'code': 'nondevelopable', 'faces': bad, 'kinds': sorted({kinds[i] for i in bad}),
                       'message': 'Skin contains surfaces other than planes, cylinders and cones (forming feature, lofted or doubly-curved); exact development is not qualified'})

    # thickness consistency + B-side faces
    b_side, measured, opposite = set(), [], {}
    for i in sorted(skin):
        for q, nq in _interior_samples(faces[i], 3):
            h = _ray_hits(solid, q, _mul(nq, -1), faces, fmap)
            if not h:
                issues.append({'code': 'thickness', 'face': i, 'message': 'Ray left the material without an opposite face'})
                continue
            measured.append(h[0][0])
            b_side.add(h[0][1])
            opposite.setdefault(i, set()).add(h[0][1])
            if abs(h[0][0] - t) > tol:
                issues.append({'code': 'variable_thickness', 'face': i, 'measured_mm': round(h[0][0], 6), 'expected_mm': round(t, 6)})
    overlap = b_side & skin
    if overlap:
        issues.append({'code': 'ambiguous_side', 'faces': sorted(overlap), 'message': 'A face is on both sides of the sheet'})

    # cylinder groups -> bends
    cyl = {i: _cyl(faces[i]) for i in skin if kinds[i] == 'cylinder'}
    cyl.update({i: _cone(faces[i]) for i in skin if kinds[i] == 'cone'})
    group = {}
    for i in cyl:
        group[i] = i

    def find(x):
        while group[x] != x:
            group[x] = group[group[x]]
            x = group[x]
        return x
    for i in cyl:
        for j, _ in adj.get(i, []):
            if j in cyl and kinds[i] == kinds[j] and (_same_cyl(cyl[i], cyl[j]) if kinds[i] == 'cylinder' else _same_cone(cyl[i], cyl[j])):
                group[find(i)] = find(j)
    # one physical bend line may be interrupted by a cut-out or relief: merge
    # coaxial, equal-radius cylinder faces bending the same way into one bend
    cl = [i for i in cyl if kinds[i] == 'cylinder']
    for x in range(len(cl)):
        for y in range(x + 1, len(cl)):
            i, j = cl[x], cl[y]
            if find(i) != find(j) and _same_cyl(cyl[i], cyl[j]) and \
                    _bend_radii(faces[i], cyl[i], t)[2] == _bend_radii(faces[j], cyl[j], t)[2]:
                group[find(i)] = find(j)
    groups = {}
    for i in order:
        if i in cyl:
            groups.setdefault(find(i), []).append(i)
        elif kinds.get(i) == 'ruled':
            groups[('ruled', i)] = [i]

    # mid-surface area / volume proof
    mid_area, b_expected = 0.0, 0.0
    for i in skin:
        f = faces[i]
        if kinds[i] == 'plane':
            mid_area += _area(f)
            b_expected += _area(f)
        elif kinds[i] == 'cylinder':
            ra, ri, concave = _bend_radii(faces[i], cyl[i], t)
            rb = ra + t if concave else ra - t
            mid_area += _area(f) * (ri + t / 2) / ra
            b_expected += _area(f) * rb / ra
            if ri <= tol:
                issues.append({'code': 'sharp_bend', 'face': i, 'message': 'Inside bend radius is zero or negative'})
        elif kinds[i] in ('cone', 'ruled'):
            # zero Gaussian curvature: offset area is linear in the offset,
            # so the mid surface is the mean of the two sheet sides.
            opp = opposite.get(i, set())
            if len(opp) != 1 or kinds.get(next(iter(opp))) is not None or _surface_kind(faces[next(iter(opp))]) != kinds[i]:
                issues.append({'code': 'cone_opposite', 'face': i, 'message': 'Conical bend has no single opposite conical face'})
                continue
            fb = faces[next(iter(opp))]
            mid_area += (_area(f) + _area(fb)) / 2
            b_expected += _area(fb)
    # tapered holes: exact cavity volume instead of a straight prism
    holes, hole_issues = _tapered_holes(faces, edges, skin, b_side, kinds, t, solid, opposite)
    issues += hole_issues
    hole_vol = sum(h['a_area'] * t - h['cavity_mm3'] for h in holes if h['kind'] == 'hole')
    hole_vol += sum(h['inside_mm3'] - t * (h['footprint_area'] - h['a_area']) for h in holes if h['kind'] == 'island')
    b_expected += sum(h['a_area'] - h['b_area'] for h in holes)
    islands = [h for h in holes if h['kind'] == 'island']
    if islands and not forming:
        issues.append({'code': 'forming_feature', 'faces': sorted({f for h in islands for f in h['side']}), 'count': len(islands),
                       'message': 'Forming features (dimple/emboss/louver) have no exact flat shape; set forming="footprint" '
                                  'to keep their footprint as flat material with a FORM layer tool mark'})
    # sharp joints: corner material beyond inside-mold-line area x t
    corner_vol, corner_b = 0.0, 0.0
    used_joints = {ei for i, pr in parent.items() if pr and pr[1] in joints for ei in [pr[1]]}
    for ei in sorted(used_joints):
        e = edges[ei][0]
        j = joints[ei]
        L = e.Length()
        a0, a1 = _edge_line(e)
        round_outer = False
        for k, f in enumerate(faces):
            if _surface_kind(f) == 'cylinder' and k not in skin:
                o, ax, r = _cyl(f)
                if (abs(r - t) <= tol and abs(abs(_dot(ax, j['dir'])) - 1) < 1e-7
                        and _norm(_reject(_sub(a0, o), ax)) < 1e-6 * max(1, r)):
                    round_outer = True
                    break
        th = j['theta']
        if round_outer:
            corner_vol += th / 2 * t * t * L
        else:
            corner_vol += math.tan(th / 2) * t * t * L
            corner_b += 2 * math.tan(th / 2) * t * L
        j['outer'] = 'round' if round_outer else 'sharp'
    b_expected += corner_b
    vol = solid.Volume()
    vol_expected = mid_area * t + corner_vol + hole_vol
    vol_err = abs(vol - vol_expected) / max(vol, 1e-12)
    b_area = sum(_area(faces[i]) for i in b_side)
    b_err = abs(b_area - b_expected) / max(b_expected, 1e-12)
    if vol_err > 2e-3:
        issues.append({'code': 'volume_mismatch', 'relative_error': round(vol_err, 6),
                       'message': 'Solid volume differs from thickness x recognised sheet area: unrecognised material (forming feature, sharp R=0 bend, variable thickness or detached region)'})
    if b_err > 5e-3:
        issues.append({'code': 'opposite_side_mismatch', 'relative_error': round(b_err, 6),
                       'message': 'Opposite sheet side does not mirror the recognised side'})
    seam = [ei for ei, j in joints.items() if sharp and ei not in used_joints
            and all(f in skin for f in edges[ei][1])]
    if seam:
        issues.append({'code': 'sharp_corner_seam', 'edges': sorted(seam),
                       'message': 'Sharp corners close a loop (box-style corner seams). Corner material ownership '
                                  '(butt/overlap/gap) is not yet supported for sharp corners; model the corners with relief or bends'})
    if joints and not sharp and any(x['code'] == 'volume_mismatch' for x in issues):
        issues.append({'code': 'sharp_corners', 'edges': sorted(joints),
                       'message': 'Sharp inside corners (R=0) found: set sharp_bend_radius to develop them as bends'})
    side = [i for i in range(len(faces)) if i not in skin and i not in b_side]
    return {'faces': faces, 'edges': edges, 'fixed': f0, 'thickness': t, 'skin': skin, 'order': order,
            'parent': parent, 'adjacency': adj, 'tangent_edges': tangent_edges, 'kinds': kinds, 'cylinders': cyl, 'groups': list(groups.values()),
            'b_side': b_side, 'side_faces': side, 'opposite': opposite,
            'joints': joints, 'used_joints': used_joints, 'holes': holes, 'switched_to_inner': switched, 'issues': issues, 'rips': rips,
            'checks': {'volume_mm3': vol, 'expected_volume_mm3': vol_expected, 'volume_relative_error': vol_err,
                       'opposite_area_relative_error': b_err,
                       'thickness_samples': len(measured),
                       'thickness_spread_mm': (max(measured) - min(measured)) if measured else None}}


def _same_cyl(a, b):
    (pa, da, ra), (pb, db, rb) = a, b
    if abs(abs(_dot(da, db)) - 1) > 1e-7 or abs(ra - rb) > 1e-6 * max(1, ra):
        return False
    return _norm(_reject(_sub(pb, pa), da)) < 1e-6 * max(1, ra)


def _same_cone(a, b):
    (pa, da, aa), (pb, db, ab) = a, b
    return _norm(_sub(pa, pb)) < 1e-6 * max(1, _norm(pa)) and _dot(da, db) > 1 - 1e-9 and abs(aa - ab) < 1e-9


def _bend_radii(face, cyl, t):
    """(R on this face, inside radius, face-is-concave)."""
    origin, axis, ra = cyl
    p, n = _interior_samples(face, 1)[0]
    radial = _reject(_sub(p, origin), axis)
    concave = _dot(n, radial) < 0    # normal points to axis: inside of bend
    return ra, (ra if concave else ra - t), concave


# --------------------------------------------------------------------------
# bend allowance rules
def bend_allowance(theta, r_inside, t, k):
    return abs(theta) * (r_inside + k * t)


def _table_k(table, r, t, angle_deg):
    """Look up a bend in a bend table.  Returns (k_factor, allowance) with at
    most one of them set, or (None, None) when the table has no answer.

    Row kinds (lengths in mm here; the caller converts from output units):
      {'thickness', 'radius', 'angle', 'allowance'}  exact bend allowance
      {'thickness', 'radius', 'angle', 'deduction'}  exact bend deduction,
            converted with BA = 2 (R + t) tan(theta/2) - BD  (theta < 180)
      {'thickness', 'radius', 'k_factor'}            K for that gauge/radius
      {'r_over_t', 'k_factor'}                       K interpolated by R/t
    Exact rows win over K rows; gauge-specific K wins over R/t interpolation.
    Rows for another thickness are ignored (R/t rows apply to all).
    """
    def near(a, b, rel=1e-4):
        return abs(float(a) - b) <= rel * max(1.0, abs(b))
    for row in table:
        if not ('thickness' in row and 'radius' in row and 'angle' in row):
            continue
        if not (near(row['radius'], r) and near(row['thickness'], t) and abs(float(row['angle']) - angle_deg) <= 0.05):
            continue
        if 'allowance' in row:
            return None, float(row['allowance'])
        if 'deduction' in row:
            th = math.radians(angle_deg)
            if th >= math.pi - 1e-9:
                raise SheetMetalError('Bend deduction is undefined at 180 degrees; give an allowance or K for hems')
            return None, 2 * (r + t) * math.tan(th / 2) - float(row['deduction'])
    for row in table:
        if 'k_factor' in row and 'thickness' in row and 'radius' in row and 'angle' not in row:
            if near(row['radius'], r) and near(row['thickness'], t):
                return float(row['k_factor']), None
    kr = sorted((float(row['r_over_t']), float(row['k_factor'])) for row in table if 'r_over_t' in row)
    if not kr:
        return None, None
    x = r / t
    if x <= kr[0][0]:
        return kr[0][1], None
    if x >= kr[-1][0]:
        return kr[-1][1], None
    for (x0, k0), (x1, k1) in zip(kr, kr[1:]):
        if x0 <= x <= x1:
            return k0 + (k1 - k0) * (x - x0) / (x1 - x0), None
    return None, None


_TABLE_ALIASES = {
    'thickness': ('thickness', 't', 'gauge thickness', 'material thickness', 'thk'),
    'radius': ('radius', 'r', 'inside radius', 'bend radius', 'ir'),
    'angle': ('angle', 'bend angle', 'a', 'deg', 'angle (deg)'),
    'allowance': ('allowance', 'ba', 'bend allowance'),
    'deduction': ('deduction', 'bd', 'bend deduction'),
    'k_factor': ('k', 'k_factor', 'k-factor', 'k factor', 'kfactor'),
    'r_over_t': ('r/t', 'r_over_t', 'r over t'),
}


def parse_bend_table(text):
    """Bend table rows from CSV (comma, semicolon or tab separated).

    Headers are matched case-insensitively against common names (Thickness,
    Radius, Angle, BA / Bend Allowance, BD / Bend Deduction, K / K-Factor,
    R/T).  Blank cells are skipped; every row must be a valid kind.
    """
    import csv
    import io
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise SheetMetalError('Bend table needs a header row and at least one data row')
    header = []
    for h in rows[0]:
        key = h.strip().lower().replace('\ufeff', '')
        key = next((k for k, names in _TABLE_ALIASES.items() if key in names), None)
        header.append(key)
    if not any(header):
        raise SheetMetalError('Bend table header not recognised (use Thickness, Radius, Angle, BA/BD/K or R/T)')
    out = []
    for n, r in enumerate(rows[1:], start=2):
        row = {}
        for key, cell in zip(header, r):
            if key and cell.strip():
                try:
                    row[key] = float(cell.strip())
                except ValueError as exc:
                    raise SheetMetalError(f'Bend table row {n}: "{cell}" is not a number') from exc
        ok = (('allowance' in row or 'deduction' in row) and {'thickness', 'radius', 'angle'} <= set(row)) \
            or ('k_factor' in row and ({'thickness', 'radius'} <= set(row) or 'r_over_t' in row))
        if not ok:
            raise SheetMetalError(f'Bend table row {n} is incomplete')
        if 'k_factor' in row and not 0 <= row['k_factor'] <= 1:
            raise SheetMetalError(f'Bend table row {n}: K must be 0-1')
        if 'k_factor' in row and 'angle' in row and 'allowance' not in row and 'deduction' not in row:
            row.pop('angle')
        out.append(row)
    return out


# --------------------------------------------------------------------------
# development
class _Plane:
    def __init__(self, origin, e1, e2, o2, d1, d2):
        self.o, self.e1, self.e2, self.o2, self.d1, self.d2 = origin, e1, e2, o2, d1, d2

    def __call__(self, p):
        r = _sub(p, self.o)
        a, b = _dot(r, self.e1), _dot(r, self.e2)
        return (self.o2[0] + self.d1[0] * a + self.d2[0] * b, self.o2[1] + self.d1[1] * a + self.d2[1] * b)


class _Bend:
    def __init__(self, axis_pt, axis, e1, e2, q, q2, a2, u2, rn):
        self.c, self.a, self.e1, self.e2, self.q, self.q2, self.a2, self.u2, self.rn = axis_pt, axis, e1, e2, q, q2, a2, u2, rn

    def phi(self, p):
        r = _reject(_sub(p, self.c), self.a)
        ang = math.atan2(_dot(r, self.e2), _dot(r, self.e1))
        if ang < -1e-6:
            ang += 2 * math.pi
        return max(ang, 0.0)

    def __call__(self, p):
        z = _dot(_sub(p, self.q), self.a)
        s = self.phi(p) * self.rn
        return (self.q2[0] + self.a2[0] * z + self.u2[0] * s, self.q2[1] + self.a2[1] * z + self.u2[1] * s)

    def tangent(self, phi):
        return _add(_mul(self.e1, -math.sin(phi)), _mul(self.e2, math.cos(phi)))


class _Cone:
    """Exact development of a conical bend onto its neutral cone.

    Offsetting a cone of half-angle alpha by d (away from the axis) gives a
    cone with the same axis and angle whose apex moves by d/sin(alpha), so a
    point at slant distance rho on the formed sheet side maps to slant
    rho + d*cot(alpha) on the neutral cone.  Angular position psi around the
    axis develops to psi*sin(alpha).  The sector is anchored so the entry
    ruling coincides with the planar wall's image (normal offsets vanish in
    the flat), which keeps the walls rigid and the pattern continuous.
    """

    def __init__(self, apex, a, alpha, e1, e2, delta):
        self.apex, self.a, self.alpha, self.e1, self.e2, self.delta = apex, a, alpha, e1, e2, delta
        self.apex2 = self.dir2 = self.u2 = None

    def phi(self, p):
        r = _reject(_sub(p, self.apex), self.a)
        if _norm(r) < 1e-12:
            return 0.0
        ang = math.atan2(_dot(r, self.e2), _dot(r, self.e1))
        if ang < -1e-6:
            ang += 2 * math.pi
        return max(ang, 0.0)

    def rho(self, p):
        return _norm(_sub(p, self.apex)) + self.delta

    def frame(self, phi):
        b = phi * math.sin(self.alpha)
        c, s = math.cos(b), math.sin(b)
        return ((c * self.dir2[0] + s * self.u2[0], c * self.dir2[1] + s * self.u2[1]),
                (-s * self.dir2[0] + c * self.u2[0], -s * self.dir2[1] + c * self.u2[1]))

    def __call__(self, p):
        d, _ = self.frame(self.phi(p))
        r = self.rho(p)
        return (self.apex2[0] + d[0] * r, self.apex2[1] + d[1] * r)

    def tangent(self, phi):
        return _add(_mul(self.e1, -math.sin(phi)), _mul(self.e2, math.cos(phi)))

    def ruling(self, phi):
        radial = _add(_mul(self.e1, math.cos(phi)), _mul(self.e2, math.sin(phi)))
        return _unit(_add(_mul(self.a, math.cos(self.alpha)), _mul(radial, math.sin(self.alpha))))


def _develop_cone(rec, i, gi, edge, q, pm, bid, k_factor, overrides, t):
    faces = rec['faces']
    apex, a, alpha = rec['cylinders'][i]
    g_faces = rec['groups'][gi]
    r0 = _reject(_sub(q, apex), a)
    if _norm(r0) < 1e-9:
        raise SheetMetalError('Conical bend entry passes through the apex', [{'code': 'cone_apex', 'face': i}])
    e1 = _unit(r0)
    e2 = _unit(_cross(a, e1))
    if _enter_sign(faces[i], edge, a, e1, apex) < 0:
        e2 = _mul(e2, -1)
    p, n = _interior_samples(faces[i], 1)[0]
    radial = _reject(_sub(p, apex), a)
    concave = _dot(n, radial) < 0          # material lies away from the axis
    ov = overrides.get(str(bid), overrides.get(bid, {})) or {}
    if 'allowance' in ov:
        raise SheetMetalError(f'Bend {bid} is conical: use a K-factor override, not a fixed allowance')
    kk = float(ov.get('k_factor', k_factor))
    if not 0 <= kk <= 1:
        raise SheetMetalError(f'Bend {bid}: K factor must be 0-1')
    d_out = kk * t if concave else -(1 - kk) * t   # neutral offset, + away from axis
    cm = _Cone(apex, a, alpha, e1, e2, d_out / math.tan(alpha))
    cm.frac = abs(d_out) / t
    g0 = cm.ruling(0.0)
    lin = _lin2(pm)
    cm.dir2 = lin(g0)
    cm.u2 = lin(cm.tangent(0.0))
    rq = cm.rho(q)
    q2 = pm(q)
    cm.apex2 = (q2[0] - cm.dir2[0] * rq, q2[1] - cm.dir2[1] * rq)
    verts = [_v(v.toTuple()) for f in g_faces for v in faces[f].Vertices()]
    psi = max(cm.phi(v) for v in verts)
    rhos = [cm.rho(v) for v in verts]
    r_lo, r_hi = min(rhos), max(rhos)
    # dihedral: rotation of the sheet normal across the bend
    def nrm(phi):
        radial = _add(_mul(e1, math.cos(phi)), _mul(e2, math.sin(phi)))
        return _add(_mul(radial, math.cos(alpha)), _mul(a, -math.sin(alpha)))
    bend_angle = math.degrees(math.acos(max(-1, min(1, _dot(nrm(0), nrm(psi))))))
    beta = psi * math.sin(alpha)

    def ray(phi, r):
        d, _ = cm.frame(phi)
        return (cm.apex2[0] + d[0] * r, cm.apex2[1] + d[1] * r)
    rho_a_mid = (r_lo + r_hi) / 2 - cm.delta
    inside_mid = (rho_a_mid * math.sin(alpha) / math.cos(alpha)) - (0 if concave else t)
    info = {
        'id': bid, 'type': 'cone', 'faces': sorted(g_faces), 'angle_deg': bend_angle,
        'cone_half_angle_deg': math.degrees(alpha), 'cone_sweep_deg': math.degrees(psi),
        'flat_angle_deg': math.degrees(beta),
        'inside_radius_mm': inside_mid,     # normal-curvature radius at mid ruling
        'k_factor': kk, 'allowance_mm': ((r_lo + r_hi) / 2) * beta, 'allowance_source': 'override' if 'k_factor' in ov else 'global',
        'bend_deduction_mm': None, 'direction': 'UP' if concave else 'DOWN',
        'axis': list(a), 'axis_point': list(apex), 'length_mm': r_hi - r_lo,
        'tangent_start': [ray(0, r_lo), ray(0, r_hi)], 'tangent_end': [ray(psi, r_lo), ray(psi, r_hi)],
        'centerline': [ray(psi / 2, r_lo), ray(psi / 2, r_hi)],
        'signature': {'apex': [round(x, 6) for x in apex], 'half_angle': round(math.degrees(alpha), 6), 'sweep': round(math.degrees(psi), 4)},
    }
    return cm, info


class _Ruled:
    """Strip-wise isometric unrolling of a developable ruled bend.

    The face is sampled across its rulings finely enough that each strip
    turns by at most ~0.1 degree; each strip's neutral-surface quad (offset
    from the formed side by K*t towards the inside of the local curvature)
    is unfolded as two triangles with exact 3D edge lengths.  Points map by
    their surface parameters, bilinearly inside a strip.  The result is an
    approximation whose quality is measured (max strain), never assumed.
    """

    def __init__(self, face, sdir, svals, rmin, rmax, Q0, Q1):
        self.face, self.sdir, self.s, self.rmin, self.rmax, self.Q0, self.Q1 = face, sdir, svals, rmin, rmax, Q0, Q1
        self.inc = svals[-1] > svals[0]

    def _sr(self, p):
        u, v = _uv(self.face, p)
        return (u, v) if self.sdir == 'u' else (v, u)

    def _locate(self, sv):
        import bisect
        keys = self.s if self.inc else self.s[::-1]
        k = bisect.bisect_left(keys, sv)
        k = min(max(k, 1), len(keys) - 1)
        if not self.inc:
            k = len(keys) - k
            i = k - 1
        else:
            i = k - 1
        i = min(max(i, 0), len(self.s) - 2)
        lam = (sv - self.s[i]) / (self.s[i + 1] - self.s[i])
        return i, min(max(lam, -0.01), 1.01)

    def __call__(self, p):
        sv, rv = self._sr(p)
        i, lam = self._locate(sv)
        mu = (rv - self.rmin) / (self.rmax - self.rmin)
        a = (self.Q0[i][0] + (self.Q0[i + 1][0] - self.Q0[i][0]) * lam, self.Q0[i][1] + (self.Q0[i + 1][1] - self.Q0[i][1]) * lam)
        b = (self.Q1[i][0] + (self.Q1[i + 1][0] - self.Q1[i][0]) * lam, self.Q1[i][1] + (self.Q1[i + 1][1] - self.Q1[i][1]) * lam)
        return (a[0] + (b[0] - a[0]) * mu, a[1] + (b[1] - a[1]) * mu)

    def forward_at(self, q2):
        """2D direction of increasing development near image point q2."""
        def dist(i):
            return min(math.dist(q2, self.Q0[i]), math.dist(q2, self.Q1[i]))
        i = 0 if dist(0) < dist(len(self.s) - 1) else len(self.s) - 2
        if i == 0:
            return (self.Q0[1][0] - self.Q0[0][0], self.Q0[1][1] - self.Q0[0][1])
        return (self.Q0[-1][0] - self.Q0[-2][0], self.Q0[-1][1] - self.Q0[-2][1])


def _develop_ruled(rec, i, edge, pm, bid, k_factor, overrides, t):
    from OCP.gp import gp_Pnt
    face = rec['faces'][i]
    rdir = _ruled(face)                     # parameter along rulings
    sdir = 'u' if rdir == 'v' else 'v'      # parameter across rulings
    u0, u1, v0, v1 = face._uvBounds()
    s0, s1, r0, r1 = (u0, u1, v0, v1) if sdir == 'u' else (v0, v1, u0, u1)
    ov = overrides.get(str(bid), overrides.get(bid, {})) or {}
    if 'allowance' in ov:
        raise SheetMetalError(f'Bend {bid} is a developable surface: use a K-factor override, not a fixed allowance')
    kk = float(ov.get('k_factor', k_factor))
    if not 0 <= kk <= 1:
        raise SheetMetalError(f'Bend {bid}: K factor must be 0-1')

    def S(sv, rv):
        return _value(face, sv, rv) if sdir == 'u' else _value(face, rv, sv)

    def N(sv, rv):
        uv = (sv, rv) if sdir == 'u' else (rv, sv)
        return _point_normal(face, *uv)[1]
    # entry end
    qm = _v(edge.positionAt(0.5).toTuple())
    um, vm = _uv(face, qm)
    se = um if sdir == 'u' else vm
    forward = 1 if abs(se - s0) <= abs(se - s1) else -1
    start, end = (s0, s1) if forward > 0 else (s1, s0)
    # sample density from the total normal turning
    pre = [start + (end - start) * k / 64 for k in range(65)]
    rm = (r0 + r1) / 2
    turn = sum(math.acos(max(-1, min(1, _dot(N(pre[k], rm), N(pre[k + 1], rm))))) for k in range(64))
    n_strips = int(min(4000, max(32, math.ceil(math.degrees(turn) / 0.1))))
    svals = [start + (end - start) * k / n_strips for k in range(n_strips + 1)]

    def neutral(sv, rv, f):
        return _sub(S(sv, rv), _mul(N(sv, rv), f * t))

    # local side of the inside of the bend: B wider than A -> A concave
    fs, conc = [], []
    for k in range(n_strips):
        a0, a1 = S(svals[k], rm), S(svals[k + 1], rm)
        b0 = _sub(a0, _mul(N(svals[k], rm), t))
        b1 = _sub(a1, _mul(N(svals[k + 1], rm), t))
        concave = math.dist(b0, b1) > math.dist(a0, a1)
        fs.append(kk if concave else 1 - kk)
        conc.append(concave)
    fpt = [fs[0]] + [(fs[k - 1] + fs[k]) / 2 for k in range(1, n_strips)] + [fs[-1]]
    P0 = [neutral(svals[k], r0, fpt[k]) for k in range(n_strips + 1)]
    P1 = [neutral(svals[k], r1, fpt[k]) for k in range(n_strips + 1)]
    Q0, Q1 = [pm(P0[0])], [pm(P1[0])]
    # forward direction in 2D from the parent wall
    into = _sub(S(svals[1], rm), S(svals[0], rm))
    rd = _unit(_sub(P1[0], P0[0]))
    into = _reject(into, rd)
    lin = _lin2(pm)
    f2 = lin(into)

    def place(A, B, dA, dB, side):
        L = math.dist(A, B)
        x = (dA * dA - dB * dB + L * L) / (2 * L)
        h2 = dA * dA - x * x
        h = math.sqrt(max(h2, 0.0))
        ex = ((B[0] - A[0]) / L, (B[1] - A[1]) / L)
        ey = (-ex[1], ex[0])
        if ey[0] * side[0] + ey[1] * side[1] < 0:
            ey = (-ey[0], -ey[1])
        return (A[0] + ex[0] * x + ey[0] * h, A[1] + ex[1] * x + ey[1] * h)
    strain = 0.0
    for k in range(n_strips):
        side = f2 if k == 0 else (Q0[k][0] - Q0[k - 1][0], Q0[k][1] - Q0[k - 1][1])
        c = place(Q0[k], Q1[k], math.dist(P0[k], P0[k + 1]), math.dist(P1[k], P0[k + 1]), side)
        d = place(c, Q1[k], math.dist(P0[k + 1], P1[k + 1]), math.dist(P1[k], P1[k + 1]), _away(c, Q1[k], Q0[k]))
        diag3 = math.dist(P0[k], P1[k + 1])
        strain = max(strain, abs(math.dist(Q0[k], d) - diag3) / max(diag3, 1e-12))
        Q0.append(c)
        Q1.append(d)
    rmap = _Ruled(face, sdir, svals, r0, r1, Q0, Q1)
    rmap.frac = sum(fs) / len(fs)
    if strain > 1e-3:
        raise SheetMetalError(f'Surface of bend {bid} is not developable within 0.1 % (strain {strain:.2e})',
                              [{'code': 'nondevelopable', 'face': i, 'strain': strain}])
    nturn = math.degrees(turn)
    concave_mid = conc[len(conc) // 2]
    # tightest inside radius of curvature across the rulings
    from OCP.GeomLProp import GeomLProp_SLProps
    from OCP.BRep import BRep_Tool
    surf = BRep_Tool.Surface_s(face.wrapped)
    kmax = 0.0
    for k in range(0, n_strips + 1, max(1, n_strips // 64)):
        uv = (svals[k], rm) if sdir == 'u' else (rm, svals[k])
        pr = GeomLProp_SLProps(surf, uv[0], uv[1], 2, 1e-9)
        if pr.IsCurvatureDefined():
            kmax = max(kmax, abs(pr.MaxCurvature()), abs(pr.MinCurvature()))
    r_in = (1 / kmax - (0 if concave_mid else t)) if kmax > 0 else float('inf')
    w_dev = (sum(math.dist(Q0[k], Q0[k + 1]) for k in range(n_strips)) + sum(math.dist(Q1[k], Q1[k + 1]) for k in range(n_strips))) / 2
    mid = n_strips // 2
    return rmap, {
        'id': bid, 'type': 'ruled', 'approximate': True, 'max_strain': strain, 'strips': n_strips,
        'faces': [i], 'angle_deg': nturn, 'inside_radius_mm': r_in, 'min_inside_radius_note': 'minimum over the bend', 'k_factor': kk,
        'allowance_mm': w_dev, 'allowance_source': 'override' if 'k_factor' in ov else 'global',
        'bend_deduction_mm': None, 'direction': 'UP' if concave_mid else 'DOWN',
        'axis': list(rd), 'axis_point': list(P0[0]), 'length_mm': math.dist(P0[mid], P1[mid]),
        'tangent_start': [Q0[0], Q1[0]], 'tangent_end': [Q0[-1], Q1[-1]], 'centerline': [Q0[mid], Q1[mid]],
        'signature': {'face_area': round(_area(face), 6), 'turn': round(nturn, 4)},
    }


def _away(c, q1, q0):
    """Side for the second triangle: away from the previous ruling's first point."""
    return (c[0] - q0[0], c[1] - q0[1])


def _lin2(m, at=None):
    """Linear part of a 2D development map for tangent directions.

    For a plane this is exact for every in-plane vector.  For a bend it is
    the map of the tangent plane at point ``at`` (used to continue the
    development across a tangent bend-to-bend transition).
    """
    if isinstance(m, _Plane):
        return lambda v: (m.d1[0] * _dot(v, m.e1) + m.d2[0] * _dot(v, m.e2), m.d1[1] * _dot(v, m.e1) + m.d2[1] * _dot(v, m.e2))
    if isinstance(m, _Cone):
        ph = m.phi(at)
        g, w = m.ruling(ph), m.tangent(ph)
        d2, u2 = m.frame(ph)
        return lambda v: (d2[0] * _dot(v, g) + u2[0] * _dot(v, w), d2[1] * _dot(v, g) + u2[1] * _dot(v, w))
    tan = m.tangent(m.phi(at))
    return lambda v: (m.a2[0] * _dot(v, m.a) + m.u2[0] * _dot(v, tan), m.a2[1] * _dot(v, m.a) + m.u2[1] * _dot(v, tan))


def _edge_line(edge):
    a = _v(edge.startPoint().toTuple())
    b = _v(edge.endPoint().toTuple())
    if _norm(_sub(b, a)) < 1e-9:
        a = _v(edge.positionAt(0.0).toTuple())
        b = _v(edge.positionAt(0.5).toTuple())
    return a, b


def develop(rec, k_factor=0.5, bend_table=None, overrides=None, sharp_radius=None):
    """Develop recognised geometry.  Raises SheetMetalError on any issue."""
    if rec['issues']:
        raise SheetMetalError('Formed part is not a qualified constant-thickness sheet: '
                              + '; '.join(sorted({i['code'] for i in rec['issues']})), rec['issues'])
    k_factor = float(k_factor)
    if not 0 <= k_factor <= 1:
        raise SheetMetalError('K factor must be 0-1')
    faces, edges, t = rec['faces'], rec['edges'], rec['thickness']
    overrides = overrides or {}
    bend_table = bend_table or []
    maps, bends = {}, []
    face_group = {i: gi for gi, g in enumerate(rec['groups']) for i in g}

    # stationary plane: right-handed frame with A-normal = +Z of the flat
    f0 = rec['fixed']
    pf, nf = _interior_samples(faces[f0], 1)[0]
    pl = _analytic(faces[f0])[1]
    e1 = _unit(_v(pl.XAxis().Direction().XYZ().Coord()))
    e2 = _cross(nf, e1)
    maps[f0] = _Plane(pf, e1, e2, (0.0, 0.0), (1.0, 0.0), (0.0, 1.0))

    group_map = {}
    for i in rec['order'][1:]:
        a, ei = rec['parent'][i]
        edge = edges[ei][0]
        q, q_end = _edge_line(edge)
        pm = maps[a]
        if ei in rec.get('joints', {}):
            info = _develop_joint(rec, a, i, ei, pm, maps, len(bends), k_factor, bend_table, overrides, sharp_radius, t)
            bends.append(info)
            continue
        if rec['kinds'][i] == 'plane' and rec['kinds'][a] == 'plane':
            maps[i] = pm                      # coplanar split of one wall
            continue
        if rec['kinds'][i] == 'ruled':
            if rec['kinds'][a] != 'plane':
                raise SheetMetalError('A developable (ruled) bend must start from a planar wall', [{'code': 'ruled_entry', 'faces': [a, i]}])
            gi = face_group[i]
            rm, info = _develop_ruled(rec, i, edge, pm, len(bends), k_factor, overrides, t)
            maps[i] = rm
            group_map[gi] = rm
            bends.append(info)
            continue
        if rec['kinds'][i] == 'cone':
            gi = face_group[i]
            if gi in group_map:
                maps[i] = group_map[gi]
                continue
            if rec['kinds'][a] != 'plane':
                raise SheetMetalError('Conical bend must start from a planar wall', [{'code': 'cone_entry', 'faces': [a, i]}])
            bm, info = _develop_cone(rec, i, gi, edge, q, pm, len(bends), k_factor, overrides, t)
            group_map[gi] = bm
            for f in rec['groups'][gi]:
                maps[f] = bm
            bends.append(info)
            continue
        if rec['kinds'][i] == 'cylinder':
            gi = face_group[i]
            if gi in group_map:               # split cylinder of an existing bend
                maps[i] = group_map[gi]
                continue
            if rec['kinds'][a] == 'cone' or (rec['kinds'][a] != 'plane' and abs(abs(_dot(rec['cylinders'][i][1], pm.a)) - 1) > 1e-7):
                raise SheetMetalError('Tangent bends with non-parallel axes (twisted transition) are not developable here',
                                      [{'code': 'bend_to_bend', 'faces': [a, i]}])
            origin, axis, ra = rec['cylinders'][i]
            ra, ri, concave = _bend_radii(faces[i], rec['cylinders'][i], t)
            r0 = _unit(_reject(_sub(q, origin), axis))
            tdir = _unit(_cross(axis, r0))
            g_faces = rec['groups'][gi]
            if _enter_sign(faces[i], edge, axis, r0, origin) < 0:
                tdir = _mul(tdir, -1)
            lin = _lin2(pm, q)
            a2 = lin(axis)
            u2 = lin(tdir)
            # numerical guard: u2 must be a unit vector perpendicular to a2
            if abs(_norm((*a2, 0)) - 1) > 1e-6 or abs(a2[0] * u2[0] + a2[1] * u2[1]) > 1e-6:
                raise SheetMetalError('Tangent line is not aligned with the bend axis', [{'code': 'bend_frame'}])
            bid = len(bends)
            ov = overrides.get(str(bid), overrides.get(bid, {})) or {}
            kk = float(ov.get('k_factor', k_factor))
            ba_fixed = ov.get('allowance')
            bm = _Bend(origin, axis, r0, tdir, q, pm(q), a2, u2, 1.0)
            theta = max(bm.phi(_v(v.toTuple())) for f in g_faces for v in faces[f].Vertices())
            angle_deg = math.degrees(theta)
            source = 'override' if ('k_factor' in ov or ba_fixed is not None) else 'global'
            if ba_fixed is None and 'k_factor' not in ov and bend_table:
                tk, tba = _table_k(bend_table, ri, t, angle_deg)
                if tba is not None:
                    ba_fixed, source = tba, 'table'
                elif tk is not None:
                    kk, source = tk, 'table'
            if not 0 <= kk <= 1:
                raise SheetMetalError(f'Bend {bid}: K factor must be 0-1')
            ba = float(ba_fixed) if ba_fixed is not None else bend_allowance(theta, ri, t, kk)
            if ba <= 0 or theta <= 0:
                raise SheetMetalError(f'Bend {bid}: invalid allowance', [{'code': 'allowance', 'bend': bid}])
            bm.rn = ba / theta                # developed width scales the arc
            bm.ra = ra
            group_map[gi] = bm
            for f in g_faces:
                maps[f] = bm
            zs = [_dot(_sub(_v(v.toTuple()), q), axis) for f in g_faces for v in faces[f].Vertices()]
            z0, z1 = min(zs), max(zs)
            spans = sorted((min(zz), max(zz)) for f in g_faces
                           for zz in [[_dot(_sub(_v(v.toTuple()), q), axis) for v in faces[f].Vertices()]])
            merged = []
            for lo_, hi_ in spans:
                if merged and lo_ <= merged[-1][1] + 1e-9:
                    merged[-1][1] = max(merged[-1][1], hi_)
                else:
                    merged.append([lo_, hi_])
            outside_setback = (ri + t) * math.tan(theta / 2) if theta < math.pi - 1e-9 else None
            bends.append({
                'id': bid, 'faces': sorted(g_faces), 'angle_deg': angle_deg, 'inside_radius_mm': ri,
                'k_factor': None if source == 'table' and ba_fixed is not None else kk,
                'allowance_mm': ba, 'allowance_source': source,
                'bend_deduction_mm': (2 * outside_setback - ba) if outside_setback is not None else None,
                'direction': 'UP' if concave else 'DOWN',
                'axis': list(axis), 'axis_point': list(origin), 'length_mm': z1 - z0,
                'tangent_start': [_p2(bm.q2, a2, z0), _p2(bm.q2, a2, z1)],
                'tangent_end': [_p2(_p2(bm.q2, u2, ba), a2, z0), _p2(_p2(bm.q2, u2, ba), a2, z1)],
                'centerline': [_p2(_p2(bm.q2, u2, ba / 2), a2, z0), _p2(_p2(bm.q2, u2, ba / 2), a2, z1)],
                'segments': [[_p2(_p2(bm.q2, u2, ba / 2), a2, lo_), _p2(_p2(bm.q2, u2, ba / 2), a2, hi_)] for lo_, hi_ in merged],
                'length_formed_mm': sum(hi_ - lo_ for lo_, hi_ in merged),
                'signature': {'axis': [round(x, 6) for x in axis], 'radius': round(ri, 6), 'angle': round(angle_deg, 4)},
            })
            continue
        # plane after a bend
        bm = pm
        if isinstance(bm, _Ruled):
            a3, b3 = _edge_line(edge)
            ia, ib = bm(a3), bm(b3)
            d3 = _unit(_sub(b3, a3))
            n_i = _interior_samples(faces[i], 1)[0][1]
            _, w = _into_face(faces[i], edge, n_i)
            if w is None:
                raise SheetMetalError('Cannot orient wall after developable bend', [{'code': 'ruled_exit', 'face': i}])
            L2 = math.dist(ia, ib)
            d2 = ((ib[0] - ia[0]) / L2, (ib[1] - ia[1]) / L2)
            u2 = (-d2[1], d2[0])
            fwd = bm.forward_at(ia)
            if u2[0] * fwd[0] + u2[1] * fwd[1] < 0:
                u2 = (-u2[0], -u2[1])
            # rigid map: the wall continues forward from the last ruling
            maps[i] = _Plane(a3, d3, w, ia, d2, u2)
            continue
        if isinstance(bm, _Cone):
            phi_e = bm.phi(q)
            g = bm.ruling(phi_e)
            w = bm.tangent(phi_e)
            d2, u2 = bm.frame(phi_e)
            maps[i] = _Plane(q, g, w, bm(q), d2, u2)
            continue
        phi_e = bm.phi(q)
        w = bm.tangent(phi_e)
        n_i = _interior_samples(faces[i], 1)[0][1]
        e2i = _cross(n_i, bm.a)
        # align plane frame (axis, w) with flat (a2, u2); w lies in plane i
        if abs(_dot(w, n_i)) > 1e-5:
            raise SheetMetalError('Wall is not tangent to its bend', [{'code': 'tangency', 'face': i}])
        maps[i] = _Plane(q, bm.a, w, bm(q), bm.a2, bm.u2)

    tree = {pr[1] for pr in rec['parent'].values() if pr}
    for ei, j in rec.get('joints', {}).items():
        anc = edges[ei][1]
        if ei in tree or ei in rec['rips'] or not (anc[0] in rec['skin'] and anc[1] in rec['skin']):
            continue
        if sharp_radius is not None:
            raise SheetMetalError('Sharp corners close a loop (e.g. box corners); select rip edges at the corner seams',
                                  [{'code': 'closed_loop', 'edge': ei, 'faces': list(anc)}])
    # consistency on every skin-internal edge (detects closed loops)
    for ei in sorted(rec['tangent_edges'] - rec['rips']):
        edge, anc = edges[ei]
        if not (anc[0] in rec['skin'] and anc[1] in rec['skin']):
            continue
        for s in (0.0, 0.5, 1.0):
            p = _v(edge.positionAt(s).toTuple())
            pa, pb = maps[anc[0]](p), maps[anc[1]](p)
            if math.hypot(pa[0] - pb[0], pa[1] - pb[1]) > 1e-5 * max(1, t) + 1e-6:
                raise SheetMetalError('Closed loop of bends cannot unfold without a rip/seam; select a rip edge',
                                      [{'code': 'closed_loop', 'edge': ei, 'faces': list(anc)}])
    return maps, bends


def _rotate(p, origin, axis, ang):
    """Rotate point p about the line (origin, unit axis) by ang (Rodrigues)."""
    v = _sub(p, origin)
    c, sn = math.cos(ang), math.sin(ang)
    r = _add(_add(_mul(v, c), _mul(_cross(axis, v), sn)), _mul(axis, _dot(axis, v) * (1 - c)))
    return _add(origin, r)


def _inside_face(face, p):
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.TopAbs import TopAbs_IN
    from OCP.gp import gp_Pnt2d
    u, v = _uv(face, p)
    return BRepClass_FaceClassifier(face.wrapped, gp_Pnt2d(u, v), 1e-9).State() == TopAbs_IN


def _develop_joint(rec, a, i, ei, pm, maps, bid, k_factor, bend_table, overrides, sharp_radius, t):
    """Sharp (inside R=0) corner developed as a bend of the given radius.

    Walls are measured to the inside mold line (their real faces), so the
    strip inserted between them is BA - 2*R*tan(theta/2) (= -bend deduction
    + 2*(R+t)tan - ... i.e. inside-dimension convention).  A negative strip
    would need wall trimming and is refused.
    """
    if sharp_radius is None:
        raise SheetMetalError('Sharp corner reached without a bend radius', [{'code': 'sharp_corners'}])
    faces, edges = rec['faces'], rec['edges']
    edge = edges[ei][0]
    j = rec['joints'][ei]
    theta = j['theta']
    R = float(sharp_radius)
    ov = overrides.get(str(bid), overrides.get(bid, {})) or {}
    kk = float(ov.get('k_factor', k_factor))
    ba_fixed = ov.get('allowance')
    source = 'override' if ('k_factor' in ov or ba_fixed is not None) else 'global'
    if ba_fixed is None and 'k_factor' not in ov and bend_table:
        tk, tba = _table_k(bend_table, R, t, math.degrees(theta)) if R > 0 else _table_k([r for r in bend_table if 'allowance' in r or 'deduction' in r], R, t, math.degrees(theta))
        if tba is not None:
            ba_fixed, source = tba, 'table'
        elif tk is not None:
            kk, source = tk, 'table'
    if not 0 <= kk <= 1:
        raise SheetMetalError(f'Bend {bid}: K factor must be 0-1')
    ba = float(ba_fixed) if ba_fixed is not None else bend_allowance(theta, R, t, kk)
    sb = R * math.tan(theta / 2)
    strip = ba - 2 * sb
    if strip < -1e-9:
        raise SheetMetalError(f'Bend radius {R:g} mm is too large for the sharp corner at bend {bid} '
                              f'(flat strip {strip:.4g} mm < 0); use a smaller radius',
                              [{'code': 'sharp_radius', 'bend': bid, 'max_strip_mm': strip}])
    fa, fb = faces[a], faces[i]
    q, q1 = _edge_line(edge)
    d = _unit(_sub(q1, q))
    wa = j['into'][id(fa)]
    wb = j['into'][id(fb)]
    lin = _lin2(pm, q)
    a2 = lin(d)
    u2 = lin(_mul(wa, -1))                    # out of the parent wall, across the corner
    q2 = pm(q)
    base = (q2[0] + u2[0] * strip, q2[1] + u2[1] * strip)
    maps[i] = _Plane(q, d, wb, base, a2, u2)
    j['strip'] = strip
    j['u2'] = u2
    j['parent'] = a
    L = _dot(_sub(q1, q), d)
    def seg(off):
        return [_p2(_p2(q2, u2, off), a2, 0.0), _p2(_p2(q2, u2, off), a2, L)]
    return {
        'id': bid, 'type': 'sharp', 'faces': [a, i], 'angle_deg': math.degrees(theta), 'inside_radius_mm': R,
        'k_factor': None if source == 'table' and ba_fixed is not None else kk,
        'allowance_mm': ba, 'allowance_source': source,
        'bend_deduction_mm': (2 * (R + t) * math.tan(theta / 2) - ba) if theta < math.pi - 1e-9 else None,
        'direction': 'UP', 'outer_corner': j.get('outer'),
        'axis': list(d), 'axis_point': list(q), 'length_mm': L,
        'tangent_start': seg(-sb), 'tangent_end': seg(-sb + ba), 'centerline': seg(-sb + ba / 2),
        'signature': {'axis': [round(x, 6) for x in d], 'radius': round(R, 6), 'angle': round(math.degrees(theta), 4), 'sharp': True},
    }


def _enter_sign(face, edge, axis, r0, origin=None):
    """+1 when the bend face continues along +cross(axis, r0) from edge.

    Independent of the surface parametrisation (works for B-spline-encoded
    cylinders and cones): rotate points of the entry tangent line slightly
    about the bend axis and ask which side lies inside the face.  For bends
    over 180 degrees only the near side of the entry line is tested.
    """
    if origin is None:
        origin = _cyl(face)[0]
    for s in (0.5, 0.3, 0.7, 0.15, 0.85):
        q = _v(edge.positionAt(s).toTuple())
        for ang in (1e-3, 1e-2):
            plus = _inside_face(face, _rotate(q, origin, axis, ang))
            minus = _inside_face(face, _rotate(q, origin, axis, -ang))
            if plus != minus:
                sign = 1 if plus else -1
                # rotation by +ang about axis moves q along +cross(axis, r0)
                return sign
    raise SheetMetalError('Cannot orient bend from its entry edge', [{'code': 'bend_orientation'}])


# --------------------------------------------------------------------------
# flat geometry
def _edge_geometry(edge):
    """('LINE', None) | ('CIRCLE', (center, radius, normal)) | (other, None).

    Native lines/circles are used directly; B-spline-encoded edges are
    recognised numerically (9 samples within 1e-7 relative) so exported
    curves stay exact lines and arcs in the DXF.
    """
    gt = edge.geomType()
    if gt == 'LINE':
        return 'LINE', None
    if gt == 'CIRCLE':
        c = edge._geomAdaptor().Circle()
        return 'CIRCLE', (_v(c.Location().Coord()), c.Radius(), _v(c.Axis().Direction().XYZ().Coord()))
    pts = [_v(edge.positionAt(i / 8).toTuple()) for i in range(9)]
    L = max(edge.Length(), 1e-12)
    tol = 1e-7 * max(1.0, L)
    a, b = pts[0], pts[-1]
    if _norm(_sub(b, a)) > tol:
        d = _unit(_sub(b, a))
        if all(_norm(_reject(_sub(p, a), d)) <= tol for p in pts) and abs(_norm(_sub(b, a)) - L) <= tol:
            return 'LINE', None
    p1, p2, p3 = pts[0], pts[4], pts[8] if _norm(_sub(pts[8], pts[0])) > tol else pts[6]
    n = _cross(_sub(p2, p1), _sub(p3, p1))
    if _norm(n) > 1e-12:
        n = _unit(n)
        # circumcentre of p1 p2 p3
        a_, b_ = _sub(p1, p3), _sub(p2, p3)
        axb = _cross(a_, b_)
        c = _add(p3, _mul(_cross(_sub(_mul(b_, _dot(a_, a_)), _mul(a_, _dot(b_, b_))), axb), 1 / (2 * _dot(axb, axb))))
        r = _norm(_sub(p1, c))
        if all(abs(_norm(_sub(p, c)) - r) <= tol and abs(_dot(_sub(p, c), n)) <= tol for p in pts):
            return 'CIRCLE', (c, r, n)
    return gt, None


def _entity_for(edge, m, kind):
    """Map one boundary edge into flat 2D entities."""
    gt, circ = _edge_geometry(edge)
    if isinstance(m, _Plane):
        if gt == 'LINE':
            a, b = _v(edge.startPoint().toTuple()), _v(edge.endPoint().toTuple())
            return {'type': 'line', 'points': [m(a), m(b)]}
        if gt == 'CIRCLE':
            center = m(circ[0])
            r = circ[1]
            if edge.IsClosed():
                return {'type': 'circle', 'center': center, 'radius': r}
            a, mid, b = (m(_v(edge.positionAt(s).toTuple())) for s in (0.0, 0.5, 1.0))
            return {'type': 'arc', 'center': center, 'radius': r, 'points': [a, mid, b]}
    elif isinstance(m, _Cone):
        a, b = _v(edge.startPoint().toTuple()), _v(edge.endPoint().toTuple())
        if gt == 'LINE':
            return {'type': 'line', 'points': [m(a), m(b)]}
        if gt == 'CIRCLE':
            cn = circ[2]
            if abs(abs(_dot(cn, m.a)) - 1) < 1e-7:   # parallel circle -> arc about apex
                r = m.rho(a)
                pts = [m(_v(edge.positionAt(s).toTuple())) for s in (0.0, 0.5, 1.0)]
                return {'type': 'arc', 'center': m.apex2, 'radius': r, 'points': pts}
    elif isinstance(m, _Bend):
        a, b = _v(edge.startPoint().toTuple()), _v(edge.endPoint().toTuple())
        if gt == 'LINE' and _norm(_reject(_sub(b, a), m.a)) < 1e-7 * max(1, _norm(_sub(b, a))):
            return {'type': 'line', 'points': [m(a), m(b)]}
        if gt == 'CIRCLE':
            cn = circ[2]
            if abs(abs(_dot(cn, m.a)) - 1) < 1e-7:   # bend end: straight in flat
                return {'type': 'line', 'points': [m(a), m(b)]}
    n = max(16, min(256, int(edge.Length() / 0.25) + 1))
    pts = [m(_v(edge.positionAt(i / n).toTuple())) for i in range(n + 1)]
    return {'type': 'polyline', 'points': pts}


def _sample(ent, n=48):
    if ent['type'] == 'line':
        return list(ent['points'])
    if ent['type'] == 'polyline':
        return list(ent['points'])
    c, r = ent['center'], ent['radius']
    if ent['type'] == 'circle':
        return [(c[0] + r * math.cos(2 * math.pi * i / n), c[1] + r * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]
    a, mid, b = ent['points']
    sa, sm, sb = (math.atan2(p[1] - c[1], p[0] - c[0]) for p in (a, mid, b))
    ccw = _arc_ccw(sa, sm, sb)
    span = (sb - sa) % (2 * math.pi) if ccw else -((sa - sb) % (2 * math.pi))
    return [(c[0] + r * math.cos(sa + span * i / n), c[1] + r * math.sin(sa + span * i / n)) for i in range(n + 1)]


def _extent_points(ent):
    """Exact extreme points of an entity (arcs include quadrant points)."""
    if ent['type'] in ('line', 'polyline'):
        return list(ent['points'])
    c, r = ent['center'], ent['radius']
    quads = [(c[0] + r, c[1]), (c[0], c[1] + r), (c[0] - r, c[1]), (c[0], c[1] - r)]
    if ent['type'] == 'circle':
        return quads
    a, mid, b = ent['points']
    sa, sm, sb = (math.atan2(p[1] - c[1], p[0] - c[0]) for p in (a, mid, b))
    ccw = _arc_ccw(sa, sm, sb)
    lo, span = (sa, (sb - sa) % (2 * math.pi)) if ccw else (sb, (sa - sb) % (2 * math.pi))
    pts = [a, b]
    for i, q in enumerate(quads):
        if (i * math.pi / 2 - lo) % (2 * math.pi) <= span:
            pts.append(q)
    return pts


def _arc_ccw(sa, sm, sb):
    return (sm - sa) % (2 * math.pi) < (sb - sa) % (2 * math.pi)


def flatten(rec, maps):
    """Boundary entities of the developed skin, and verified loops."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union, polygonize
    faces, edges, skin = rec['faces'], rec['edges'], rec['skin']
    ents = []
    for ei, (edge, anc) in enumerate(edges):
        in_skin = list(dict.fromkeys(f for f in anc if f in skin))
        joint = ei in rec.get('joints', {}) and 'strip' in rec['joints'][ei]
        internal = (ei in rec['tangent_edges'] or joint) and len(in_skin) == 2 and ei not in rec['rips']
        if len(anc) == 2 and anc[0] == anc[1]:
            internal = True                 # periodic seam inside one face
        if not in_skin or internal:
            continue
        for f in in_skin:   # rip edges contribute from both sides
            if edge.Length() < 1e-9:
                continue
            ent = _entity_for(edge, maps[f], rec['kinds'][f])
            ent['edge'] = ei
            ent['face'] = f
            ents.append(ent)

    # tapered holes: cut the through profile, note the surface profile
    notes, hole_delta = [], 0.0
    forms = []
    for h in rec.get('holes', []):
        m = maps[h['face']]
        if h['kind'] == 'island':
            a_ents = [e for e in ents if e['edge'] in h['a_loop'] and e['face'] == h['face']]
            ents = [e for e in ents if not (e['edge'] in h['a_loop'] and e['face'] == h['face'])]
            outline = list(a_ents)
            for ei in h['b_loop']:
                e = _entity_for(edges[ei][0], m, 'plane')
                e['edge'], e['face'] = ei, h['face']
                outline.append(e)
            hole_delta += h['a_area']
            forms.append({'type': 'forming', 'entities': outline, 'footprint_area_mm2': h['footprint_area'],
                          'height_mm': h['height_mm']})
            continue
        a_ents = [e for e in ents if e['edge'] in h['a_loop'] and e['face'] == h['face']]
        b_ents = []
        for ei in h['b_loop']:
            e = _entity_for(edges[ei][0], m, 'plane')     # plane map projects along the normal
            e['edge'], e['face'] = ei, h['face']
            b_ents.append(e)
        if h['b_area'] < h['a_area']:
            cut, note, side = b_ents, a_ents, 'NEAR'
            ents = [e for e in ents if not (e['edge'] in h['a_loop'] and e['face'] == h['face'])] + b_ents
            hole_delta += h['a_area'] - h['b_area']
        else:
            cut, note, side = a_ents, b_ents, 'FAR'
        dia = [2 * e['radius'] for e in note if e['type'] == 'circle']
        through = [2 * e['radius'] for e in cut if e['type'] == 'circle']
        notes.append({'type': 'countersink' if dia else 'tapered_hole', 'side': side,
                      'surface_entities': note, 'surface_diameter_mm': dia[0] if dia else None,
                      'through_diameter_mm': through[0] if through else None,
                      'cavity_mm3': h['cavity_mm3']})
    rec['hole_notes'] = notes
    rec['form_notes'] = forms

    # per-face developed polygons -> overlap proof
    polys, area_sum = [], 0.0
    for f in skin:
        fe = []
        for ei, (edge, anc) in enumerate(edges):
            if f in anc and edge.Length() > 1e-9:
                fe.append(_entity_for(edge, maps[f], rec['kinds'][f]))
        segs = []
        for e in fe:
            pts = _sample(e)
            segs += [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        from shapely.geometry import LineString
        merged = unary_union([LineString([_r(a), _r(b)]) for a, b in segs if math.dist(a, b) > 1e-9])
        pieces = list(polygonize(merged))
        if not pieces:
            raise SheetMetalError('Developed face boundary is not closed', [{'code': 'open_face', 'face': f}])
        # even-odd: outer minus holes
        poly = max(pieces, key=lambda g: g.area)
        polys.append(poly)
        area_sum += poly.area
    # sharp-corner bend strips (material that no formed face represents)
    from shapely.geometry import Polygon as _Poly
    strip_area, sides = 0.0, {}
    for ei, j in rec.get('joints', {}).items():
        if 'strip' not in j or j['strip'] <= 1e-12:
            continue
        e = edges[ei][0]
        m = maps[j['parent']]
        e0, e1 = m(_v(e.startPoint().toTuple())), m(_v(e.endPoint().toTuple()))
        w, u2 = j['strip'], j['u2']
        f0_, f1_ = _p2(e0, u2, w), _p2(e1, u2, w)
        polys.append(_Poly([_r(e0), _r(e1), _r(f1_), _r(f0_)]))
        strip_area += w * math.dist(e0, e1)
        for a_, b_ in ((e0, f0_), (e1, f1_)):
            k = (_r(a_, 6), _r(b_, 6))
            sides[k] = sides.get(k, 0) + 1
            sides.setdefault(('pts',) + k, (a_, b_, ei))
    for k, n in list(sides.items()):
        if k[0] != 'pts' and n == 1:
            a_, b_, ei = sides[('pts',) + k]
            ents.append({'type': 'line', 'points': [a_, b_], 'edge': ei, 'face': -1})
    # snap hairline cracks between independently mapped faces (strip-mapped
    # ruled bends meet rigid walls to ~1e-7 mm) without hiding real gaps
    span = max(max(g.bounds[2] for g in polys) - min(g.bounds[0] for g in polys),
               max(g.bounds[3] for g in polys) - min(g.bounds[1] for g in polys))
    eps = 1e-6 * max(span, 1.0)
    union = unary_union([g.buffer(eps, join_style=2) for g in polys]).buffer(-eps, join_style=2)
    if union.geom_type == 'Polygon':
        from shapely.geometry import Polygon as _P
        union = _P(union.exterior, [r for r in union.interiors if _P(r).area > 1e-9 * union.area])
    exact = strip_area + hole_delta
    for f, poly in zip(skin, polys):
        m = maps[f]
        if isinstance(m, (_Cone, _Ruled)):
            # area is linear in the normal offset on a developable surface
            fa = _area(faces[f])
            fb = _area(faces[next(iter(rec['opposite'][f]))])
            exact += fa + m.frac * (fb - fa)
        else:
            exact += _area(faces[f]) * (m.rn / m.ra if isinstance(m, _Bend) else 1.0)
    if abs(exact - hole_delta - union.area) > 5e-3 * exact:
        raise SheetMetalError('Developed outline does not enclose the developed sheet area',
                              [{'code': 'outline_area', 'exact_mm2': exact, 'outline_mm2': union.area}])
    if area_sum - union.area > 1e-4 * max(1.0, area_sum):
        raise SheetMetalError('Developed flat pattern overlaps itself (material collides when flattened); add relief or rip',
                              [{'code': 'flat_overlap', 'overlap_mm2': area_sum - union.area}])
    if union.geom_type != 'Polygon':
        raise SheetMetalError('Developed flat pattern is not one connected blank', [{'code': 'disconnected'}])
    return ents, union, exact


def _r(p, nd=7):
    return (round(p[0], nd), round(p[1], nd))


# --------------------------------------------------------------------------
# public pipeline
DEFAULTS = {'body': None, 'fixed_face': 'auto', 'k_factor': 0.5, 'bend_table': [], 'bend_table_csv': None, 'overrides': {}, 'rips': [], 'output_units': None,
            'sharp_bend_radius': None, 'forming': 'refuse'}


def _settings_mm(s, out_unit):
    """Length-valued settings are given in the output units; convert to mm."""
    f = UNIT_MM[out_unit]
    table = []
    rows = list(s.get('bend_table') or [])
    if s.get('bend_table_csv'):
        rows += parse_bend_table(s['bend_table_csv'])
    for row in rows:
        row = dict(row)
        for k in ('radius', 'thickness', 'allowance', 'deduction'):
            if k in row:
                row[k] = float(row[k]) * f
        table.append(row)
    ov = {}
    for k, v in (s.get('overrides') or {}).items():
        v = dict(v or {})
        if 'allowance' in v:
            v['allowance'] = float(v['allowance']) * f
        ov[str(k)] = v
    r = s.get('sharp_bend_radius')
    if r is not None:
        r = float(r)
        if not math.isfinite(r) or r < 0:
            raise SheetMetalError('Sharp bend radius must be zero or positive')
        r *= f
    return table, ov, r


def _release_caches():
    _SAS.clear()
    _ADAPT.clear()
    _ANALYTIC.clear()


def run(raw: bytes, settings=None):
    """Recognise + develop formed STEP bytes.  Returns a JSON-safe result."""
    try:
        return _run(raw, settings)
    finally:
        _release_caches()


def _run(raw: bytes, settings=None, solid=None):
    s = {**DEFAULTS, **(settings or {})}
    unit = detect_step_unit(raw)
    out_unit = s['output_units'] or unit
    if out_unit not in UNIT_MM:
        raise SheetMetalError('Output units must be "in" or "mm"')
    if solid is None:
        solid = load_step(raw, s.get('body'))
    table, ov, sharp_r = _settings_mm(s, out_unit)
    if s.get('forming') not in ('refuse', 'footprint'):
        raise SheetMetalError('forming must be "refuse" or "footprint"')
    rec = recognize(solid, s['fixed_face'], s['rips'], sharp=sharp_r is not None, forming=s['forming'] == 'footprint')
    maps, bends = develop(rec, s['k_factor'], table, ov, sharp_r)
    ents, blank, exact = flatten(rec, maps)
    return _report(raw, unit, out_unit, s, rec, bends, ents, blank, exact)


def run_all(raw: bytes, settings=None):
    """Develop every body of an assembly STEP; non-sheet bodies are reported.

    Each body uses the shared settings with an automatic stationary face
    (per-body faces and overrides are not shared between bodies).
    """
    try:
        solids = load_bodies(raw)
        base = {k: v for k, v in (settings or {}).items() if k not in ('body', 'fixed_face', 'overrides', 'rips')}
        out = []
        for i, solid in enumerate(solids):
            st = {**base, 'body': i}
            try:
                if not solid.isValid() or solid.Volume() <= 1e-9:
                    raise SheetMetalError('Invalid body', [{'code': 'invalid_solid'}])
                out.append({'body': i, 'result': _run(raw, st, solid)})
            except SheetMetalError as exc:
                out.append({'body': i, 'error': str(exc), 'issues': exc.issues})
            finally:
                _release_caches()
        return {'bodies': len(solids), 'developed': sum('result' in o for o in out), 'parts': out}
    finally:
        _release_caches()


def dxf_zip(batch, stem='part', closed_contours=True):
    """Zip of one DXF per developed body plus a JSON summary."""
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z, tempfile.TemporaryDirectory() as d:
        summary = []
        for part in batch['parts']:
            if 'result' not in part:
                summary.append({'body': part['body'], 'error': part['error']})
                continue
            r = part['result']
            name = f"{stem}-body{part['body']:02d}-flat.dxf"
            write_dxf(r, Path(d) / name, closed_contours=closed_contours)
            z.write(Path(d) / name, name)
            summary.append({'body': part['body'], 'dxf': name, 'units': r['units'], 'thickness': r['thickness'],
                            'blank': r['blank'], 'bends': len(r['bends'])})
        z.writestr(f'{stem}-flat-summary.json', json.dumps(summary, indent=1, allow_nan=False))
    return buf.getvalue()


def recognize_only(raw: bytes, settings=None):
    """Preview: recognition without development (issues are returned, not raised)."""
    try:
        return _recognize_only(raw, settings)
    finally:
        _release_caches()


def _recognize_only(raw: bytes, settings=None):
    s = {**DEFAULTS, **(settings or {})}
    solid = load_step(raw, s.get('body'))
    rec = recognize(solid, s['fixed_face'], s['rips'], sharp=s.get('sharp_bend_radius') is not None,
                    forming=s.get('forming') == 'footprint')
    unit = detect_step_unit(raw)
    sc = 1 / UNIT_MM[unit]
    return {'source_units': unit, 'thickness': rec['thickness'] * sc,
            'fixed_face': {'index': rec['fixed'], 'signature': face_signature(rec['faces'][rec['fixed']])},
            'faces': {'total': len(rec['faces']), 'sheet_side': len(rec['skin']), 'opposite_side': len(rec['b_side']),
                      'thickness_walls': len(rec['side_faces'])},
            'planar_faces': [i for i in sorted(rec['skin']) if rec['kinds'][i] == 'plane'],
            'bend_faces': [sorted(g) for g in rec['groups']],
            'rip_candidates': [{'edge': ei, 'faces': list(rec['edges'][ei][1]),
                                'midpoint': [x * sc for x in rec['edges'][ei][0].positionAt(0.5).toTuple()]}
                               for ei in sorted(rec['tangent_edges']) if all(f in rec['skin'] for f in rec['edges'][ei][1])],
            'sharp_corners': [{'edge': ei, 'angle_deg': math.degrees(j['theta'])} for ei, j in sorted(rec['joints'].items())],
            'switched_to_inner_side': rec['switched_to_inner'],
            'issues': rec['issues'], 'checks': rec['checks']}


def _report(raw, unit, out_unit, s, rec, bends, ents, blank, exact):
    sc = 1 / UNIT_MM[out_unit]

    def p2(p):
        return [p[0] * sc, p[1] * sc]

    def scale_ent(e):
        o = {'type': e['type'], 'edge': e['edge'], 'face': e['face']}
        if 'points' in e:
            o['points'] = [p2(p) for p in e['points']]
        if 'center' in e:
            o['center'] = p2(e['center'])
            o['radius'] = e['radius'] * sc
        return o
    ext = [p for e in ents for p in _extent_points(e)]
    minx, miny = min(p[0] for p in ext), min(p[1] for p in ext)
    maxx, maxy = max(p[0] for p in ext), max(p[1] for p in ext)
    interiors = list(blank.interiors)
    bl = []
    for b in bends:
        bl.append({**b, 'inside_radius': b['inside_radius_mm'] * sc, 'allowance': b['allowance_mm'] * sc,
                   'bend_deduction': None if b['bend_deduction_mm'] is None else b['bend_deduction_mm'] * sc,
                   'length': b['length_mm'] * sc,
                   'tangent_start': [p2(p) for p in b['tangent_start']], 'tangent_end': [p2(p) for p in b['tangent_end']],
                   'centerline': [p2(p) for p in b['centerline']],
                   'segments': [[p2(p) for p in sg] for sg in b.get('segments', [b['centerline']])]})
    return {
        'format': FORMAT, 'version': VERSION, 'units': out_unit, 'source_units': unit, 'source_sha256': sha256(raw),
        'settings': {k: s[k] for k in DEFAULTS},
        'fixed_face': {'index': rec['fixed'], 'signature': face_signature(rec['faces'][rec['fixed']])},
        'thickness': rec['thickness'] * sc,
        'switched_to_inner_side': rec['switched_to_inner'],
        'blank': {'bounds': [minx * sc, miny * sc, maxx * sc, maxy * sc], 'width': (maxx - minx) * sc,
                  'height': (maxy - miny) * sc, 'area': exact * sc * sc, 'cutouts': len(interiors) - len(rec.get('form_notes', [])),
                  'outer_perimeter': blank.exterior.length * sc},
        'bends': bl, 'entities': [scale_ent(e) for e in ents],
        'form_features': [{'type': f['type'], 'footprint_area': f['footprint_area_mm2'] * sc * sc,
                           'height': [x * sc for x in f['height_mm']],
                           'entities': [scale_ent(e) for e in f['entities']]} for f in rec.get('form_notes', [])],
        'hole_features': [{'type': h['type'], 'side': h['side'],
                           'surface_diameter': None if h['surface_diameter_mm'] is None else h['surface_diameter_mm'] * sc,
                           'through_diameter': None if h['through_diameter_mm'] is None else h['through_diameter_mm'] * sc,
                           'surface_entities': [scale_ent(e) for e in h['surface_entities']]}
                          for h in rec.get('hole_notes', [])],
        'checks': {k: v for k, v in rec['checks'].items()},
        'recognition': {'faces': len(rec['faces']), 'sheet_side': len(rec['skin']), 'opposite_side': len(rec['b_side']),
                        'thickness_walls': len(rec['side_faces'])},
    }


# --------------------------------------------------------------------------
# DXF
def contours(entities, tol=None):
    """Chain cut entities into closed loops of (x, y, bulge) vertices.

    Lines and polylines contribute straight spans; arcs become exact bulges
    (bulge = tan(sweep/4), positive counter-clockwise).  Full circles stay
    circles.  Raises if any chain does not close, so a CAM-ready file is
    never written with an open contour.
    """
    pts = [p for e in entities for p in (e.get('points') or [])]
    span = max((max(p[0] for p in pts) - min(p[0] for p in pts)) if pts else 1.0,
               (max(p[1] for p in pts) - min(p[1] for p in pts)) if pts else 1.0)
    tol = tol or 1e-6 * max(span, 1.0)
    circles = [e for e in entities if e['type'] == 'circle']
    segs = []
    for e in entities:
        if e['type'] == 'circle':
            continue
        if e['type'] == 'arc':
            c = e['center']
            a, mid, b = e['points']
            sa, sm, sb = (math.atan2(p[1] - c[1], p[0] - c[0]) for p in (a, mid, b))
            ccw = _arc_ccw(sa, sm, sb)
            sweep = (sb - sa) % (2 * math.pi) if ccw else -((sa - sb) % (2 * math.pi))
            segs.append({'start': a, 'end': b, 'verts': [(a, math.tan(sweep / 4))]})
        else:
            p = e['points']
            segs.append({'start': p[0], 'end': p[-1], 'verts': [(q, 0.0) for q in p[:-1]]})
    used = [False] * len(segs)
    loops = []

    def close(p, q):
        return math.dist(p, q) <= tol
    for i in range(len(segs)):
        if used[i]:
            continue
        used[i] = True
        verts = list(segs[i]['verts'])
        start, cur = segs[i]['start'], segs[i]['end']
        while not close(cur, start):
            for j in range(len(segs)):
                if used[j]:
                    continue
                if close(segs[j]['start'], cur):
                    verts += segs[j]['verts']
                    cur = segs[j]['end']
                    used[j] = True
                    break
                if close(segs[j]['end'], cur):           # traverse reversed
                    rv = _reverse_verts(segs[j])
                    verts += rv
                    cur = segs[j]['start']
                    used[j] = True
                    break
            else:
                raise SheetMetalError('Cut geometry does not close into contours', [{'code': 'open_contour', 'at': list(cur)}])
        loops.append(verts)
    return loops, circles


def _reverse_verts(seg):
    """Vertices of a segment traversed end -> start (bulges negate and shift)."""
    v = seg['verts']
    pts = [p for p, _ in v] + [seg['end']]
    bul = [b for _, b in v]
    pts = pts[::-1]
    bul = [-b for b in bul[::-1]]
    return [(pts[k], bul[k]) for k in range(len(bul))]


def write_dxf(result, path, bend_notes=True, tangent_lines=False, closed_contours=False):
    """Manufacturing DXF: CUT profile, BEND_UP/BEND_DOWN centre lines, notes."""
    import ezdxf
    import os
    target = Path(path)
    doc = ezdxf.new('R2010', setup=True)
    doc.units = ezdxf.units.IN if result['units'] == 'in' else ezdxf.units.MM
    doc.header['$MEASUREMENT'] = 0 if result['units'] == 'in' else 1
    doc.layers.add('CUT', color=7)
    doc.layers.add('BEND_UP', color=3, linetype='DASHED')
    doc.layers.add('BEND_DOWN', color=1, linetype='DASHED')
    doc.layers.add('BEND_TANGENT', color=8, linetype='DOTTED')
    doc.layers.add('BEND_NOTES', color=4)
    doc.layers.add('COUNTERSINK', color=6, linetype='DASHED')
    doc.layers.add('FORM', color=5, linetype='DASHDOT')
    m = doc.modelspace()
    loops = None
    if closed_contours:
        loops, circles = contours(result['entities'])
        for lp in loops:
            m.add_lwpolyline([(p[0], p[1], 0, 0, b) for p, b in lp], format='xyseb', close=True, dxfattribs={'layer': 'CUT'})
        for e in circles:
            m.add_circle(e['center'], e['radius'], dxfattribs={'layer': 'CUT'})
    for e in ([] if closed_contours else result['entities']):
        if e['type'] == 'line':
            m.add_line(e['points'][0], e['points'][1], dxfattribs={'layer': 'CUT'})
        elif e['type'] == 'circle':
            m.add_circle(e['center'], e['radius'], dxfattribs={'layer': 'CUT'})
        elif e['type'] == 'arc':
            c = e['center']
            a, mid, b = e['points']
            sa, sm, sb = (math.degrees(math.atan2(p[1] - c[1], p[0] - c[0])) for p in (a, mid, b))
            if _arc_ccw(math.radians(sa), math.radians(sm), math.radians(sb)):
                m.add_arc(c, e['radius'], sa, sb, dxfattribs={'layer': 'CUT'})
            else:
                m.add_arc(c, e['radius'], sb, sa, dxfattribs={'layer': 'CUT'})
        else:
            m.add_lwpolyline(e['points'], dxfattribs={'layer': 'CUT'})
    u = '"' if result['units'] == 'in' else ' mm'
    for ff in result.get('form_features', []):
        for e in ff['entities']:
            if e['type'] == 'circle':
                m.add_circle(e['center'], e['radius'], dxfattribs={'layer': 'FORM'})
            else:
                m.add_lwpolyline(_sample(e) if e['type'] == 'arc' else e['points'], dxfattribs={'layer': 'FORM'})
    for hf in result.get('hole_features', []):
        for e in hf['surface_entities']:
            if e['type'] == 'circle':
                m.add_circle(e['center'], e['radius'], dxfattribs={'layer': 'COUNTERSINK'})
            else:
                pts = e['points']
                m.add_lwpolyline(pts if e['type'] != 'arc' else _sample({**e}), dxfattribs={'layer': 'COUNTERSINK'})
        circ = [e for e in hf['surface_entities'] if e['type'] == 'circle']
        if circ and hf['surface_diameter'] is not None:
            c = circ[0]
            ht = max(result['thickness'] * 1.2, 0.05 if result['units'] == 'in' else 1.2)
            m.add_text(f"CSK \u2300{hf['surface_diameter']:.4g}{u} {hf['side']} SIDE", height=ht,
                       dxfattribs={'layer': 'COUNTERSINK'}).set_placement((c['center'][0] + c['radius'], c['center'][1] + c['radius']))
    h = max(result['thickness'] * 1.5, 0.06 if result['units'] == 'in' else 1.5)
    for b in result['bends']:
        layer = 'BEND_' + b['direction']
        for sg in b.get('segments', [b['centerline']]):
            m.add_line(*sg, dxfattribs={'layer': layer})
        if tangent_lines:
            m.add_line(*b['tangent_start'], dxfattribs={'layer': 'BEND_TANGENT'})
            m.add_line(*b['tangent_end'], dxfattribs={'layer': 'BEND_TANGENT'})
        if bend_notes:
            (x0, y0), (x1, y1) = b['centerline']
            ang = math.degrees(math.atan2(y1 - y0, x1 - x0))
            txt = f"{b['direction']} {b['angle_deg']:.1f}° R{b['inside_radius']:.4g}{u}"
            seg = math.hypot(x1 - x0, y1 - y0)
            hb = max(min(h, seg / (0.75 * len(txt) + 2)), 1e-3)   # text fits along its bend line
            m.add_text(txt, height=hb, rotation=ang, dxfattribs={'layer': 'BEND_NOTES'}).set_placement(((x0 + x1) / 2, (y0 + y1) / 2))
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / 'flat.dxf'
        doc.saveas(staged)
        chk = ezdxf.readfile(staged)
        cut = [x for x in chk.modelspace() if x.dxf.layer == 'CUT']
        expected = (len(loops) + len(circles)) if closed_contours else len(result['entities'])
        if closed_contours and len(loops) + len(circles) != 1 + result['blank']['cutouts']:
            raise SheetMetalError('Contour count does not match blank outline plus cut-outs')
        if len(cut) != expected:
            raise SheetMetalError('DXF verification failed: cut geometry count mismatch')
        if sum(x.dxf.layer in ('BEND_UP', 'BEND_DOWN') for x in chk.modelspace()) != sum(len(b.get('segments', [1])) for b in result['bends']):
            raise SheetMetalError('DXF verification failed: bend line count mismatch')
        os.replace(staged, target)
    return target


# --------------------------------------------------------------------------
# native associative flat-pattern document (.ezflat)
def make_document(raw: bytes, settings=None, filename='formed.step', embed_source=True):
    result = run(raw, settings)
    doc = {'format': FORMAT, 'version': VERSION,
           'source': {'filename': Path(filename).name, 'sha256': sha256(raw), 'units': result['source_units'],
                      'bytes': len(raw)},
           'settings': {**result['settings'], 'fixed_face': result['fixed_face']},
           'result': result}
    if embed_source:
        doc['source']['step_base64'] = base64.b64encode(raw).decode('ascii')
    return doc


def regenerate(doc, raw: bytes | None = None, settings=None):
    """Re-develop a saved document (optionally with edited settings).

    The source STEP is verified against the stored hash and is never
    altered; only the derived flat result is replaced.
    """
    if doc.get('format') != FORMAT or doc.get('version') != VERSION:
        raise SheetMetalError('Not an EZ-CAD flat-pattern document')
    if raw is None:
        b64 = doc['source'].get('step_base64')
        if not b64:
            raise SheetMetalError('Document does not embed its source STEP; supply the original file')
        raw = base64.b64decode(b64, validate=True)
    if sha256(raw) != doc['source']['sha256']:
        raise SheetMetalError('Source STEP changed since the flat pattern was created; re-import to update',
                              [{'code': 'source_changed'}])
    s = {**doc['settings'], **(settings or {})}
    new = dict(doc)
    new['settings'] = s
    new['result'] = run(raw, s)
    new['settings']['fixed_face'] = new['result']['fixed_face']
    return new


def save_document(doc, path):
    Path(path).write_text(json.dumps(doc, indent=1, allow_nan=False), encoding='utf-8')


def load_document(path):
    return regenerate(json.loads(Path(path).read_text(encoding='utf-8')))


# --------------------------------------------------------------------------
# viewer support
def mesh(raw: bytes, max_triangles=400_000):
    """Per-face tessellation (source units) so a viewer can pick faces by index."""
    try:
        unit = detect_step_unit(raw)
        sc = 1 / UNIT_MM[unit]
        solids = load_bodies(raw)
        if not solids:
            raise SheetMetalError('STEP contains no solid body')
        comp = cq.Compound.makeCompound(solids)
        bb = comp.BoundingBox()
        tol = max(bb.DiagonalLength / 800, 1e-3)
        out, total = [], 0
        for bi, solid in enumerate(solids):
            faces, _ = _topology(solid)
            for i, f in enumerate(faces):
                verts, tris = f.tessellate(tol, 0.3)
                total += len(tris)
                if total > max_triangles:
                    raise SheetMetalError('Part is too large to preview')
                kind = _surface_kind(f)
                item = {'body': bi, 'index': i, 'kind': kind, 'area': _area(f) * sc * sc,
                        'verts': [round(c * sc, 6) for v in verts for c in v.toTuple()],
                        'tris': [k for tr in tris for k in tr]}
                if kind == 'plane':
                    item['normal'] = list(_interior_samples(f, 1)[0][1])
                out.append(item)
        return {'units': unit, 'faces': out, 'bodies': len(solids),
                'bounds': [bb.xmin * sc, bb.ymin * sc, bb.zmin * sc, bb.xmax * sc, bb.ymax * sc, bb.zmax * sc]}
    finally:
        _release_caches()


# --------------------------------------------------------------------------
# API entry point (POST /api/sheet-unfold)
def execute(data):
    op = data.get('operation')
    raw = base64.b64decode(data.get('source_b64', ''), validate=True) if data.get('source_b64') else None
    settings = data.get('settings') or {}
    try:
        if op == 'mesh':
            return mesh(raw)
        if op == 'recognize':
            return recognize_only(raw, settings)
        if op == 'develop_all':
            batch = run_all(raw, settings)
            stem = Path(data.get('filename', 'part')).stem or 'part'
            z = dxf_zip(batch, stem, closed_contours=bool(data.get('closed_contours', True)))
            return {'bodies': batch['bodies'], 'developed': batch['developed'],
                    'parts': [{'body': p['body'], **({'blank': p['result']['blank'], 'thickness': p['result']['thickness'],
                                                       'units': p['result']['units'], 'bends': len(p['result']['bends'])}
                                                      if 'result' in p else {'error': p['error']})} for p in batch['parts']],
                    'zip_b64': base64.b64encode(z).decode('ascii'), 'filename': f'{stem}-flat-patterns.zip'}
        if op == 'develop':
            return make_document(raw, settings, data.get('filename', 'formed.step'), embed_source=bool(data.get('embed_source', True)))
        if op == 'regenerate':
            return regenerate(data['document'], raw, settings)
        if op == 'dxf':
            res = run(raw, settings) if raw is not None else regenerate(data['document'], None, settings)['result']
            with tempfile.TemporaryDirectory() as d:
                p = write_dxf(res, Path(d) / 'flat.dxf', tangent_lines=bool(data.get('tangent_lines')),
                              closed_contours=bool(data.get('closed_contours')))
                return {'dxf_b64': base64.b64encode(p.read_bytes()).decode('ascii'), 'filename': 'flat-pattern.dxf',
                        'units': res['units'], 'bends': len(res['bends'])}
    except SheetMetalError as exc:
        return {'error': str(exc), 'issues': exc.issues}
    raise ValueError('Unsupported sheet-unfold operation')


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description='Develop a formed sheet-metal STEP into a flat-pattern DXF')
    ap.add_argument('step')
    ap.add_argument('-o', '--output', default=None)
    ap.add_argument('-k', '--k-factor', type=float, default=0.5)
    ap.add_argument('--fixed-face', default='auto')
    ap.add_argument('--units', choices=['in', 'mm'], default=None)
    ap.add_argument('--rip', type=int, action='append', default=[])
    ap.add_argument('--tangent-lines', action='store_true')
    ap.add_argument('--contours', action='store_true', help='write closed LWPOLYLINE contours (CAM-ready)')
    ap.add_argument('--bend-table', default=None, help='CSV bend table (BA, BD or K rows; output units)')
    ap.add_argument('--sharp-radius', type=float, default=None, help='develop sharp (R=0) corners with this radius')
    ap.add_argument('--forming', choices=['refuse', 'footprint'], default='refuse')
    ap.add_argument('--body', type=int, default=None)
    ap.add_argument('--document', default=None, help='also write native .ezflat document')
    ap.add_argument('--all-bodies', action='store_true', help='develop every body; write a zip of DXFs')
    a = ap.parse_args(argv)
    raw = Path(a.step).read_bytes()
    if a.all_bodies:
        batch = run_all(raw, {'k_factor': a.k_factor, 'output_units': a.units, 'sharp_bend_radius': a.sharp_radius,
                              'forming': a.forming,
                              'bend_table_csv': Path(a.bend_table).read_text(encoding='utf-8-sig') if a.bend_table else None})
        out = a.output or str(Path(a.step).with_suffix('.flat.zip'))
        Path(out).write_bytes(dxf_zip(batch, Path(a.step).stem, closed_contours=True))
        print(json.dumps({'zip': out, 'bodies': batch['bodies'], 'developed': batch['developed'],
                          'refused': [{'body': p['body'], 'error': p['error']} for p in batch['parts'] if 'error' in p]}, indent=1))
        return 0
    st = {'k_factor': a.k_factor, 'fixed_face': a.fixed_face if a.fixed_face == 'auto' else int(a.fixed_face),
          'output_units': a.units, 'rips': a.rip, 'sharp_bend_radius': a.sharp_radius, 'forming': a.forming, 'body': a.body,
          'bend_table_csv': Path(a.bend_table).read_text(encoding='utf-8-sig') if a.bend_table else None}
    try:
        res = run(raw, st)
    except SheetMetalError as exc:
        print(json.dumps({'error': str(exc), 'issues': exc.issues}, indent=1, default=str))
        return 2
    out = a.output or str(Path(a.step).with_suffix('.flat.dxf'))
    write_dxf(res, out, tangent_lines=a.tangent_lines, closed_contours=a.contours)
    if a.document:
        save_document(make_document(raw, st, a.step), a.document)
    print(json.dumps({'dxf': out, 'units': res['units'], 'thickness': res['thickness'], 'blank': res['blank'],
                      'bends': [{k: b[k] for k in ('id', 'direction', 'angle_deg', 'inside_radius', 'allowance', 'allowance_source')} for b in res['bends']]},
                     indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
