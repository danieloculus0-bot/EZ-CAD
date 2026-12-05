"""Generic-reference initialization, subject-specific bundle adjustment and held-out validation."""
import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import lil_matrix
from .face_reference_points import POINTS


def _project(X,pose,K):
    return cv2.projectPoints(X,pose[:3],pose[3:],K,None)[0].reshape(-1,2)


def _triangulate(rows):
    if len(rows)<2:return None
    A=np.concatenate([np.stack((u[0]*P[2]-P[0],u[1]*P[2]-P[1])) for P,u in rows])
    A/=np.maximum(np.linalg.norm(A[:,:3],axis=1,keepdims=True),1e-12)
    _,s,V=np.linalg.svd(A)
    if s[-2]<1e-9 or abs(V[-1,3])<1e-9:return None
    p=V[-1,:3]/V[-1,3]
    rays=[]
    for P,u in rows:
        q=P@np.r_[p,1.]
        if q[2]<=1e-8:return None
        ray=p+np.linalg.solve(P[:,:3],P[:,3]);n=np.linalg.norm(ray)
        if n<=1e-8:return None
        rays.append(ray/n)
    if not any(abs(a@b)<np.cos(np.deg2rad(8)) for i,a in enumerate(rays) for b in rays[i+1:]):return None
    return p


