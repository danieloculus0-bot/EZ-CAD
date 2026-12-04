"""Local additive topology repair from a fitted, authorized anatomical prior."""
import numpy as np
import cv2
import trimesh
from .anatomical_features import CHAINS

FEATURES={name:labels for name,labels in CHAINS.items()
          if '_hand_' in labels[0] or '_toe_' in labels[0] or name.endswith('_ear_detail')}


def region(feature,anchors,extent,absent):
    if feature not in FEATURES:raise ValueError('Unknown completion feature')
    side=feature.split('_')[0];labels=FEATURES[feature]
    parent={feature,side+'_hand',side+'_arm'} if '_hand_' in labels[0] else ({feature,side+'_foot',side+'_leg'} if '_toe_' in labels[0] else {feature,side+'_ear'})
    # A nearby absent digit may intersect a repair box. Block the entire
    # affected hand/foot neighborhood unless a future segmented prior proves otherwise.
    absent=set(absent)
    nearby={n for n,ks in FEATURES.items() if n.startswith(side+'_') and (('_hand_' in labels[0] and '_hand_' in ks[0]) or ('_toe_' in labels[0] and '_toe_' in ks[0]))}
    if (parent|nearby)&absent:raise ValueError('Confirmed anatomical absence blocks completion')
    # Endpoints establish the extent of this particular observed feature.
    if labels[0] not in anchors or labels[-1] not in anchors:raise ValueError('Missing observed feature endpoints')
    p=np.asarray([anchors[k] for k in labels if k in anchors],float)
    if p.ndim!=2 or p.shape[1]!=3 or not np.isfinite(p).all():raise ValueError('Invalid feature landmarks')
    span=float(np.linalg.norm(np.ptp(p,axis=0)))
    if not .001*extent<=span<=.12*extent:raise ValueError('Feature outside local repair scale')
    margin=.4*span
    return np.array([p.min(0)-margin,p.max(0)+margin])


def _triangles(mesh,extent):
    # Ignore face and vertex ordering; compare at a float32-safe precision.
    tri=np.rint(np.asarray(mesh.triangles)/(extent*2e-6)).astype(np.int64)
    return [tuple(sorted(map(tuple,row))) for row in tri]


