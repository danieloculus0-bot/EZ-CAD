"""Uniform periodic cubic B-spline with explicit editable control poles."""
import math
import cadquery as cq
from OCP.Geom import Geom_BSplineCurve
from OCP.TColgp import TColgp_Array1OfPnt
from OCP.TColStd import TColStd_Array1OfReal,TColStd_Array1OfInteger
from OCP.gp import gp_Pnt
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge

def spline_profile(wp,poles):
    if not isinstance(poles,list) or not 4<=len(poles)<=100:
        raise ValueError('Closed cubic spline requires 4–100 control points')
    for p in poles:
        if not isinstance(p,list) or len(p)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e6 for v in p):
            raise ValueError('Invalid spline control point')
    if any(math.dist(a,b)<1e-6 for a,b in zip(poles,poles[1:]+poles[:1])):
        raise ValueError('Consecutive spline control points must be distinct')
    n=len(poles)
    points=TColgp_Array1OfPnt(1,n)
    knots=TColStd_Array1OfReal(1,n+1)
    mults=TColStd_Array1OfInteger(1,n+1)
    for i,p in enumerate(poles,1):
        points.SetValue(i,gp_Pnt(*wp.plane.toWorldCoords(tuple(p)).toTuple()))
    for i in range(1,n+2):
        knots.SetValue(i,float(i-1));mults.SetValue(i,1)
    curve=Geom_BSplineCurve(points,knots,mults,3,True)
    edge=cq.Edge(BRepBuilderAPI_MakeEdge(curve).Edge())
    wire=cq.Wire.assembleEdges([edge])
    face=cq.Face.makeFromWires(wire)
    if not wire.IsClosed() or not wire.isValid() or not face.isValid() or face.Area()<=1e-9:
        raise ValueError('Spline does not form a valid closed planar profile')
    return wp.newObject([wire]).toPending()
