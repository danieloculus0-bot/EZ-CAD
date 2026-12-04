"""Reference-seeded whole-body camera initialization.

The body counterpart of ``face_reference_camera``. A face is close to rigid,
so a generic face can seed poses directly. A body is articulated: a generic
standing pose is wrong for almost every photograph. The generic reference is
therefore used only for

* a coarse first pose from the near-rigid head/torso core, and
* pose-invariant *segment length ratios* (upper arm, thigh, shoulder width...)
  as weak, robust priors during bundle adjustment.

Limb positions come from the photographs. Fitted points are never exported:
anchors are re-triangulated from the accepted cameras, and every camera must
reproject landmarks that never entered its fit. A view that fails is rejected
with a reason instead of failing the whole capture, provided three remain.

The reference proportions are generic adult anthropometry written for this
module. They are a starting hypothesis, never evidence about the subject;
asymmetry, unusual proportions and missing limbs are preserved because
priors only act between landmarks that were actually observed.
"""
import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import lil_matrix
from .face_reference_camera import _triangulate

# Relaxed standing pose, centimetres. x: subject's left, y: up, z: forward.
_LEFT={0:(0,158,10),7:(7.5,160,0),11:(19,143,0),13:(24,114,-3),15:(27,89,1),
       17:(30,80,1),19:(28,79,5),21:(25,83,6),23:(10,93,0),25:(10,50,2),
       27:(10,8,-3),29:(10,2,-7),31:(11,1,14)}
REFERENCE={}
for _i,(_x,_y,_z) in _LEFT.items():
    REFERENCE['b'+str(_i)]=np.array([_x,_y,_z],float)
    if _i:REFERENCE['b'+str(_i+1)]=np.array([-_x,_y,_z],float)
_C=np.mean(list(REFERENCE.values()),axis=0)
_S=100/np.sqrt(np.mean([np.sum((p-_C)**2) for p in REFERENCE.values()]))
REFERENCE={k:(p-_C)*_S for k,p in REFERENCE.items()}

# Near-rigid core used for the first per-view pose.
CORE=('b0','b7','b8','b11','b12','b23','b24')
# Segment pairs whose lengths do not depend on pose (left side; right mirrors).
_SEG=((11,13),(13,15),(15,17),(15,19),(15,21),(23,25),(25,27),(27,29),(27,31),(29,31),
      (11,23),(7,11),(0,7))
SEGMENTS=[]
MIRRORED=[]
for _a,_b in _SEG:
    left=('b'+str(_a),'b'+str(_b))
    right=tuple('b'+str(i+1) if i else 'b0' for i in (_a,_b))
    SEGMENTS+=[left,right];MIRRORED.append((left,right))
SEGMENTS+=[('b11','b12'),('b23','b24'),('b7','b8'),('b11','b24'),('b12','b23')]
HELD_OUT_ORDER=('b29','b30','b8','b19','b20','b7','b31','b32','b17','b18')
SEGMENT_SIGMA=.12      # generic-to-individual proportion spread (log ratio)
SYMMETRY_SIGMA=.10     # weak; real asymmetry survives strong photo evidence


def _K(f,w,h):
    return np.array([[f,0,(w-1)/2],[0,f,(h-1)/2],[0,0,1.]])


def _projection(cam,w,h):
    return _K(np.exp(cam[6]),w,h)@np.column_stack((cv2.Rodrigues(cam[:3])[0],cam[3:6]))


def _core_pose(X,q,K,size):
    """Per-view pose from the near-rigid core, falling back to robust all-label PnP."""
    try:
        if len(X)>=4 and np.linalg.matrix_rank(X-X.mean(0),tol=1e-3)>=3:
            ok,rv,tv=cv2.solvePnP(X,q,K,None,flags=cv2.SOLVEPNP_SQPNP)
            if ok:return np.r_[rv.ravel(),tv.ravel()]
    except cv2.error:
        pass
    return None


def _initial_pose(train,obs,K,size):
    core=[k for k in CORE if k in train and k in obs]
    if len(core)>=4:
        pose=_core_pose(np.array([REFERENCE[k] for k in core]),np.array([obs[k] for k in core]),K,size)
        if pose is not None:
            keys=core
        else:keys=None
    else:pose=keys=None
    if pose is None:
        keys=[k for k in train if k in obs]
        if len(keys)<6:return None
        try:
            ok,rv,tv,_=cv2.solvePnPRansac(np.array([REFERENCE[k] for k in keys]),np.array([obs[k] for k in keys]),K,None,
                iterationsCount=300,reprojectionError=float(.06*size),confidence=.99,flags=cv2.SOLVEPNP_EPNP)
        except cv2.error:return None
        if not ok:return None
        pose=np.r_[rv.ravel(),tv.ravel()]
    X=np.array([REFERENCE[k] for k in keys]);q=np.array([obs[k] for k in keys])
    fit=least_squares(lambda p:(cv2.projectPoints(X,p[:3],p[3:],K,None)[0].reshape(-1,2)-q).ravel(),
                      pose,loss='huber',f_scale=.02*size,max_nfev=80)
    depth=(X@cv2.Rodrigues(fit.x[:3])[0].T+fit.x[3:])[:,2]
    return fit.x if np.isfinite(fit.x).all() and np.all(depth>0) else None


