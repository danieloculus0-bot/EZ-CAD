"""Exact modeling operations; reusable feature tools and explicit selection references."""
import math
import cadquery as cq

def val(v):
    v=float(v)
    if not math.isfinite(v) or abs(v)>1e6: raise ValueError('Invalid dimension')
    return v

def pos(v):
    v=val(v)
    if v<=0: raise ValueError('Dimension must be positive')
    return v

def axis(a):
    return {'X':(1,0,0),'Y':(0,1,0),'Z':(0,0,1)}[a]

def hole_tool(f):
    plane=cq.Plane.named(f.get('plane','XY'))
    origin=plane.toWorldCoords((val(f['x']),val(f['y']),val(f['offset'])))
    direction=plane.zDir.multiply(-1)
    r=pos(f['diameter'])/2; depth=pos(f['depth'])
    tool=cq.Solid.makeCylinder(r,depth,origin,direction)
    kind=f.get('hole_kind','plain')
    if kind=='counterbore':
        R=pos(f['head_diameter'])/2; h=pos(f['head_depth'])
        if R<=r or h>=depth: raise ValueError('Counterbore must be wider and shallower than hole')
        tool=tool.fuse(cq.Solid.makeCylinder(R,h,origin,direction)).clean()
    elif kind=='countersink':
        R=pos(f['head_diameter'])/2; angle=pos(f['included_angle'])
        if R<=r or angle>=180: raise ValueError('Invalid countersink diameter or angle')
        h=(R-r)/math.tan(math.radians(angle/2))
        if h>=depth: raise ValueError('Countersink deeper than hole')
        tool=tool.fuse(cq.Solid.makeCone(R,r,h,origin,direction)).clean()
    elif kind=='tapped':
        pitch=pos(f['pitch'])
        if pitch>=2*r: raise ValueError('Thread pitch exceeds drill diameter')
        if pos(f['major_diameter'])<=2*r: raise ValueError('Major diameter must exceed drill diameter')
    elif kind!='plain': raise ValueError('Unsupported hole type')
    return tool

def copies(f,tool):
    t=f['type']; a=axis(f.get('axis','X'))
    if t=='mirror':
        return [tool.mirror(a,tuple(v*val(f.get('offset',0)) for v in a))]
    count=val(f['count'])
    if not count.is_integer() or not 2<=count<=100: raise ValueError('Pattern count must be integer 2–100')
    n=int(count)
    if t=='linear_pattern':
        spacing=val(f['spacing'])
        if spacing==0: raise ValueError('Spacing cannot be zero')
        return [tool.translate(tuple(v*spacing*i for v in a)) for i in range(1,n)]
    angle=val(f['angle'])
    if not 0<abs(angle)<=360: raise ValueError('Pattern angle must be within ±360°')
    step=angle/(n if abs(angle)==360 else n-1)
    return [tool.rotate((0,0,0),a,step*i) for i in range(1,n)]

def combine(shape,tool,operation):
    if operation=='cut':
        if shape is None: raise ValueError('Cut requires existing solid')
        result=shape.cut(tool).clean()
        if shape.Volume()-result.Volume()<1e-9: raise ValueError('Cut does not intersect solid')
        return result
    if operation!='join': raise ValueError('Invalid operation')
    return tool if shape is None else shape.fuse(tool).clean()

def reference(obj):
    measure=obj.Length() if isinstance(obj,cq.Edge) else obj.Area()
    return {'kind':obj.geomType(),'center':list(obj.Center().toTuple()),'measure':measure}

def resolve(objects,ref):
    if not isinstance(ref,dict): raise ValueError('Invalid selection reference')
    matches=[]
    for o in objects:
        r=reference(o)
        if r['kind']==ref['kind'] and abs(r['measure']-float(ref['measure']))<1e-5 and math.dist(r['center'],ref['center'])<1e-5:
            matches.append(o)
    if len(matches)!=1: raise ValueError('Selected geometry changed or is ambiguous; reselect')
    return matches[0]

def sheet_dimensions(f):
    t=pos(f['thickness']); r=pos(f['radius']); w=pos(f['width']); a=pos(f['base']); b=pos(f['flange']); k=val(f['k_factor'])
    if not 0<=k<=1: raise ValueError('K factor must be 0–1')
    return t,r,w,a,b,k

def sheet_solid(f):
    t,r,w,a,b,k=sheet_dimensions(f); R=r+t; q=math.sqrt(.5)
    return (cq.Workplane('XZ').moveTo(-a,0).lineTo(0,0)
        .threePointArc((R*q,R*(1-q)),(R,R)).lineTo(R,R+b).lineTo(r,R+b).lineTo(r,R)
        .threePointArc((r*q,R-r*q),(0,t)).lineTo(-a,t).close().extrude(w).val())

def sheet_flat(f):
    t,r,w,a,b,k=sheet_dimensions(f)
    return cq.Workplane('XY').rect(a+b+math.pi/2*(r+k*t),w)

def component_solid(f,rebuild):
    doc=f['document']
    if any(x.get('type')=='component' for x in doc.get('features',[])): raise ValueError('Nested assemblies not supported')
    s=rebuild(doc)
    if s is None: raise ValueError('Empty component')
    for a,key in [('X','rx'),('Y','ry'),('Z','rz')]:
        s=s.rotate((0,0,0),axis(a),val(f.get(key,0)))
    return s.translate(tuple(val(f.get(k,0)) for k in ('tx','ty','tz')))

