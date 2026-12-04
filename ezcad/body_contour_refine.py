"""Bounded normal-direction silhouette refinement of an estimated mesh.

Only training cameras propose deformation; a separate camera validates it.
No changes to source images, the observed mesh or fitted joint coordinates.
"""
import numpy as np
import cv2
from scipy.spatial.distance import cdist


def _distance(mask):
    mask=np.asarray(mask,bool)
    inside=cv2.distanceTransform(mask.astype(np.uint8),cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
    outside=cv2.distanceTransform((~mask).astype(np.uint8),cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
    return outside-inside


def _camera(P):
    return -np.linalg.solve(P[:,:3],P[:,3])


def _axis(a,b):
    return abs(float(np.dot(a,b)))<np.cos(np.deg2rad(12))


def split_views(projections,center):
    dirs=[]
    for P in projections:
        v=np.asarray(center)-_camera(np.asarray(P,float))
        n=np.linalg.norm(v)
        if n<=1e-8:return None
        dirs.append(v/n)
    # Fixed order; never choose a split according to optimization outcome.
    for h in range(len(dirs)-1,-1,-1):
        train=[i for i in range(len(dirs)) if i!=h]
        if any(_axis(dirs[a],dirs[b]) and _axis(dirs[a],dirs[h]) and _axis(dirs[b],dirs[h])
               for j,a in enumerate(train) for b in train[j+1:]):
            return train,h
    return None


def normal_steps(vertices,normals,rendered,observed,P):
    """Image signed-distance residual projected onto each surface normal."""
    q=vertices@P[:,:3].T+P[:,3]
    d=normals@P[:,:3].T
    if np.any(q[:,2]<=1e-8):raise ValueError('Contour points behind camera')
    uv=q[:,:2]/q[:,2,None]
    du=(d[:,:2]-uv*d[:,2,None])/q[:,2,None]
    sdf=_distance(observed)
    gy,gx=np.gradient(sdf)
    boundary=_distance(rendered)
    h,w=observed.shape
    valid=np.isfinite(uv).all(1)&(uv[:,0]>=1)&(uv[:,0]<w-2)&(uv[:,1]>=1)&(uv[:,1]<h-2)
    ids=np.flatnonzero(valid)
    x,y=np.rint(uv[ids]).astype(int).T
    # Only vertices close to the rendered outline may drive the update.
    good=(np.abs(boundary[y,x])<=2.5)&(np.abs(sdf[y,x])>1.5)
    ids=ids[good];x=x[good];y=y[good]
    derivative=gx[y,x]*du[ids,0]+gy[y,x]*du[ids,1]
    numerator=np.zeros(len(vertices));denominator=np.zeros(len(vertices))
    numerator[ids]=-sdf[y,x]*derivative
    denominator[ids]=derivative**2
    return numerator,denominator


def propose(mesh,masks,projections,train,region_points,protected,extent):
    from .body_region_coverage import raster
    v=np.asarray(mesh.vertices,float);n=np.asarray(mesh.vertex_normals,float)
    support=np.zeros(len(v));protection=np.ones(len(v))
    # Restrict modification to observed anatomical neighborhoods and freeze
    # joints, with smooth falloff. These are not segmented body-part masks.
    for p in region_points:
        dist=np.linalg.norm(v-p,axis=1)/(.12*extent)
        t=np.clip(1-dist,0,1);support=np.maximum(support,t*t*(3-2*t))
    for p in protected:
        t=np.clip((np.linalg.norm(v-p,axis=1)/extent-.015)/.025,0,1)
        protection=np.minimum(protection,t*t*(3-2*t))
    num=np.zeros(len(v));den=np.zeros(len(v))
    for i in train:
        m=np.asarray(masks[i],bool);P=np.asarray(projections[i],float)
        h,w=m.shape;s=min(1.,512/max(h,w));nw,nh=max(1,round(w*s)),max(1,round(h*s))
        if (nh,nw)!=(h,w):
            sx,sy=nw/w,nh/h
            m=cv2.resize(m.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        a,b=normal_steps(v,n,raster(mesh,P,m.shape),m,P)
        num+=a;den+=b
    step=np.divide(num,den,out=np.zeros_like(num),where=den>1e-10)
    step=np.clip(.5*step,-.005*extent,.005*extent)*support*protection
    return v+n*step[:,None]


def refine(mesh,masks,projections,anchors,protected,baseline,extent):
    from .body_prior_fit import REGIONAL_LABELS,silhouette_scores,regional_gate
    report={'accepted':False,'reason':'insufficient_independent_views'}
    if not any(k in anchors for labels in REGIONAL_LABELS.values() for k in labels):
        report['reason']='no_body_landmarks';return mesh,baseline,report
    split=split_views(projections,mesh.bounds.mean(0))
    if split is None:return mesh,baseline,report
    train,h=split
    report.update(training_views=train,validation_view=h)
    regions=[]
    for name in REGIONAL_LABELS:
        rows=[baseline[i].get('regions',{}).get(name) for i in train]
        if sum(r is not None and r['iou']<.90 for r in rows)>=2:regions.append(name)
    report['regions']=regions
    if not regions:
        report['reason']='no_supported_regional_deficit';return mesh,baseline,report
    points=[anchors[k] for k in sorted({k for name in regions for k in REGIONAL_LABELS[name]}) if k in anchors]
    vertices=propose(mesh,masks,projections,train,points,protected,extent)
    delta=np.linalg.norm(vertices-mesh.vertices,axis=1)
    report.update(changed_vertices=int(np.count_nonzero(delta>extent*1e-12)),max_shift_relative=float(delta.max()/extent))
    if not report['changed_vertices']:
        report['reason']='no_contour_update';return mesh,baseline,report
    trial=mesh.copy();trial.vertices=vertices
    if (not trial.is_volume or trial.body_count!=mesh.body_count or trial.euler_number!=mesh.euler_number or
        not .95<=trial.volume/mesh.volume<=1.05 or
        np.any(np.einsum('ij,ij->i',trial.face_normals,mesh.face_normals)<.5) or
        np.any(trial.area_faces<.1*mesh.area_faces)):
        report['reason']='geometry_integrity';return mesh,baseline,report
    scores=silhouette_scores(trial,masks,projections,anchors)
    # Validate all windows and require a held-out regional gain; never use
    # held-out scores to tune the step or choose an alternative trial.
    gains=[]
    for i,(a,b) in enumerate(zip(baseline,scores)):
        if b['iou']<a['iou']-.002 or any(b[k]>a[k]+.002 for k in ('missing_fraction','excess_fraction')):
            report['reason']='global_regression';return mesh,baseline,report
        old=a.get('regions',{});new=b.get('regions',{})
        if set(old)!=set(new):
            report['reason']='coverage_changed';return mesh,baseline,report
        for name,x in old.items():
            y=new[name]
            if y['iou']<x['iou']-.005 or any(y[k]>x[k]+.005 for k in ('missing_fraction','excess_fraction')):
                report['reason']='regional_regression';return mesh,baseline,report
            if i==h and name in regions:gains.append(y['iou']-x['iou'])
    if not gains or max(gains)<.002 or any(r['status']=='conflict' for r in regional_gate(baseline,scores).values()):
        report['reason']='no_independent_contour_gain';return mesh,baseline,report
    report.update(accepted=True,reason='independent_contour_gain',validation_region_max_iou_gain=float(max(gains)))
    return trial,scores,report
