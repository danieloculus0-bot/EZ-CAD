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
            'cylindrical_span_in':(hi-lo)/25.4, 'start_mm':lo,'end_mm':hi,
            'through':role=='bore' and bool(feature.get('through'))}


def manufacturing_geometry(feature,bore,solids,head=None):
    """Conservative final-shape validation of entry, bottom and exit.
    No thread callout: native tapped geometry is a drill cylinder only.
    """
    if feature.get('hole_kind','plain')=='tapped' or len(solids)!=1:
        raise ValueError('Manufacturing callout requires a single solid and modeled hole geometry')
    solid=solids[0]
    plane=cq.Plane.named(feature.get('plane','XY'))
    origin=plane.toWorldCoords(tuple(float(feature[k]) for k in ('x','y','offset')))
    direction=plane.zDir.multiply(-1)
    radius=bore['diameter_in']*25.4/2
    lo,hi=bore['start_mm'],bore['end_mm']
    kind=feature.get('hole_kind','plain')
    def axial(p):
        return (p-origin).dot(direction)
    def rim(edge,depth,r):
        if edge.geomType()!='CIRCLE' or abs(edge.Length()-2*math.pi*r)>max(TOL,r*TOL):
            return False
        return all(abs(axial(p)-depth)<=TOL and abs((p-origin-direction*depth).Length-r)<=TOL
                   for p in (edge.positionAt(i/8) for i in range(8)))
    def planar_rim(depth,r,filled):
        for face in solid.Faces():
            if face.geomType()!='PLANE' or not any(rim(edge,depth,r) for edge in face.Edges()):
                continue
            # Confirm disk vs annular boundary through actual face topology.
            from OCP.BRepClass import BRepClass_FaceClassifier
            from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
            p=origin+direction*depth
            cls=BRepClass_FaceClassifier(face.wrapped,p.toPnt(),TOL)
            if cls.State()==(TopAbs_IN if filled else TopAbs_OUT):
                return True
        return False
    extra={}
    entry_radius=radius
    if kind=='counterbore':
        if head is None or abs(head['start_mm'])>TOL or abs(head['end_mm']-lo)>TOL:
            raise ValueError('Counterbore shoulder is not verified')
        entry_radius=head['diameter_in']*25.4/2
        extra={'head_diameter_in':head['diameter_in'],'head_depth_in':head['end_mm']/25.4}
    elif kind=='countersink':
        entry_radius=float(feature['head_diameter'])/2
        matches=[]
        for face in solid.Faces():
            if face.geomType()!='CONE':
                continue
            surf=BRepAdaptor_Surface(face.wrapped);cone=surf.Cone()
            angle=2*abs(math.degrees(cone.SemiAngle()))
            axis=cq.Vector(*[getattr(cone.Axis().Direction(),k)() for k in ('X','Y','Z')])
            if abs(abs(axis.dot(direction))-1)>TOL or abs(surf.LastUParameter()-surf.FirstUParameter()-2*math.pi)>TOL:
                continue
            if not any(rim(e,0,entry_radius) for e in face.Edges()) or not any(rim(e,lo,radius) for e in face.Edges()):
                continue
            if abs(angle-float(feature['included_angle']))>TOL or abs(lo-(entry_radius-radius)/math.tan(math.radians(angle/2)))>TOL:
                continue
            matches.append(angle)
        if len(matches)!=1:
            raise ValueError('Countersink cone is not uniquely verified')
        extra={'head_diameter_in':2*entry_radius/25.4,'included_angle_deg':matches[0]}
    elif abs(lo)>TOL:
        raise ValueError('Plain bore entry does not match feature origin')
    if not planar_rim(0,entry_radius,False):
        raise ValueError('Hole entry rim does not meet a planar material face')
    if planar_rim(hi,radius,True):
        termination='blind'
    elif planar_rim(hi,radius,False):
        # Exact solid/cylinder intersection downstream rules out an internal
        # cavity or another wall in the projected bore, not just sample rays.
        bb=solid.BoundingBox()
        end=max(axial(cq.Vector(x,y,z)) for x in (bb.xmin,bb.xmax) for y in (bb.ymin,bb.ymax) for z in (bb.zmin,bb.zmax))
        if end>hi+TOL:
            if radius<=1e-6:raise ValueError('Bore too small to verify exit')
            tool=cq.Solid.makeCylinder(radius-1e-6,end-hi+1,origin+direction*(hi+TOL),direction)
            if solid.intersect(tool).Volume()>1e-9:
                raise ValueError('Bore exit has downstream material')
        termination='through'
    else:
        raise ValueError('Hole termination is not verified')
    return dict(kind=kind,termination=termination,**({'depth_in':hi/25.4} if termination=='blind' else {}),**extra)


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
        rebuilt = rebuild(resolved, holes=holes)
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
    by_key={(r['feature_id'],r['role']):r for r in eligible}
    for f in resolved['features']:
        bore=by_key.get((f.get('id'),'bore'))
        if bore is None:continue
        try:
            bore['manufacturing']=manufacturing_geometry(holes.get(f['id'],f),bore,solids,by_key.get((f['id'],'head')))
        except (ValueError,RuntimeError):
            pass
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
