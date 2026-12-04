"""Fit an explicitly supplied, locally licensed anatomical reference.

Produces a separately labelled estimated reference candidate, never a hidden
surface replacement for the observed reconstruction. Skeletal landmarks can
lie inside the mesh; fitting does not snap them to surface vertices.
"""
import numpy as np
from scipy.spatial.distance import cdist
from .human_fidelity import similarity_transform,apply_transform


def _points(values):
    if not isinstance(values,dict) or not 8<=len(values)<=64:raise ValueError('Supply 8–64 labelled reference landmarks')
    out={}
    for k,p in values.items():
        p=np.asarray(p,float)
        if not isinstance(k,str) or not k or len(k)>64 or p.shape!=(3,) or not np.isfinite(p).all() or np.max(abs(p))>1e6:
            raise ValueError('Invalid anatomical landmark')
        out[k]=p
    return out


def _warp(source,target,extent):
    # Gaussian radial basis displacement. Regularization suppresses
    # oscillation and interior anatomical anchors need no mesh vertex match.
    distances=cdist(source,source)
    d=distances.copy();np.fill_diagonal(d,np.inf)
    if np.min(d)<extent*1e-6:raise ValueError('Coincident reference landmarks')
    width=max(float(np.median(d.min(1)))*2,extent*.08)
    K=np.exp(-.5*(distances/width)**2)
    weights=np.linalg.solve(K+.015*np.eye(len(source)),target-source)
    def move(points):
        points=np.asarray(points,float);out=np.empty_like(points)
        for i in range(0,len(points),8192):
            q=points[i:i+8192]
            out[i:i+8192]=q+np.exp(-.5*(cdist(q,source)/width)**2)@weights
        return out
    return move


# MediaPipe body labels; distal windows require more than a wrist/ankle.
# Windows are shared between baseline and candidate and are not body-part
# segmentations. Overlapping anatomy may hide defects in a given view.
REGIONAL_LABELS={
    'head':tuple('b'+str(i) for i in range(11)),
    'torso':('b11','b12','b23','b24'),
    'left_arm':('b11','b13','b15'), 'right_arm':('b12','b14','b16'),
    'left_leg':('b23','b25','b27'), 'right_leg':('b24','b26','b28'),
    'left_hand':('b15','b17','b19','b21'), 'right_hand':('b16','b18','b20','b22'),
    'left_foot':('b27','b29','b31'), 'right_foot':('b28','b30','b32')}


from .anatomical_features import REGION_LABELS as FINE_REGION_LABELS
REGIONAL_LABELS.update(FINE_REGION_LABELS)


def regional_windows(mask,rendered,P,anchors):
    if not anchors:return {}
    y,x=np.nonzero(mask)
    if not len(x):return {}
    h,w=mask.shape
    radius=max(4.,.055*float(np.hypot(np.ptp(x),np.ptp(y))))
    camera=-np.linalg.solve(P[:,:3],P[:,3])
    rows={}
    for name,labels in REGIONAL_LABELS.items():
        keys=[k for k in labels if k in anchors]
        if len(keys)<(3 if name in ('torso','head') else 2):continue
        points=np.asarray([anchors[k] for k in keys],float)
        projected=points@P[:,:3].T+P[:,3]
        if (projected[:,2]<=1e-8).any():continue
        uv=projected[:,:2]/projected[:,2,None]
        if not np.isfinite(uv).all() or np.max(abs(uv))>1e6:continue
        window_radius=max(3.,radius*.35) if name in FINE_REGION_LABELS else radius
        x0,y0=np.floor(uv.min(0)-window_radius).astype(int)
        x1,y1=np.ceil(uv.max(0)+window_radius).astype(int)+1
        # Cropping is missing evidence, not a successful local fit.
        if x0<0 or y0<0 or x1>w or y1>h:continue
        m=mask[y0:y1,x0:x1];q=rendered[y0:y1,x0:x1]
        count=int(m.sum())
        if count<20:continue
        direction=points.mean(0)-camera
        norm=np.linalg.norm(direction)
        if norm<=1e-8:continue
        missing=int((m&~q).sum());excess=int((q&~m).sum())
        rows[name]={'anchor_count':len(keys),'observed_pixels':count,
                    'iou':(count-missing)/(count+excess),
                    'missing_fraction':missing/count,'excess_fraction':excess/count,
                    'view_direction':(direction/norm).tolist()}
    return rows


