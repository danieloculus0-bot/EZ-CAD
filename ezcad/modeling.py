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

def hole_tool(f,lead=0.):
    """Cutting tool for a hole entering at ``offset`` along -plane normal.

    ``lead`` extends the shaft (and any counterbore or countersink head
    diameter) above the entry as one continuous cylinder. Building the lead
    as a separate fused cylinder leaves a cleaned seam that made OCCT
    booleans silently remove nothing for some patterned copies.
    """
    plane=cq.Plane.named(f.get('plane','XY'))
    origin=plane.toWorldCoords((val(f['x']),val(f['y']),val(f['offset'])))
    direction=plane.zDir.multiply(-1)
    lead=float(lead)
    if not math.isfinite(lead) or lead<0: raise ValueError('Invalid hole lead')
    start=origin.add(plane.zDir.multiply(lead))
    r=pos(f['diameter'])/2; depth=pos(f['depth'])
    tool=cq.Solid.makeCylinder(r,depth+lead,start,direction)
    kind=f.get('hole_kind','plain')
    if kind=='counterbore':
        R=pos(f['head_diameter'])/2; h=pos(f['head_depth'])
        if R<=r or h>=depth: raise ValueError('Counterbore must be wider and shallower than hole')
        tool=tool.fuse(cq.Solid.makeCylinder(R,h+lead,start,direction)).clean()
    elif kind=='countersink':
        R=pos(f['head_diameter'])/2; angle=pos(f['included_angle'])
        if R<=r or angle>=180: raise ValueError('Invalid countersink diameter or angle')
        h=(R-r)/math.tan(math.radians(angle/2))
        if h>=depth: raise ValueError('Countersink deeper than hole')
        tool=tool.fuse(cq.Solid.makeCone(R,r,h,origin,direction))
        if lead:
            tool=tool.fuse(cq.Solid.makeCylinder(R,lead,start,direction))
        tool=tool.clean()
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
    # Optional pattern center: a bolt circle need not sit on the global origin.
    center=f.get('center',[0,0,0])
    if not isinstance(center,(list,tuple)) or len(center)!=3:
        raise ValueError('Pattern center must be [x, y, z]')
    c=tuple(val(v) for v in center)
    end=tuple(c[k]+a[k] for k in range(3))
    return [tool.rotate(c,end,step*i) for i in range(1,n)]

FUZZY_MM=1e-6


