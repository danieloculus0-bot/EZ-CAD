"""Independent formed sheet-metal STEP fixtures for reverse development tests.

Every fixture is constructed directly as an exact B-rep (cross-section of
straight walls and true circular bends swept along the bend axis), *not*
through EZ-CAD's sheet-metal feature code, and exported to STEP so the
unfolder sees nothing but anonymous imported geometry.  The analytic flat
dimensions in the tests are computed independently from the same inputs.
"""
import math
import tempfile
from pathlib import Path

import cadquery as cq
from cadquery import Vector


def _profile_points(segments, t):
    """Return A-side and B-side edge lists in the XZ plane.

    ``segments``: ('line', L) or ('bend', +/-angle_deg, inside_radius).
    Walking +X from the origin; A side is the path itself, material lies to
    the right (towards -Z for the first wall).  Positive angle bends towards
    the A side (A concave, bend UP when viewed from A).
    """
    x, z, h = 0.0, 0.0, 0.0
    A, B = [], []

    def P(px, pz):
        return Vector(px, 0, pz)
    for seg in segments:
        nl = (-math.sin(h), math.cos(h))
        if seg[0] == 'line':
            L = seg[1]
            d = (math.cos(h), math.sin(h))
            A.append(('line', P(x, z), P(x + L * d[0], z + L * d[1])))
            bx, bz = x - t * nl[0], z - t * nl[1]
            B.append(('line', P(bx, bz), P(bx + L * d[0], bz + L * d[1])))
            x, z = x + L * d[0], z + L * d[1]
        else:
            ang = math.radians(seg[1])
            R = seg[2]
            if ang > 0:
                ra, rb = R, R + t
                cx, cz = x + ra * nl[0], z + ra * nl[1]
                start = math.atan2(z - cz, x - cx)
                sweep = ang
            else:
                ra, rb = R + t, R
                cx, cz = x - ra * nl[0], z - ra * nl[1]
                start = math.atan2(z - cz, x - cx)
                sweep = ang

            def arc(r):
                pts = [P(cx + r * math.cos(start + sweep * f), cz + r * math.sin(start + sweep * f)) for f in (0, .5, 1)]
                return ('arc', *pts)
            A.append(arc(ra))
            B.append(arc(rb))
            x, z = cx + ra * math.cos(start + sweep), cz + ra * math.sin(start + sweep)
            h += ang
    return A, B


def _edge(spec):
    if spec[0] == 'line':
        return cq.Edge.makeLine(spec[1], spec[2])
    return cq.Edge.makeThreePointArc(spec[1], spec[2], spec[3])


def _rev(spec):
    if spec[0] == 'line':
        return ('line', spec[2], spec[1])
    return ('arc', spec[3], spec[2], spec[1])


def profile_solid(segments, t, width, y0=0.0):
    """Straight-axis formed part: sweep the exact cross-section along +Y."""
    A, B = _profile_points(segments, t)
    edges = [_edge(s) for s in A]
    edges.append(cq.Edge.makeLine(A[-1][-1], B[-1][-1]))
    edges += [_edge(_rev(s)) for s in reversed(B)]
    edges.append(cq.Edge.makeLine(B[0][1], A[0][1]))
    face = cq.Face.makeFromWires(cq.Wire.assembleEdges(edges))
    solid = cq.Solid.extrudeLinear(face, Vector(0, width, 0)).translate(Vector(0, y0, 0))
    solid = cq.Solid(solid.wrapped) if not isinstance(solid, cq.Solid) else solid
    assert solid.isValid()
    return solid


def bracket(L1=40.0, L2=30.0, R=3.0, t=2.0, W=50.0, angle=90.0):
    return profile_solid([('line', L1), ('bend', angle, R), ('line', L2)], t, W)


def u_channel(L=(25.0, 40.0, 25.0), R=(2.0, 5.0), t=1.5, W=60.0):
    return profile_solid([('line', L[0]), ('bend', 90, R[0]), ('line', L[1]), ('bend', 90, R[1]), ('line', L[2])], t, W)


def z_bend(L=(30.0, 20.0, 30.0), R=(3.0, 4.0), t=2.0, W=40.0):
    return profile_solid([('line', L[0]), ('bend', 90, R[0]), ('line', L[1]), ('bend', -90, R[1]), ('line', L[2])], t, W)


