"""Stable native hole diameter references, validated against final B-rep.

Only part-document hole features with a surviving complete internal cylindrical
face are eligible. Never use a topology index or the feature's requested value
alone as a drawing measurement. Pattern instances and assembly occurrences
are deliberately not exposed until occurrence-level references are available.
"""
import math
import cadquery as cq
from OCP.BRepAdaptor import BRepAdaptor_Surface
from .parameters import resolve

TOL = 1e-5


def _measure(feature, role, solids):
    plane = cq.Plane.named(feature.get('plane', 'XY'))
    origin = plane.toWorldCoords(tuple(float(feature[k]) for k in ('x','y','offset')))
    direction = plane.zDir.multiply(-1)
    radius = float(feature['diameter' if role == 'bore' else 'head_diameter'])/2
    depth = float(feature['depth' if role == 'bore' else 'head_depth'])
    if not all(math.isfinite(v) and v > 0 for v in (radius,depth)):
        raise ValueError('Invalid hole dimensions')
    matches = []
    for solid in solids:
        for face in solid.Faces():
            if face.geomType() != 'CYLINDER':
                continue
            surface = BRepAdaptor_Surface(face.wrapped)
            cyl = surface.Cylinder()
            center = cq.Vector(cyl.Location().X(),cyl.Location().Y(),cyl.Location().Z())
            axis = cq.Vector(cyl.Axis().Direction().X(),cyl.Axis().Direction().Y(),cyl.Axis().Direction().Z())
            measured = cyl.Radius()
            if (abs(measured-radius)>TOL or abs(abs(axis.dot(direction))-1)>TOL
                    or (center-origin).cross(direction).Length>TOL):
                continue
            if abs(surface.LastUParameter()-surface.FirstUParameter()-2*math.pi)>TOL:
                continue
            bb = face.BoundingBox()
            corners = [cq.Vector(x,y,z) for x in (bb.xmin,bb.xmax)
                       for y in (bb.ymin,bb.ymax) for z in (bb.zmin,bb.zmax)]
            distances = [(p-origin).dot(direction) for p in corners]
            lo,hi = min(distances),max(distances)
            if lo < -TOL or hi > depth+TOL or hi-lo <= TOL:
                continue
            mid = origin+direction*((lo+hi)/2)
            # Verify bore orientation against the final material, rather than
            # mistaking a coaxial external boss for an internal hole.
            eps = min(measured/10, (hi-lo)/10, 1e-3)
            if eps <= 1e-7:
                continue
            def inside(p):
                return any(s.isInside(p,1e-7) for s in solids)
            if not all(not inside(mid+radial*(measured-eps)) and inside(mid+radial*(measured+eps))
                       for radial in (plane.xDir,plane.xDir.multiply(-1),plane.yDir,plane.yDir.multiply(-1))):
                continue
            matches.append((measured,lo,hi))
    if len(matches) != 1:
        raise ValueError('Hole reference has no unique surviving complete internal cylindrical face')
    measured,lo,hi = matches[0]
    center = origin+direction*lo
    normal = plane.zDir
    return {'feature_id':feature['id'],'role':role,'diameter_in':2*measured/25.4,
            'center_mm':list(center.toTuple()),'axis':list(normal.toTuple()),
            'cylindrical_span_in':(hi-lo)/25.4,'through':role=='bore' and bool(feature.get('through'))}


def references(model, shape=None):
    """List eligible stable feature/role pairs, including explicit exclusions."""
    from .kernel import rebuild
    resolved,_ = resolve(model)
    if any(f.get('type')=='component' and not f.get('suppressed') for f in resolved['features']):
        raise ValueError('Hole references currently require a native part document')
    # Holes that start at the part surface or run Through All are measured
    # at the entry and depth actually cut, not their stored nominal values.
    from .hole_extent import dynamic
    holes = {}
    if shape is None or any(f.get('type')=='hole' and dynamic(f) for f in resolved['features']):
        rebuilt = rebuild(resolved, holes)
        shape = rebuilt if shape is None else shape
    if shape is None:
        raise ValueError('Hole references require a rebuilt solid')
    solids = shape.Solids()
    if not solids:
        raise ValueError('Hole references require a rebuilt solid')
    eligible,excluded = [],[]
    for f in resolved['features']:
        if f.get('type')!='hole' or f.get('suppressed'):
            continue
        f = holes.get(f['id'], f)
        roles = ('bore','head') if f.get('hole_kind')=='counterbore' else ('bore',)
        for role in roles:
            try:
                eligible.append(_measure(f,role,solids))
            except ValueError as exc:
                excluded.append({'feature_id':f['id'],'role':role,'reason':str(exc)})
    return {'references':eligible,'excluded':excluded}


def resolve_reference(model, feature_id, role='bore', shape=None):
    """Re-resolve a stored feature/role pair; stale references fail closed."""
    if role not in ('bore','head') or not isinstance(feature_id,str) or not feature_id:
        raise ValueError('Invalid hole diameter reference')
    found = [r for r in references(model,shape)['references']
             if r['feature_id']==feature_id and r['role']==role]
    if len(found)!=1:
        raise ValueError('Stale or ambiguous hole diameter reference: '+feature_id)
    return found[0]
