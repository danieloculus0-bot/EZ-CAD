"""Associative construction frames, points and axes for native part documents."""
import math
import cadquery as cq
PLANES={'XY','XZ','YZ'}

def length(value):
    v=float(value)
    if not math.isfinite(v) or abs(v)>1e6:
        raise ValueError('Invalid datum distance')
    return v

def vector(v):
    if not isinstance(v,(tuple,list)) or len(v)!=3:raise ValueError('Expected XYZ coordinates')
    return cq.Vector(*(length(x) for x in v))

def frame(plane):
    return {'origin':list(plane.origin.toTuple()),'x_dir':list(plane.xDir.toTuple()),
            'y_dir':list(plane.yDir.toTuple()),'normal':list(plane.zDir.toTuple())}

def from_frame(f):
    return cq.Plane(vector(f['origin']),xDir=vector(f['x_dir']),normal=vector(f['normal']))

def offset_plane(p, distance):
    return cq.Plane(p.origin+p.zDir.multiply(length(distance)),xDir=p.xDir,normal=p.zDir)

def three_point_plane(a,b,c):
    ab,ac=b-a,c-a
    if min(ab.Length,ac.Length,(c-b).Length)<1e-7:
        raise ValueError('Three-point plane requires three distinct points')
    n=ab.cross(ac)
    if n.Length/(ab.Length*ac.Length)<1e-7:
        raise ValueError('Three-point plane requires noncollinear points')
    return cq.Plane(a,xDir=ab.normalized(),normal=n.normalized())

def coplanar_edge_plane(a,b,c,d):
    """Plane containing two distinct straight supporting lines."""
    u,v=b-a,d-c
    if min(u.Length,v.Length)<1e-7:
        raise ValueError('Select two nonzero straight edges')
    u,v=u.normalized(),v.normalized()
    n=u.cross(v)
    if n.Length<1e-7:
        n=u.cross(c-a)
        if n.Length<1e-7:
            raise ValueError('Collinear edges do not define a unique plane')
    n=n.normalized()
    if max(abs((c-a).dot(n)),abs((d-a).dot(n)))>1e-6:
        raise ValueError('Selected edges are skew; choose coplanar straight edges')
    return cq.Plane(a,xDir=u,normal=n)

def edge_angle_plane(p,a,b,angle):
    axis=(b-a)
    if axis.Length<1e-7:
        raise ValueError('Angle plane requires a nonzero straight edge')
    axis=axis.normalized()
    n=p.zDir
    if max(abs((a-p.origin).dot(n)),abs((b-p.origin).dot(n)))>1e-6:
        raise ValueError('Selected straight edge must lie in the reference plane')
    rad=math.radians(length(angle))
    normal=n.multiply(math.cos(rad))+axis.cross(n).multiply(math.sin(rad))
    return cq.Plane(a,xDir=axis,normal=normal.normalized())

def curve_contact(edge, fraction):
    t=float(fraction)
    if not math.isfinite(t) or not 0<=t<=1:
        raise ValueError('Curve position must lie between 0 and 100 percent')
    curve=edge._geomAdaptor()
    first,last=curve.FirstParameter(),curve.LastParameter()
    if not math.isfinite(first) or not math.isfinite(last) or last<=first:
        raise ValueError('Curve requires a finite parameter interval')
    param=first+t*(last-first)
    return edge.positionAt(param,mode='parameter'),edge.tangentAt(param,mode='parameter')

def plane_with_normal(origin, normal, preferred=None):
    n=normal.normalized()
    x=preferred if preferred is not None else cq.Vector(1,0,0)
    x=x-n.multiply(x.dot(n))
    if x.Length<1e-7:
        x=min((cq.Vector(1,0,0),cq.Vector(0,1,0),cq.Vector(0,0,1)),key=lambda a:abs(a.dot(n)))
        x=x-n.multiply(x.dot(n))
    return cq.Plane(origin,xDir=x.normalized(),normal=n)

def normal_curve_plane(edge,fraction):
    p,t=curve_contact(edge,fraction)
    return plane_with_normal(p,t)