def hem(L1=40.0, L2=15.0, R=1.0, t=1.0, W=30.0):
    return profile_solid([('line', L1), ('bend', 180, R), ('line', L2)], t, W)


def bracket_with_cutouts(L1=40.0, L2=30.0, R=3.0, t=2.0, W=50.0):
    """Bracket with a hole in each wall, a slot, and a window across the bend."""
    s = bracket(L1, L2, R, t, W)
    hole_a = cq.Solid.makeCylinder(3.0, 10, Vector(15, 12, -5), Vector(0, 0, 1))
    # vertical wall is at x in [L1+R, L1+R+t], z from R
    slot = (cq.Workplane('YZ', origin=(L1 + R - 2, 0, 0)).center(35, R + 18).slot2D(12, 5, 0).extrude(t + 4)).val()
    hole_b = cq.Solid.makeCylinder(2.5, 10, Vector(L1 + R - 3, 12, R + 20), Vector(1, 0, 0))
    window = cq.Solid.makeBox(L1 - 30 + R + t + 3, 10, R + 12 + t + 2, Vector(30, 20, -t - 1))
    for tool in (hole_a, slot, hole_b, window):
        s = s.cut(tool)
    s = s.clean()
    assert s.isValid() and len(s.Solids()) == 1
    return s.Solids()[0]


def enclosure(W=100.0, D=70.0, H=25.0, R=2.0, t=1.5, gap=3.0):
    """Base with four up-flanges and square corner reliefs (gap at corners)."""
    base = cq.Solid.makeBox(W, D, t, Vector(-W / 2, -D / 2, -t))
    parts = [base]
    for side, (half, span) in enumerate(((W / 2, D), (D / 2, W), (W / 2, D), (D / 2, W))):
        f = profile_solid([('bend', 90, R), ('line', H)], t, span - 2 * gap, y0=-(span / 2 - gap))
        f = f.translate(Vector(half, 0, 0)).rotate(Vector(0, 0, 0), Vector(0, 0, 1), 90 * side)
        parts.append(f)
    s = parts[0].fuse(*parts[1:]).clean()
    assert s.isValid() and len(s.Solids()) == 1
    return s.Solids()[0]


def closed_tube(W=40.0, D=30.0, R=4.0, t=1.5, L=50.0):
    """Rounded rectangular tube: a closed loop of walls and bends."""
    segs = []
    for side in (W, D, W, D):
        segs += [('line', side), ('bend', 90, R)]
    A, B = _profile_points(segs, t)
    outer = cq.Wire.assembleEdges([_edge(s) for s in A])
    inner = cq.Wire.assembleEdges([_edge(s) for s in B])
    face = cq.Face.makeFromWires(outer, [inner]) if abs(cq.Face.makeFromWires(outer).Area()) > abs(cq.Face.makeFromWires(inner).Area()) else cq.Face.makeFromWires(inner, [outer])
    return cq.Solid.extrudeLinear(face, Vector(0, L, 0))


def stepped_plate(t=2.0):
    """Variable thickness: not a sheet."""
    a = cq.Solid.makeBox(40, 30, t)
    b = cq.Solid.makeBox(20, 30, t, Vector(40, 0, 0))
    b2 = cq.Solid.makeBox(20, 30, t, Vector(40, 0, t))
    return a.fuse(b, b2).clean().Solids()[0]


def sharp_bracket(t=2.0):
    """R=0 (sharp) bend: no cylinder, must be refused, not guessed."""
    a = cq.Solid.makeBox(40, 30, t)
    b = cq.Solid.makeBox(t, 30, 25, Vector(40 - t, 0, t))
    return a.fuse(b).clean().Solids()[0]


def dimpled_plate(t=1.0, ro=10.0, zc=6.0, size=60.0):
    """Plate (z in [-t, 0]) with a pressed spherical dimple: a cap shell of
    wall thickness t hanging below an opening in the top surface."""
    plate = cq.Solid.makeBox(size, size, t, Vector(0, 0, -t))
    c = Vector(size / 2, size / 2, zc)
    below = cq.Solid.makeBox(size, size, 50, Vector(0, 0, -50))
    outer = cq.Solid.makeSphere(ro, c, angleDegrees1=-90).intersect(below)
    inner = cq.Solid.makeSphere(ro - t, c, angleDegrees1=-90).intersect(cq.Solid.makeBox(size, size, 50, Vector(0, 0, -50 + 1e-9)))
    s = plate.fuse(outer).cut(inner).clean()
    assert s.isValid() and len(s.Solids()) == 1
    return s.Solids()[0]