def validate(mesh,trial,bounds,masks,projections,extent):
    from .body_region_coverage import raster
    report={'accepted':False,'reason':'invalid_topology','observed_reconstruction_replaced':False}
    if (not trial.is_volume or trial.body_count!=mesh.body_count or len(trial.faces)>250000 or
        not 1.<trial.volume/mesh.volume<=1.03):return report
    # Boolean retriangulation is allowed only where a triangle intersects the
    # repair box. Require unchanged triangle geometry outside this neighborhood.
    tri=np.asarray(mesh.triangles);tol=extent*4e-6
    outside=np.any((tri.max(1)<bounds[0]-tol)|(tri.min(1)>bounds[1]+tol),axis=1)
    if not outside.any():report['reason']='no_protected_surface';return report
    original=_triangles(mesh,extent);candidate=_triangles(trial,extent)
    newtri=np.asarray(trial.triangles)
    newoutside=np.any((newtri.max(1)<bounds[0]-tol)|(newtri.min(1)>bounds[1]+tol),axis=1)
    if {original[i] for i in np.flatnonzero(outside)}!={candidate[i] for i in np.flatnonzero(newoutside)}:
        report['reason']='outside_region_surface_changed';return report
    report['protected_outside_faces']=int(outside.sum())
    if not 3<=len(masks)==len(projections)<=12:raise ValueError('Require qualified canonical views')
    center=bounds.mean(0);views=[];rays=[]
    for m,P in zip(masks,projections):
        m=np.asarray(m,bool);P=np.asarray(P,float)
        if m.ndim!=2 or not m.any() or P.shape!=(3,4) or not np.isfinite(P).all():raise ValueError('Invalid completion view')
        h,w=m.shape;s=min(1.,512/max(h,w));nw,nh=max(1,round(w*s)),max(1,round(h*s))
        if (nh,nw)!=(h,w):
            sx,sy=nw/w,nh/h
            m=cv2.resize(m.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        old=raster(mesh,P,m.shape);new=raster(trial,P,m.shape)
        added=new&~old;gain=int((added&m).sum());excess=int((added&~m).sum());lost=int((old&~new&m).sum())
        views.append({'supported_added_pixels':gain,'unsupported_added_pixels':excess,'lost_observed_pixels':lost})
        if lost>2 or excess>max(2,int(.05*gain)):
            report.update(reason='silhouette_conflict',views=views);return report
        if gain>=8:
            camera=-np.linalg.solve(P[:,:3],P[:,3]);ray=camera-center
            if np.linalg.norm(ray)>1e-8:rays.append(ray/np.linalg.norm(ray))
    report['views']=views
    if not any(abs(float(a@b))<np.cos(np.deg2rad(12)) for i,a in enumerate(rays) for b in rays[i+1:]):
        report['reason']='insufficient_independent_silhouette_gain';return report
    report.update(accepted=True,reason='local_additive_reference_candidate',topology_changed=True,euler_before=int(mesh.euler_number),euler_after=int(trial.euler_number),
                  volume_gain_fraction=float(trial.volume/mesh.volume-1),hidden_geometry_verified=False,
                  physical_accuracy_verified=False)
    return report


def complete(mesh,reference,feature,anchors,masks,projections,absent=()):
    extent=float(max(mesh.extents));bounds=region(feature,anchors,extent,absent)
    if not mesh.is_volume or not reference.is_volume:raise ValueError('Require closed positive volume geometry')
    # Normalize for Manifold's floating point operation, never scale the result physically.
    origin=np.asarray(mesh.bounds).mean(0);a=mesh.copy();b=reference.copy()
    a.vertices=(a.vertices-origin)/extent;b.vertices=(b.vertices-origin)/extent
    box=trimesh.creation.box(extents=(bounds[1]-bounds[0])/extent)
    box.apply_translation((bounds.mean(0)-origin)/extent)
    try:
        patch=trimesh.boolean.intersection([b,box],engine='manifold')
        if not isinstance(patch,trimesh.Trimesh) or not patch.is_volume:raise ValueError('Empty local reference patch')
        trial=trimesh.boolean.union([a,patch],engine='manifold')
        if not isinstance(trial,trimesh.Trimesh):raise ValueError('Invalid local boolean output')
    except (ImportError,ModuleNotFoundError,RuntimeError,ValueError) as exc:
        return mesh,{'accepted':False,'reason':str(exc),'observed_reconstruction_replaced':False}
    trial.vertices=trial.vertices*extent+origin
    report=validate(mesh,trial,bounds,masks,projections,extent)
    report['feature']=feature;report['repair_bounds']=bounds.tolist()
    return (trial if report['accepted'] else mesh),report


def propose(mesh,reference,anchors,masks,projections,absent=()):
    """Rank observed feature endpoints that actually expose a silhouette gap."""
    from .body_region_coverage import raster
    extent=float(max(mesh.extents));reports=[];options=[]
    # No fine observations means no topology-changing candidate.
    if not any(all(k in anchors for k in (labels[0],labels[-1])) for labels in FEATURES.values()):
        return mesh,{'accepted':False,'reason':'no_observed_feature_endpoints','attempts':[]}
    prepared=[]
    for m,P in zip(masks,projections):
        m=np.asarray(m,bool);P=np.asarray(P,float)
        h,w=m.shape;s=min(1.,512/max(h,w));nw,nh=round(w*s),round(h*s)
        if (nh,nw)!=(h,w):
            sx,sy=nw/w,nh/h
            m=cv2.resize(m.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        prepared.append((m,P,raster(mesh,P,m.shape)))
    for name,labels in sorted(FEATURES.items()):
        if labels[0] not in anchors or labels[-1] not in anchors:continue
        try:bounds=region(name,anchors,extent,absent)
        except ValueError as exc:
            reports.append({'feature':name,'accepted':False,'reason':str(exc)});continue
        points=np.asarray([anchors[k] for k in labels if k in anchors],float)
        rays=[]
        for m,P,old in prepared:
            q=points@P[:,:3].T+P[:,3]
            if np.any(q[:,2]<=1e-8):continue
            uv=q[:,:2]/q[:,2,None];h,w=m.shape
            ids=np.flatnonzero((uv[:,0]>=0)&(uv[:,0]<w)&(uv[:,1]>=0)&(uv[:,1]<h))
            x,y=np.clip(np.rint(uv[ids]).astype(int),[0,0],[w-1,h-1]).T
            if not np.any(m[y,x]&~old[y,x]):continue
            ray=-np.linalg.solve(P[:,:3],P[:,3])-bounds.mean(0)
            if np.linalg.norm(ray)>1e-8:rays.append(ray/np.linalg.norm(ray))
        if any(abs(float(a@b))<np.cos(np.deg2rad(12)) for i,a in enumerate(rays) for b in rays[i+1:]):
            options.append((-len(rays),name))
    # Bounded beta workload: return the first independently qualified candidate.
    for _,name in sorted(options)[:3]:
        out,receipt=complete(mesh,reference,name,anchors,masks,projections,absent)
        reports.append({'feature':name,**receipt})
        if receipt['accepted']:
            return out,{**receipt,'attempts':reports,'ranked_feature_count':len(options)}
    return mesh,{'accepted':False,'reason':'no_qualified_feature_completion','attempts':reports,'ranked_feature_count':len(options)}