def tangent_face_plane(face,edge,fraction):
    if face.geomType()=='PLANE':
        raise ValueError('Select a curved face for a tangent plane')
    if not any(edge.isSame(e) for e in face.Edges()):
        raise ValueError('Select a boundary edge of the selected curved face')
    p,t=curve_contact(edge,fraction)
    if face.distance(cq.Vertex.makeVertex(*p.toTuple()))>1e-6:
        raise ValueError('Curve contact must lie on the selected face')
    n=face.normalAt(p)
    return plane_with_normal(p,n,t)

def solve_relative_spatial_segment(anchor, seed, plane, target, reference, angle):
    """Intersect a length sphere, endpoint plane and reference-angle plane."""
    if target is None:
        raise ValueError('Relative direction requires a driving segment length')
    if reference is None or reference.Length<=1e-7:
        raise ValueError('Select a nonzero earlier reference segment')
    if not math.isfinite(angle) or not 0<=angle<=180:
        raise ValueError('3D segment angle must be between 0 and 180 degrees')
    r,n=reference.normalized(),plane.zDir
    signed=(plane.origin-anchor).dot(n)
    wanted=target*math.cos(math.radians(angle))
    c=r.dot(n); transverse=r-n*c
    tol=1e-6
    if transverse.Length<=1e-9:
        if abs(wanted-c*signed)>tol or abs(signed)>target+tol:
            raise ValueError('3D angle, length and endpoint plane conflict')
        foot=anchor+n*signed
        radius=math.sqrt(max(0.,(target-abs(signed))*(target+abs(signed))))
        if radius<=1e-7:return foot,0
        bearing=seed-foot
        if bearing.Length<=1e-7:
            raise ValueError('Choose an endpoint bearing to resolve the relative angle')
        return foot+bearing.normalized()*radius,1
    axis=transverse.normalized()
    base=n*signed+axis*((wanted-c*signed)/transverse.Length)
    residual=target*target-base.dot(base)
    if residual < -tol*max(1.,target):
        raise ValueError('3D angle, length and endpoint plane conflict')
    side=n.cross(axis).normalized()
    travel=math.sqrt(max(0.,residual))
    # Keep the solution on the seed's side of the reference plane.
    if (seed-anchor-base).dot(side)<0:travel=-travel
    return anchor+base+side*travel,0

def solve_spatial_segment(anchor, seed, plane, constraint, reference=None, report=False):
    """Solve one forward-driving segment ending at a free point on a plane.

    Upstream points and native references never move. Length-only solutions
    follow the seed's in-plane bearing; signed directions keep their branch.
    """
    if not isinstance(constraint,dict):
        raise ValueError('Invalid 3D segment constraint')
    target=constraint.get('length')
    if target is not None:
        target=length(target)
        if target<=1e-7:
            raise ValueError('3D segment length must be positive')
    direction=constraint.get('direction','free')
    axes={'X':cq.Vector(1,0,0),'Y':cq.Vector(0,1,0),'Z':cq.Vector(0,0,1),
          'U':plane.xDir,'V':plane.yDir}
    n=plane.zDir
    signed=(plane.origin-anchor).dot(n)
    tol=1e-6
    dof=0
    if direction in ('parallel','antiparallel','perpendicular','angle'):
        angle={'parallel':0.,'antiparallel':180.,'perpendicular':90.}.get(direction)
        if angle is None:angle=float(constraint.get('angle',float('nan')))
        result,dof=solve_relative_spatial_segment(anchor,seed,plane,target,reference,angle)
    elif direction=='free':
        if target is None:
            return (seed,2) if report else seed
        if abs(signed)>target+tol:
            raise ValueError('3D segment length cannot reach its endpoint plane')
        foot=anchor+n*signed
        radius=math.sqrt(max(0.,(target-abs(signed))*(target+abs(signed))))
        bearing=seed-foot
        if radius<=1e-7:
            result=foot
        elif bearing.Length<=1e-7:
            raise ValueError('Choose an in-plane endpoint direction for this length')
        else:
            result=foot+bearing.normalized()*radius
            dof=1
    else:
        if not isinstance(direction,str) or len(direction)!=2 or direction[0] not in '+-' or direction[1] not in axes:
            raise ValueError('Invalid signed 3D segment direction')
        axis=axes[direction[1]]*(1 if direction[0]=='+' else -1)
        slope=axis.dot(n)
        if target is not None:
            travel=target
        elif abs(slope)>1e-9:
            travel=signed/slope
        elif abs(signed)<=tol:
            travel=(seed-anchor).dot(axis)
            dof=1
        else:
            raise ValueError('3D segment direction is parallel to a different endpoint plane')
        if travel<=1e-7:
            raise ValueError('3D segment direction cannot reach the endpoint in the chosen sign')
        result=anchor+axis*travel
    if abs((result-plane.origin).dot(n))>tol:
        raise ValueError('3D segment length and direction conflict with the endpoint plane')
    if target is not None and abs((result-anchor).Length-target)>tol:
        raise ValueError('3D segment length cannot be satisfied on the endpoint plane')
    if (result-anchor).Length<=1e-7:
        raise ValueError('3D segment must have nonzero length')
    return (result,dof) if report else result

