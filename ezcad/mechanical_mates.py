"""Deterministic directed datum mates for reviewed fixed assemblies."""
import math
import warnings
import numpy as np
from scipy.spatial.transform import Rotation


def solve(by_id, rows, resolve):
    if not isinstance(rows,list) or len(rows)>64:
        raise ValueError('Invalid placement constraints')
    def number(v):
        if type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e6:
            raise ValueError('Invalid mate dimension')
        return float(v)
    def pose(f):
        return (np.array([number(f.get(k,0)) for k in ('tx','ty','tz')]),
                Rotation.from_euler('xyz',[number(f.get(k,0)) for k in ('rx','ry','rz')],degrees=True))
    def datum(f,selector,face):
        if not face:
            if selector not in ('X','Y','Z'):raise ValueError('Select a local datum axis')
            return np.zeros(3),np.eye(3)['XYZ'.index(selector)]
        if selector not in ('base','top'):raise ValueError('Select base or top datum plane')
        doc,_=resolve(f['document']); fs=[s for s in doc['features'] if not s.get('suppressed')]
        if len(fs)<2 or fs[0].get('type')!='sketch' or fs[0].get('kind') not in ('circle','rectangle') or fs[0].get('plane')!='XY' or fs[0].get('offset',0)!=0 or fs[0].get('x')!=0 or fs[0].get('y')!=0 or fs[1].get('type')!='extrude' or fs[1].get('sketch')!=fs[0]['id'] or fs[1].get('operation','join')!='join' or any(s.get('type') not in ('hole','linear_pattern','circular_pattern') for s in fs[2:]):
            raise ValueError('Face mates require reconstructed primitive extrusion datums')
        h=number(fs[1]['distance'])
        if h<=0:raise ValueError('Invalid extrusion datum height')
        return np.array([0.,0.,h if selector=='top' else 0.]),np.array([0.,0.,1. if selector=='top' else -1.])
    drivers={}
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'kind','a','b','datum_a','datum_b','offset_mm'}:
            raise ValueError('Invalid directed placement constraint')
        a,b=row['a'],row['b'];kind=row['kind']
        if not isinstance(a,str) or not isinstance(b,str) or a==b or a not in by_id or b not in by_id or b in drivers:
            raise ValueError('Missing component or multiple placement drivers')
        if kind not in ('coaxial','mate','flush','coaxial_mate','coaxial_flush'):
            raise ValueError('Unsupported placement constraint')
        if row['offset_mm'] is None and kind!='coaxial':raise ValueError('Explicit face offset required')
        if row['offset_mm'] is not None:number(row['offset_mm'])
        drivers[b]=row
    done=set(); visiting=set(); receipts=[]
    def visit(b):
        if b in done or b not in drivers:return
        if b in visiting:raise ValueError('Cyclic placement dependency')
        visiting.add(b); row=drivers[b];a=row['a'];visit(a)
        fa,fb=by_id[a],by_id[b];kind=row['kind'];face=kind!='coaxial'
        la,na=datum(fa,row['datum_a'],face);lb,nb=datum(fb,row['datum_b'],face)
        ta,ra=pose(fa);tb,rb=pose(fb);pa=ta+ra.apply(la);da=ra.apply(na)
        pb=tb+rb.apply(lb);db=rb.apply(nb)
        target=-da if kind in ('mate','coaxial_mate') else da
        if kind=='coaxial' and np.dot(db,da)<0:target=-da
        cross=np.cross(db,target);sin=float(np.linalg.norm(cross));cos=float(np.clip(np.dot(db,target),-1,1))
        if sin>1e-12: delta=Rotation.from_rotvec(cross/sin*math.atan2(sin,cos))
        elif cos<0:
            # Deterministic half turn about the least-aligned global basis.
            v=np.cross(db,np.eye(3)[int(np.argmin(abs(db)))]);delta=Rotation.from_rotvec(v/np.linalg.norm(v)*math.pi)
        else:delta=Rotation.identity()
        rot=delta*rb
        seed=pb-pa; axial=float(np.dot(seed,da)); transverse=seed-axial*da
        gap=axial if row['offset_mm'] is None else number(row['offset_mm'])
        desired=pa+gap*da
        if kind in ('mate','flush'):desired+=transverse
        translation=desired-rot.apply(lb)
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore',message='Gimbal lock detected.*',category=UserWarning)
            euler=rot.as_euler('xyz',degrees=True)
        for key,v in zip(('tx','ty','tz','rx','ry','rz'),[*translation,*euler]):fb[key]=number(float(v))
        t2,r2=pose(fb);p2=t2+r2.apply(lb);d2=r2.apply(nb)
        residual=p2-pa-gap*da
        if kind in ('mate','flush'):residual=np.dot(residual,da)*da
        if np.linalg.norm(residual)>1e-7 or np.linalg.norm(d2-target)>1e-9:
            raise ValueError('Mate placement verification failed')
        receipts.append({**row,'solved_translation_mm':translation.tolist(),'solved_rotation_deg':euler.tolist(),
                         'resolved_offset_mm':gap,'position_residual_mm':float(np.linalg.norm(residual)),
                         'direction_residual':float(np.linalg.norm(d2-target))})
        visiting.remove(b);done.add(b)
    for b in drivers:visit(b)
    return receipts
