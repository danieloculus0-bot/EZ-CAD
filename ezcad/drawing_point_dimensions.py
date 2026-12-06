"""Projected straight-edge point references, without unstable topology indexes.

Exact geometric signatures survive changes to paper placement and scale.
A change to the referenced edge itself requires reselection; do not silently
reattach to a nearest edge or imply persistent topology naming.
"""
import math
from xml.etree import ElementTree as ET
from .drawing_dimensions import format_size
from .drawing_angles import resolve_angle, render_angle
from .drawing_hole_locations import AXES

NS = '{http://www.w3.org/2000/svg}'


def _edges(projected,view):
    edges=set()
    for path in projected[view][0]:
        if len(path)!=2 or math.dist(*path)<=1e-6:
            continue
        edges.add(tuple(sorted(tuple(round(v,7) for v in p) for p in path)))
    return sorted(edges)


def _arcs(projected,view):
    # Only true visible circular semicircles recognized by the projection kernel.
    result={}
    for path in projected[view][0]:
        if hasattr(path,'signature'):
            result[path.signature]=path.snap_points if hasattr(path,'snap_points') else {'arc_center':path.center,'arc_apex':path.apex}
    return result


def native_circle_points(projected, rims):
    """Associate only uniquely identified complete visible native hole rims.

    The hole reference layer validates the surviving internal cylindrical face.
    Require its exact projected circle, not a nearest tessellated edge.
    Coincident feature rims are ambiguous and must not acquire a stable ID.
    """
    result={}
    for view,items in rims.items():
        arcs=_arcs(projected,view)
        matches={}
        for fid,role,center,radius in items:
            expected=((center[0]-radius,center[1]),(center[0],center[1]+radius),
                      (center[0]+radius,center[1]),(center[0],center[1]-radius))
            eligible=[sig for sig,points in arcs.items() if 'circle_center' in points
                      and len(sig)==4 and all(math.dist(a,b)<=1e-6 for a,b in zip(sig,expected))]
            if len(eligible)==1:
                matches.setdefault(eligible[0],[]).append((fid,role))
        result[view]={sig:keys[0] for sig,keys in matches.items() if len(keys)==1}
    return result


def native_slot_points(model, pose, projected, mode):
    """Bind both visible semicircular ends to the native slot sketch and cut.

    Restrict provenance to a single slot extrusion or one rectangular base
    with one slot cut. Verify both exact projected arcs, including radius
    and directed apex. Complex histories retain coordinate references.
    """
    if mode=='wireframe' or set(pose)!={'part'}:
        return {}
    from .parameters import resolve
    from .kernel import sketch_workplane
    resolved,_=resolve(model)
    active=[f for f in resolved.get('features',[]) if not f.get('suppressed')]
    if len(active)==2:
        sketch,extrusion=active
        if extrusion.get('operation','join')!='join':
            return {}
    elif len(active)==4:
        base,body,sketch,extrusion=active
        if (base.get('type')!='sketch' or base.get('kind')!='rectangle'
                or body.get('type')!='extrude' or body.get('sketch')!=base.get('id')
                or body.get('operation','join')!='join' or extrusion.get('operation')!='cut'):
            return {}
    else:
        return {}
    if (sketch.get('type')!='sketch' or sketch.get('kind')!='slot'
            or extrusion.get('type')!='extrude' or extrusion.get('sketch')!=sketch.get('id')
            or extrusion.get('taper',0) or extrusion.get('body_target')
            or any(sketch.get(k) for k in ('tilt_x','tilt_y','_frame','datum_ref','profile_ref',
                'face_source','projected_edges','projection_profile','region_edge_source',
                'region_projection_source')) or len(pose['part'].Solids())!=1):
        return {}
    plane_name=sketch.get('plane','XY')
    view={'XY':'TOP','XZ':'FRONT','YZ':'RIGHT'}.get(plane_name)
    if view not in projected:
        return {}
    plane=sketch_workplane(sketch).plane
    indices=['XYZ'.index(axis) for axis in AXES[view]]
    def project(x,y):
        q=plane.toWorldCoords((x,y,0)).toTuple()
        return tuple(q[i] for i in indices)
    x,y=float(sketch['x']),float(sketch['y'])
    length,width=float(sketch['w']),float(sketch['h'])
    if not all(math.isfinite(v) for v in (x,y,length,width)) or not length>width>0:
        return {}
    angle=math.radians(float(sketch.get('rotation',0)))
    ux,uy=math.cos(angle),math.sin(angle)
    arcs=_arcs(projected,view)
    radius=width/2
    half=(length-width)/2
    result={}
    for side,sign in (('start',-1),('end',1)):
        cx,cy=x+sign*half*ux,y+sign*half*uy
        center=project(cx,cy)
        apex=project(x+sign*length/2*ux,y+sign*length/2*uy)
        # Sort the same rounded coordinates as ProjectedSemicircle.
        endpoints=sorted(tuple(round(v,7) for v in q) for q in (
            project(cx-radius*uy,cy+radius*ux),project(cx+radius*uy,cy-radius*ux)))
        expected=(endpoints[0],apex,endpoints[1])
        eligible=[sig for sig,pts in arcs.items() if len(sig)==3 and 'arc_center' in pts
                  and math.dist(pts['arc_center'],center)<=1e-5
                  and all(math.dist(a,b)<=1e-5 for a,b in zip(sig,expected))]
        if len(eligible)!=1 or eligible[0] in result:
            return {}
        result[eligible[0]]={'scheme':'slot-end-v1','sketch':sketch['id'],
                             'extrusion':extrusion['id'],'plane':plane_name,
                             'operation':extrusion.get('operation','join'),'end':side}
    return {view:result}