def _occt_boolean(kind,shape,tool,fuzzy=FUZZY_MM):
    """Direct OCCT Boolean with a small fuzzy tolerance."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.TopTools import TopTools_ListOfShape
    op=(BRepAlgoAPI_Fuse if kind=='join' else BRepAlgoAPI_Cut)()
    a=TopTools_ListOfShape();a.Append(shape.wrapped)
    b=TopTools_ListOfShape();b.Append(tool.wrapped)
    op.SetArguments(a);op.SetTools(b);op.SetFuzzyValue(fuzzy);op.Build()
    if not op.IsDone() or op.Shape().IsNull():
        return None
    return cq.Shape.cast(op.Shape()).clean()


def _boolean(kind,shape,tool):
    """Join or cut with a validated fallback.

    CadQuery's Boolean wrapper occasionally returns a null shape for valid
    touching or coincident inputs (for example a boss whose axis lies in a
    face plane). Retry once with a direct OCCT Boolean at a 1e-6 mm fuzzy
    tolerance and accept it only if it is a valid solid whose volume lies
    within the bounds the operation implies; otherwise explain the failure.
    """
    try:
        result=(shape.fuse(tool) if kind=='join' else shape.cut(tool)).clean()
        if result.isValid() and result.Solids():
            return result
    except (ValueError,RuntimeError,AttributeError):
        result=None
    retry=_occt_boolean(kind,shape,tool)
    if retry is not None and retry.isValid() and retry.Solids():
        a,b,v=shape.Volume(),tool.Volume(),retry.Volume()
        eps=1e-6*max(a,b,1.)
        bounded=(max(a,b)-eps<=v<=a+b+eps) if kind=='join' else (max(0.,a-b)-eps<=v<=a+eps)
        if bounded:
            return retry
    raise ValueError('The geometry kernel could not '+('join' if kind=='join' else 'cut')+' this feature with the part '
                     '(usually exactly coincident or tangent faces); change a dimension slightly or the feature extent')


def combine(shape,tool,operation):
    if operation=='cut':
        if shape is None: raise ValueError('Cut requires existing solid')
        result=_boolean('cut',shape,tool)
        if shape.Volume()-result.Volume()<1e-9: raise ValueError('Cut does not intersect solid')
        return result
    if operation=='new_body':
        return tool if shape is None else cq.Compound.makeCompound(shape.Solids()+tool.Solids())
    if operation!='join': raise ValueError('Invalid operation')
    return tool if shape is None else _boolean('join',shape,tool)

def targeted_cut(shape, tool, source):
    """Select a body by exact positive-volume overlap with its additive origin.
    Never select by solid index, centroid proximity, or enumeration order.
    """
    if shape is None:
        raise ValueError('Targeted cut requires an existing solid')
    bodies=shape.Solids()
    matches=[i for i,b in enumerate(bodies) if b.intersect(source).Volume()>1e-7]
    if len(matches)!=1:
        raise ValueError('Body target is missing or ambiguous; restore or reselect its additive feature')
    i=matches[0]
    cut=combine(bodies[i],tool,'cut')
    remaining=[b for j,b in enumerate(bodies) if j!=i]+cut.Solids()
    if not cut.Solids():
        raise ValueError('Targeted cut would remove the complete target body')
    return remaining[0] if len(remaining)==1 else cq.Compound.makeCompound(remaining)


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

def body_boolean(shape, source, tool, operation):
    """Resolve still-independent bodies by exact OCCT identity, not overlap."""
    if shape is None or operation not in ('union','cut','intersection'):
        raise ValueError('Invalid body Boolean')
    bodies=shape.Solids()
    def find(original):
        original=original.Solids()
        if len(original)!=1:raise ValueError('Boolean operand must be a single solid')
        matches=[i for i,b in enumerate(bodies) if b.isSame(original[0])]
        if len(matches)!=1:raise ValueError('Boolean body identity changed; select an independent body')
        return matches[0]
    i,j=find(source),find(tool)
    if i==j:raise ValueError('Boolean operands must be distinct bodies')
    a,b=bodies[i],bodies[j]
    result={'union':a.fuse,'cut':a.cut,'intersection':a.intersect}[operation](b).clean()
    if not result.isValid() or not result.Solids() or result.Volume()<=1e-9:
        raise ValueError('Boolean produced no valid solid')
    if operation=='cut' and a.Volume()-result.Volume()<1e-9:
        raise ValueError('Boolean cut does not intersect target')
    remaining=[v for index,v in enumerate(bodies) if index not in (i,j)]+result.Solids()
    return (remaining[0] if len(remaining)==1 else cq.Compound.makeCompound(remaining)),result

def split_body(shape, plane):
    """Exact B-rep plane split of one native solid; conserve material."""
    if shape is None or len(shape.Solids())!=1:
        raise ValueError('Split Body currently requires exactly one solid')
    from itertools import product
    from .topology import _bounds
    lo,hi=_bounds(shape)
    local=[plane.toLocalCoords(cq.Vector(*v)) for v in product(*zip(lo,hi))]
    span=2*(max(max(abs(v.x),abs(v.y)) for v in local)+1)
    cutter=cq.Face.makePlane(span,span,plane.origin,plane.zDir)
    result=shape.split(cutter)
    solids=result.Solids()
    if len(solids)<2 or not result.isValid() or any(s.Volume()<=1e-9 for s in solids):
        raise ValueError('Construction plane must split the solid into valid pieces')
    if not math.isclose(sum(s.Volume() for s in solids),shape.Volume(),rel_tol=1e-8,abs_tol=1e-6):
        raise ValueError('Split failed material conservation')
    return cq.Compound.makeCompound(solids)

def press_pull(shape,face,distance,offset_only=False):
    """Move a planar face of a single prismatic solid along its outward normal.

    Signed offset is exact only when adjacent faces are planar and normal to
    the selected face. Press Pull uses the same validated local prism operation.
    Other surface treatments must use a future general offset kernel.
    """
    d=val(distance)
    if not d:raise ValueError('Face movement cannot be zero')
    if shape is None or len(shape.Solids())!=1 or face.geomType()!='PLANE':
        raise ValueError('Face movement requires one solid and a planar face')
    n=face.normalAt()
    adjacent=[f for f in shape.Faces() if not f.isSame(face) and any(e.isSame(a) for e in face.Edges() for a in f.Edges())]
    if not adjacent or any(f.geomType()!='PLANE' or abs(f.normalAt().dot(n))>1e-7 for f in adjacent):
        raise ValueError('Face movement requires perpendicular planar adjacent faces')
    tool=cq.Solid.extrudeLinear(face.outerWire(),face.innerWires(),n.multiply(d))
    result=(shape.fuse(tool) if d>0 else shape.cut(tool)).clean()
    if not result.isValid() or len(result.Solids())!=1:
        raise ValueError('Face movement must retain one valid solid')
    expected=shape.Volume()+d*face.Area()
    if expected<=1e-9 or not math.isclose(result.Volume(),expected,rel_tol=1e-8,abs_tol=1e-6):
        raise ValueError('Face movement intersects or extends beyond available material')
    return result

def reinforcement(shape, plane, feature):
    """Finite-width straight rib or multi-segment web on a construction plane."""
    if shape is None or len(shape.Solids())!=1:raise ValueError('Reinforcement requires one existing solid')
    segments=feature.get('segments',[])
    n=len(segments)
    if not 1<=n<=50 or feature['type']=='rib' and n!=1:
        raise ValueError('Rib requires one segment; Web requires 1–50 segments')
    thickness=pos(feature['thickness']);depth=val(feature['distance'])
    if not depth:raise ValueError('Reinforcement depth cannot be zero')
    strips=[]
    for a,b in segments:
        if len(a)!=2 or len(b)!=2:raise ValueError('Expected two local XY endpoints')
        a,b=tuple(map(val,a)),tuple(map(val,b))
        dx,dy=b[0]-a[0],b[1]-a[1];l=math.hypot(dx,dy)
        if l<1e-7:raise ValueError('Reinforcement segment is degenerate')
        u,v=-dy*thickness/(2*l),dx*thickness/(2*l)
        strip=cq.Workplane(plane).polyline([(a[0]+u,a[1]+v),(b[0]+u,b[1]+v),
            (b[0]-u,b[1]-v),(a[0]-u,a[1]-v)]).close().extrude(depth,combine=False).val()
        strips.append(strip)
    result=shape.fuse(*strips).clean()
    if not result.isValid() or len(result.Solids())!=1 or result.Volume()<=shape.Volume()+1e-7:
        raise ValueError('Reinforcement must add material connected to the existing body')
    return result

def planar_emboss(shape, wp, distance, mode):
    """Exact raised/recessed planar profile; reject detached or partial engraving."""
    if shape is None or len(shape.Solids())!=1:raise ValueError('Emboss requires one existing solid')
    if mode not in ('raise','recess'):raise ValueError('Invalid emboss mode')
    tool=wp.extrude(pos(distance)*(1 if mode=='raise' else -1),combine=False).val()
    result=(shape.fuse(tool) if mode=='raise' else shape.cut(tool)).clean()
    expected=shape.Volume()+(1 if mode=='raise' else -1)*tool.Volume()
    if expected<=1e-9 or not result.isValid() or len(result.Solids())!=1 or not math.isclose(result.Volume(),expected,rel_tol=1e-8,abs_tol=1e-6):
        raise ValueError('Emboss profile must add or remove its complete volume on the selected planar face')
    return result

def boundary_fill(shape, source, tool, seed):
    """Select one exact bounded cell of two independent solid tools."""
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    from OCP.gp import gp_Pnt
    if shape is None or len(seed)!=3:raise ValueError('Boundary Fill requires two solids and an interior XYZ point')
    bodies=shape.Solids()
    def find(original):
        solids=original.Solids()
        if len(solids)!=1:raise ValueError('Boundary Fill requires single-solid operands')
        matches=[i for i,b in enumerate(bodies) if b.isSame(solids[0])]
        if len(matches)!=1:raise ValueError('Boundary Fill operand changed; select an independent body')
        return matches[0]
    i,j=find(source),find(tool)
    if i==j:raise ValueError('Boundary Fill requires distinct bodies')
    a,b=bodies[i],bodies[j]
    cells=[s for region in (a.cut(b),a.intersect(b),b.cut(a)) for s in region.Solids() if s.Volume()>1e-9]
    point=gp_Pnt(*map(val,seed))
    matches=[s for s in cells if BRepClass3d_SolidClassifier(s.wrapped,point,1e-7).State()==TopAbs_IN]
    if len(matches)!=1:raise ValueError('Select a point strictly inside one bounded cell')
    result=matches[0]
    if not result.isValid():raise ValueError('Invalid bounded cell')
    remaining=[s for n,s in enumerate(bodies) if n not in (i,j)]+[result]
    return (remaining[0] if len(remaining)==1 else cq.Compound.makeCompound(remaining)),result

def variable_fillet(shape, edge, radius, end_radius, flip=False):
    """Linear radius evolution on one straight native edge."""
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    if shape is None or len(shape.Solids())!=1 or edge.geomType()!='LINE':
        raise ValueError('Variable fillet requires one solid and one straight edge')
    r1,r2=pos(radius),pos(end_radius)
    if flip:r1,r2=r2,r1
    maker=BRepFilletAPI_MakeFillet(shape.wrapped)
    maker.Add(r1,r2,edge.wrapped)
    maker.Build()
    if not maker.IsDone():raise ValueError('Variable-radius fillet failed')
    result=cq.Shape.cast(maker.Shape())
    if not result.isValid() or len(result.Solids())!=1 or result.Volume()>=shape.Volume():
        raise ValueError('Invalid variable-radius fillet')
    return result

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


def default_pattern_axis(source):
    """Circular patterns default to the source feature's plane normal."""
    plane=(source or {}).get('plane','XY')
    return {'XY':'Z','XZ':'Y','YZ':'X'}.get(plane,'Z')


