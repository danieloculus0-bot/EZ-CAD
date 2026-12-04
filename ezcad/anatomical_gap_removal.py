"""Local subtractive repair: reference-guided, photo-qualified free space."""
import numpy as np
import cv2
import trimesh


def gap_bounds(left,right,extent):
    a,b=np.asarray(left,float),np.asarray(right,float)
    if a.shape!=(2,3) or b.shape!=(2,3) or not np.isfinite([a,b]).all() or not np.isfinite(extent) or extent<=0:
        raise ValueError('Invalid gap anchors')
    lengths=np.linalg.norm(np.stack((a[1]-a[0],b[1]-b[0])),axis=1)
    span=float(min(lengths))
    if not .001*extent<=span<=.35*extent:raise ValueError('Invalid gap scale')
    # Distal half only: avoid removing the normal web or proximal joint.
    t=np.array([.55,1.]);x=a[0]+t[:,None]*(a[1]-a[0]);y=b[0]+t[:,None]*(b[1]-b[0])
    separation=np.linalg.norm(x-y,axis=1)
    if np.min(separation)<.05*span or np.max(separation)>.8*span:raise ValueError('Ambiguous gap separation')
    mid=(x+y)/2;pad=.25*float(min(separation))
    return np.array([mid.min(0)-pad,mid.max(0)+pad])


def _face_keys(mesh,extent):
    q=np.rint(np.asarray(mesh.triangles)/(extent*2e-6)).astype(np.int64)
    return [tuple(sorted(map(tuple,row))) for row in q]