def native_prism_edges(model, pose, projected, mode):
    """Feature-provenance roles for complete visible simple rectangular edges.

    Opposite depth caps project to an equivalent 2D boundary. Only exact
    surviving B-rep edges are eligible; never search for a nearest edge.
    """
    if mode=='wireframe' or set(pose)!={'part'}:
        return {}
    from .parameters import resolve
    from .topology import prism_context, persistent_reference
    resolved,_=resolve(model)
    active=[f for f in resolved.get('features',[]) if not f.get('suppressed')]
    if len(active)!=2 or active[0].get('kind')!='rectangle':
        return {}
    if any(active[0].get(k) for k in ('datum_ref','profile_ref','face_source',
            'projected_edges','projection_profile','region_edge_source','region_projection_source')):
        return {}
    shape=pose['part']
    context=prism_context(active,shape)
    if not context or context['scheme']!='rect-extrusion-v1':
        return {}
    result={}
    for view,axes in AXES.items():
        indices=['XYZ'.index(axis) for axis in axes]
        visible=set(_edges(projected,view))
        matches={}
        for edge in shape.Edges():
            if edge.geomType()!='LINE':
                continue
            ref=persistent_reference(edge,context).get('topology')
            if not ref or ref['scheme']!='rect-extrusion-v1':
                continue
            role=[ref['role'][i] for i in indices]
            if role.count('mid')!=1:
                continue
            endpoints=[edge.positionAt(t).toTuple() for t in (0,1)]
            sig=tuple(sorted(tuple(round(q[i],7) for i in indices) for q in endpoints))
            if sig not in visible:
                continue
            identity={'scheme':'rect-projected-edge-v1','source':ref['source'],'role':role}
            entries=matches.setdefault(sig,[])
            if identity not in entries:
                entries.append(identity)
        result[view]={sig:entries[0] for sig,entries in matches.items()
                      if len(entries)==1 and sum(entries[0] in other for other in matches.values())==1}
    return result