def revolve_axis_check(sketch):
    """Reject profiles that straddle the revolve axis (the sketch Y axis).

    Revolving such a profile makes a self-intersecting solid; OCCT reports
    only a generic failure, so explain the actual cause before attempting it.
    """
    kind=sketch.get('kind')
    tol=1e-7
    if kind in ('rectangle','ellipse','slot'):
        w,h=val(sketch['w']),val(sketch['h'])
        t=math.radians(val(sketch.get('rotation',0))) if kind!='rectangle' else 0.
        if kind=='ellipse':
            half=math.hypot(w/2*math.cos(t),h/2*math.sin(t))
        elif kind=='slot':
            half=(w-h)/2*abs(math.cos(t))+h/2
        else:
            half=w/2
        lo,hi=val(sketch['x'])-half,val(sketch['x'])+half
    elif kind=='circle':
        lo,hi=val(sketch['x'])-val(sketch['r']),val(sketch['x'])+val(sketch['r'])
    elif kind=='polygon':
        xs=[val(p[0]) for p in sketch['points']]
        for loop in sketch.get('curve_loops') or []:
            for e in loop.get('entities',[]):
                xs+=[val(e[k][0]) for k in ('start','mid','end') if k in e]
        lo,hi=min(xs),max(xs)
    else:
        return
    if lo<-tol and hi>tol:
        raise ValueError('Revolve profile crosses the revolve axis (sketch Y axis); '
                         'keep the whole profile on one side of the axis')


