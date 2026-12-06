"""Associative fixed-root component patterns. All distances in native mm."""
from copy import deepcopy
import math
import numpy as np
from scipy.spatial.transform import Rotation
from .modeling import val

def refresh_patterns(model):
    records=model.get('component_patterns',[])
    if not records:return model
    if not isinstance(records,list) or len(records)>20:raise ValueError('Invalid component pattern table')
    result=deepcopy(model)
    features=result['features']
    by_id={f['id']:f for f in features}
    if len(by_id)!=len(features):raise ValueError('Duplicate occurrence ID')
    generated={f['id'] for f in features if f.get('pattern_owner')}
    hardware_ids={i for m in result.get('hardware_mates',[]) for i in m.get('ids',{}).values()}
    from .parameters import resolve
    resolved,_=resolve(result)
    resolved_by_id={f['id']:f for f in resolved['features']}
    if (result.get('mechanical_relationships') or result.get('assembly_mates') or result.get('closed_loop') or result.get('loop_closure')):
        raise ValueError('Component patterns currently require independent root placements')
    if any(f.get('parent') in generated for f in features if f['id'] not in generated):
        raise ValueError('Pattern member has dependent components')
    if any(p.get('feature') in generated for p in result.get('parameters',{}).values()):
        raise ValueError('Pattern members are controlled by their seed')
    if any(r.get('component_id') in generated or any(s[0] in generated for s in r.get('sources',[])) for r in result.get('hardware_mates',[])):
        raise ValueError('Hardware stacks cannot reference generated pattern members yet')
    roots=[f for f in features if f['id'] not in generated]
    used={f['id'] for f in roots}; owners=set(); expanded=[]
    def count(n):
        n=val(n)
        if not n.is_integer() or not 1<=n<=50:raise ValueError('Pattern count must be 1–50')
        return int(n)
    def vector(v):
        if not isinstance(v,list) or len(v)!=3:raise ValueError('Expected XYZ vector')
        return np.array([val(x) for x in v],float)
    for rec in records:
        ident=rec.get('id'); seed=by_id.get(rec.get('seed'))
        if not isinstance(ident,str) or not ident or ident in owners or not seed or seed['id'] in hardware_ids or seed.get('pattern_owner') or seed.get('type')!='component' or seed.get('suppressed') or seed.get('parent') or (seed.get('joint') or {}).get('kind','fixed')!='fixed':
            raise ValueError('Select an independent active root component as pattern seed')
        owners.add(ident)
        pose_seed=resolved_by_id[seed['id']]
        origin=np.array([val(pose_seed.get(k,0)) for k in ('tx','ty','tz')])
        rotation=Rotation.from_euler('xyz',[val(pose_seed.get(k,0)) for k in ('rx','ry','rz')],degrees=True)
        placements=[]
        kind=rec.get('kind')
        if kind=='rectangular':
            nx,ny=count(rec['nx']),count(rec['ny'])
            dx,dy=val(rec['dx']),val(rec['dy'])
            if nx*ny<2 or nx*ny>100 or (nx>1 and not dx) or (ny>1 and not dy):raise ValueError('Invalid rectangular pattern extent')
            plane=rec.get('plane','XY')
            if plane not in ('XY','XZ','YZ'):raise ValueError('Invalid pattern plane')
            for i in range(nx):
                for j in range(ny):
                    if not i and not j:continue
                    delta=np.zeros(3);delta['XYZ'.index(plane[0])]=i*dx;delta['XYZ'.index(plane[1])]=j*dy
                    placements.append((f'{i}-{j}',origin+delta,rotation))
        elif kind=='circular':
            n=count(rec['count']);angle=val(rec['angle'])
            if n<2 or not 0<abs(angle)<=360:raise ValueError('Invalid circular pattern extent')
            axis=rec.get('axis','Z')
            if axis not in ('X','Y','Z'):raise ValueError('Invalid pattern axis')
            pivot=vector(rec.get('center_mm',[0,0,0]));direction=np.eye(3)['XYZ'.index(axis)]
            if np.linalg.norm(np.cross(origin-pivot,direction))<1e-7:raise ValueError('Seed is on the pattern axis')
            step=angle/(n if abs(angle)==360 else n-1)
            for i in range(1,n):
                turn=Rotation.from_rotvec(direction*math.radians(i*step))
                placements.append((str(i),pivot+turn.apply(origin-pivot),turn*rotation))
        elif kind=='hole':
            # A feature-driven pattern uses exact surviving native hole centers,
            # not an independent pitch/count copy. The seed placement is retained.
            from .fasteners import _pattern_members
            from .drawing_hole_references import _measure
            from .parameters import resolve
            from .kernel import rebuild
            driver=resolved_by_id.get(rec.get('driver'))
            if not driver or driver.get('pattern_owner') or driver.get('suppressed') or driver.get('parent') or (driver.get('joint') or {}).get('kind','fixed')!='fixed' or driver['id']==seed['id']:
                raise ValueError('Select a separate active fixed root hole-pattern component')
            doc,_=resolve(driver['document'])
            members=_pattern_members(doc,rec['feature'])
            shape=rebuild(doc)
            if shape is None:raise ValueError('Hole-pattern source has no geometry')
            points=[]
            for member in members:
                try:
                    measured=_measure(member,'bore',shape.Solids())
                    points.append(np.array(measured['center_mm'],float))
                except ValueError as exc:
                    raise ValueError('Pattern hole '+member['id']+' no longer exists') from exc
            dr=Rotation.from_euler('xyz',[val(driver.get(k,0)) for k in ('rx','ry','rz')],degrees=True)
            for i,point in enumerate(points[1:],1):
                placements.append((str(i),origin+dr.apply(point-points[0]),rotation))
        else:raise ValueError('Unknown component pattern')
        for slot,t,r in placements:
            fid=f'{ident}@{slot}'
            if fid in used:raise ValueError('Pattern occurrence ID collision')
            used.add(fid)
            item=deepcopy(seed);item.update(id=fid,name=(seed.get('name') or seed['id'])+' : '+slot,pattern_owner=ident,grounded=False)
            item.pop('parent',None);item['joint']={'kind':'fixed'}
            for k,v in zip(('tx','ty','tz','rx','ry','rz'),[*t,*r.as_euler('xyz',degrees=True)]):item[k]=float(v)
            expanded.append(item)
    if any(f.get('pattern_owner') not in owners for f in features if f.get('pattern_owner')):raise ValueError('Missing pattern definition')
    if len(roots)+len(expanded)>200:raise ValueError('Pattern exceeds 200-component budget')
    result['features']=roots+expanded
    return result
