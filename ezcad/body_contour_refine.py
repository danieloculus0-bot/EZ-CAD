"""Bounded normal-direction silhouette refinement of an estimated mesh.

Only training cameras propose deformation; a separate camera validates it.
No changes to source images, the observed mesh or fitted joint coordinates.
"""
import numpy as np
import cv2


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


def propose(mesh,masks,projections,train,region_points,protected,extent,*,
            resolution=512,support_relative=.12,step_relative=.005):
    from .body_region_coverage import raster
    if not 32<=resolution<=512 or not .01<=support_relative<=.2 or not 0<step_relative<=.005:
        raise ValueError('Invalid contour refinement level')
    v=np.asarray(mesh.vertices,float);n=np.asarray(mesh.vertex_normals,float)
    support=np.zeros(len(v));protection=np.ones(len(v))
    # Restrict modification to observed anatomical neighborhoods and freeze
    # joints, with smooth falloff. These are not segmented body-part masks.
    for p in region_points:
        dist=np.linalg.norm(v-p,axis=1)/(support_relative*extent)
        t=np.clip(1-dist,0,1);support=np.maximum(support,t*t*(3-2*t))
    for p in protected:
        t=np.clip((np.linalg.norm(v-p,axis=1)/extent-.015)/.025,0,1)
        protection=np.minimum(protection,t*t*(3-2*t))
    num=np.zeros(len(v));den=np.zeros(len(v))
    for i in train:
        m=np.asarray(masks[i],bool);P=np.asarray(projections[i],float)
        h,w=m.shape;s=min(1.,resolution/max(h,w));nw,nh=max(1,round(w*s)),max(1,round(h*s))
        if (nh,nw)!=(h,w):
            sx,sy=nw/w,nh/h
            m=cv2.resize(m.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        a,b=normal_steps(v,n,raster(mesh,P,m.shape),m,P)
        num+=a;den+=b
    step=np.divide(num,den,out=np.zeros_like(num),where=den>1e-10)
    step=np.clip(.5*step,-step_relative*extent,step_relative*extent)*support*protection
    return v+n*step[:,None]


# Deterministic schedule: wider support at lower resolution, followed by
# tighter support and smaller steps. Total displacement budget is unchanged.
LEVELS=((128,.14,.003),(256,.10,.0015),(512,.07,.0005))


def geometry_ok(reference,trial):
    return bool(trial.is_volume and trial.body_count==reference.body_count and
                trial.euler_number==reference.euler_number and
                .95<=trial.volume/reference.volume<=1.05 and
                np.all(np.einsum('ij,ij->i',trial.face_normals,reference.face_normals)>=.5) and
                np.all(trial.area_faces>=.1*reference.area_faces))


def multires_proposal(mesh,masks,projections,train,points,protected,extent):
    current=mesh
    origin=np.asarray(mesh.vertices,float)
    frozen=np.zeros(len(origin),bool)
    for p in protected:
        frozen|=np.linalg.norm(origin-p,axis=1)<=.015*extent
    levels=[]
    for resolution,support,cap in LEVELS:
        vertices=propose(current,masks,projections,train,points,protected,extent,
                         resolution=resolution,support_relative=support,step_relative=cap)
        vertices=np.asarray(vertices,float).copy()
        vertices[frozen]=origin[frozen]
        delta=np.linalg.norm(vertices-current.vertices,axis=1)
        total=np.linalg.norm(vertices-origin,axis=1)
        row={'resolution_cap':resolution,'support_relative':support,'step_cap_relative':cap,
             'changed_vertices':int(np.count_nonzero(delta>extent*1e-12)),
             'max_step_relative':float(delta.max()/extent),'accepted':False}
        levels.append(row)
        if not np.isfinite(vertices).all() or delta.max()>cap*extent+extent*1e-9 or total.max()>.005*extent+extent*1e-9:
            row['reason']='displacement_budget';continue
        if not row['changed_vertices']:
            row['reason']='no_update';continue
        trial=current.copy();trial.vertices=vertices
        if not geometry_ok(current,trial) or not geometry_ok(mesh,trial):
            row['reason']='geometry_integrity';continue
        current=trial
        row.update(accepted=True,reason='training_proposal_geometry_valid')
    return current,levels


def refine(mesh,masks,projections,anchors,protected,baseline,extent,*,topology=None):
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
    from .body_adaptive_mesh import subdivide
    supported={name:[anchors[k] for k in REGIONAL_LABELS[name] if k in anchors] for name in regions}
    try:
        work,edges,subdivision=subdivide(mesh,supported,extent)
    except ValueError as exc:
        work=mesh;edges=np.empty((0,2),np.int64)
        subdivision={'faces_before':len(mesh.faces),'faces_after':len(mesh.faces),
                     'edges_split':0,'reason':str(exc)}
    report['subdivision']={**subdivision,'retained':False}
    trial,levels=multires_proposal(work,masks,projections,train,points,protected,extent)
    delta=np.linalg.norm(trial.vertices-work.vertices,axis=1)
    report.update(levels=levels,changed_vertices=int(np.count_nonzero(delta>extent*1e-12)),
                  max_shift_relative=float(delta.max()/extent))
    if not report['changed_vertices']:
        report['reason']='no_contour_update';return mesh,baseline,report
    if not geometry_ok(work,trial):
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
    report['subdivision']['retained']=bool(len(edges))
    if topology is not None:topology['split_edges']=edges
    report.update(accepted=True,reason='independent_contour_gain',validation_region_max_iou_gain=float(max(gains)))
    return trial,scores,report
