"""Length-preserving skeletal pose normalization, separate from surface fusion."""
import numpy as np

CHAINS={'left_arm':('b11','b13','b15'),'right_arm':('b12','b14','b16'),
        'left_leg':('b23','b25','b27'),'right_leg':('b24','b26','b28')}


def segment_transform(source,target,extent):
    """Map a posed segment onto its canonical axis, without guessing twist."""
    a,b=np.asarray(source,float);c,d=np.asarray(target,float)
    x=b-a;y=d-c;lx=float(np.linalg.norm(x));ly=float(np.linalg.norm(y))
    if min(lx,ly)<=extent*1e-6:raise ValueError('Degenerate segment')
    if abs(lx-ly)>max(.02*ly,extent*1e-6):raise ValueError('Segment length conflict')
    u=x/lx;v=y/ly;cos=float(np.clip(u@v,-1,1));cross=np.cross(u,v)
    if cos<-1+1e-8:raise ValueError('Antiparallel axis has ambiguous rotation')
    S=np.array([[0,-cross[2],cross[1]],[cross[2],0,-cross[0]],[-cross[1],cross[0],0]])
    R=np.eye(3)+S+S@S/(1+cos)
    t=c-R@a
    return {'rotation':R.tolist(),'translation':t.tolist(),'posed_length':lx,
            'canonical_length':ly,'endpoint_residual':float(np.linalg.norm(R@b+t-d)),
            'axial_twist_verified':False,'surface_mapping_authorized':False}


def normalize(canonical,posed,extent):
    if not np.isfinite(extent) or extent<=0:raise ValueError('Invalid canonical extent')
    for points in (canonical,posed):
        if not isinstance(points,dict):raise ValueError('Invalid joint coordinates')
        for p in points.values():
            p=np.asarray(p,float)
            if p.shape!=(3,) or not np.isfinite(p).all():raise ValueError('Invalid joint coordinates')
    chains={}
    for name,keys in CHAINS.items():
        if not all(k in canonical and k in posed for k in keys):
            chains[name]={'status':'insufficient_joint_evidence'};continue
        segments=[]
        try:
            for a,b in zip(keys,keys[1:]):
                segments.append({'from':a,'to':b,**segment_transform([posed[a],posed[b]],[canonical[a],canonical[b]],extent)})
        except ValueError as exc:
            chains[name]={'status':'rejected','reason':str(exc)};continue
        a,b=segments
        joint=np.asarray(posed[keys[1]])
        gap=float(np.linalg.norm(np.asarray(a['rotation'])@joint+a['translation']-np.asarray(b['rotation'])@joint-b['translation']))
        if gap>max(.02*a['canonical_length'],extent*1e-6):
            chains[name]={'status':'rejected','reason':'Shared joint closure conflict'};continue
        chains[name]={'status':'axis_normalized','segments':segments,'shared_joint_residual':gap,
                      'surface_mapping_authorized':False}
    return {'chains':chains,'canonical_modified':False,'surface_modified':False,
            'limitation':'Joint axes only. Axial twist and soft tissue deformation are not established.'}


def triangulate_joints(observations,projections,masks,ids,tolerance):
    from .anatomical_features import _solve,_errors,_independent
    keys=sorted({k for chain in CHAINS.values() for k in chain})
    points={};evidence={}
    for k in keys:
        rows=[]
        for i in ids:
            if k not in observations[i] or masks[i] is None:continue
            P=np.asarray(projections[i],float);uv=np.asarray(observations[i][k],float)
            m=np.asarray(masks[i],bool);h,w=m.shape
            if P.shape!=(3,4) or not np.isfinite(P).all() or uv.shape!=(2,) or not np.isfinite(uv).all():continue
            if not (0<=uv[0]<w and 0<=uv[1]<h):continue
            x,y=np.clip(np.rint(uv).astype(int),[0,0],[w-1,h-1])
            if m[max(0,y-2):y+3,max(0,x-2):x+3].any():rows.append((i,P,uv))
        evidence[k]={'status':'insufficient_evidence','views':[r[0] for r in rows]}
        if len(rows)<3:continue
        train=rows[:-1];p=_solve(train)
        if p is None or not _independent(train,p) or not any(_independent([r,rows[-1]],p) for r in train):continue
        errors=_errors(rows,p)
        if not np.isfinite(errors).all() or errors.max()>tolerance:
            evidence[k]['status']='reprojection_conflict';continue
        points[k]=p.tolist();evidence[k].update(status='triangulated_estimate',holdout_view=rows[-1][0],holdout_error_px=float(errors[-1]))
    return points,evidence


def evaluate_groups(groups,canonical,observations,masks,allowed,extent,tolerance=2.):
    if not isinstance(groups,list) or len(groups)>4 or not .5<=tolerance<=5:raise ValueError('Invalid skeletal pose groups')
    results=[];used=set()
    for group in groups:
        if not isinstance(group,dict) or group.get('same_alternate_pose_reviewed') is not True:raise ValueError('Review each alternate pose group')
        ids=group.get('views');cameras=group.get('projections')
        if not isinstance(ids,list) or not 3<=len(ids)<=12 or any(type(i) is not int or i not in allowed for i in ids) or len(set(ids))!=len(ids) or set(ids)&used:
            raise ValueError('Require distinct noncanonical alternate pose views')
        if not isinstance(cameras,list) or len(cameras)!=len(ids):raise ValueError('Supply camera projections in one common relative-scale frame')
        P={i:np.asarray(p,float) for i,p in zip(ids,cameras)}
        if any(p.shape!=(3,4) or not np.isfinite(p).all() or abs(np.linalg.det(p[:,:3]))<1e-12 for p in P.values()):raise ValueError('Invalid alternate pose camera')
        used.update(ids)
        # Automatically estimated group cameras carry the detector-scale
        # tolerance they were validated at; never tighter than requested.
        scale=group.get('effective_tolerance_px',0.)
        if type(scale) not in (int,float) or not 0<=scale<=64:raise ValueError('Invalid group tolerance')
        points,evidence=triangulate_joints(observations,P,masks,ids,max(tolerance,float(scale)))
        results.append({'views':ids,'joint_evidence':evidence,'posed_joints':points,**normalize(canonical,points,extent),
                        **({'camera_estimation':group['camera_estimation']} if isinstance(group.get('camera_estimation'),dict) else {})})
    return {'groups':results,'canonical_modified':False,'alternate_pose_used_for_global_hull':False,
            'camera_calibration_verified':False,'surface_mapping_authorized':False}
