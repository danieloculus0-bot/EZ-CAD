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
        self.conic=('arc',tuple(center),math.dist(center,apex),tuple(points[0]),tuple(apex),tuple(points[-1]))


class ProjectedCircle(list):
    """Exact complete projected circle, independent of seam and tessellation."""
    def __init__(self, points, center, radius):
        super().__init__(points)
        x,y=center
        west=(x-radius,y);east=(x+radius,y);north=(x,y+radius);south=(x,y-radius)
        rounded=lambda p:tuple(round(v,7) for v in p)
        self.signature=tuple(map(rounded,(west,north,east,south)))
        self.conic=('circle',tuple(center),radius)
        self.snap_points={k:rounded(p) for k,p in zip(
            ('circle_center','tangent_left','tangent_top','tangent_right','tangent_bottom'),
            (center,west,north,east,south))}


def conic_attributes(curve,xy):
    """Exact paper-space circular geometry; polyline remains the preview fallback."""
    c=getattr(curve,'conic',None)
    if c is None:
        return {}
    kind,center,radius,*witnesses=c
    cx,cy=xy(center)
    r=math.dist((cx,cy),xy((center[0]+radius,center[1])))
    result={'data_conic':kind,'data_conic_center':f'{cx:.12g},{cy:.12g}','data_conic_radius':f'{r:.12g}'}
    if kind=='arc':
        result['data_conic_witnesses']=' '.join(f'{x:.12g},{y:.12g}' for x,y in map(xy,witnesses))
    return result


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
    return paths
