"""Conservative measured stereo depth correction of an aligned closed prior."""
import numpy as np
import trimesh
from scipy.spatial import cKDTree


def measure(prior, patch, focal, cx, cy, step=2, max_depth_error=None, probe_points=None, probe_normals=None):
    if any(type(x) not in (int,float) or not np.isfinite(x) for x in (focal,cx,cy)) or focal<=0 or type(step) is not int or step not in (1,2,3,4):
        raise ValueError('Invalid calibrated projection')
    if not prior.is_volume or not 4<=len(prior.faces)<=250000 or len(prior.vertices)>250000:
        raise ValueError('Require bounded closed positive-volume prior')
    v=np.asarray(prior.vertices,dtype=float);f=np.asarray(prior.faces);p=np.asarray(patch.vertices,dtype=float)
    if not np.isfinite(v).all() or not np.isfinite(p).all() or np.any(v[:,2]<=1) or np.any(p[:,2]<=1) or len(p)<4:
        raise ValueError('Prior and patch must lie in positive calibrated camera depth')
    def project(a):return a[:,:2]*focal/a[:,2,None]+[cx,cy]
    q=v if probe_points is None else np.asarray(probe_points,dtype=float)
    normals=prior.vertex_normals if probe_normals is None else np.asarray(probe_normals,dtype=float)
    if q.ndim!=2 or q.shape[1]!=3 or normals.shape!=q.shape or not np.isfinite(q).all() or not np.isfinite(normals).all() or np.any(q[:,2]<=1) or len(q)>250000:raise ValueError('Invalid surface probes')
    uv=project(q);pu=project(p)
    # Require four nearby agreeing samples, rather than bridging missing depth or an occlusion edge.
    distance,idx=cKDTree(pu).query(uv,k=4)
    depth=p[idx,2];target=np.median(depth,axis=1)
    support=(distance[:,-1]<=2*step)&(np.ptp(depth,axis=1)<=np.maximum(.5,2.5*step*target/focal))
    support&=(np.einsum('ij,ij->i',normals,q)<-.15*np.linalg.norm(q,axis=1))
    if max_depth_error is not None:support&=(np.abs(target-q[:,2])<=max_depth_error)
    ids=np.flatnonzero(support)
    # Exact perspective depth of all projected prior triangles covering each candidate ray.
    # Spatial bins bound the work; reject pathological projections instead of guessing visibility.
    tri=project(v)[f];lo=tri.min(axis=1);hi=tri.max(axis=1);bins={};budget=0
    for i in ids:bins.setdefault(tuple(np.floor(uv[i]/16).astype(int)),[]).append(i)
    visible=[]
    for (x,y),group in bins.items():
        faces=np.flatnonzero((lo[:,0]<=16*(x+1))&(hi[:,0]>=16*x)&(lo[:,1]<=16*(y+1))&(hi[:,1]>=16*y))
        budget+=len(faces)*len(group)+len(f)
        if budget>30_000_000:raise ValueError('Prior visibility exceeds work budget; reduce mesh resolution')
        a,b,c=np.moveaxis(tri[faces],1,0);ab=b-a;ac=c-a
        det=ab[:,0]*ac[:,1]-ab[:,1]*ac[:,0];ok=np.abs(det)>1e-10
        faces=faces[ok];a=a[ok];ab=ab[ok];ac=ac[ok];det=det[ok]
        for i in group:
            ray2=uv[i]-a;s=(ray2[:,0]*ac[:,1]-ray2[:,1]*ac[:,0])/det;t=(ab[:,0]*ray2[:,1]-ab[:,1]*ray2[:,0])/det
            hit=(s>=-1e-8)&(t>=-1e-8)&(s+t<=1+1e-8)
            if not hit.any():continue
            z=v[f[faces[hit]],2];s=s[hit];t=t[hit]
            front=np.min(1/((1-s-t)/z[:,0]+s/z[:,1]+t/z[:,2]))
            if abs(front-q[i,2])<=1e-4:visible.append(i)
    ids=np.asarray(visible,dtype=int)
    return ids,target[ids]


def fuse(prior, patch, focal, cx, cy, max_shift_mm, step=2):
    if type(max_shift_mm) not in (int,float) or not np.isfinite(max_shift_mm) or not 0<max_shift_mm<=10:
        raise ValueError('Maximum correction must be in (0, 10] mm')
    ids,depths=measure(prior,patch,focal,cx,cy,step,max_shift_mm)
    if len(ids)<3:raise ValueError('Insufficient visible agreeing stereo evidence')
    v=np.asarray(prior.vertices,dtype=float);f=np.asarray(prior.faces)
    target=v[:,2].copy();target[ids]=depths
    delta=np.zeros_like(v);delta[ids]=v[ids]*(target[ids]/v[ids,2]-1)[:,None]
    length=np.linalg.norm(delta,axis=1);delta*=np.minimum(1,max_shift_mm/np.maximum(length,1e-12))[:,None]
    def normals(a):
        x,y,z=np.moveaxis(a[f],1,0);return np.cross(y-x,z-x)
    n=normals(v);n2=np.einsum('ij,ij->i',n,n)
    if np.any(n2<=1e-24):raise ValueError('Degenerate prior triangles')
    before=np.abs(target[ids]-v[ids,2]);after=before.copy();result=prior.copy();accepted=0.
    for factor in (1.,.5,.25,.125,.0625):
        candidate=v+factor*delta
        if np.any(np.einsum('ij,ij->i',normals(candidate),n)<.2*n2):continue
        error=np.abs(target[ids]-candidate[ids,2])
        if error.mean()>=before.mean()-1e-9 or np.any(error>before+1e-9):continue
        trial=prior.copy();trial.vertices=candidate
        if not trial.is_volume or not .85<=trial.volume/prior.volume<=1.15:continue
        result=trial;after=error;accepted=factor;break
    return result,{'method':'visible_stereo_prior_fusion','visible_supported_vertices':len(ids),'accepted_step':accepted,
        'moved_vertices':int(np.count_nonzero(np.linalg.norm(result.vertices-v,axis=1)>1e-9)),
        'mean_depth_error_before_mm':float(before.mean()),'mean_depth_error_after_mm':float(after.mean()),
        'max_displacement_mm':float(np.linalg.norm(result.vertices-v,axis=1).max()),'faces_unchanged':True,
        'physical_accuracy_verified':False,'limitations':'Single rectified neutral stereo pair and explicitly aligned prior; only supported visible vertices corrected. No hidden detail synthesis or self-intersection certification.'}
