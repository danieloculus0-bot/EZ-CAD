"""Orthographic hidden-line projection of posed native B-rep geometry.

Returned paths are in model millimetres in the supplied drawing basis.
The kernel determines visibility; discretization affects display only.
"""
import math
import cadquery as cq
from OCP.BRepLib import BRepLib
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt


class ProjectedSemicircle(list):
    """Display samples plus exact native circular-arc reference geometry."""
    def __init__(self, points, center, apex):
        super().__init__(points)
        endpoints=sorted(tuple(round(v,7) for v in p) for p in (points[0],points[-1]))
        self.signature=(endpoints[0],tuple(round(v,7) for v in apex),endpoints[1])
        self.center=tuple(round(v,7) for v in center)
        self.apex=tuple(round(v,7) for v in apex)


class ProjectedCircle(list):
    """Exact complete projected circle, independent of seam and tessellation."""
    def __init__(self, points, center, radius):
        super().__init__(points)
        x,y=center
        west=(x-radius,y);east=(x+radius,y);north=(x,y+radius);south=(x,y-radius)
        rounded=lambda p:tuple(round(v,7) for v in p)
        self.signature=tuple(map(rounded,(west,north,east,south)))
        self.snap_points={k:rounded(p) for k,p in zip(
            ('circle_center','tangent_left','tangent_top','tangent_right','tangent_bottom'),
            (center,west,north,east,south))}


def _semicircle(edge, points):
    if edge.geomType()!='CIRCLE':
        return points
    circle=BRepAdaptor_Curve(edge.wrapped).Circle()
    radius=circle.Radius()
    loc=circle.Location()
    center=(loc.X(),loc.Y())
    if radius<=1e-6:
        return points
    tol=max(1e-6,radius*1e-7)
    if abs(edge.Length()-2*math.pi*radius)<=tol and math.dist(points[0],points[-1])<=tol:
        if all(abs(math.dist(center,p)-radius)<=tol for p in points):
            return ProjectedCircle(points,center,radius)
    if abs(edge.Length()-math.pi*radius)>tol:
        return points
    # Exact kernel arc midpoint, not a bounding box or tessellation extremum.
    apex=edge.positionAt(.5).toTuple()[:2]
    if abs(math.dist(center,apex)-radius)>1e-6 or math.dist(center,tuple((a+b)/2 for a,b in zip(points[0],points[-1])))>1e-6:
        return points
    return ProjectedSemicircle(points,center,apex)


def _segment_distance(p, a, b):
    ax, ay = a; bx, by = b
    dx, dy = bx-ax, by-ay
    den = dx*dx+dy*dy
    t = 0.0 if den <= 0 else max(0.0, min(1.0, ((p[0]-ax)*dx+(p[1]-ay)*dy)/den))
    return math.hypot(p[0]-ax-t*dx, p[1]-ay-t*dy)


