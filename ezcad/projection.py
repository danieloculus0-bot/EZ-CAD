"""Exact orthogonal projection of persistent native solid edge references.

Line endpoints and full circular curves are projected analytically. Display
samples are never used as geometry or as topology identities.
"""
import math
import cadquery as cq
from .topology import resolve_persistent
from OCP.BRepAdaptor import BRepAdaptor_Curve

TOL=1e-6

def project_edges(shape, context, refs, plane):
    if not isinstance(refs,list) or not 1<=len(refs)<=100:
        raise ValueError('Select 1–100 projected edges')
    out=[]
    used=[]
    def local(v):
        q=plane.toLocalCoords(v)
        return [q.x,q.y]
    for ref in refs:
        e=resolve_persistent(shape.Edges(),ref,context)
        if any(e.isSame(old) for old in used):
            raise ValueError('Duplicate projected edge')
        used.append(e)
        kind=e.geomType()
        if kind=='LINE':
            a,b=local(e.startPoint()),local(e.endPoint())
            out.append(dict(kind='point' if math.dist(a,b)<TOL else 'line',points=[a,b]))
        elif kind=='CIRCLE':
            curve=BRepAdaptor_Curve(e.wrapped)
            c=curve.Circle()
            if abs((curve.LastParameter()-curve.FirstParameter())-2*math.pi)>TOL:
                raise ValueError('Circular arcs are not yet supported by Project Geometry')
            def vec(p):return cq.Vector(p.X(),p.Y(),p.Z())
            center=vec(c.Location())
            a=local(center)
            u=local(center+vec(c.XAxis().Direction())*c.Radius())
            v=local(center+vec(c.YAxis().Direction())*c.Radius())
            u=[x-y for x,y in zip(u,a)];v=[x-y for x,y in zip(v,a)]
            determinant=u[0]*v[1]-u[1]*v[0]
            radius=math.hypot(*u)
            circle=(abs(math.hypot(*v)-radius)<TOL and abs(sum(x*y for x,y in zip(u,v)))<TOL and abs(determinant)>TOL)
            out.append(dict(kind='circle' if circle else 'ellipse' if abs(determinant)>TOL else 'collapsed_circle',
                            center=a,u=u,v=v,radius=radius if circle else None))
        else:
            raise ValueError('Project Geometry currently supports straight edges and full circles')
    return out

def linked_profile(sketch, curves):
    """Use a selected closed line loop or full parallel circle as exact profile."""
    if len(curves)==1 and curves[0]['kind']=='circle' and sketch.get('kind')=='circle':
        c=curves[0]
        return {**sketch,'x':c['center'][0],'y':c['center'][1],'r':c['radius']}
    if sketch.get('kind')!='polygon' or not all(c['kind']=='line' for c in curves) or len(curves)<3:
        raise ValueError('Use a polygon sketch for a closed line loop or a circle sketch for one projected circle')
    if sketch.get('constraints') or sketch.get('holes') or sketch.get('curve_loops'):
        raise ValueError('Linked projected profiles cannot have independent constraints or inner loops')
    pending=[c['points'] for c in curves]
    chain=list(pending.pop(0))
    while pending:
        matches=[(i,j) for i,p in enumerate(pending) for j in (0,1) if math.dist(chain[-1],p[j])<TOL]
        if len(matches)!=1:
            raise ValueError('Projected edges must form one unambiguous closed loop')
        i,j=matches[0]
        chain.append(pending.pop(i)[1-j])
    if math.dist(chain[0],chain[-1])>=TOL:
        raise ValueError('Projected edges do not close')
    from .sketch_validation import validate_polygon
    validate_polygon(chain[:-1],[])
    return {**sketch,'points':chain[:-1]}