def step_bytes(shape, unit='mm'):
    """Export a genuine STEP file whose length unit is 'mm' or 'in'.

    Inch files carry CONVERSION_BASED_UNIT('INCH') and inch coordinates,
    like files from commercial CAD set to IPS units.
    """
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.Interface import Interface_Static
    from OCP.IFSelect import IFSelect_RetDone
    doc = TDocStd_Document(TCollection_ExtendedString('XmlOcaf'))
    XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()).AddShape(shape.wrapped)
    XCAFDoc_DocumentTool.SetLengthUnit_s(doc, 0.001)
    w = STEPCAFControl_Writer()
    Interface_Static.SetCVal_s('write.step.unit', 'INCH' if unit == 'in' else 'MM')
    try:
        assert w.Transfer(doc, STEPControl_AsIs)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'part.step'
            assert w.Write(str(p)) == IFSelect_RetDone
            raw = p.read_bytes()
    finally:
        Interface_Static.SetCVal_s('write.step.unit', 'MM')
    assert (b"'INCH'" in raw) == (unit == 'in')
    return raw


def ba(theta_deg, r, t, k):
    return math.radians(abs(theta_deg)) * (r + k * t)


def cone_bend(alpha_deg=30.0, sweep_deg=100.0, rho0=20.0, rho1=60.0, L=25.0, t=1.5):
    """Two planar walls joined by an exact conical bend (tapered bend).

    The bend is a revolved meridian quad: sheet side A on the cone with apex
    at the origin (axis +Z, half-angle alpha) between slant rho0..rho1, and
    the opposite side B its exact normal offset by t away from the axis.
    Walls are tangent planes along the two boundary rulings, width L.
    A is concave (material outside), so the bend reads UP from side A.
    """
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.gp import gp_Ax1, gp_Pnt, gp_Dir
    a = math.radians(alpha_deg)
    g = Vector(math.sin(a), 0, math.cos(a))          # ruling at psi=0
    n_out = Vector(math.cos(a), 0, -math.sin(a))     # towards material
    A0, A1 = g * rho0, g * rho1
    B0, B1 = A0 + n_out * t, A1 + n_out * t
    quad = cq.Face.makeFromWires(cq.Wire.makePolygon([A0, A1, B1, B0], close=True))
    shell = cq.Solid(BRepPrimAPI_MakeRevol(quad.wrapped, gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), math.radians(sweep_deg)).Shape())

    def wall(sign):
        w = Vector(0, sign * L, 0)
        face = cq.Face.makeFromWires(cq.Wire.makePolygon([A0, A1, A1 + w, A0 + w], close=True))
        return cq.Solid.extrudeLinear(face, n_out * t)
    w1 = wall(-1)
    w2 = wall(+1).rotate(Vector(0, 0, 0), Vector(0, 0, 1), sweep_deg)
    s = shell.fuse(w1, w2).clean()
    assert s.isValid() and len(s.Solids()) == 1, 'cone fixture'
    return s.Solids()[0]


def cone_flat_area(alpha_deg, sweep_deg, rho0, rho1, L, t, k):
    a = math.radians(alpha_deg)
    beta = math.radians(sweep_deg) * math.sin(a)
    d = k * t / math.tan(a)
    return 2 * L * (rho1 - rho0) + beta / 2 * ((rho1 + d) ** 2 - (rho0 + d) ** 2), math.degrees(beta)