def move_copy(shape, feature):
    """Rigid placement of the current native result, without tessellation.

    Copy is deliberately restricted to a single input solid and a strictly
    disjoint destination. Neither overlapping nor touching copies are silently
    fused, and multibody copies never guess which body the user meant.
    """
    import math
    import cadquery as cq
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    if shape is None or not shape.Solids():
        raise ValueError('Move/Copy requires native solid geometry')
    operation=feature.get('action','move')
    pivot=feature.get('pivot','origin')
    if operation not in ('move','copy') or pivot not in ('origin','center'):
        raise ValueError('Invalid Move/Copy operation or pivot')
    def number(key):
        v=float(feature.get(key,0))
        if not math.isfinite(v) or abs(v)>1e6:
            raise ValueError('Invalid Move/Copy dimension: '+key)
        return v
    origin=shape.Center() if pivot=='center' else cq.Vector(0,0,0)
    result=shape
    # Fixed world axes, X then Y then Z, then world translation.
    for key,axis in zip(('rx','ry','rz'),((1,0,0),(0,1,0),(0,0,1))):
        a=number(key)%360
        if a:
            result=result.rotate(origin,origin+cq.Vector(*axis),a)
    result=result.translate(cq.Vector(*(number(key) for key in ('tx','ty','tz'))))
    if not result.isValid() or len(result.Solids())!=len(shape.Solids()):
        raise ValueError('Invalid rigid transformation')
    if operation=='move':
        return result
    if len(shape.Solids())!=1:
        raise ValueError('Copy requires exactly one input solid; use a body-specific workflow for multibody parts')
    separation=BRepExtrema_DistShapeShape(shape.wrapped,result.wrapped)
    separation.Perform()
    if not separation.IsDone() or separation.Value()<=1e-6 or separation.InnerSolution():
        raise ValueError('Copy must be separated from its source; overlapping or touching solids are not copied')
    # Containment is rejected even if the nearest boundary is separated.
    if shape.intersect(result).Volume()>1e-9:
        raise ValueError('Copy overlaps its source')
    return cq.Compound.makeCompound([shape,result])

def extrusion_solid(wp, feature, shape=None, context=None):
    """Build one exact prism across the selected sketch plane.

    Legacy signed one-sided depth remains unchanged. Symmetric distance is
    total thickness; two-sided distances are positive extents on each side.
    """
    mode=feature.get('extent','one_side')
    taper=val(feature.get('taper',0))
    if abs(taper)>=89:raise ValueError('Taper angle must be between -89 and 89 degrees')
    if taper and mode!='one_side':
        raise ValueError('Taper currently supports one-sided distance only')
    if mode=='one_side':
        d=val(feature['distance'])
        if d==0:raise ValueError('Extrusion distance cannot be zero')
        return wp.extrude(d,combine=False,taper=taper).val()
    if mode in ('through_all','to_face'):
        if shape is None:raise ValueError('Termination requires existing native solid geometry')
        if mode=='through_all':
            if feature.get('operation')!='cut':raise ValueError('Through All currently supports cuts only')
            from itertools import product
            from .topology import _bounds
            lo,hi=_bounds(shape)
            normal=wp.plane.zDir
            direction=feature.get('direction','forward')
            if direction not in ('forward','reverse','both'):raise ValueError('Unknown Through All direction')
            values=[(cq.Vector(*xyz)-wp.plane.origin).dot(normal) for xyz in product(*zip(lo,hi))]
            margin=1.0
            front=max(0,max(values)+margin)
            back=max(0,-min(values)+margin)
            if direction=='forward':return wp.extrude(pos(front),combine=False).val()
            if direction=='reverse':return wp.extrude(-pos(back),combine=False).val()
            return wp.extrude(pos(front+back),combine=False).val().translate(normal.multiply(-back))
        from .topology import resolve_persistent
        face=resolve_persistent(shape.Faces(),feature.get('termination_face'),context)
        if face.geomType()!='PLANE' or abs(abs(face.normalAt().dot(wp.plane.zDir))-1)>1e-7:
            raise ValueError('To Face requires a planar face parallel to the sketch')
        d=(face.Center()-wp.plane.origin).dot(wp.plane.zDir)
        if abs(d)<1e-6:raise ValueError('Termination face lies on the sketch plane')
        # Explicit planar extension, not a claim of arbitrary curved-face trimming.
        return wp.extrude(val(d),combine=False).val()
    if mode=='symmetric':
        d=pos(feature['distance'])
        back=d/2
    elif mode=='two_sided':
        front=pos(feature['distance'])
        back=pos(feature['back_distance'])
        d=pos(front+back)
    else:
        raise ValueError('Unknown extrusion extent')
    return wp.extrude(d,combine=False).val().translate(wp.plane.zDir.multiply(-back))

def unequal_chamfer(shape, edge, face, size, second):
    """Exact two-distance chamfer with explicit adjacent planar reference face."""
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer
    if edge.geomType()!='LINE' or face.geomType()!='PLANE':
        raise ValueError('Two-distance chamfer requires a straight edge and planar reference face')
    adjacent=[f for f in shape.Faces() if any(e.isSame(edge) for e in f.Edges())]
    if len(adjacent)!=2 or any(f.geomType()!='PLANE' for f in adjacent) or not any(f.isSame(face) for f in adjacent):
        raise ValueError('Select one of the two adjacent planar faces for the chamfer')
    maker=BRepFilletAPI_MakeChamfer(shape.wrapped)
    maker.Add(pos(size),pos(second),edge.wrapped,face.wrapped)
    maker.Build()
    if not maker.IsDone():raise ValueError('Two-distance chamfer could not be built')
    result=cq.Shape.cast(maker.Shape())
    if not result.isValid():raise ValueError('Two-distance chamfer produced invalid geometry')
    return result