def regional_gate(old,new):
    # A single image can be occluded or ambiguous. Require independent viewing
    # axes for rejection; report single-view disagreement without claiming fit.
    def independent(rows):
        return any(abs(float(np.dot(a['view_direction'],b['view_direction'])))<np.cos(np.deg2rad(12))
                   for i,a in enumerate(rows) for b in rows[i+1:])
    result={}
    for name in REGIONAL_LABELS:
        pairs=[(i,a['regions'][name],b['regions'][name]) for i,(a,b) in enumerate(zip(old,new))
               if name in a.get('regions',{}) and name in b.get('regions',{})]
        bad=[(i,b) for i,a,b in pairs if
             b['iou']<.35 or a['iou']-b['iou']>.12 or
             b['missing_fraction']-a['missing_fraction']>.12 or
             b['excess_fraction']-a['excess_fraction']>.12]
        enough=independent([b for _,_,b in pairs])
        conflict=independent([b for _,b in bad])
        status=('conflict' if conflict else 'ambiguous' if bad else
                'window_agreement' if enough else 'insufficient_evidence')
        result[name]={'status':status,'independent_views':enough,'view_count':len(pairs),
                      'conflicting_view_indices':[i for i,_ in bad],
                      'min_candidate_iou':min((b['iou'] for _,_,b in pairs),default=None)}
    return result


def local_residual_field(labels,positions,targets,regions,extent):
    """Compact-support correction from training correspondences only.

    No holdout coordinates enter the field. Points outside the support stay
    byte-identical. Shared joint labels are deduplicated across regions.
    """
    selected=set()
    for name in regions:
        ids=set(REGIONAL_LABELS[name])&set(labels)
        if len(ids)>=2:selected.update(ids)
    idx=[i for i,k in enumerate(labels) if k in selected]
    if not idx:return None
    centers=np.asarray(positions,float)[idx]
    residual=np.asarray(targets,float)[idx]-centers
    limit=.02*extent
    lengths=np.linalg.norm(residual,axis=1)
    residual*=np.minimum(1.,limit/np.maximum(lengths,1e-15))[:,None]
    if np.max(np.linalg.norm(residual,axis=1))<=extent*1e-6:return None
    radii=[]
    for i in idx:
        neighbors=set()
        for name in regions:
            if labels[i] in REGIONAL_LABELS[name]:neighbors.update(REGIONAL_LABELS[name])
        others=[j for j in idx if j!=i and labels[j] in neighbors]
        nearest=min((np.linalg.norm(positions[i]-positions[j]) for j in others),default=.05*extent)
        radii.append(np.clip(.8*nearest,.025*extent,.10*extent))
    radii=np.asarray(radii)
    def correct(points):
        points=np.asarray(points,float);out=points.copy()
        for i in range(0,len(points),8192):
            p=points[i:i+8192]
            d=cdist(p,centers)/radii
            w=np.maximum(0.,1.-d)**4*(1.+4.*d)
            shift=(w@residual)/np.maximum(1.,w.sum(1))[:,None]
            out[i:i+8192]+=shift
        return out
    return correct