def point_targets(projected,transforms,display_mode,sketch=None,native=None,prisms=None,auxiliary_refs=None):
    if display_mode=='wireframe':
        return []
    targets=[]
    for view in (*AXES,*(auxiliary_refs or {})):
        if view not in projected:
            continue
        for edge in _edges(projected,view):
            for t,kind in ((0,'endpoint'),(.5,'midpoint'),(1,'endpoint')):
                point=tuple(a+(b-a)*t for a,b in zip(*edge))
                identity=(prisms or {}).get(view,{}).get(edge)
                targets.append({'view':view,'edge':[list(p) for p in edge],'t':t,'kind':kind,
                                'point':list(transforms[view](point)),
                                **({'native_edge':identity} if identity else {})})
        for signature,points in sorted(_arcs(projected,view).items()):
            key=(native or {}).get(view,{}).get(signature)
            identity=({'native_slot':key} if isinstance(key,dict) else
                      {'feature_id':key[0],'role':key[1]} if key else {})
            for kind,point in points.items():
                targets.append({'view':view,'arc':[list(p) for p in signature],'t':kind,'kind':kind,
                                'point':list(transforms[view](point)),**identity})
        for ident,entity in (sketch or {}).items():
            if entity['view']!=view:
                continue
            for i,point in enumerate(entity['points']):
                targets.append({'view':view,'sketch':ident,'t':i,'kind':'sketch_point',
                                'manual':entity['manual'][i],'point':list(transforms[view](point))})
    for target in targets:
        if target['view'] in (auxiliary_refs or {}):
            target['auxiliary_ref']=auxiliary_refs[target['view']]
    return targets


def _resolve(ref,edges,arcs=None,sketch=None,view=None,native=None,prisms=None):
    if isinstance(ref,dict) and set(ref)=={'native_edge','t'}:
        identity,t=ref['native_edge'],ref['t']
        if not isinstance(identity,dict) or type(t) not in (int,float) or not math.isfinite(t) or not 0<=t<=1:
            raise ValueError('Invalid native projected edge reference')
        found=[sig for sig,key in (prisms or {}).get(view,{}).items() if key==identity]
        if len(found)!=1 or found[0] not in edges:
            raise ValueError('Stale or ambiguous native projected edge reference; reselect geometry')
        return tuple(a+(b-a)*t for a,b in zip(*found[0]))
    if isinstance(ref,dict) and set(ref)=={'native_slot','t'}:
        identity,kind=ref['native_slot'],ref['t']
        if not isinstance(identity,dict) or kind not in ('arc_apex','arc_center'):
            raise ValueError('Invalid native slot point reference')
        found=[sig for sig,key in (native or {}).get(view,{}).items() if key==identity]
        if len(found)!=1 or kind not in (arcs or {}).get(found[0],{}):
            raise ValueError('Stale or ambiguous native slot point reference; reselect geometry')
        return arcs[found[0]][kind]
    if isinstance(ref,dict) and set(ref)=={'feature_id','role','t'}:
        fid,role,kind=ref['feature_id'],ref['role'],ref['t']
        if not isinstance(fid,str) or not fid or role not in ('bore','head') or kind not in (
                'circle_center','tangent_left','tangent_top','tangent_right','tangent_bottom'):
            raise ValueError('Invalid native hole point reference')
        found=[sig for sig,key in (native or {}).get(view,{}).items() if key==(fid,role)]
        if len(found)!=1 or kind not in (arcs or {}).get(found[0],{}):
            raise ValueError('Stale or ambiguous native hole point reference; reselect geometry')
        return arcs[found[0]][kind]
    if isinstance(ref,dict) and set(ref)=={'sketch','t'}:
        ident=ref['sketch'];i=ref['t']
        entity=(sketch or {}).get(ident) if isinstance(ident,str) else None
        if not entity or entity['view']!=view or type(i) is not int or not 0<=i<len(entity['points']):
            raise ValueError('Stale drawing sketch point reference')
        return entity['points'][i]
    if isinstance(ref,dict) and set(ref)=={'arc','t'}:
        raw=ref['arc'];kind=ref['t']
        if kind not in ('arc_center','arc_apex','circle_center','tangent_left','tangent_top','tangent_right','tangent_bottom') or not isinstance(raw,list) or len(raw)!=(3 if kind in ('arc_center','arc_apex') else 4) or any(not isinstance(p,list) or len(p)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in p) for p in raw):
            raise ValueError('Invalid projected semicircle reference')
        signature=tuple(tuple(round(v,7) for v in p) for p in raw)
        if signature not in (arcs or {}) or kind not in arcs[signature]:
            raise ValueError('Stale projected semicircle reference; reselect geometry')
        return arcs[signature][kind]
    if not isinstance(ref,dict) or set(ref)!={'edge','t'}:
        raise ValueError('Invalid projected point reference')
    t=ref['t'];raw=ref['edge']
    if type(t) not in (int,float) or not math.isfinite(t) or not 0<=t<=1 or not isinstance(raw,list) or len(raw)!=2:
        raise ValueError('Invalid projected point reference')
    if any(not isinstance(p,list) or len(p)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in p) for p in raw):
        raise ValueError('Invalid projected edge coordinates')
    edge=tuple(tuple(round(v,7) for v in p) for p in raw)
    if edge not in edges:
        raise ValueError('Stale projected edge reference; reselect geometry')
    return tuple(a+(b-a)*t for a,b in zip(*edge))