def _tolerance(tolerance,w,h):
    # Whole-body detectors localise joints to a fraction of the frame, not to
    # fixed pixels. The floor is reported so it is never a hidden relaxation.
    return float(max(tolerance,.008*max(w,h)))


def _bundle(ids,views,obs,train,cams0,tols):
    """Joint subject-landmark and camera fit with pose-invariant priors."""
    n=len(train);m=len(ids);index={k:j for j,k in enumerate(train)}
    P0=[_projection(c,*views[i]['dimensions']) for c,i in zip(cams0,ids)]
    init=np.empty((n,3));seeded=[]
    for k,key in enumerate(train):
        rows=[(P,obs[i][key]) for P,i in zip(P0,ids) if key in obs[i]]
        p=_triangulate(rows) if len(rows)>=2 else None
        ok=p is not None and np.linalg.norm(p-REFERENCE[key])<=60 and all((P@np.r_[p,1.])[2]>0 for P,_ in rows)
        init[k]=p if ok else REFERENCE[key]
        if not ok:seeded.append(key)
    tracks=[(j,index[key],obs[i][key]) for j,i in enumerate(ids) for key in train if key in obs[i]]
    ij=np.array([(j,k) for j,k,_ in tracks]);uv=np.array([u for _,_,u in tracks]);count=len(uv)
    scale=np.array([tols[j] for j,_ in ij])[:,None]
    segments=[(index[a],index[b],np.linalg.norm(REFERENCE[a]-REFERENCE[b])) for a,b in SEGMENTS if a in index and b in index]
    mirrored=[(index[l[0]],index[l[1]],index[r[0]],index[r[1]]) for l,r in MIRRORED
              if all(x in index for x in (*l,*r))]
    priors=[]
    for j,i in enumerate(ids):
        prior=views[i].get('focal_px_prior')
        priors.append((np.log(prior),.15) if prior is not None else (cams0[j][6],.6))
    rows=2*count+3*n+len(segments)+len(mirrored)+m
    sparsity=lil_matrix((rows,3*n+7*m),dtype=int)
    for q,(j,k) in enumerate(ij):
        sparsity[2*q:2*q+2,3*k:3*k+3]=1;sparsity[2*q:2*q+2,3*n+7*j:3*n+7*j+7]=1
    r=2*count
    for k in range(n):sparsity[r+3*k:r+3*k+3,3*k:3*k+3]=1
    r+=3*n
    for s,(a,b,_) in enumerate(segments):sparsity[r+s,3*a:3*a+3]=1;sparsity[r+s,3*b:3*b+3]=1
    r+=len(segments)
    for s,group in enumerate(mirrored):
        for a in group:sparsity[r+s,3*a:3*a+3]=1
    r+=len(mirrored)
    for j in range(m):sparsity[r+j,3*n+7*j+6]=1
    unit=float(np.median(tols))
    def residual(z):
        pts=z[:3*n].reshape(n,3);cam=z[3*n:].reshape(m,7);out=np.empty((count,2))
        for j,i in enumerate(ids):
            w,h=views[i]['dimensions'];mask=ij[:,0]==j
            out[mask]=cv2.projectPoints(pts[ij[mask,1]],cam[j,:3],cam[j,3:6],_K(np.exp(cam[j,6]),w,h),None)[0].reshape(-1,2)-uv[mask]
        # Normalise each view's residual by its own detector tolerance so
        # high-resolution photos do not dominate low-resolution ones.
        out=out/scale*unit
        seg=[unit*np.log(max(np.linalg.norm(pts[a]-pts[b]),1e-6)/L)/SEGMENT_SIGMA for a,b,L in segments]
        sym=[.5*unit*np.log(max(np.linalg.norm(pts[a]-pts[b]),1e-6)/max(np.linalg.norm(pts[c]-pts[d]),1e-6))/SYMMETRY_SIGMA
             for a,b,c,d in mirrored]
        foc=[unit*(cam[j,6]-mu)/sd for j,(mu,sd) in enumerate(priors)]
        return np.r_[out.ravel(),.015*(pts-init).ravel(),seg,sym,foc]
    z0=np.r_[init.ravel(),np.asarray(cams0).ravel()]
    sizes=[max(views[i]['dimensions']) for i in ids]
    lower=np.r_[[-np.inf]*(3*n),np.ravel([[-np.inf]*6+[np.log(.25*s)] for s in sizes])]
    upper=np.r_[[np.inf]*(3*n),np.ravel([[np.inf]*6+[np.log(min(20000,6*s))] for s in sizes])]
    z0=np.clip(z0,lower+1e-9,upper-1e-9)
    fit=least_squares(residual,z0,jac_sparsity=sparsity.tocsr(),bounds=(lower,upper),
                      loss='soft_l1',f_scale=unit,max_nfev=300,x_scale='jac')
    z=fit.x;pts=z[:3*n].reshape(n,3);cam=z[3*n:].reshape(m,7)
    err=np.empty(count)
    for j,i in enumerate(ids):
        w,h=views[i]['dimensions'];mask=ij[:,0]==j
        err[mask]=np.linalg.norm(cv2.projectPoints(pts[ij[mask,1]],cam[j,:3],cam[j,3:6],_K(np.exp(cam[j,6]),w,h),None)[0].reshape(-1,2)-uv[mask],axis=1)
    return pts,cam,ij,err,seeded