def suppress_coincident_hidden(visible, hidden, tol=1e-6):
    """Drop hidden portions drawn on top of visible lines.

    Drafting practice (ASME Y14.2): a visible line takes precedence over a
    coincident hidden line. HLR reports the back edges of a prism exactly
    under its front outline, which otherwise prints dashed lines over every
    silhouette. Straight hidden edges are trimmed by exact interval
    subtraction against collinear visible segments; sampled curves drop the
    chords that lie on visible geometry within their own chord sagitta.
    """
    segments = [(line[i], line[i+1]) for line in visible for i in range(len(line)-1)
                if math.dist(line[i], line[i+1]) > tol]
    if not segments or not hidden:
        return list(hidden)
    xs = [p[0] for a, b in segments for p in (a, b)]
    ys = [p[1] for a, b in segments for p in (a, b)]
    size = max(max(xs)-min(xs), max(ys)-min(ys), 1.0)
    eps = max(tol, size*1e-9)

    def near_visible(point, radius):
        return any(_segment_distance(point, a, b) <= radius for a, b in segments)

    out = []
    for path in hidden:
        if len(path) == 2:
            p, q = path
            length = math.dist(p, q)
            if length <= eps:
                continue
            ux, uy = (q[0]-p[0])/length, (q[1]-p[1])/length
            covered = []
            for a, b in segments:
                # Both visible endpoints on the hidden line's carrier.
                da = abs((a[0]-p[0])*uy-(a[1]-p[1])*ux)
                db = abs((b[0]-p[0])*uy-(b[1]-p[1])*ux)
                if da > eps or db > eps:
                    continue
                ta = ((a[0]-p[0])*ux+(a[1]-p[1])*uy)
                tb = ((b[0]-p[0])*ux+(b[1]-p[1])*uy)
                lo, hi = max(0.0, min(ta, tb)), min(length, max(ta, tb))
                if hi-lo > eps:
                    covered.append((lo, hi))
            if not covered:
                out.append(path)
                continue
            covered.sort()
            cursor = 0.0
            for lo, hi in covered:
                if lo-cursor > eps:
                    out.append([(p[0]+ux*cursor, p[1]+uy*cursor), (p[0]+ux*lo, p[1]+uy*lo)])
                cursor = max(cursor, hi)
            if length-cursor > eps:
                out.append([(p[0]+ux*cursor, p[1]+uy*cursor), q])
            continue
        keep = []
        for i in range(len(path)-1):
            a, b = path[i], path[i+1]
            chord = math.dist(a, b)
            radius = max(eps, .02*chord)
            mid = ((a[0]+b[0])/2, (a[1]+b[1])/2)
            keep.append(not (near_visible(a, radius) and near_visible(b, radius) and near_visible(mid, radius)))
        if all(keep):
            out.append(path)
            continue
        run = None
        for i, kept in enumerate(keep):
            if kept:
                run = run or [path[i]]
                run.append(path[i+1])
            elif run:
                out.append(run)
                run = None
        if run:
            out.append(run)
    return out


def project_edges(shapes, basis, *, max_edges=4000):
    """Return visible and hidden paths, including silhouette edges."""
    x, y = (cq.Vector(*axis) for axis in basis)
    if abs(x.Length-1) > 1e-8 or abs(y.Length-1) > 1e-8 or abs(x.dot(y)) > 1e-8:
        raise ValueError('Drawing basis must be orthonormal')
    shapes = list(shapes)
    if not shapes:
        raise ValueError('Projection requires geometry')
    normal = x.cross(y)
    algo = HLRBRep_Algo()
    algo.Add(cq.Compound.makeCompound(shapes).wrapped)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(), gp_Dir(*normal.toTuple()), gp_Dir(*x.toTuple()))))
    algo.Update()
    algo.Hide()
    result = HLRBRep_HLRToShape(algo)
    paths = {'visible': [], 'hidden': []}
    count = 0
    for name, compounds in (
        ('visible', (result.VCompound(), result.Rg1LineVCompound(), result.OutLineVCompound())),
        ('hidden', (result.HCompound(), result.OutLineHCompound())),
    ):
        for compound in compounds:
            if compound.IsNull():
                continue
            BRepLib.BuildCurves3d_s(compound, 1e-7)
            for edge in cq.Shape.cast(compound).Edges():
                count += 1
                if count > max_edges:
                    raise ValueError('Projected drawing edge budget exceeded')
                segments = 1 if edge.geomType() == 'LINE' else 64
                points = [edge.positionAt(i/segments).toTuple()[:2] for i in range(segments+1)]
                if not all(math.isfinite(v) for p in points for v in p):
                    raise ValueError('Nonfinite projected drawing geometry')
                if any(math.dist(points[0], p) > 1e-8 for p in points[1:]):
                    paths[name].append(_semicircle(edge,points))
    if not paths['visible']:
        raise ValueError('Projection has no visible edges')
    paths['hidden'] = suppress_coincident_hidden(paths['visible'], paths['hidden'])
    return paths