def virtual_intersection(first,second):
    """Intersection of two infinite supporting lines, in model millimetres."""
    a,b=first
    c,d=second
    u=(b[0]-a[0],b[1]-a[1])
    v=(d[0]-c[0],d[1]-c[1])
    cross=lambda p,q:p[0]*q[1]-p[1]*q[0]
    determinant=cross(u,v)
    if abs(determinant)<=1e-6*math.hypot(*u)*math.hypot(*v):
        raise ValueError('Virtual sharp requires two nonparallel edges')
    t=cross((c[0]-a[0],c[1]-a[1]),v)/determinant
    point=(a[0]+t*u[0],a[1]+t*u[1])
    if not all(math.isfinite(n) for n in point):
        raise ValueError('Invalid virtual sharp intersection')
    return point


def parallel_centerline(first,second):
    a,b=first;c,d=second
    u=tuple(b[i]-a[i] for i in (0,1));v=tuple(d[i]-c[i] for i in (0,1))
    lu,lv=math.hypot(*u),math.hypot(*v)
    if min(lu,lv)<=1e-6 or abs(u[0]*v[1]-u[1]*v[0])>1e-6*lu*lv:
        raise ValueError('Centerline requires parallel straight edges')
    u=tuple(n/lu for n in u);n=(-u[1],u[0])
    dot=lambda p,q:sum(a*b for a,b in zip(p,q))
    a0,a1=sorted(dot(p,u) for p in first);b0,b1=sorted(dot(p,u) for p in second)
    lo,hi=max(a0,b0),min(a1,b1);na,nb=dot(a,n),dot(c,n)
    if hi-lo<=1e-6 or abs(na-nb)<=1e-6:
        raise ValueError('Centerline requires separated edges with overlapping spans')
    return [tuple(t*u[i]+(na+nb)/2*n[i] for i in (0,1)) for t in (lo,hi)]


def circumcircle(points):
    a,b,c=points
    u=tuple(b[i]-a[i] for i in (0,1));v=tuple(c[i]-a[i] for i in (0,1))
    det=2*(u[0]*v[1]-u[1]*v[0])
    if min(math.hypot(*u),math.hypot(*v),math.dist(b,c))<=1e-6 or abs(det)<=2e-6*math.hypot(*u)*math.hypot(*v):
        raise ValueError('Bolt circle requires three distinct noncollinear centers')
    uu=sum(n*n for n in u);vv=sum(n*n for n in v)
    center=(a[0]+(uu*v[1]-vv*u[1])/det,a[1]+(u[0]*vv-v[0]*uu)/det)
    radius=math.dist(a,center)
    if not all(math.isfinite(n) for n in (*center,radius)) or radius<=1e-6:
        raise ValueError('Invalid bolt circle')
    return center,radius


