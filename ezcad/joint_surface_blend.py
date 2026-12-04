"""Blend reviewed normalized surface observations on one continuous mesh.

The original mesh is never modified. Sample association is conservative nearest
vertex association, not a claim of exact surface correspondence.
"""
import numpy as np
from scipy.spatial import cKDTree
from .joint_pose_groups import SEGMENTS
from .body_contour_refine import geometry_ok


def blend(mesh,records,anchors,extent):
    report={'accepted':False,'reason':'insufficient_adjacent_segment_evidence',
            'observed_reconstruction_replaced':False,'articulation_output':False}
    groups=[r for r in records if r.get('accepted') and r.get('surface_blend_reviewed')]
    if len(groups)<2:return mesh,report
    names=[r['segment'] for r in groups]
    if len(set(names))!=len(names) or any(n not in SEGMENTS for n in names):
        report['reason']='duplicate_or_unknown_segment';return mesh,report
    adjacent=[(i,j) for i,n in enumerate(names) for j in range(i+1,len(names))
              if set(SEGMENTS[n])&set(SEGMENTS[names[j]])]
    if not adjacent or set(range(len(names)))!={k for pair in adjacent for k in pair}:
        return mesh,report
    if not np.isfinite(extent) or extent<=0 or not mesh.is_volume:
        report['reason']='invalid_reference_mesh';return mesh,report
    origin=np.asarray(mesh.vertices,float)
    tree=cKDTree(origin)
    numerator=np.zeros_like(origin);denominator=np.zeros(len(origin))
    fields=[];holdouts=[];training_ids=set();held_ids=set()
    # All fields are evaluated against the same original mesh; no order-dependent
    # sequential deformation or duplicate vertices at segment boundaries.
    for r in groups:
        name=r['segment'];a,b=[np.asarray(anchors[k],float) for k in SEGMENTS[name]]
        span=float(np.linalg.norm(b-a))
        if span<=1e-8:
            report['reason']='degenerate_segment';return mesh,report
        canonical=r['canonical_surface_samples'];target=r['normalized_samples']
        keys=sorted(canonical)
        if len(keys)<3 or set(keys)!=set(target):
            report['reason']='insufficient_reviewed_samples';return mesh,report
        c=np.asarray([canonical[k] for k in keys],float)
        t=np.asarray([target[k] for k in keys],float)
        if c.shape!=(len(keys),3) or t.shape!=c.shape or not np.isfinite(c).all() or not np.isfinite(t).all():
            report['reason']='invalid_sample';return mesh,report
        if np.linalg.norm(c-t,axis=1).max()>.03*span:
            report['reason']='normalized_sample_conflict';return mesh,report
        distances,idx=tree.query(c)
        cap=min(.02*span,.005*extent)
        if np.any(distances>.04*span) or len(set(idx))!=len(idx) or np.linalg.norm(t-origin[idx],axis=1).max()>cap:
            report['reason']='ambiguous_or_excessive_surface_association';return mesh,report
        weights=r.get('surface_sample_weights')
        if weights is None:confidence=np.ones(len(keys))
        elif isinstance(weights,dict) and set(weights)==set(keys):confidence=np.asarray([weights[k] for k in keys],float)
        else:
            report['reason']='invalid_surface_sample_weights';return mesh,report
        if confidence.shape!=(len(keys),) or not np.isfinite(confidence).all() or np.any((confidence<=0)|(confidence>1)):
            report['reason']='invalid_surface_sample_weights';return mesh,report
        # Deterministic holdout: never used in the displacement field.
        train=np.arange(len(keys))%3!=0
        if set(idx[train])&held_ids or set(idx[~train])&training_ids:
            report['reason']='cross_segment_holdout_leakage';return mesh,report
        training_ids.update(idx[train]);held_ids.update(idx[~train])
        for j in np.flatnonzero(~train):
            holdouts.append((name,int(idx[j]),c[j],t[j],span))
        local_num=np.zeros_like(origin);local_den=np.zeros(len(origin))
        # Normalize dense clusters so many nearby samples cannot overpower
        # a better observation solely by their multiplicity. Manual samples
        # retain the original behavior.
        train_idx=np.flatnonzero(train)
        density=np.ones(len(keys))
        if weights is not None:
            local_tree=cKDTree(origin[idx[train]])
            density[train]=np.maximum(1.,local_tree.query_ball_point(origin[idx[train]],.025*span,return_length=True))
        for j in train_idx:
            radius=.25*span
            ids=np.asarray(tree.query_ball_point(origin[idx[j]],radius),int)
            d=np.linalg.norm(origin[ids]-origin[idx[j]],axis=1)/radius
            w=np.maximum(0.,1.-d)**4*(1.+4.*d)*confidence[j]/density[j]
            delta=t[j]-origin[idx[j]]
            local_num[ids]+=w[:,None]*delta;local_den[ids]+=w
        fields.append((local_num,local_den,cap))
        numerator+=local_num;denominator+=local_den
    if training_ids&held_ids:
        report['reason']='cross_segment_holdout_leakage';return mesh,report
    overlap=0
    for i,j in adjacent:
        na,da,ca=fields[i];nb,db,cb=fields[j]
        shared=(da>.05)&(db>.05)
        overlap+=int(shared.sum())
        if shared.any():
            v1=na[shared]/da[shared,None];v2=nb[shared]/db[shared,None]
            if np.any(np.linalg.norm(v1-v2,axis=1)>min(ca,cb)):
                report['reason']='adjacent_segment_displacement_conflict';return mesh,report
    if not overlap:
        report['reason']='no_supported_joint_boundary_overlap';return mesh,report
    shift=numerator/np.maximum(1.,denominator)[:,None]
    # Freeze immediate joint-center neighborhoods; surface remains continuous.
    for key in sorted({k for name in names for k in SEGMENTS[name]}):
        lengths=[float(np.linalg.norm(np.asarray(anchors[SEGMENTS[n][0]])-anchors[SEGMENTS[n][1]]))
                 for n in names if key in SEGMENTS[n]]
        radius=.03*min(lengths)
        if radius>0:
            d=np.linalg.norm(origin-np.asarray(anchors[key]),axis=1)
            t=np.clip((d-radius)/radius,0.,1.);shift*= (t*t*(3-2*t))[:,None]
    vertices=origin+shift
    trial=mesh.copy();trial.vertices=vertices
    report.update(confidence_weighting_used=any(r.get('surface_sample_weights') is not None for r in groups),
                  overlap_vertex_count=overlap,changed_vertices=int(np.count_nonzero(np.any(shift!=0,axis=1))),
                  max_displacement_relative=float(np.linalg.norm(shift,axis=1).max()/extent))
    if report['max_displacement_relative']>.005+1e-9 or not geometry_ok(mesh,trial):
        report['reason']='geometry_integrity';return mesh,report
    validation=[]
    for name,i,c,t,span in holdouts:
        before=float(np.linalg.norm(origin[i]-c));after=float(np.linalg.norm(vertices[i]-c))
        alt_before=float(np.linalg.norm(origin[i]-t));alt_after=float(np.linalg.norm(vertices[i]-t))
        validation.append({'segment':name,'before_relative':before/span,'after_relative':after/span,
                           'alternate_before_relative':alt_before/span,'alternate_after_relative':alt_after/span})
        if after>before+1e-9*span or alt_after>alt_before+1e-9*span:
            report.update(reason='surface_holdout_regression',holdouts=validation);return mesh,report
    report['holdouts']=validation
    if any(not any(v['segment']==n and v['before_relative']-v['after_relative']>=.0005 and
                   v['alternate_before_relative']-v['alternate_after_relative']>=.0005
                   for v in validation) for n in names):
        report['reason']='insufficient_independent_surface_gain';return mesh,report
    report.update(accepted=True,reason='continuous_validated_surface_candidate',
                  topology_changed=False,physical_accuracy_verified=False)
    return trial,report
