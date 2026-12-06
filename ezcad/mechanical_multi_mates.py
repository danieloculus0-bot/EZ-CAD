"""Grounded simultaneous rigid datum constraints and local mobility analysis."""
import math
import warnings
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation


def solve(by_id, spec, resolve):
    from .mechanical_face_datums import geometry,select
    face_cache={}
    if not isinstance(spec,dict) or set(spec)!={'grounded','constraints'}:
        raise ValueError('Supply grounded components and simultaneous constraints')
    grounds,rows=spec['grounded'],spec['constraints']
    if not isinstance(grounds,list) or not grounds or any(not isinstance(k,str) or k not in by_id for k in grounds) or len(set(grounds))!=len(grounds):
        raise ValueError('Invalid grounded component set')
    if not isinstance(rows,list) or not 1<=len(rows)<=64:
        raise ValueError('Invalid simultaneous constraint count')
    def num(v):
        if type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e6:raise ValueError('Invalid datum dimension')
        return float(v)
    def vec(v):
        if not isinstance(v,list) or len(v)!=3:raise ValueError('Expected local XYZ datum')
        return np.array([num(x) for x in v])
    def datum(f,d,kind):
        if isinstance(d,dict) and ("face_ref" in d or "edge_ref" in d):
            from .kernel import rebuild
            if f["id"] not in face_cache:face_cache[f["id"]]=geometry(f["document"],rebuild,resolve)
            return select(face_cache[f["id"]],d,kind)
        if kind=='insert':raise ValueError('Insert requires native circular rims')
        if isinstance(d,str) and d in ('X','Y','Z'):
            return np.zeros(3),np.eye(3)['XYZ'.index(d)]
        if isinstance(d,str) and d in ('base','top'):
            doc,_=resolve(f['document']); fs=[s for s in doc['features'] if not s.get('suppressed')]
            if len(fs)<2 or fs[0].get('type')!='sketch' or fs[0].get('plane')!='XY' or fs[0].get('kind') not in ('circle','rectangle') or fs[0].get('offset',0)!=0 or fs[0].get('x')!=0 or fs[0].get('y')!=0 or fs[1].get('type')!='extrude' or fs[1].get('sketch')!=fs[0]['id'] or fs[1].get('operation','join')!='join' or any(s.get('type') not in ('hole','linear_pattern','circular_pattern') for s in fs[2:]):
                raise ValueError('Base/top requires reconstructed primitive extrusion')
            h=num(fs[1]['distance'])
            if h<=0:raise ValueError('Invalid extrusion datum height')
            return np.array([0.,0.,h if d=='top' else 0.]),np.array([0.,0.,1. if d=='top' else -1.])
        if not isinstance(d,dict) or set(d)!={'point_mm','direction'}:raise ValueError('Invalid local datum')
        p,n=vec(d['point_mm']),vec(d['direction']); mag=np.linalg.norm(n)
        if mag<1e-9:raise ValueError('Datum direction is zero')
        return p,n/mag
    pairs=[]; graph={k:set() for k in by_id}; active=set()
    for row in rows:
        fields={'kind','a','b','datum_a','datum_b','offset_mm'}
        if not isinstance(row,dict) or set(row) not in (fields,fields|{'flip'}):raise ValueError('Invalid simultaneous constraint')
        flip=row.get('flip',False)
        if type(flip) is not bool or ('flip' in row and row['kind']!='insert'):raise ValueError('Flip applies to Insert only')
        a,b,kind=row['a'],row['b'],row['kind']
        if not isinstance(a,str) or not isinstance(b,str) or a==b or a not in by_id or b not in by_id:raise ValueError('Invalid constraint component pair')
        if kind not in ('coaxial','mate','flush','parallel','perpendicular','point','insert'):raise ValueError('Unknown simultaneous constraint')
        offset=num(row['offset_mm'])
        if kind not in ('mate','flush','insert') and offset!=0:raise ValueError('Offset applies to planar or Insert constraints only')
        pa,da=datum(by_id[a],row['datum_a'],kind);pb,db=datum(by_id[b],row['datum_b'],kind)
        pairs.append((kind,a,b,pa,da,pb,db,offset,flip));graph[a].add(b);graph[b].add(a);active.update((a,b))
    reached=set(grounds);todo=list(grounds)
    while todo:
        a=todo.pop()
        for b in graph[a]-reached:reached.add(b);todo.append(b)
    if active-reached:raise ValueError('Constraint network has no grounded reference')
    free=sorted(active-set(grounds))
    if not free or len(free)>12:raise ValueError('Select one to twelve ungrounded constrained components')
    seed={k:(np.array([num(f.get(v,0)) for v in ('tx','ty','tz')]),Rotation.from_euler('xyz',[num(f.get(v,0)) for v in ('rx','ry','rz')],degrees=True)) for k,f in by_id.items()}
    scale=max(1.,max(max(np.linalg.norm(pa),np.linalg.norm(pb),abs(off)) for _,_,_,pa,_,pb,_,off,_ in pairs))
    def poses(x,base):
        out=dict(base)
        for i,k in enumerate(free):
            t,r=base[k];v=x[6*i:6*i+6];out[k]=(t+v[:3]*scale,Rotation.from_rotvec(v[3:])*r)
        return out
    def errors(p):
        blocks=[]
        for kind,a,b,la,na,lb,nb,off,flip in pairs:
            ta,ra=p[a];tb,rb=p[b];da=ra.apply(na);db=rb.apply(nb);delta=tb+rb.apply(lb)-ta-ra.apply(la)
            if kind=='insert':
                ang=db-(-da if flip else da);pos=delta-off*da
            elif kind=='coaxial': ang=np.cross(da,db); pos=(delta-np.dot(delta,da)*da)
            elif kind in ('mate','flush'):ang=db-(-da if kind=='mate' else da);pos=np.array([np.dot(delta,da)-off])
            elif kind=='parallel':ang=np.cross(da,db);pos=np.empty(0)
            elif kind=='perpendicular':ang=np.array([np.dot(da,db)]);pos=np.empty(0)
            else:ang=np.empty(0);pos=delta
            blocks.append((pos,ang))
        return blocks
    def residual(x,base):return np.concatenate([np.r_[p/scale,a] for p,a in errors(poses(x,base))])
    # An exactly reversed axis is a stationary point of the vector residual.
    # Seed the opposite orientation explicitly for grounded face/rim pairs.
    # Only the numerical starting pose changes; all rows still solve together.
    for kind,a,b,pa,na,pb,nb,off,flip in pairs:
        if kind not in ('insert','mate','flush') or (a in grounds)==(b in grounds):continue
        moving=b if a in grounds else a
        ta,ra=seed[a];tb,rb=seed[b]
        da,db=ra.apply(na),rb.apply(nb);sign=-1 if kind=='mate' or (kind=='insert' and flip) else 1
        if np.dot(da,db)*sign < -1+1e-8:
            direction=db if moving==b else da
            perpendicular=np.cross(direction,np.eye(3)[np.argmin(np.abs(direction))])
            turn=Rotation.from_rotvec(perpendicular/np.linalg.norm(perpendicular)*math.pi)
            t,r=seed[moving];seed[moving]=(t,turn*r)
    zero=np.zeros(6*len(free));sol=least_squares(lambda x:residual(x,seed),zero,max_nfev=300,ftol=1e-12,xtol=1e-12,gtol=1e-12)
    solved=poses(sol.x,seed);blocks=errors(solved)
    if not sol.success or any(np.linalg.norm(p)>1e-6 or np.linalg.norm(a)>1e-8 for p,a in blocks):
        raise ValueError('Conflicting or unresolved simultaneous assembly constraints')
    # Central differences in physical local pose coordinates at the solution.
    step=1e-5;J=np.column_stack([(residual(zero+v*step,solved)-residual(zero-v*step,solved))/(2*step) for v in np.eye(len(zero))])
    _,sv,vh=np.linalg.svd(J,full_matrices=True);rank=int(np.sum(sv>max(1e-8,sv[0]*1e-7)))
    null=vh[rank:].T
    def directions(block):
        if not block.size:return []
        u,s,_=np.linalg.svd(block,full_matrices=False)
        return [u[:,i].tolist() for i in range(len(s)) if s[i]>1e-7]
    mobility=[]
    for k in sorted(by_id):
        if k in grounds:
            block=np.zeros((6,0));state='grounded'
        elif k in free:
            i=free.index(k);block=null[6*i:6*i+6];state='constrained'
        else:
            block=np.eye(6);state='outside_network'
        t,r=solved[k]
        tr,rot=directions(block[:3]),directions(block[3:])
        mobility.append({'component':k,'state':state,'origin_mm':t.tolist(),
                         'local_dof':len(directions(block)),
                         'translation_directions':tr,'rotation_axes':rot})
    for k in free:
        t,r=solved[k]
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore',message='Gimbal lock detected.*',category=UserWarning)
            e=r.as_euler('xyz',degrees=True)
        for key,v in zip(('tx','ty','tz','rx','ry','rz'),[*t,*e]):by_id[k][key]=num(float(v))
    return [{'kind':'simultaneous_placement','grounded':grounds.copy(),'solved_components':free,
             'constraint_count':len(rows),'jacobian_rank':rank,'remaining_dof':len(zero)-rank,
             'component_mobility':mobility,
             'max_position_residual_mm':float(max(np.linalg.norm(p) for p,a in blocks)),
             'max_orientation_residual':float(max(np.linalg.norm(a) for p,a in blocks)),
             'mobility_basis':'local linearized Jacobian; not a global motion guarantee'}]