def render_sketch(root,specs,projected,transforms,slots,mode,native=None,prisms=None):
    """Drawing-only, view-local construction geometry. Free points are manual."""
    if not isinstance(specs,list) or len(specs)>150:
        raise ValueError('Expected up to 150 drawing sketch entities')
    if specs and mode=='wireframe':
        raise ValueError('Drawing sketches require visible-edge projection')
    entities={}
    for item in specs:
        if not isinstance(item,dict) or set(item)!={'id','view','kind','refs'}:
            raise ValueError('Invalid drawing sketch entity')
        ident,view,kind,refs=(item[k] for k in ('id','view','kind','refs'))
        if not isinstance(ident,str) or not ident or len(ident)>100 or ident in entities or view not in AXES or kind not in ('point','line','virtual_sharp','centerline','bolt_circle','construction_circle') or not isinstance(refs,list) or len(refs)!=(1 if kind=='point' else 3 if kind=='bolt_circle' else 2):
            raise ValueError('Invalid or duplicate drawing sketch entity')
        points=[];manual=[];extensions=[];circle=None
        if kind in ('virtual_sharp','centerline'):
            edges=_edges(projected,view)
            selected=[]
            for ref in refs:
                if not isinstance(ref,dict) or set(ref) not in ({'edge','t'},{'native_edge','t'}):
                    raise ValueError('Construction requires native straight edges')
                _resolve(ref,edges,view=view,prisms=prisms)
                if 'native_edge' in ref:
                    # The same exact resolver validates both end roles.
                    selected.append(tuple(_resolve({**ref,'t':v},edges,view=view,prisms=prisms) for v in (0,1)))
                else:
                    selected.append(tuple(tuple(round(v,7) for v in p) for p in ref['edge']))
            if kind=='centerline':
                points=parallel_centerline(*selected);manual=[False,False]
            else:
                point=virtual_intersection(*selected)
                points=[point];manual=[False]
            for edge in selected if kind=='virtual_sharp' else []:
                a,b=edge
                u=tuple(b[i]-a[i] for i in (0,1))
                t=sum((point[i]-a[i])*u[i] for i in (0,1))/sum(v*v for v in u)
                if t<0 or t>1:
                    extensions.append((a if t<0 else b,point))
        elif kind=='bolt_circle':
            arcs=_arcs(projected,view)
            centers=[]
            for ref in refs:
                if not isinstance(ref,dict) or set(ref) not in ({'arc','t'},{'feature_id','role','t'}) or ref['t']!='circle_center':
                    raise ValueError('Bolt circle requires native complete circle centers')
                centers.append(_resolve(ref,_edges(projected,view),arcs,view=view,native=native,prisms=prisms))
            center,radius=circumcircle(centers)
            x,y=center
            points=[center,(x-radius,y),(x+radius,y),(x,y-radius),(x,y+radius)]
            manual=[False]*5;circle=(center,radius)
        for ref in ([] if kind in ('virtual_sharp','centerline','bolt_circle') else refs):
            if isinstance(ref,dict) and set(ref)=={'point_in'}:
                raw=ref['point_in']
                if not isinstance(raw,list) or len(raw)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e6 for v in raw):
                    raise ValueError('Invalid free drawing sketch point')
                point=tuple(v*25.4 for v in raw);is_manual=True
            elif isinstance(ref,dict) and 'sketch' not in ref:
                point=_resolve(ref,_edges(projected,view),_arcs(projected,view),view=view,native=native,prisms=prisms);is_manual=False
            else:
                raise ValueError('Drawing sketch endpoints must reference native geometry or explicit free points')
            x,y=transforms[view](point);sx,sy,w,h=slots[view]
            if not sx+.04<=x<=sx+w-.04 or not sy+.04<=y<=sy+h-.04:
                raise ValueError('Drawing sketch point outside its parent view')
            points.append(point);manual.append(is_manual)
        if kind=='construction_circle':
            center,rim=points
            radius=math.dist(center,rim)
            if radius<=1e-6:
                raise ValueError('Construction circle requires nonzero radius')
            x,y=center
            points=[center,(x-radius,y),(x+radius,y),(x,y-radius),(x,y+radius)]
            manual=[any(manual)]*5;circle=(center,radius)
        if kind in ('virtual_sharp','centerline','bolt_circle','construction_circle'):
            sx,sy,w,h=slots[view]
            if any(not sx+.04<=x<=sx+w-.04 or not sy+.04<=y<=sy+h-.04 for x,y in map(transforms[view],points)):
                raise ValueError('Construction outside its parent view')
        if kind=='line' and math.dist(*points)<=1e-6:
            raise ValueError('Drawing sketch line has zero length')
        entities[ident]={'view':view,'points':points,'manual':manual,'kind':kind}
        g=ET.SubElement(root,NS+'g',{'data-drawing-sketch':ident,'data-view':view,'data-sketch-kind':kind})
        def line(a,b,dashed=False):
            attrs={'x1':str(a[0]),'y1':str(a[1]),'x2':str(b[0]),'y2':str(b[1]),'stroke':'black','stroke-width':'.006'}
            if dashed:attrs['stroke-dasharray']='.08 .04'
            ET.SubElement(g,NS+'line',attrs)
        paper=[transforms[view](p) for p in points]
        if kind=='line':line(*paper,dashed=True)
        if kind=='centerline':
            line(*paper,dashed=True)
            g[-1].set('stroke-dasharray','.16 .035 .035 .035')
        if circle:
            cx,cy=paper[0];radius=math.dist(paper[0],paper[1])
            ET.SubElement(g,NS+'circle',{'cx':str(cx),'cy':str(cy),'r':str(radius),'fill':'none','stroke':'black','stroke-width':'.006','stroke-dasharray':'.16 .035 .035 .035',**({'data-bolt-circle':'true'} if kind=='bolt_circle' else {'data-construction-circle':'true'})})
        for a,b in extensions:
            line(transforms[view](a),transforms[view](b),dashed=True)
        for x,y in paper:
            line((x-.035,y),(x+.035,y));line((x,y-.035),(x,y+.035))
    return entities


