"""Bounded sequential repair of a canonical mesh; estimates remain separate."""
import cv2
import numpy as np


def _prepare(masks,projections):
    if not 3<=len(masks)==len(projections)<=12:raise ValueError('Require qualified canonical views')
    out=[]
    for m,P in zip(masks,projections):
        m=np.asarray(m,bool);P=np.asarray(P,float)
        if m.ndim!=2 or not m.any() or P.shape!=(3,4) or not np.isfinite(P).all():raise ValueError('Invalid repair camera or mask')
        h,w=m.shape;s=min(1.,512/max(h,w));nw,nh=max(1,round(w*s)),max(1,round(h*s))
        if (nh,nw)!=(h,w):
            sx,sy=nw/w,nh/h
            m=cv2.resize(m.astype(np.uint8),(nw,nh),interpolation=cv2.INTER_NEAREST_EXACT)>0
            P=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])@P
        out.append((m,P))
    return out


def _run(mesh,masks,projections,stages):
    from .body_region_coverage import raster
    if not mesh.is_volume or len(mesh.faces)>250000:raise ValueError('Require bounded closed baseline')
    views=_prepare(masks,projections)
    def render(obj):return [raster(obj,P,m.shape)==m for m,P in views]
    current=mesh.copy();base_volume=float(mesh.volume);extent=float(max(mesh.extents))
    if not np.isfinite(extent) or extent<=0:raise ValueError('Invalid baseline extent')
    correct=render(current);ever_correct=[a.copy() for a in correct]
    initial_errors=[int((~a).sum()) for a in correct]
    cumulative=0.;accepted=[];attempts=[];used=set()
    for kind,run in stages:
        item={'stage':kind,'accepted':False};attempts.append(item)
        try:
            trial,receipt=run(current.copy())
            item['local_receipt']=receipt
            if not receipt.get('accepted'):item['reason']=receipt.get('reason','local_rejection');continue
            repair_id=receipt.get('gap') or receipt.get('feature')
            if repair_id and (kind,repair_id) in used:item['reason']='duplicate_repair';continue
            if (not trial.is_volume or trial.body_count!=mesh.body_count or len(trial.faces)>250000 or
                not np.isfinite(trial.vertices).all()):item['reason']='cumulative_geometry_integrity';continue
            change=abs(float(trial.volume)-float(current.volume))/base_volume
            if cumulative+change>.05 or not .95<=trial.volume/base_volume<=1.05:
                item['reason']='cumulative_volume_budget';continue
            if np.any(abs(trial.bounds-mesh.bounds)>.02*extent):item['reason']='cumulative_bounds_budget';continue
            next_correct=render(trial)
            regressions=[int((old&~new).sum()) for old,new in zip(ever_correct,next_correct)]
            gain=[int((new&~old).sum()) for old,new in zip(correct,next_correct)]
            old_errors=[int((~a).sum()) for a in correct];errors=[int((~a).sum()) for a in next_correct]
            item.update(newly_correct_pixels=gain,cumulative_correct_pixel_regressions=regressions,view_error_pixels=errors)
            if any(x>2 for x in regressions) or any(b>a for a,b in zip(old_errors,errors)):
                item['reason']='cumulative_silhouette_regression';continue
            # Topology edits must improve the silhouette, not simply shuffle material.
            if kind!='surface' and sum(gain)<8:item['reason']='no_incremental_evidence_gain';continue
            if np.array_equal(trial.faces,current.faces) and np.array_equal(trial.vertices,current.vertices):
                item['reason']='unchanged_geometry';continue
            current=trial;cumulative+=change;correct=next_correct
            ever_correct=[a|b for a,b in zip(ever_correct,next_correct)]
            if repair_id:used.add((kind,repair_id))
            item.update(accepted=True,reason='cumulative_gate_passed',absolute_net_volume_change_fraction=change)
            accepted.append(kind)
        except (ValueError,TypeError,KeyError,RuntimeError,ImportError,np.linalg.LinAlgError,cv2.error) as exc:
            item['reason']=str(exc)
    report={'accepted':bool(accepted),'reason':'combined_estimated_candidate' if accepted else 'no_accepted_repairs',
            'accepted_stages':accepted,'attempts':attempts,'initial_view_error_pixels':initial_errors,
            'final_view_error_pixels':[int((~a).sum()) for a in correct],
            'cumulative_absolute_net_volume_change_fraction':cumulative,
            'final_volume_change_fraction':float(current.volume/base_volume-1),
            'euler_before':int(mesh.euler_number),'euler_after':int(current.euler_number),
            'observed_reconstruction_replaced':False,'physical_accuracy_verified':False,
            'limitations':'Cumulative absolute net volume changes are not swept volume; silhouette gates do not verify hidden geometry.'}
    return (current if accepted else mesh),report


def combine(mesh,reference,masks,projections,anchors,*,feature_anchors=None,removal_anchors=None,absent=(),surface=True):
    from .anatomical_feature_completion import propose as add
    from .anatomical_gap_removal import propose as remove
    from .anatomical_gap_completion import complete as refine
    stages=[]
    for _ in range(2):
        if removal_anchors is not None:stages.append(('subtract',lambda m:remove(m,reference,removal_anchors,masks,projections,absent)))
        if feature_anchors is not None:stages.append(('add',lambda m:add(m,reference,feature_anchors,masks,projections,absent)))
    if surface:stages.append(('surface',lambda m:refine(m,reference,masks,projections,anchors)))
    return _run(mesh,masks,projections,stages)
