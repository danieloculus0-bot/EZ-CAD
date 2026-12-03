"""Orthographic hidden-line projection of posed native B-rep geometry.

Returned paths are in model millimetres in the supplied drawing basis.
The kernel determines visibility; discretization affects display only.
"""
import math
import cadquery as cq
from OCP.BRepLib import BRepLib
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt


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
                    paths[name].append(points)
    if not paths['visible']:
        raise ValueError('Projection has no visible edges')
    return paths