def validate_point_view(spec,projected,auxiliary_refs):
    view=spec.get('view')
    if view not in projected or view not in AXES and view not in (auxiliary_refs or {}):
        raise ValueError('Parent view unavailable for exact point references')
    if view in (auxiliary_refs or {}):
        if spec.get('auxiliary_ref')!=auxiliary_refs[view]:
            raise ValueError('Stale auxiliary dimension source; reselect geometry')
    elif 'auxiliary_ref' in spec:
        raise ValueError('Auxiliary reference requires an inclined auxiliary view')


def diagnose_point_references(specs,projected,mode,sketch=None,native=None,prisms=None,auxiliary_refs=None):
    """Resolve every witness independently using the same strict renderer resolver.

    No geometry is reassigned and no partial dimension is manufactured.
    This is a diagnostic-only receipt, including all failures rather than
    stopping at the first one.
    """
    if not isinstance(specs,list) or len(specs)>80:
        raise ValueError('Expected up to 80 projected point dimensions to diagnose')
    issues=[]
    for spec in specs:
        if not isinstance(spec,dict) or not isinstance(spec.get('id'),str):
            raise ValueError('Invalid projected point diagnostic specification')
        view=spec.get('view')
        fields=('vertex','first','second') if spec.get('direction')=='angular' else ('first','second')
        for field in fields:
            try:
                if mode=='wireframe':
                    raise ValueError('Parent view unavailable for exact point references')
                validate_point_view(spec,projected,auxiliary_refs)
                _resolve(spec.get(field),_edges(projected,view),_arcs(projected,view),sketch,view,native,prisms)
            except (ValueError,TypeError,KeyError) as exc:
                issues.append({'id':spec['id'],'view':view,'field':field,'message':str(exc)})
    return issues