def projected_curve_point(curve, fraction):
    """Evaluate an exact projected reference, not its display tessellation."""
    if type(fraction) not in (int,float) or not math.isfinite(fraction) or not 0<=fraction<=1:
        raise ValueError('Projected curve fraction must be between 0 and 1')
    if curve['kind'] in ('line','point'):
        a,b=(vector(p) for p in curve['points'])
        return a+(b-a)*fraction
    if curve['kind'] not in ('circle','ellipse','collapsed_circle'):
        raise ValueError('Unsupported projected curve')
    angle=2*math.pi*fraction
    return vector(curve['center'])+vector(curve['u'])*math.cos(angle)+vector(curve['v'])*math.sin(angle)

def materialize(features, resolve_face=None, resolve_edge=None, resolve_native_face=None, resolve_native_edge=None, project_native=None):
    planes, sketches, out = {}, {}, []
    points,axes,spatial_paths,spatial_curves={},{},{},{}
    def earlier(mapping,key,label):
        if key not in mapping:raise ValueError(label+' must identify an earlier active construction feature')
        return mapping[key]
    def point_source(row,index):
        if not isinstance(row,dict):
            raise ValueError('Invalid point reference')
        if row.get('point_ref'):
            return earlier(points,row['point_ref'],'Plane point')
        if resolve_edge is None or type(row.get('endpoint')) is not int or row['endpoint'] not in (0,1):
            raise ValueError('Select a valid straight-edge endpoint')
        return resolve_edge(row,index)[row['endpoint']]
    def plane_source(row,index):
        if not isinstance(row,dict):
            raise ValueError('Select a reference plane')
        if row.get('datum_ref'):
            return earlier(planes,row['datum_ref'],'Reference plane')[2]
        if row.get('origin_plane') in PLANES:
            return cq.Plane.named(row['origin_plane'])
        if resolve_face is None:
            raise ValueError('Select an earlier planar face')
        return resolve_face(row,index)
    for index, f in enumerate(features):
        if f.get('suppressed'):
            out.append(f)
            continue
        f=dict(f)
        typ=f.get('type')
        if typ=='datum_point':
            p=vector(f.get('position',[0,0,0]))
            if f.get('datum_ref'):
                _,_,plane=earlier(planes,f['datum_ref'],'Point plane')
                p=plane.toWorldCoords(p)
            points[f['id']]=p
            f['_construction']={'kind':'point','position':list(p.toTuple())}
        elif typ=='datum_axis':
            a=earlier(points,f['start_ref'],'Axis start') if f.get('start_ref') else vector(f.get('start',[0,0,0]))
            b=earlier(points,f['end_ref'],'Axis end') if f.get('end_ref') else vector(f.get('end',[0,0,1]))
            if (b-a).Length<1e-7:raise ValueError('Construction axis requires distinct points')
            direction=(b-a).normalized()
            axes[f['id']]=(a,direction)
            f['_construction']={'kind':'axis','origin':list(a.toTuple()),'direction':list(direction.toTuple())}
        elif typ=='datum_plane':
            base=f.get('plane','XY')
            offset=length(f.get('offset',0))
            method=f.get('datum_method')
            if method:
                if method not in ('face_offset','midplane','three_point','edge_angle','plane_offset','parallel_point','coplanar_edges','curve_normal','face_tangent'):
                    raise ValueError('Unknown graphical work plane method')
                if any(f.get(key) for key in ('datum_ref','point_ref','axis_ref','tilt_x','tilt_y')):
                    raise ValueError('Choose a single work plane definition')
                if method in ('plane_offset','parallel_point'):
                    p=plane_source(f.get('plane_source'),index)
                    if method=='parallel_point':
                        if abs(offset)>1e-9:
                            raise ValueError('Parallel through point has no additional offset')
                        p=cq.Plane(point_source(f.get('point_source'),index),xDir=p.xDir,normal=p.zDir)
                    else:
                        p=offset_plane(p,offset)
                    planes[f['id']]=(base,0,p)
                    out.append(f)
                    continue
                if method in ('curve_normal','face_tangent'):
                    if abs(offset)>1e-9 or resolve_native_edge is None:
                        raise ValueError('Select a native curve with no additional offset')
                    edge=resolve_native_edge(f.get('curve_source'),index)
                    fraction=f.get('curve_fraction',0.5)
                    if method=='face_tangent':
                        if resolve_native_face is None:
                            raise ValueError('Select a curved face')
                        face=resolve_native_face(f.get('tangent_face_source'),index)
                        p=tangent_face_plane(face,edge,fraction)
                    else:
                        p=normal_curve_plane(edge,fraction)
                    planes[f['id']]=(base,0,p)
                    out.append(f)
                    continue
                if method=='coplanar_edges':
                    sources=f.get('edge_sources')
                    if abs(offset)>1e-9 or not isinstance(sources,list) or len(sources)!=2 or resolve_edge is None:
                        raise ValueError('Select two straight edges with no additional offset')
                    if sources[0]==sources[1]:
                        raise ValueError('Select two distinct straight edges')
                    a,b=resolve_edge(sources[0],index)
                    c,d=resolve_edge(sources[1],index)
                    p=coplanar_edge_plane(a,b,c,d)
                    planes[f['id']]=(base,0,p)
                    out.append(f)
                    continue
                if method in ('three_point','edge_angle'):
                    if abs(offset)>1e-9:
                        raise ValueError('This work plane method has no additional offset')
                    if method=='three_point':
                        sources=f.get('point_sources')
                        if not isinstance(sources,list) or len(sources)!=3:
                            raise ValueError('Select three construction points or straight-edge endpoints')
                        picked=[point_source(row,index) for row in sources]
                        p=three_point_plane(*picked)
                    else:
                        sources=f.get('face_sources')
                        if not isinstance(sources,list) or len(sources)!=1 or resolve_face is None or resolve_edge is None:
                            raise ValueError('Select a planar face and a straight edge')
                        p=resolve_face(sources[0],index)
                        a,b=resolve_edge(f.get('edge_source'),index)
                        p=edge_angle_plane(p,a,b,f.get('angle',45))
                    planes[f['id']]=(base,0,p)
                    out.append(f)
                    continue
                sources=f.get('face_sources')
                count=1 if method=='face_offset' else 2
                if not isinstance(sources,list) or len(sources)!=count or resolve_face is None:
                    raise ValueError('Select the required earlier planar faces')
                picked=[resolve_face(row,index) for row in sources]
                p=picked[0]
                if method=='midplane':
                    q=picked[1]
                    if abs(abs(p.zDir.dot(q.zDir))-1)>1e-7:
                        raise ValueError('Midplane requires parallel planar faces')
                    distance=(q.origin-p.origin).dot(p.zDir)
                    if abs(distance)<1e-7:
                        raise ValueError('Midplane requires distinct noncoincident faces')
                    if abs(offset)>1e-9:
                        raise ValueError('Midplane has no additional offset')
                    p=offset_plane(p,distance/2)
                else:
                    p=offset_plane(p,offset)
                planes[f['id']]=(base,0,p)
                out.append(f)
                continue
            if f.get('datum_ref'):
                base,parent,p=earlier(planes,f['datum_ref'],'Datum parent')
            else:
                if base not in PLANES:raise ValueError('Invalid datum plane')
                parent=0;p=cq.Plane.named(base)
            if f.get('point_ref'):
                p=cq.Plane(earlier(points,f['point_ref'],'Plane origin'),xDir=p.xDir,normal=p.zDir)
            if f.get('axis_ref'):
                origin,n=earlier(axes,f['axis_ref'],'Plane normal axis')
                x=p.xDir-n.multiply(p.xDir.dot(n))
                if x.Length<1e-7:x=p.yDir-n.multiply(p.yDir.dot(n))
                p=cq.Plane(origin,xDir=x.normalized(),normal=n)
            p=p.rotated((length(f.get('tilt_x',0)),length(f.get('tilt_y',0)),0))
            p=offset_plane(p,offset)
            planes[f['id']]=(base,parent+offset,p)
        elif typ=='path' and f.get('path_space')=='world':
            sources=f.get('path_sources')
            projections=f.get('projected_sources',[])
            if not isinstance(projections,list) or len(projections)>100:
                raise ValueError('3D sketch supports up to 100 projected edges')
            if not isinstance(sources,list) or len(sources)>200 or len(sources)==1 or not (sources or projections):
                raise ValueError('3D sketch requires 2–200 points or projected reference edges')
            if f.get('curve','polyline')!='polyline':
                raise ValueError('Graphical 3D sketches currently support straight segments')
            closed=f.get('path_closed',False)
            if type(closed) is not bool:
                raise ValueError('Invalid 3D sketch closure state')
            solver=f.get('path_solver','sequential')
            if solver not in ('sequential','coupled'):
                raise ValueError('Unknown 3D sketch solver')
            coupled=closed or solver=='coupled'
            preserve=f.get('preserve_branch',False)
            if type(preserve) is not bool:
                raise ValueError('Invalid preserve bend side setting')
            if closed and len(sources)<3:
                raise ValueError('Closed 3D sketch requires at least three vertices')
            if not closed and 'closing_length' in f:
                raise ValueError('Closing length requires a closed 3D sketch')
            world=[];vertex_ids=set();endpoint_dof=[];frames=[]
            for row in sources:
                if not isinstance(row,dict) or not isinstance(row.get('id'),str) or not row['id'] or row['id'] in vertex_ids:
                    raise ValueError('3D sketch vertices require unique persistent IDs')
                vertex_ids.add(row['id'])
                if row.get('path_ref'):
                    if 'path_curve' in row:
                        if 'path_vertex' in row or 'position' in row:
                            raise ValueError('Choose a single projected curve point reference')
                        curves=earlier(spatial_curves,row['path_ref'],'3D sketch projected curves')
                        curve=earlier(curves,row['path_curve'],'Projected curve')
                        p=projected_curve_point(curve,row.get('fraction'))
                    else:
                        prior=earlier(spatial_paths,row['path_ref'],'3D sketch point')
                        p=earlier(prior,row.get('path_vertex'),'3D sketch vertex')
                elif 'position' in row:
                    local=vector(row['position'])
                    if abs(local.z)>1e-7:
                        raise ValueError('3D sketch plane point requires local Z=0')
                    p=plane_source(row,index).toWorldCoords(local)
                else:
                    p=point_source(row,index)
                if 'project_plane' in row:
                    if 'position' in row:
                        raise ValueError('Projected 3D sketch point requires a native source')
                    plane=plane_source(row['project_plane'],index)
                    local=plane.toLocalCoords(p)
                    p=plane.toWorldCoords((local.x,local.y,0))
                dof=2 if 'position' in row else 0
                frames.append(plane_source(row,index) if 'position' in row else None)
                if 'segment_constraint' in row and not coupled:
                    constraint=row['segment_constraint']
                    if not world or 'position' not in row or row.get('path_ref') or 'project_plane' in row:
                        raise ValueError('Driving 3D segment constraints require a free endpoint after an earlier vertex')
                    if not isinstance(constraint,dict) or constraint.get('from')!=sources[len(world)-1]['id']:
                        raise ValueError('3D segment start vertex changed; repair its constraint')
                    reference=None
                    if constraint.get('direction') in ('parallel','antiparallel','perpendicular','angle'):
                        matches=[j for j in range(1,len(world)) if sources[j]['id']==constraint.get('reference')]
                        if len(matches)!=1:
                            raise ValueError('Select an earlier reference segment; repair its constraint')
                        j=matches[0];reference=world[j]-world[j-1]
                    p,dof=solve_spatial_segment(world[-1],p,plane_source(row,index),constraint,reference,True)
                world.append(p);endpoint_dof.append(dof)
            if coupled and world:
                from .spatial_closed import solve_spatial_network
                world,network_dof=solve_spatial_network(sources,world,frames,f.get('closing_length'),closed=closed,preserve_branch=preserve)
                f['_spatial_network_dof']=network_dof
                endpoint_dof=[]
            f['_spatial_endpoint_dof']=endpoint_dof
            f['_spatial_seed_positions']={row['id']:[local.x,local.y,0.] for row,p,plane in zip(sources,world,frames) if plane is not None for local in [plane.toLocalCoords(p)]}
            f['path']=[list(p.toTuple()) for p in world]
            from .advanced import path_points
            if world:
                path_points(f)
            projected=[];used=set();vertices_by_id={row['id']:p for row,p in zip(sources,world)}
            for row in projections:
                if not isinstance(row,dict) or not isinstance(row.get('id'),str) or not row['id'] or row['id'] in used:
                    raise ValueError('Projected edges require unique persistent IDs')
                used.add(row['id'])
                if project_native is None:
                    raise ValueError('Select an earlier native edge for projection')
                plane=plane_source(row.get('project_plane'),index)
                curve=project_native(row,index,plane)
                def world_point(p):
                    return list(plane.toWorldCoords((p[0],p[1],0)).toTuple())
                record={'id':row['id'],'kind':curve['kind']}
                if 'points' in curve:
                    record['points']=[world_point(p) for p in curve['points']]
                    ids=[row['id']+':0',row['id']+':1']
                    if any(key in vertices_by_id for key in ids):
                        raise ValueError('Projected endpoint IDs must be unique')
                    record['vertex_ids']=ids
                    vertices_by_id.update({key:vector(p) for key,p in zip(ids,record['points'])})
                else:
                    record['center']=world_point(curve['center'])
                    record['u']=list((plane.xDir*curve['u'][0]+plane.yDir*curve['u'][1]).toTuple())
                    record['v']=list((plane.xDir*curve['v'][0]+plane.yDir*curve['v'][1]).toTuple())
                projected.append(record)
            f['_spatial_projected']=projected
            spatial_paths[f['id']]=vertices_by_id
            spatial_curves[f['id']]={row['id']:row for row in projected}
        elif typ=='sketch':
            ref=f.get('datum_ref')
            if ref:
                base,parent,p=earlier(planes,ref,'Sketch datum')
                f['plane']=base
                f['_frame']=frame(offset_plane(p,f.get('offset',0)))
                f['offset']=length(parent+length(f.get('offset',0)))
            ref=f.get('profile_ref')
            if ref:
                source=sketches.get(ref)
                if (source is None or source.get('kind')!=f.get('kind')
                        or source.get('plane','XY')!=f.get('plane','XY')
                        or f.get('kind') not in ('rectangle','circle')
                        or source.get('face_source') or f.get('face_source')):
                    raise ValueError('Projected profile requires an earlier active parallel rectangle or circle of the same kind')
                def plane_of(s):
                    return from_frame(s['_frame']) if s.get('_frame') else offset_plane(cq.Plane.named(s.get('plane','XY')).rotated((length(s.get('tilt_x',0)),length(s.get('tilt_y',0)),0)),s.get('offset',0))
                src,dst=plane_of(source),plane_of(f)
                if (src.xDir-dst.xDir).Length>1e-7 or (src.yDir-dst.yDir).Length>1e-7:
                    raise ValueError('Linked profile planes must have the same orientation; use Project Geometry instead')
                local=dst.toLocalCoords(src.toWorldCoords((source['x'],source['y'],0)))
                f['x'],f['y']=local.x,local.y
                for key in (('r',) if f['kind']=='circle' else ('w','h')):
                    f[key]=source[key]
            sketches[f['id']]=f
        out.append(f)
    return out,planes,sketches

def face_frame(face,offset=0):
    if face.geomType()!='PLANE':raise ValueError('Sketch requires a planar face')
    n=face.normalAt().normalized()
    x=cq.Vector(1,0,0)
    x=x-n.multiply(x.dot(n))
    if x.Length<1e-7:
        x=cq.Vector(0,1,0);x=x-n.multiply(x.dot(n))
    return offset_plane(cq.Plane(face.Center(),xDir=x.normalized(),normal=n),offset)