def local_evidence_improves(before,after,regions):
    if len(before)!=len(after):return False
    # Strictly preserve every existing measurement window, including neighbors.
    # Require a meaningful IoU gain in each selected region without trading
    # missing material for excess or damaging another camera's observation.
    gains={name:[] for name in regions}
    for a,b in zip(before,after):
        if b['iou']<a['iou']-.005 or any(b[k]>a[k]+.005 for k in ('missing_fraction','excess_fraction')):
            return False
        old=a.get('regions',{});new=b.get('regions',{})
        if set(old)!=set(new):return False
        for name,x in old.items():
            y=new[name]
            if y['iou']<x['iou']-.01 or any(y[k]>x[k]+.01 for k in ('missing_fraction','excess_fraction')):
                return False
            if name in gains:gains[name].append(y['iou']-x['iou'])
    return all(values and np.mean(values)>=.02 for values in gains.values())


def silhouette_scores(mesh,masks,projections,anchors=None):
    from .body_region_coverage import raster
    from .visual_hull import prepare_views
    if not 3<=len(masks)==len(projections)<=12:raise ValueError('Require 3–12 reviewed silhouettes')
    prepare_views(masks,projections,mesh.bounds)
    out=[]
    for m,P in zip(masks,projections):
        m=np.asarray(m,bool);P=np.asarray(P,float)
        if P.shape!=(3,4):raise ValueError('Require perspective reference fitting views')
        # Limit fitting verification to a bounded raster. Camera parameters
        # follow the identical pixel center transform used for the mask.
        import cv2
        h,w=m.shape;s=min(1.,512/max(h,w));nw,nh=round(w*s),round(h*s)
        if (nh,nw)!=(h,w):
            sx,sy=nw/w,nh/h
            m=cv2.resize(m.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        q=raster(mesh,P,m.shape)
        intersection=int((m&q).sum());union=int((m|q).sum())
        out.append({'iou':intersection/union,'missing_fraction':int((m&~q).sum())/int(m.sum()),
                    'excess_fraction':int((q&~m).sum())/int(m.sum())})
        if anchors:out[-1]['regions']=regional_windows(m,q,P,anchors)
    return out


def fit(mesh,source,target,holdout,masks,projections,confirmed_absent_regions=None,reference_absent_regions=None):
    if not mesh.is_volume or not 4<=len(mesh.faces)<=250000 or not np.isfinite(mesh.vertices).all():
        raise ValueError('Require a closed positive-volume reference within native limits')
    source,target=_points(source),_points(target)
    from .anatomy_reference import REGIONS
    for v in (confirmed_absent_regions,reference_absent_regions):
        if v is not None and (not isinstance(v,list) or any(not isinstance(k,str) or k not in REGIONS for k in v) or len(set(v))!=len(v)):
            raise ValueError('Invalid reference anatomical variation')
    if set(confirmed_absent_regions or [])!=set(reference_absent_regions or []):
        raise ValueError('Reference anatomical variation does not match the reviewed subject')
    labels=sorted(set(source)&set(target))
    if not isinstance(holdout,list) or len(holdout)<3 or len(set(holdout))!=len(holdout) or not set(holdout)<=set(labels):
        raise ValueError('Choose at least three independent landmark holdouts')
    train=[k for k in labels if k not in holdout]
    if len(train)<6:raise ValueError('Require at least six fitting landmarks in addition to holdouts')
    transform=similarity_transform(source,target,train)
    aligned=mesh.copy();aligned.vertices=apply_transform(transform,mesh.vertices)
    extent=float(max(aligned.extents))
    if extent<=1e-8:raise ValueError('Degenerate reference')
    a=apply_transform(transform,[source[k] for k in train]);b=np.array([target[k] for k in train])
    q=apply_transform(transform,[source[k] for k in holdout]);truth=np.array([target[k] for k in holdout])
    move=_warp(a,b,extent)
    before=np.linalg.norm(q-truth,axis=1);after=np.linalg.norm(move(q)-truth,axis=1)
    receipt={'method':'similarity_and_regularized_anatomical_reference_fit',
             'fit_labels':train,'holdout_labels':holdout,'alignment':transform,
             'holdout_rms_before':float(np.sqrt(np.mean(before**2))),
             'holdout_rms_after':float(np.sqrt(np.mean(after**2))),
             'reference_source':'explicit_local_mesh','learned_shape_prior':False,
             'physical_accuracy_verified':False,'observed_reconstruction_replaced':False,
             'accepted':False,'reason':None}
    # A reference already aligned within numerical precision needs no warp.
    # Otherwise demand improvement AND a bounded absolute holdout error.
    # These are provisional relative geometry gates, not physical accuracy claims.
    exact_alignment=bool(before.max()<=extent*1e-6 and transform['residual_max']<=extent*1e-6)
    if exact_alignment:
        after=before.copy()
        receipt['holdout_rms_after']=receipt['holdout_rms_before']
        vertices=aligned.vertices.copy()
    else:
        if not (after.mean()<before.mean()-extent*1e-6 and after.max()<=before.max()+extent*.002):
            receipt['reason']='independent_landmark_fit_not_improved';return None,receipt
        vertices=move(aligned.vertices)
    receipt.update(alignment_only=exact_alignment,holdout_rms_relative=float(np.sqrt(np.mean(after**2))/extent),
                   holdout_max_relative=float(after.max()/extent))
    if receipt['holdout_rms_relative']>.05 or receipt['holdout_max_relative']>.08:
        receipt['reason']='absolute_holdout_error_exceeds_bound';return None,receipt
    shifts=np.linalg.norm(vertices-aligned.vertices,axis=1)
    f=np.asarray(aligned.faces)
    def normals(v):
        a,b,c=np.moveaxis(v[f],1,0);return np.cross(b-a,c-a)
    base=normals(aligned.vertices);nextn=normals(vertices)
    if np.any(np.einsum('ij,ij->i',base,nextn)<.1*np.einsum('ij,ij->i',base,base)) or shifts.max()>extent*.2:
        receipt['reason']='deformation_bound_or_triangle_orientation';return None,receipt
    candidate=aligned.copy();candidate.vertices=vertices
    if not candidate.is_volume or candidate.body_count!=aligned.body_count or candidate.euler_number!=aligned.euler_number or not .5<=candidate.volume/aligned.volume<=1.75:
        receipt['reason']='deformation_topology_or_volume';return None,receipt
    old=silhouette_scores(aligned,masks,projections,target);new=silhouette_scores(candidate,masks,projections,target)
    receipt.update(silhouette_before=old,silhouette_after=new,max_displacement_relative=float(shifts.max()/extent))
    if (min(v['iou'] for v in new)<.70 or
        np.mean([v['iou'] for v in new])<np.mean([v['iou'] for v in old])-.001 or
        any(b['iou']<a['iou']-.025 or b['excess_fraction']>a['excess_fraction']+.025 or b['missing_fraction']>a['missing_fraction']+.025 for a,b in zip(old,new))):
        receipt['reason']='silhouette_evidence_conflict';return None,receipt
    regions=regional_gate(old,new)
    receipt['regional_silhouette_evidence']=regions
    conflicts=[name for name,row in regions.items() if row['status']=='conflict']
    if conflicts:
        # One bounded deterministic trial; never optimize on held-out landmarks.
        receipt['local_correction']={'attempted_regions':conflicts,'accepted':False,
                                     'reason':'insufficient_training_residual'}
        pos=a if exact_alignment else move(a)
        held=q if exact_alignment else move(q)
        correct=local_residual_field(train,pos,b,conflicts,extent)
        if correct is not None:
            local=receipt['local_correction']
            trial=correct(vertices);trial_shifts=np.linalg.norm(trial-aligned.vertices,axis=1)
            errors=np.linalg.norm(correct(held)-truth,axis=1)
            rms=float(np.sqrt(np.mean(errors**2)))
            local.update(max_local_shift_relative=float(np.linalg.norm(trial-vertices,axis=1).max()/extent),
                         changed_vertices=int(np.count_nonzero(np.any(trial!=vertices,axis=1))),
                         holdout_rms_relative=rms/extent,holdout_max_relative=float(errors.max()/extent))
            trial_mesh=candidate.copy();trial_mesh.vertices=trial
            trial_normals=normals(trial)
            if not local['changed_vertices']:
                local['reason']='no_surface_vertices_in_support'
            elif (np.any(np.einsum('ij,ij->i',base,trial_normals)<.1*np.einsum('ij,ij->i',base,base)) or
                np.any(np.einsum('ij,ij->i',nextn,trial_normals)<.1*np.einsum('ij,ij->i',nextn,nextn)) or
                trial_shifts.max()>extent*.2 or not trial_mesh.is_volume or
                trial_mesh.body_count!=aligned.body_count or trial_mesh.euler_number!=aligned.euler_number or
                not .5<=trial_mesh.volume/aligned.volume<=1.75):
                local['reason']='geometry_integrity'
            elif (rms>min(.05*extent,receipt['holdout_rms_after']+.001*extent) or
                  errors.max()>.08*extent or np.any(errors>after+.001*extent)):
                local['reason']='holdout_regression'
            else:
                scores=silhouette_scores(trial_mesh,masks,projections,target)
                verified=regional_gate(old,scores)
                if (any(row['status']=='conflict' for row in verified.values()) or
                    not local_evidence_improves(new,scores,conflicts) or
                    min(v['iou'] for v in scores)<.70 or
                    np.mean([v['iou'] for v in scores])<np.mean([v['iou'] for v in old])-.001 or
                    any(y['iou']<x['iou']-.025 or y['excess_fraction']>x['excess_fraction']+.025 or
                        y['missing_fraction']>x['missing_fraction']+.025 for x,y in zip(old,scores))):
                    local['reason']='silhouette_conflict_or_no_regional_gain'
                else:
                    local.update(accepted=True,reason='bounded_regional_gain')
                    candidate=trial_mesh
                    receipt.update(silhouette_after=scores,regional_silhouette_evidence=verified,
                                   max_displacement_relative=float(trial_shifts.max()/extent),
                                   holdout_rms_after=rms,holdout_rms_relative=rms/extent,
                                   holdout_max_relative=float(errors.max()/extent))
        if not receipt['local_correction']['accepted']:
            receipt['reason']='regional_silhouette_evidence_conflict';return None,receipt
    # A contour-only refinement is optional and never replaces a valid fit
    # unless a camera reserved for this step confirms the improvement.
    from .body_contour_refine import refine
    fitted=apply_transform(transform,[source[k] for k in labels])
    if not exact_alignment:fitted=move(fitted)
    if receipt.get('local_correction',{}).get('accepted'):fitted=correct(fitted)
    try:
        topology={}
        refined,scores,contour=refine(candidate,masks,projections,target,fitted,
                                      receipt['silhouette_after'],extent,topology=topology)
        if contour['accepted']:
            from .body_adaptive_mesh import split_edges
            aligned_ref=split_edges(aligned,topology.get('split_edges',[]))
            if not np.array_equal(aligned_ref.faces,refined.faces):
                raise ValueError('Contour topology correspondence lost')
            displacement=np.linalg.norm(refined.vertices-aligned_ref.vertices,axis=1)
            def area_normals(mesh):
                a,b,c=np.moveaxis(np.asarray(mesh.vertices)[mesh.faces],1,0)
                return np.cross(b-a,c-a)
            ref_normals=area_normals(aligned_ref);refined_normals=area_normals(refined)
            verified=regional_gate(old,scores)
            if (displacement.max()>extent*.2 or
                np.any(np.einsum('ij,ij->i',ref_normals,refined_normals)<.1*np.einsum('ij,ij->i',ref_normals,ref_normals)) or
                not .5<=refined.volume/aligned.volume<=1.75 or
                any(row['status']=='conflict' for row in verified.values()) or
                min(v['iou'] for v in scores)<.70 or
                np.mean([v['iou'] for v in scores])<np.mean([v['iou'] for v in old])-.001 or
                any(y['iou']<x['iou']-.025 or y['excess_fraction']>x['excess_fraction']+.025 or
                    y['missing_fraction']>x['missing_fraction']+.025 for x,y in zip(old,scores))):
                contour.update(accepted=False,reason='original_fit_gate_regression')
                if 'subdivision' in contour:contour['subdivision']['retained']=False
            else:
                candidate=refined
                receipt.update(silhouette_after=scores,regional_silhouette_evidence=verified,
                               max_displacement_relative=float(displacement.max()/extent))
        receipt['contour_refinement']=contour
    except (ValueError,np.linalg.LinAlgError) as exc:
        receipt['contour_refinement']={'accepted':False,'reason':str(exc)}
    receipt.update(accepted=True,reason='estimated_reference_candidate_only',
                   limitations='Supplied reference and estimated landmarks; held-out landmark and silhouette agreement do not validate hidden surface anatomy, exact likeness or self-intersections. Candidate is not a replacement for observed geometry.')
    return candidate,receipt


def execute(req):
    import base64,hashlib,io
    from PIL import Image
    from .hybrid import load_body,MAX_MESH_BYTES
    from .generation import reconstruction_quality
    import trimesh
    if req.get('allow_estimate') is not True or req.get('reference_authorized') is not True:
        raise ValueError('Confirm estimated reference geometry and authorization to use the local reference mesh')
    prior=req.get('prior')
    if not isinstance(prior,dict) or not {'source','format','size_mm','tx','ty','tz','rx','ry','rz'}<=set(prior):
        raise ValueError('Supply reference mesh with explicit CAD placement and corresponding reference coordinates')
    mesh,digest=load_body(prior)
    masks=req.get('masks');P=req.get('cameras')
    if not isinstance(masks,list) or not isinstance(P,list) or not 3<=len(masks)==len(P)<=12:
        raise ValueError('Supply 3–12 matched masks and cameras')
    decoded=[];total=0;pixels=0
    for encoded in masks:
        if not isinstance(encoded,str) or len(encoded)>5_600_000:raise ValueError('Mask exceeds byte budget')
        raw=base64.b64decode(encoded,validate=True);total+=len(raw)
        if total>24_000_000:raise ValueError('Masks exceed byte budget')
        with Image.open(io.BytesIO(raw)) as im:
            if im.format!='PNG' or im.mode not in ('1','L') or min(im.size)<16 or max(im.size)>2048:raise ValueError('Use binary PNG masks')
            pixels+=im.width*im.height
            if pixels>24_000_000:raise ValueError('Masks exceed pixel budget')
            a=np.asarray(im.convert('L'))
        if not np.isin(a,[0,255]).all():raise ValueError('Mask must be binary')
        decoded.append(a==255)
    result,receipt=fit(mesh,req.get('source_landmarks'),req.get('target_landmarks'),req.get('holdout_labels'),
                       decoded,P,req.get('confirmed_absent_regions'),req.get('reference_absent_regions'))
    receipt['reference_sha256']=digest
    if result is None:return {'kind':'human_fit_reference','estimated':True,'native_import':False,'reconstruction':receipt}
    result.visual=trimesh.visual.ColorVisuals(mesh=result)
    result.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
    data=result.export(file_type='glb')
    if len(data)>MAX_MESH_BYTES:raise ValueError('Reference candidate exceeds native byte budget')
    quality=reconstruction_quality(data)
    if not quality['watertight'] or quality['volume_mm3'] is None:raise ValueError('Reference failed native mesh reload')
    return {'kind':'human_fit_reference','glb':base64.b64encode(data).decode(),
            'artifact_sha256':hashlib.sha256(data).hexdigest(),'estimated':True,'geometry_only':True,
            'native_import':True,'scale_calibrated':False,'quality':quality,'reconstruction':receipt}