def initialize(views,stable,neutral,tolerance=2.):
    """Independent held-out labels never enter pose fitting or hypothesis ranking."""
    if not .5<=tolerance<=4 or not 3<=len(views)<=48:raise ValueError('Invalid reference camera request')
    ids=sorted(set(neutral))
    if len(ids)<3 or any(type(i) is not int or not 0<=i<len(views) for i in ids):raise ValueError('Need three neutral reference views')
    ids=ids if len(ids)<=12 else [ids[i] for i in np.linspace(0,len(ids)-1,12,dtype=int)]
    obs={}
    for i in ids:
        row=views[i];w,h=row['dimensions']
        if min(w,h)<32 or max(w,h)>8192:raise ValueError('Invalid reference photo dimensions')
        obs[i]={k:np.asarray(p,float) for k,p in row['observations'].items() if k in POINTS and k in stable}
        if any(p.shape!=(2,) or not np.isfinite(p).all() or not (0<=p[0]<w and 0<=p[1]<h) for p in obs[i].values()):raise ValueError('Invalid reference observation')
    labels=sorted([k for k in set(stable)&set(POINTS) if sum(k in obs[i] for i in ids)>=3],key=int)
    held=labels[::5];train=[k for k in labels if k not in held]
    if len(train)<12 or len(held)<3:raise ValueError('Insufficient shared canonical landmarks for independent reference fit')
    ids=[i for i in ids if sum(k in obs[i] for k in train)>=12 and sum(k in obs[i] for k in held)>=3]
    if len(ids)<3:raise ValueError('Insufficient visible training and validation landmarks')
    X=np.array([POINTS[k] for k in train],float)
    X-=X.mean(0);X*=100/np.sqrt(np.mean(np.sum(X*X,axis=1)))
    n=len(X);m=len(ids);tracks=[]
    for j,i in enumerate(ids):
        for k,key in enumerate(train):
            if key in obs[i]:tracks.append((j,k,obs[i][key]))
    if any(sum(k==idx for _,k,_ in tracks)<3 for idx in range(n)):raise ValueError('Insufficient common training views')
    ij=np.array([(j,k) for j,k,_ in tracks]);uv=np.array([u for _,_,u in tracks]);count=len(uv)
    # Weak regularizer fixes the arbitrary similarity gauge and discourages
    # unobservable deformation, but only photograph-derived points are returned.
    sparsity=lil_matrix((2*count+3*n,3*n+6*m),dtype=int)
    for q,(j,k) in enumerate(ij):
        sparsity[2*q:2*q+2,3*k:3*k+3]=1
        sparsity[2*q:2*q+2,3*n+6*j:3*n+6*j+6]=1
    for k in range(n):sparsity[2*count+3*k:2*count+3*k+3,3*k:3*k+3]=1
    best=None
    for ratio in (.8,1.2,1.8):
        Ks=[];poses=[]
        for i in ids:
            w,h=views[i]['dimensions'];prior=views[i].get('focal_px_prior');f=float(prior if prior is not None else ratio*max(w,h))
            if not 20<=f<=20000:raise ValueError('Invalid reference focal prior')
            K=np.array([[f,0,(w-1)/2],[0,f,(h-1)/2],[0,0,1.]])
            use=[k for k,key in enumerate(train) if key in obs[i]]
            q=np.array([obs[i][train[k]] for k in use])
            try:
                ok,rv,tv=cv2.solvePnP(X[use],q,K,None,flags=cv2.SOLVEPNP_EPNP)
                if not ok:break
                pose=np.r_[rv.ravel(),tv.ravel()]
                local=least_squares(lambda p:(_project(X[use],p,K)-q).ravel(),pose,loss='soft_l1',f_scale=8.,max_nfev=60)
                poses.append(local.x);Ks.append(K)
            except (ValueError,cv2.error):break
        if len(poses)!=m:continue
        def residual(z):
            pts=z[:3*n].reshape(n,3);cam=z[3*n:].reshape(m,6);out=np.empty((count,2))
            for j in range(m):
                mask=ij[:,0]==j;out[mask]=_project(pts[ij[mask,1]],cam[j],Ks[j])-uv[mask]
            return np.r_[out.ravel(),.015*(pts-X).ravel()]
        try:
            fit=least_squares(residual,np.r_[X.ravel(),np.asarray(poses).ravel()],jac_sparsity=sparsity.tocsr(),
                loss='soft_l1',f_scale=tolerance,max_nfev=180)
        except (ValueError,cv2.error,np.linalg.LinAlgError):continue
        err=np.linalg.norm(residual(fit.x)[:2*count].reshape(-1,2),axis=1)
        score=(int(np.sum(err<=tolerance)),-float(np.median(err)),-float(np.mean(np.minimum(err,20.)**2)))
        if best is None or score>best[0]:best=(score,fit.x,Ks,err,ratio)
    if best is None:raise ValueError('Reference camera initialization failed')
    _,z,Ks,err,ratio=best;pts=z[:3*n].reshape(n,3);poses=z[3*n:].reshape(m,6)
    if not np.isfinite(z).all():raise ValueError('Nonfinite reference fit')
    P=[K@np.column_stack((cv2.Rodrigues(p[:3])[0],p[3:])) for K,p in zip(Ks,poses)]
    # A validation landmark is triangulated without the camera being tested.
    # Two independent rays and positive depth are mandatory.
    checks=[[] for _ in ids];landmarks={}
    for key in held:
        available=[j for j,i in enumerate(ids) if key in obs[i]]
        for j in available:
            rows=[(P[k],obs[ids[k]][key]) for k in available if k!=j]
            p=_triangulate(rows)
            if p is None:checks[j].append(float('inf'));continue
            q=P[j]@np.r_[p,1.]
            checks[j].append(float(np.linalg.norm(q[:2]/q[2]-obs[ids[j]][key])) if q[2]>0 else float('inf'))
    reports=[];cameras=[]
    for j,i in enumerate(ids):
        e=err[ij[:,0]==j];h=np.asarray(checks[j]);good=int(np.sum(h<=tolerance))
        depth=pts@P[j][2,:3]+P[j][2,3]
        if len(h)<3 or good<max(3,int(np.ceil(.75*len(h)))) or np.sum(e<=tolerance)<max(9,int(np.ceil(.75*len(e)))) or np.any(depth<=0):
            raise ValueError('Reference fit failed independent landmark or positive-depth consensus')
        reports.append({'view':i,'accepted':True,'projection':P[j].tolist(),'anchor_inliers':[train[k] for k in ij[ij[:,0]==j,1][e<=tolerance]],'rms_px':float(np.sqrt(np.mean(e[e<=tolerance]**2)))})
        cameras.append({'view':i,'accepted':True,'intrinsics':Ks[j].tolist(),'focal_px':float(Ks[j][0,0]),'held_out_count':len(h),'held_out_inliers':good,'focal_method':'canonical_reference_seed_fixed_focal'})
    # Triangulate subject anchors afresh; do not export fitted reference points.
    anchors={}
    for key in train+held:
        rows=[(P[j],obs[i][key]) for j,i in enumerate(ids) if key in obs[i]]
        if len(rows)<3:continue
        p=_triangulate(rows)
        if p is None:continue
        errors=[]
        for Q,u in rows:
            q=Q@np.r_[p,1.];errors.append(float(np.linalg.norm(q[:2]/q[2]-u)))
        if max(errors)<=tolerance:anchors[key]=p.tolist()
    if len(anchors)<12:raise ValueError('Insufficient independently triangulated subject anchors')
    return {'method':'canonical_face_seed_subject_bundle_adjustment','views':reports,'camera_estimates':cameras,
            'fixed_anchors':anchors,'landmarks':landmarks,'rejected':{},'seed_fov_ratio':ratio,
            'scale_calibrated':False,'intrinsics_calibrated':False,'coordinate_units':'relative_reference_seed',
            'reference_initialization':{'training_labels':train,'held_out_labels':held,'selected_views':ids,
                'generic_coordinates_exported':False,'physical_accuracy_verified':False},
            'limitations':'Reference-seeded fixed focal hypotheses and estimated subject landmarks; no metric scale, exact likeness, or validated occlusion.'}