DRAFT_LIMIT_DEG=45


def draft_faces(shape,f,faces=None):
    """Apply a neutral-plane draft to faces parallel to the pull direction.

    ``angle`` (degrees, nonzero, |angle| < 45): positive tapers the faces
    inward as they rise along the pull direction (plane normal), which is the
    usual mold draft for a part standing on the neutral plane.
    ``plane`` (XY/XZ/YZ) sets the pull direction; ``neutral_offset`` places
    the neutral plane, where drafted faces keep their position.
    ``faces`` limits the draft to explicitly selected faces; otherwise every
    planar face parallel to the pull direction and every cylinder/cone whose
    axis is parallel to it is drafted.
    """
    from OCP.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
    if shape is None:raise ValueError('Draft requires a solid')
    angle=val(f['angle'])
    if angle==0 or abs(angle)>=DRAFT_LIMIT_DEG:
        raise ValueError(f'Draft angle must be nonzero and smaller than {DRAFT_LIMIT_DEG}°')
    plane=cq.Plane.named(f.get('plane','XY'))
    n=plane.zDir
    offset=val(f.get('neutral_offset',0))
    origin=plane.origin.add(n.multiply(offset))
    neutral=gp_Pln(gp_Pnt(origin.x,origin.y,origin.z),gp_Dir(n.x,n.y,n.z))
    if faces is None:
        faces=[]
        for face in shape.Faces():
            kind=face.geomType()
            if kind=='PLANE':
                if abs(face.normalAt().dot(n))<1e-7:faces.append(face)
            elif kind=='CYLINDER':
                from OCP.BRepAdaptor import BRepAdaptor_Surface
                ax=BRepAdaptor_Surface(face.wrapped).Cylinder().Axis().Direction()
                if abs(abs(ax.X()*n.x+ax.Y()*n.y+ax.Z()*n.z)-1)<1e-7:faces.append(face)
    if not faces:raise ValueError('No faces parallel to the pull direction; choose faces or another pull plane')
    if len(faces)>200:raise ValueError('Draft supports at most 200 faces')
    # OCCT tilts a face about its intersection with the neutral plane by the
    # given angle measured from the pull direction; the sign that tapers an
    # outward-facing wall inward is negative for a +normal pull.
    builder=BRepOffsetAPI_DraftAngle(shape.wrapped)
    direction=gp_Dir(n.x,n.y,n.z)
    for face in faces:
        builder.Add(face.wrapped,direction,math.radians(angle),neutral,True)
        if not builder.AddDone():
            raise ValueError('A selected face cannot be drafted from this neutral plane; reselect faces or move the neutral plane')
    builder.Build()
    if not builder.IsDone():
        raise ValueError('Draft could not be built; reduce the angle or reselect faces')
    result=cq.Shape.cast(builder.Shape())
    if not result.isValid() or result.Volume()<=1e-9:
        raise ValueError('Draft produced an invalid solid; reduce the angle')
    return result.clean()
