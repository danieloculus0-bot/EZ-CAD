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


def dimpled_plate(t=1.0):
    """A sheet with a spherical forming feature: nondevelopable."""
    s = cq.Solid.makeBox(60, 60, t)
    dome = cq.Solid.makeSphere(10, Vector(30, 30, -6))
    s = s.fuse(dome).cut(cq.Solid.makeSphere(10 - t, Vector(30, 30, -6))).clean()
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