def _validate(ids,views,obs,held,P,pts,ij,err,tols):
    """Per-view independent checks; returns (passed, report row, reason)."""
    out=[]
    for j,i in enumerate(ids):
        tol=tols[j];e=err[ij[:,0]==j];checks=[]
        for key in held:
            if key not in obs[i]:continue
            rows=[(P[k],obs[ids[k]][key]) for k in range(len(ids)) if k!=j and key in obs[ids[k]]]
            p=_triangulate(rows) if len(rows)>=2 else None
            if p is None:continue
            q=P[j]@np.r_[p,1.]
            checks.append(float(np.linalg.norm(q[:2]/q[2]-obs[i][key])) if q[2]>0 else float('inf'))
        h=np.asarray(checks);good=int(np.sum(h<=tol))
        depth=pts@P[j][2,:3]+P[j][2,3]
        reason=None
        if np.any(depth<=0):reason='landmarks behind camera'
        elif np.sum(e<=tol)<max(6,int(np.ceil(.7*len(e)))):reason='training reprojection consensus failed'
        elif len(h)<2:reason='insufficient independent held-out landmarks'
        elif good<max(2,int(np.ceil(.67*len(h)))):reason='held-out landmark consensus failed'
        out.append((reason is None,{'held_out_count':len(h),'held_out_inliers':good,
            'held_out_median_px':float(np.median(h)) if len(h) else None},reason))
    return out