def validate(mesh,trial,removed,bounds,masks,projections,extent):
    from .body_region_coverage import raster
    out={'accepted':False,'reason':'invalid_subtractive_topology','observed_reconstruction_replaced':False}
    if not mesh.is_volume or not trial.is_volume or not removed.is_volume or trial.body_count!=mesh.body_count or len(trial.faces)>250000:
        return out
    fraction=float(1-trial.volume/mesh.volume)
    if not 1e-7<fraction<=.03 or abs(mesh.volume-trial.volume-removed.volume)>1e-5*mesh.volume:return out
    tol=extent*4e-6
    if np.any(removed.bounds[0]<bounds[0]-tol) or np.any(removed.bounds[1]>bounds[1]+tol):
        out['reason']='removed_volume_outside_gap';return out
    def exterior(m):
        tri=np.asarray(m.triangles);idx=np.flatnonzero(np.any((tri.max(1)<bounds[0]-tol)|(tri.min(1)>bounds[1]+tol),axis=1))
        keys=_face_keys(m,extent)
        return sorted(keys[i] for i in idx)
    original=exterior(mesh)
    if not original or original!=exterior(trial):out['reason']='outside_region_surface_changed';return out
    if not 3<=len(masks)==len(projections)<=12:raise ValueError('Require qualified canonical views')
    records=[];rays=[];center=bounds.mean(0)
    for m,P in zip(masks,projections):
        m=np.asarray(m,bool);P=np.asarray(P,float)
        if m.ndim!=2 or not m.any() or P.shape!=(3,4) or not np.isfinite(P).all():raise ValueError('Invalid gap view')
        h,w=m.shape;s=min(1.,512/max(h,w));nw,nh=max(1,round(w*s)),max(1,round(h*s))
        if (nh,nw)!=(h,w):
            sx,sy=nw/w,nh/h;m=cv2.resize(m.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        q=np.asarray(removed.vertices)@P[:,:3].T+P[:,3]
        if np.any(q[:,2]<=1e-8):raise ValueError('Removed volume crosses camera plane')
        uv=q[:,:2]/q[:,2,None]
        in_frame=bool(np.all((uv[:,0]>=1)&(uv[:,0]<nw-1)&(uv[:,1]>=1)&(uv[:,1]<nh-1)))
        old=raster(mesh,P,m.shape);new=raster(trial,P,m.shape);cut=raster(removed,P,m.shape)
        lost=old&~new;gain=int((lost&~m).sum());foreground_loss=int((lost&m).sum());added=int((new&~old).sum())
        # Interior foreground is a hard veto for qualifying a view as direct
        # free-space evidence; a one-pixel boundary is uncertain rasterization.
        interior=cv2.erode(m.astype(np.uint8),np.ones((3,3),np.uint8),borderType=cv2.BORDER_CONSTANT,borderValue=0)>0
        conflict=int((cut&interior).sum());free=int((cut&~m).sum())
        qualifies=in_frame and conflict==0 and free>=8 and gain>=8
        records.append({'background_pixels_cleared':gain,'foreground_pixels_lost':foreground_loss,'new_silhouette_pixels':added,'cut_foreground_interior_pixels':conflict,'direct_free_space':bool(qualifies)})
        if foreground_loss>2 or added>2:
            out.update(reason='observed_silhouette_regression',views=records);return out
        if qualifies:
            ray=-np.linalg.solve(P[:,:3],P[:,3])-center;length=np.linalg.norm(ray)
            if length>1e-8:rays.append(ray/length)
    out['views']=records
    if not any(abs(float(a@b))<np.cos(np.deg2rad(12)) for i,a in enumerate(rays) for b in rays[i+1:]):
        out['reason']='insufficient_independent_free_space';return out
    out.update(accepted=True,reason='local_subtractive_free_space_candidate',removed_volume_fraction=fraction,
               protected_outside_faces=len(original),euler_before=int(mesh.euler_number),euler_after=int(trial.euler_number),
               connectivity_preserved=True,physical_accuracy_verified=False)
    return out


def carve(mesh,reference,bounds,masks,projections):
    extent=float(max(mesh.extents));bounds=np.asarray(bounds,float)
    if not mesh.is_volume or not reference.is_volume or extent<=0 or bounds.shape!=(2,3) or not np.isfinite(bounds).all() or np.any(bounds[1]<=bounds[0]):raise ValueError('Invalid local repair geometry')
    origin=np.asarray(mesh.bounds).mean(0);a=mesh.copy();b=reference.copy()
    a.vertices=(a.vertices-origin)/extent;b.vertices=(b.vertices-origin)/extent
    box=trimesh.creation.box(extents=(bounds[1]-bounds[0])/extent);box.apply_translation((bounds.mean(0)-origin)/extent)
    try:
        local=trimesh.boolean.intersection([a,box],engine='manifold')
        removed=trimesh.boolean.difference([local,b],engine='manifold')
        if not isinstance(removed,trimesh.Trimesh) or not removed.is_volume:raise ValueError('No local excess volume')
        trial=trimesh.boolean.difference([a,removed],engine='manifold')
        if not isinstance(trial,trimesh.Trimesh):raise ValueError('Invalid subtractive result')
    except (ValueError,RuntimeError,ImportError) as exc:
        return mesh,{'accepted':False,'reason':str(exc),'observed_reconstruction_replaced':False}
    for part in (trial,removed):part.vertices=part.vertices*extent+origin
    report=validate(mesh,trial,removed,bounds,masks,projections,extent)
    return (trial if report['accepted'] else mesh),report


def propose(mesh,reference,anchors,masks,projections,absent=()):
    from .anatomical_features import CHAINS,DIGITS
    extent=float(max(mesh.extents));blocked=set(absent);options=[];reports=[]
    for side in ('left','right'):
        for names,parent in [([side+'_'+d for d in DIGITS],{side+'_hand',side+'_arm'}),([side+'_toe_'+str(i) for i in range(1,6)],{side+'_foot',side+'_leg'})]:
            if blocked&(set(names)|parent):continue
            for x,y in zip(names,names[1:]):
                labels=[CHAINS[x][0],CHAINS[x][-1],CHAINS[y][0],CHAINS[y][-1]]
                if not all(k in anchors for k in labels):continue
                try:bounds=gap_bounds([anchors[k] for k in labels[:2]],[anchors[k] for k in labels[2:]],extent)
                except ValueError:continue
                options.append((x+'__'+y,bounds))
    if not blocked&{'left_leg','right_leg','left_foot','right_foot'}:
        if all(k in anchors for k in ('b25','b27','b26','b28')):
            try:options.append(('lower_leg_gap',gap_bounds([anchors['b25'],anchors['b27']],[anchors['b26'],anchors['b28']],extent)))
            except ValueError:pass
    # Rank by actual background excess in the projected gap box, not by typical anatomy.
    from .body_region_coverage import raster
    prepared=[]
    if not options:return mesh,{'accepted':False,'reason':'no_qualified_gap_anchors','attempts':[]}
    for m,P in zip(masks,projections):
        m=np.asarray(m,bool);P=np.asarray(P,float);h,w=m.shape
        s=min(1.,512/max(h,w));nw,nh=max(1,round(w*s)),max(1,round(h*s))
        if (nh,nw)!=(h,w):
            sx,sy=nw/w,nh/h;m=cv2.resize(m.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        prepared.append((m,P,raster(mesh,P,m.shape)))
    ranked=[]
    for name,bounds in options:
        box=trimesh.creation.box(extents=bounds[1]-bounds[0]);box.apply_translation(bounds.mean(0));scores=[]
        for m,P,old in prepared:
            q=box.vertices@P[:,:3].T+P[:,3]
            if np.any(q[:,2]<=1e-8):continue
            area=raster(box,P,m.shape);scores.append(int((area&old&~m).sum()))
        if sum(x>=8 for x in scores)>=2:ranked.append((-sum(scores),name,bounds))
    for _,name,bounds in sorted(ranked,key=lambda r:r[:2])[:3]:
        trial,report=carve(mesh,reference,bounds,masks,projections);reports.append({'gap':name,**report})
        if report['accepted']:return trial,{**report,'gap':name,'attempts':reports,'ranked_gap_count':len(ranked)}
    return mesh,{'accepted':False,'reason':'no_qualified_gap_removal','attempts':reports,'ranked_gap_count':len(ranked)}