def render_points(root,specs,projected,transforms,slots,mode,occupied,sketch=None,native=None,prisms=None,auxiliary_refs=None):
    if not isinstance(specs,list) or len(specs)>80:
        raise ValueError('Expected up to 80 projected point dimensions')
    if specs and mode=='wireframe':
        raise ValueError('Point dimensions require visible-edge projection')
    rows=[]
    for s in specs:
        if not isinstance(s,dict) or set(s)-{'id','view','first','second','vertex','direction','at','precision','plus','minus','notation','auxiliary_ref'}:
            raise ValueError('Invalid projected point dimension')
        ident=s.get('id');view=s.get('view');direction=s.get('direction')
        if not isinstance(ident,str) or not ident or ident in occupied or direction not in ('horizontal','vertical','aligned','angular','circle_diameter'):
            raise ValueError('Invalid or duplicate projected point dimension')
        validate_point_view(s,projected,auxiliary_refs)
        edges=_edges(projected,view)
        arcs=_arcs(projected,view)
        a,b=(_resolve(s.get(k),edges,arcs,sketch,view,native,prisms) for k in ('first','second'))
        def manual_ref(ref):
            if not isinstance(ref,dict) or set(ref)!={'sketch','t'}:
                return False
            _resolve(ref,edges,arcs,sketch,view)
            return sketch[ref['sketch']]['manual'][ref['t']]
        manual=any(manual_ref(s[k]) for k in ('first','second','vertex') if k in s)
        virtual=any(isinstance(s[k],dict) and isinstance(s[k].get('sketch'),str) and (sketch or {}).get(s[k]['sketch'],{}).get('kind')=='virtual_sharp' for k in ('first','second','vertex') if k in s)
        derived={ (sketch or {}).get(s[k].get('sketch'),{}).get('kind') for k in ('first','second','vertex') if isinstance(s.get(k),dict) and isinstance(s[k].get('sketch'),str)}
        associative=any(isinstance(s.get(k),dict) and 'feature_id' in s[k] for k in ('first','second','vertex'))
        edge_associative=any(isinstance(s.get(k),dict) and 'native_edge' in s[k] for k in ('first','second','vertex'))
        slot_associative=any(isinstance(s.get(k),dict) and 'native_slot' in s[k] for k in ('first','second','vertex'))
        provenance=(' - NATIVE SLOT POINT' if slot_associative else '')+(' - NATIVE EDGE POINT' if edge_associative else '')+(' - NATIVE HOLE POINT' if associative else '')+(' - VIRTUAL SHARP' if virtual else '')+(' - CENTERLINE' if 'centerline' in derived else '')+(' - BOLT CIRCLE' if 'bolt_circle' in derived else '')+(' - MANUAL DRAWING POINT' if manual else '')
        if direction == 'angular':
            if s.get('notation','inline')!='inline':
                raise ValueError('Angular dimensions support inline notation only')
            vertex = _resolve(s.get('vertex'),edges,arcs,sketch,view,native,prisms)
            d = resolve_angle(vertex,a,b,s)
            render_angle(root,ident,view,d,list(map(transforms[view],(vertex,a,b))),s.get('at'),slots[view])
            occupied.add(ident)
            rows.append({**d,'id':ident,'view':view,'direction':direction,
                         'reference':f'{view} INCLUDED ANGLE'+provenance,'component_id':None,**({'manual_reference':True} if manual else {})})
            continue
        if 'vertex' in s:
            raise ValueError('Vertex is only valid for angular dimensions')
        if direction=='circle_diameter':
            first,second=s['first'],s['second']
            if set(first)!={'sketch','t'} or set(second)!={'sketch','t'} or first['sketch']!=second['sketch'] or {first['t'],second['t']} not in ({1,2},{3,4}):
                raise ValueError('Diameter requires opposite points on the same drawing circle')
            circle_kind=sketch[first['sketch']]['kind']
            if circle_kind not in ('bolt_circle','construction_circle'):
                raise ValueError('Diameter requires a construction or bolt circle')
        delta=(b[0]-a[0],b[1]-a[1])
        nominal=(abs(delta[0]) if direction=='horizontal' else abs(delta[1]) if direction=='vertical' else math.hypot(*delta))/25.4
        d=format_size(nominal,s)
        prefix=('PCD ' if circle_kind=='bolt_circle' else '')+'Ø' if direction=='circle_diameter' else ''
        if prefix:
            d['label']=prefix+d['label']
        if d['notation'] not in ('inline','stacked'):
            raise ValueError('Point dimensions support inline or stacked notation only')
        at=s.get('at')
        if not isinstance(at,list) or len(at)!=2 or any(type(v) not in (float,int) or not math.isfinite(v) for v in at):
            raise ValueError('Invalid point dimension placement')
        a,b=map(transforms[view],(a,b))
        dx,dy=b[0]-a[0],b[1]-a[1]
        if direction=='horizontal': ux,uy=1.,0.
        elif direction=='vertical': ux,uy=0.,1.
        else:
            length=math.hypot(dx,dy);ux,uy=dx/length,dy/length
            if ux<0 or (abs(ux)<1e-10 and uy<0): ux,uy=-ux,-uy
        nx,ny=-uy,ux
        offset=at[0]*nx+at[1]*ny
        def project(p):
            v=offset-(p[0]*nx+p[1]*ny)
            return (p[0]+v*nx,p[1]+v*ny)
        u,v=project(a),project(b)
        tx,ty=(u[0]+v[0])/2-.045*nx,(u[1]+v[1])/2-.045*ny
        x,y,w,h=slots[view]
        if not all(x<=p[0]<=x+w and y<=p[1]<=y+h for p in (u,v,(tx,ty))):
            raise ValueError('Dimension line must fit in its parent view')
        if math.dist(u,v)<.13:
            raise ValueError('Dimension too small at this scale; increase view scale')
        g=ET.SubElement(root,NS+'g',{'data-dimension':ident,'data-point-dimension':ident,'data-view':view})
        def line(p,q):
            ET.SubElement(g,NS+'line',{'x1':str(p[0]),'y1':str(p[1]),'x2':str(q[0]),'y2':str(q[1]),'stroke':'black','stroke-width':'.008'})
        line(a,u);line(b,v);line(u,v)
        sign=1 if (v[0]-u[0])*ux+(v[1]-u[1])*uy>0 else -1
        for p,k in ((u,sign),(v,-sign)):
            q=(p[0]+.065*k*ux,p[1]+.065*k*uy)
            pts=(p,(q[0]+.022*nx,q[1]+.022*ny),(q[0]-.022*nx,q[1]-.022*ny))
            ET.SubElement(g,NS+'polygon',{'points':' '.join(f'{x},{y}' for x,y in pts),'fill':'black'})
        angle=math.degrees(math.atan2(uy,ux))
        if d['notation']=='inline':
            ET.SubElement(g,NS+'text',{'x':str(tx),'y':str(ty),'font-size':'.105','font-family':'monospace',
                'text-anchor':'middle','transform':f'rotate({angle} {tx} {ty})','data-location-label':'true'}).text=d['label']
        else:
            nominal=prefix+d['nominal_text']
            nominal_width=len(nominal)*.063
            tolerance_width=max(len(d['plus_text']),len(d['minus_text']))*.051
            left=-(nominal_width+tolerance_width+.045)/2
            # Place each baseline in absolute paper coordinates. This preserves
            # the FAIR anchor and avoids nested-transform ambiguity in exports.
            label=ET.SubElement(g,NS+'g',{'data-notation':'stacked'})
            for value,px,py,size in ((nominal,left,-.035,'.105'),
                    (d['plus_text'],left+nominal_width+.045,-.095,'.085'),
                    (d['minus_text'],left+nominal_width+.045,0,'.085')):
                qx,qy=tx+px*ux+py*nx,ty+px*uy+py*ny
                if not x<=qx<=x+w or not y<=qy<=y+h:
                    raise ValueError('Stacked dimension label must fit in its parent view')
                ET.SubElement(label,NS+'text',{'x':str(qx),'y':str(qy),'font-size':size,
                    'font-family':'monospace','text-anchor':'start',
                    'transform':f'rotate({angle} {qx} {qy})'}).text=value
        occupied.add(ident)
        kinds=[s[k].get('t') for k in ('first','second')]
        # Distinguish inspection intent without asserting that arbitrary arcs form a slot.
        description='ARC APEX TO APEX' if kinds==['arc_apex']*2 else 'ARC CENTER TO CENTER' if kinds==['arc_center']*2 else 'POINT TO POINT'
        if direction=='circle_diameter':
            description='BOLT PITCH DIAMETER' if circle_kind=='bolt_circle' else 'CONSTRUCTION CIRCLE DIAMETER'
        rows.append({**d,'id':ident,'kind':'PROJECTED_DIAMETER' if direction=='circle_diameter' else 'PROJECTED_LINEAR','view':view,'direction':direction,
                     'reference':f'{view} {direction.upper()} {description}'+provenance,'component_id':None,**({'manual_reference':True} if manual else {})})
    return rows
