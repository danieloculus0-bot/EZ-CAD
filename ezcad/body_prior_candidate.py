"""Optional reference fitting within an observed human reconstruction session."""
import base64
import hashlib
import numpy as np


def candidate(options,report,masks,projections,confirmed_absent,*,observed_mesh=None,feature_anchors=None,feature_absent=(),gap_enabled=True,removal_anchors=None):
    if not isinstance(options,dict) or options.get('reference_authorized') is not True:
        raise ValueError('Confirm authorization for the supplied reference mesh')
    if set(options)-{'reference_authorized','prior','source_landmarks','holdout_labels','reference_absent_regions','reference_absent_features','provider'}:
        raise ValueError('Unknown anatomical reference option')
    from .hybrid import load_body,MAX_MESH_BYTES
    from .body_prior_fit import fit
    target=report['fixed_anchors']
    provenance=None
    if options.get('provider')=='makehuman_hm08':
        if set(options)-{'provider','reference_authorized'}:raise ValueError('Unexpected pinned reference options')
        if confirmed_absent or feature_absent:raise ValueError('Generic reference does not represent confirmed anatomical variation')
        from .makehuman_reference import load
        mesh,source,provenance=load();digest=provenance['asset_sha256']
        matched=sorted(set(source)&set(target))
        if len(matched)<9:raise ValueError('Reference fitting needs at least nine supported joint correspondences')
        # Fixed ordered split, not chosen according to fitting outcome.
        holdout=matched[::4][:3]
        if len(holdout)<3:holdout=matched[:3]
        result,receipt=fit(mesh,source,target,holdout,masks,projections,confirmed_absent,[])
    else:
        if 'provider' in options:raise ValueError('Unknown reference provider')
        from .anatomical_feature_completion import FEATURES
        absent=options.get('reference_absent_features',[])
        if not isinstance(absent,list) or any(not isinstance(k,str) or k not in FEATURES for k in absent) or set(absent)!=set(feature_absent):
            raise ValueError('Reference feature variation does not match the reviewed subject')
        prior=options.get('prior')
        if not isinstance(prior,dict) or not {'source','format','size_mm','tx','ty','tz','rx','ry','rz'}<=set(prior):
            raise ValueError('Supply local reference mesh and explicit placement')
        if any(type(prior[k]) not in (int,float) or not np.isfinite(prior[k]) for k in ('size_mm','tx','ty','tz','rx','ry','rz')):
            raise ValueError('Invalid reference placement')
        mesh,digest=load_body(prior)
        result,receipt=fit(mesh,options.get('source_landmarks'),target,
            options.get('holdout_labels'),masks,projections,confirmed_absent,options.get('reference_absent_regions'))
    if provenance is not None:receipt['asset_provenance']=provenance
    receipt.update(reference_sha256=digest,source='current_session_triangulated_anchors',
                   observed_reconstruction_replaced=False)
    if result is None:return {'available':False,'reconstruction':receipt}
    import trimesh
    from .generation import reconstruction_quality
    completion=None;feature_completion=None
    if observed_mesh is not None and gap_enabled:
        from .anatomical_gap_completion import complete
        try:
            trial,gap=complete(observed_mesh,result,masks,projections,target)
            receipt['gap_completion']=gap
            if gap['accepted']:
                trial=trial.copy();trial.visual=trimesh.visual.ColorVisuals(mesh=trial)
                trial.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
                gap_data=trial.export(file_type='glb')
                if len(gap_data)>MAX_MESH_BYTES:raise ValueError('Completion candidate exceeds native byte budget')
                gap_quality=reconstruction_quality(gap_data)
                if not gap_quality['watertight'] or gap_quality['volume_mm3'] is None:
                    raise ValueError('Completion candidate failed native reload')
                completion={'available':True,'estimated':True,'geometry_only':True,'native_import':True,
                            'glb':base64.b64encode(gap_data).decode(),'artifact_sha256':hashlib.sha256(gap_data).hexdigest(),
                            'quality':gap_quality,'reconstruction':gap}
        except (ValueError,TypeError,KeyError,np.linalg.LinAlgError) as exc:
            receipt['gap_completion']={'accepted':False,'reason':str(exc),'observed_reconstruction_replaced':False}
    if observed_mesh is not None and feature_anchors is not None:
        from .anatomical_feature_completion import propose
        try:
            trial,feature_receipt=propose(observed_mesh,result,feature_anchors,masks,projections,
                                          [*(confirmed_absent or []),*feature_absent])
            receipt['feature_completion']=feature_receipt
            if feature_receipt['accepted']:
                trial=trial.copy();trial.visual=trimesh.visual.ColorVisuals(mesh=trial)
                trial.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
                feature_data=trial.export(file_type='glb')
                if len(feature_data)>MAX_MESH_BYTES:raise ValueError('Feature completion exceeds native byte budget')
                feature_quality=reconstruction_quality(feature_data)
                if not feature_quality['watertight'] or feature_quality['volume_mm3'] is None:
                    raise ValueError('Feature completion failed native reload')
                feature_completion={'available':True,'estimated':True,'geometry_only':True,'native_import':True,
                    'glb':base64.b64encode(feature_data).decode(),'artifact_sha256':hashlib.sha256(feature_data).hexdigest(),
                    'quality':feature_quality,'reconstruction':feature_receipt}
        except (ValueError,TypeError,KeyError,RuntimeError,np.linalg.LinAlgError) as exc:
            receipt['feature_completion']={'accepted':False,'reason':str(exc),'observed_reconstruction_replaced':False}
    subtractive=None
    if observed_mesh is not None and removal_anchors is not None:
        from .anatomical_gap_removal import propose as subtract
        try:
            trial,removal=subtract(observed_mesh,result,removal_anchors,masks,projections,
                                   [*(confirmed_absent or []),*feature_absent])
            receipt['gap_removal']=removal
            if removal['accepted']:
                trial=trial.copy();trial.visual=trimesh.visual.ColorVisuals(mesh=trial)
                trial.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
                cut_data=trial.export(file_type='glb')
                if len(cut_data)>MAX_MESH_BYTES:raise ValueError('Gap removal exceeds native byte budget')
                cut_quality=reconstruction_quality(cut_data)
                if not cut_quality['watertight'] or cut_quality['volume_mm3'] is None:
                    raise ValueError('Gap removal failed native reload')
                subtractive={'available':True,'estimated':True,'geometry_only':True,'native_import':True,
                    'glb':base64.b64encode(cut_data).decode(),'artifact_sha256':hashlib.sha256(cut_data).hexdigest(),
                    'quality':cut_quality,'reconstruction':removal}
        except (ValueError,TypeError,KeyError,RuntimeError,np.linalg.LinAlgError) as exc:
            receipt['gap_removal']={'accepted':False,'reason':str(exc),'observed_reconstruction_replaced':False}
    result.visual=trimesh.visual.ColorVisuals(mesh=result)
    result.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
    data=result.export(file_type='glb')
    if len(data)>MAX_MESH_BYTES:raise ValueError('Reference candidate exceeds native byte budget')
    quality=reconstruction_quality(data)
    if not quality['watertight'] or quality['volume_mm3'] is None:
        raise ValueError('Reference candidate failed native reload')
    return {'available':True,'estimated':True,'geometry_only':True,'native_import':True,
            'glb':base64.b64encode(data).decode(),'artifact_sha256':hashlib.sha256(data).hexdigest(),
            'quality':quality,'reconstruction':receipt,**({'gap_completion_candidate':completion} if completion is not None else {}),**({'feature_completion_candidate':feature_completion} if feature_completion is not None else {}),**({'gap_removal_candidate':subtractive} if subtractive is not None else {})}


def optional_candidate(options,report,masks,projections,confirmed_absent,*,observed_mesh=None,feature_anchors=None,feature_absent=(),gap_enabled=True,removal_anchors=None):
    # An unqualified reference must not abort a valid measured reconstruction.
    try:return candidate(options,report,masks,projections,confirmed_absent,observed_mesh=observed_mesh,
                         feature_anchors=feature_anchors,feature_absent=feature_absent,gap_enabled=gap_enabled,removal_anchors=removal_anchors)
    except (ValueError,TypeError,KeyError,np.linalg.LinAlgError) as exc:
        return {'available':False,'reconstruction':{'accepted':False,
                 'reason':str(exc),'observed_reconstruction_replaced':False}}