def as_nurbs(shape):
    """Re-encode every surface and curve as B-spline (as some exporters do)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
    out = cq.Shape.cast(BRepBuilderAPI_NurbsConvert(shape.wrapped, True).Shape())
    assert out.isValid() and {f.geomType() for f in out.Faces()} == {'BSPLINE'}
    return out.Solids()[0] if out.Solids() else out


def sharp_corner_bracket(L1=40.0, H=25.0, t=2.0, W=30.0, outer='sharp'):
    """Inside R=0 corner (solid-modelled bracket).  Inside mold lengths L1, H.

    outer='sharp' -> square outer corner; outer='round' -> outer radius t.
    """
    base = cq.Solid.makeBox(L1, W, t, Vector(0, 0, -t))
    wall = cq.Solid.makeBox(t, W, H, Vector(L1, 0, 0))
    parts = [base, wall]
    if outer == 'sharp':
        parts.append(cq.Solid.makeBox(t, W, t, Vector(L1, 0, -t)))
    else:
        cyl = cq.Solid.makeCylinder(t, W, Vector(L1, 0, 0), Vector(0, 1, 0))
        quad = cq.Solid.makeBox(t, W, t, Vector(L1, 0, -t))
        parts.append(cyl.intersect(quad))
    s = parts[0].fuse(*parts[1:]).clean()
    assert s.isValid() and len(s.Solids()) == 1
    return s.Solids()[0]


def sharp_box(W=60.0, D=40.0, H=20.0, t=1.5):
    """Open box with sharp inside corners everywhere (needs rips at corners)."""
    b = cq.Workplane('XY').box(W, D, H, centered=(True, True, False))
    s = b.faces('>Z').shell(-t).val()
    return s.Solids()[0]


def countersunk_bracket(side='near', r=2.5, rc=4.0, t=2.0):
    """Bracket whose base wall has a 90-degree countersunk hole.

    side='near': countersink opens on the sheet side A (top of the base,
    z=0); side='far': it opens on the opposite face (z=-t).
    """
    s = bracket(L1=40, L2=30, R=3, t=t, W=50)
    x, y = 15.0, 20.0
    through = cq.Solid.makeCylinder(r, t + 2, Vector(x, y, -t - 1))
    if side == 'near':
        csk = cq.Solid.makeCone(rc + 0.5, 0, rc + 0.5, Vector(x, y, 0.5), Vector(0, 0, -1))
    else:
        csk = cq.Solid.makeCone(rc + 0.5, 0, rc + 0.5, Vector(x, y, -t - 0.5), Vector(0, 0, 1))
    s = s.cut(through).cut(csk).clean()
    assert s.isValid() and len(s.Solids()) == 1
    return s.Solids()[0]


def dimpled_bracket(t=2.0, ro=8.0, zc=4.0):
    """Bracket with a pressed dimple in its base wall (z in [-t, 0])."""
    s = bracket(L1=40, L2=30, R=3, t=t, W=50)
    c = Vector(18, 25, zc)
    below = cq.Solid.makeBox(30, 40, 30, Vector(3, 5, -30))
    outer = cq.Solid.makeSphere(ro, c, angleDegrees1=-90).intersect(below)
    inner = cq.Solid.makeSphere(ro - t, c, angleDegrees1=-90).intersect(cq.Solid.makeBox(30, 40, 30, Vector(3, 5, -30 + 1e-9)))
    s = s.fuse(outer).cut(inner).clean()
    assert s.isValid() and len(s.Solids()) == 1
    return s.Solids()[0]


def elliptic_bend(a=12.0, b=7.0, L1=20.0, L2=25.0, t=1.5, W=30.0):
    """Variable-radius bend: quarter-ellipse sheet side, exact offset opposite side.

    Sheet side A (concave, inside of the bend): vertical wall x=a from
    y=-L1 to 0, quarter ellipse (a,0)->(0,b), horizontal wall y=b to x=-L2.
    Side B is the exact normal offset by t (Geom_OffsetCurve) away from the
    centre.  Extruded W along +Z.
    """
    from OCP.Geom import Geom_OffsetCurve, Geom_TrimmedCurve
    from OCP.BRep import BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.gp import gp_Dir
    arc = cq.Edge.makeEllipse(a, b, Vector(0, 0, 0), Vector(0, 0, 1), Vector(1, 0, 0), 0, 90)
    crv, f, l = BRep_Tool.Curve_s(arc.wrapped, 0.0, 0.0), arc._bounds()[0], arc._bounds()[1]
    off = Geom_OffsetCurve(Geom_TrimmedCurve(crv, f, l), t, gp_Dir(0, 0, 1))
    oarc = cq.Edge(BRepBuilderAPI_MakeEdge(off).Edge())
    p_a0, p_a1 = arc.startPoint(), arc.endPoint()
    p_b0, p_b1 = oarc.startPoint(), oarc.endPoint()
    assert abs((p_b0 - p_a0).Length - t) < 1e-9 and abs((p_b1 - p_a1).Length - t) < 1e-9
    E = cq.Edge.makeLine
    edges = [E(Vector(a, -L1, 0), p_a0), arc, E(p_a1, Vector(-L2, b, 0)), E(Vector(-L2, b, 0), Vector(-L2, b + t, 0)),
             E(Vector(-L2, b + t, 0), p_b1), oarc.reversed() if hasattr(oarc, 'reversed') else oarc,
             E(p_b0, Vector(a + t, -L1, 0)), E(Vector(a + t, -L1, 0), Vector(a, -L1, 0))]
    wire = cq.Wire.assembleEdges(edges)
    face = cq.Face.makeFromWires(wire)
    s = cq.Solid.extrudeLinear(face, Vector(0, 0, W))
    assert s.isValid()
    return s


def ellipse_quarter_length(a, b, n=200000):
    s, prev = 0.0, (a, 0.0)
    for k in range(1, n + 1):
        th = math.pi / 2 * k / n
        p = (a * math.cos(th), b * math.sin(th))
        s += math.dist(prev, p)
        prev = p
    return s


def rect_to_round(W=6 * 25.4, D=4 * 25.4, rc=0.75 * 25.4, R=1.25 * 25.4, H=4 * 25.4,
                  t=.0747 * 25.4, seam_deg=3.0):
    """Issue #81 case C analog: rounded W x D bottom, radius-R top circle H above.

    Sheet side A = the inner surface: four planar triangles and four
    oblique-cone corner patches (ruled between the bottom corner arc and the
    top quarter arc; tangent to the triangles by construction).  The seam is
    an angular gap of ``seam_deg`` through the middle of corner 0.  The shell
    is thickened outward by t with OpenCascade's exact offset.
    Returns (solid, info) where info has the A-side boundary data.
    """
    from OCP.BRepFill import BRepFill
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeThickSolid
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
    hx, hy = W / 2 - rc, D / 2 - rc
    corners = [(hx, hy, 0), (-hx, hy, 90), (-hx, -hy, 180), (hx, -hy, 270)]

    def top(a):
        return Vector(R * math.cos(math.radians(a)), R * math.sin(math.radians(a)), H)

    def bot(cx, cy, a):
        return Vector(cx + rc * math.cos(math.radians(a)), cy + rc * math.sin(math.radians(a)), 0)

    def cone(cx, cy, a, b):
        e1 = cq.Edge.makeThreePointArc(bot(cx, cy, a), bot(cx, cy, (a + b) / 2), bot(cx, cy, b))
        e2 = cq.Edge.makeThreePointArc(top(a), top((a + b) / 2), top(b))
        return cq.Face(BRepFill.Face_s(e1.wrapped, e2.wrapped))
    faces = []
    for k, (cx, cy, a0) in enumerate(corners):
        if k == 0:
            faces.append(cone(cx, cy, a0, a0 + 45 - seam_deg / 2))
            faces.append(cone(cx, cy, a0 + 45 + seam_deg / 2, a0 + 90))
        else:
            faces.append(cone(cx, cy, a0, a0 + 90))
        nx, ny, na = corners[(k + 1) % 4]
        p0, p1, apex = bot(cx, cy, a0 + 90), bot(nx, ny, na), top(a0 + 90)
        faces.append(cq.Face.makeFromWires(cq.Wire.makePolygon([p0, p1, apex], close=True)))
    sew = BRepBuilderAPI_Sewing(1e-6)
    for f in faces:
        sew.Add(f.wrapped)
    sew.Perform()
    shell = sew.SewedShape()
    mk = BRepOffsetAPI_MakeThickSolid()
    mk.MakeThickSolidBySimple(shell, t)
    mk.Build()
    solid = cq.Shape.cast(mk.Shape())
    solid = solid.Solids()[0] if solid.Solids() else solid
    if solid.Volume() < 0:
        solid = cq.Solid(solid.wrapped.Reversed())
    assert solid.isValid() and solid.Volume() > 0, 'transition solid invalid'
    return solid