def initialize(views,stable,neutral,tolerance=2.):
    """Same-pose whole-body views; held-out labels never enter camera fitting."""
    if type(tolerance) not in (int,float) or not .5<=tolerance<=4 or not isinstance(views,list) or not 3<=len(views)<=48:
        raise ValueError('Invalid body reference camera request')
    ids=sorted(set(neutral))
    if len(ids)<3 or any(type(i) is not int or not 0<=i<len(views) for i in ids):raise ValueError('Need three same-pose body views')
    ids=ids if len(ids)<=16 else [ids[i] for i in np.linspace(0,len(ids)-1,16,dtype=int)]
    obs={}
    for i in ids:
        row=views[i];dims=row.get('dimensions')
        if not isinstance(dims,list) or len(dims)!=2 or any(type(v) is not int or not 32<=v<=8192 for v in dims):
            raise ValueError('Invalid reference photo dimensions')
        w,h=dims;prior=row.get('focal_px_prior')
        if prior is not None and (type(prior) not in (int,float) or not 20<=prior<=20000):raise ValueError('Invalid focal prior')
        obs[i]={k:np.asarray(p,float) for k,p in row['observations'].items() if k in REFERENCE and k in stable}
        if any(p.shape!=(2,) or not np.isfinite(p).all() or not (0<=p[0]<w and 0<=p[1]<h) for p in obs[i].values()):
            raise ValueError('Invalid reference observation')
    labels=sorted([k for k in set(stable)&set(REFERENCE) if sum(k in obs[i] for i in ids)>=3],key=lambda k:int(k[1:]))
    # Hold out distal leaves (heels, ears, index fingers...) so validation
    # never removes a hub such as a wrist and the segment priors around it.
    held=[k for k in HELD_OUT_ORDER if k in labels][:5];train=[k for k in labels if k not in held]
    if len(train)<10 or len(held)<3:raise ValueError('Insufficient shared body landmarks for independent reference fit')
    rejected={}
    for i in list(ids):
        if sum(k in obs[i] for k in train)<8:rejected[i]='fewer than eight visible training landmarks'
    ids=[i for i in ids if i not in rejected]
    if len(ids)<3:raise ValueError('Insufficient visible body training landmarks')
    best=None;failures=[]
    for ratio in (.8,1.2,1.8):
        cams=[];tols=[]
        for i in ids:
            w,h=views[i]['dimensions'];prior=views[i].get('focal_px_prior')
            f=float(prior if prior is not None else ratio*max(w,h))
            pose=_initial_pose(train,obs[i],_K(f,w,h),max(w,h))
            if pose is None:break
            cams.append(np.r_[pose,np.log(f)]);tols.append(_tolerance(tolerance,w,h))
        if len(cams)!=len(ids):failures.append(f'ratio {ratio}: initial core pose failed');continue
        active=list(ids);active_cams=cams;active_tols=tols;dropped={}
        for _ in range(1+max(2,len(ids)//3)):
            try:
                pts,cam,ij,err,seeded=_bundle(active,views,obs,train,active_cams,active_tols)
            except (ValueError,cv2.error,np.linalg.LinAlgError) as exc:
                failures.append(f'ratio {ratio}: '+str(exc)[:200]);pts=None;break
            if not np.isfinite(cam).all() or not np.isfinite(pts).all():pts=None;break
            P=[_projection(c,*views[i]['dimensions']) for c,i in zip(cam,active)]
            checks=_validate(active,views,obs,held,P,pts,ij,err,active_tols)
            bad=[j for j,(ok,_,_) in enumerate(checks) if not ok]
            if not bad:break
            # Drop only the worst view and refit; one poor photograph must
            # not drag the others away from consensus.
            worst=max(bad,key=lambda j:float(np.median(err[ij[:,0]==j]))/active_tols[j])
            dropped[active[worst]]=checks[worst][2]
            keep=[j for j in range(len(active)) if j!=worst]
            if len(keep)<3:pts=None;break
            active=[active[j] for j in keep];active_cams=[cam[j] for j in keep];active_tols=[active_tols[j] for j in keep]
        else:pts=None
        if pts is None:failures.append(f'ratio {ratio}: held-out consensus failed');continue
        inl=sum(int(np.sum(err[ij[:,0]==j]<=active_tols[j])) for j in range(len(active)))
        score=(len(active),inl,-float(np.median(err)))
        if best is None or score>best[0]:
            best=(score,ratio,active,cam,P,ij,err,checks,active_tols,dropped,seeded,pts)
    if best is None:raise ValueError('Body reference initialization failed: '+'; '.join(sorted(set(failures)))[:800])
    _,ratio,active,cam,P,ij,err,checks,tols,dropped,seeded,pts=best
    rejected.update(dropped)
    reports=[];estimates=[]
    for j,i in enumerate(active):
        e=err[ij[:,0]==j];inl=e<=tols[j];w,h=views[i]['dimensions']
        reports.append({'view':i,'accepted':True,'projection':P[j].tolist(),
            'anchor_inliers':[train[k] for k in ij[ij[:,0]==j,1][inl]],'rms_px':float(np.sqrt(np.mean(e[inl]**2))),
            'effective_tolerance_px':tols[j]})
        estimates.append({'view':i,'accepted':True,'intrinsics':_K(np.exp(cam[j,6]),w,h).tolist(),
            'focal_px':float(np.exp(cam[j,6])),'prior_px':views[i].get('focal_px_prior'),**checks[j][1],
            'focal_method':'body_reference_bundle_estimated_focal'})
    for i,reason in sorted(rejected.items()):
        reports.append({'view':i,'accepted':False,'reason':reason})
        estimates.append({'view':i,'accepted':False,'reason':reason})
    # Export only freshly triangulated subject anchors, never fitted points.
    anchors={};support={}
    tol_of=dict(zip(active,tols))
    for key in labels:
        rows=[(P[j],obs[i][key],tol_of[i]) for j,i in enumerate(active) if key in obs[i]]
        if len(rows)<3:continue
        p=_triangulate([(Q,u) for Q,u,_ in rows])
        if p is None:continue
        errors=[]
        for Q,u,_ in rows:
            q=Q@np.r_[p,1.]
            errors.append(float(np.linalg.norm(q[:2]/q[2]-u)) if q[2]>0 else float('inf'))
        if all(e<=t for e,(_,_,t) in zip(errors,rows)):
            anchors[key]=p.tolist();support[key]=len(rows)
    if len(anchors)<10:raise ValueError('Insufficient independently triangulated body anchors')
    segments={}
    for a,b in SEGMENTS:
        if a in anchors and b in anchors:
            L=np.linalg.norm(np.subtract(anchors[a],anchors[b]))/np.linalg.norm(REFERENCE[a]-REFERENCE[b])
            segments[a+'-'+b]=float(L)
    if segments:
        typical=float(np.median(list(segments.values())))
        segments={k:v/typical for k,v in segments.items()}
    unusual=sorted(k for k,v in segments.items() if abs(np.log(v))>2.5*SEGMENT_SIGMA)
    return {'method':'body_reference_seed_articulated_bundle_adjustment','views':reports,'camera_estimates':estimates,
            'fixed_anchors':anchors,'landmarks':{},'rejected':{},'seed_fov_ratio':ratio,
            'scale_calibrated':False,'intrinsics_calibrated':False,'coordinate_units':'relative_reference_seed',
            'effective_tolerance_px':float(max(tols)),
            'reference_initialization':{'training_labels':train,'held_out_labels':held,'selected_views':active,
                'rejected_views':{str(k):v for k,v in rejected.items()},
                'reference_seeded_labels':seeded,'anchor_view_support':support,
                'segment_ratio_to_reference':segments,'segments_outside_typical_range':unusual,
                'generic_coordinates_exported':False,'physical_accuracy_verified':False,
                'prior':'pose-invariant segment-length ratios and weak bilateral symmetry'},
            'limitations':'Same-pose views, estimated per-view focal lengths with centred principal points and no distortion; '
                          'generic proportions act only as robust priors. No metric scale, and low reprojection error does not prove unique 3D shape.'}


TORSO=('b11','b12','b23','b24')


def _similarity(src,dst):
    """Umeyama similarity mapping src onto dst (rows are corresponding points)."""
    a=src.mean(0);b=dst.mean(0);A=src-a;B=dst-b
    U,S,Vt=np.linalg.svd(B.T@A/len(src));D=np.eye(3)
    if np.linalg.det(U@Vt)<0:D[2,2]=-1
    R=U@D@Vt;s=float(np.trace(np.diag(S)@D)/np.mean(np.sum(A*A,axis=1)))
    return s,R,b-s*R@a


def register_group(views,stable,ids,canonical,tolerance=2.):
    """Estimate cameras for an alternate-pose group in the canonical frame.

    The group is solved independently, then aligned by a similarity on the
    torso, which is the region least changed by limb articulation. The head
    joins the alignment only when it agrees. Limb joints never enter the
    alignment, so they remain free to show the alternate pose.
    """
    local=initialize([views[i] for i in ids],stable,list(range(len(ids))),tolerance)
    group={k:np.asarray(p,float) for k,p in local['fixed_anchors'].items()}
    base={k:np.asarray(p,float) for k,p in canonical.items()}
    keys=[k for k in TORSO if k in group and k in base]
    if len(keys)<3:raise ValueError('Alternate pose group lacks shared torso landmarks for registration')
    s,R,t=_similarity(np.array([group[k] for k in keys]),np.array([base[k] for k in keys]))
    size=float(np.median([np.linalg.norm(base[a]-base[b]) for a,b in (('b11','b23'),('b12','b24'),('b11','b12')) if a in base and b in base]))
    for k in ('b0','b7','b8'):
        if k in group and k in base and np.linalg.norm(s*R@group[k]+t-base[k])<=.06*size:keys.append(k)
    if len(keys)>len([k for k in TORSO if k in group and k in base]):
        s,R,t=_similarity(np.array([group[k] for k in keys]),np.array([base[k] for k in keys]))
    residual=float(max(np.linalg.norm(s*R@group[k]+t-base[k]) for k in keys))
    if not np.isfinite(size) or size<=0 or residual>.06*size:
        raise ValueError('Alternate pose torso does not register to the canonical subject')
    T=np.eye(4);T[:3,:3]=s*R;T[:3,3]=t;Tinv=np.linalg.inv(T)
    projections={};rejected={}
    for v in local['views']:
        if v['accepted']:projections[ids[v['view']]]=(np.asarray(v['projection'])@Tinv).tolist()
        else:rejected[str(ids[v['view']])]=v.get('reason','rejected')
    return projections,{'registration_labels':keys,'registration_residual_ratio':residual/size,
        'effective_tolerance_px':local['effective_tolerance_px'],'rejected_views':rejected,
        'method':'independent_body_reference_seed_torso_similarity','camera_calibration_verified':False}
