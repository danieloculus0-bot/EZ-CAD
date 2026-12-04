"""Optional reference fitting within an observed human reconstruction session."""
import base64
import hashlib
import numpy as np


def candidate(options,report,masks,projections,confirmed_absent):
    if not isinstance(options,dict) or options.get('reference_authorized') is not True:
        raise ValueError('Confirm authorization for the supplied reference mesh')
    if set(options)-{'reference_authorized','prior','source_landmarks','holdout_labels','reference_absent_regions','provider'}:
        raise ValueError('Unknown anatomical reference option')
    from .hybrid import load_body,MAX_MESH_BYTES
    from .body_prior_fit import fit
    target=report['fixed_anchors']
    provenance=None
    if options.get('provider')=='makehuman_hm08':
        if set(options)-{'provider','reference_authorized'}:raise ValueError('Unexpected pinned reference options')
        if confirmed_absent:raise ValueError('Generic reference does not represent confirmed anatomical variation')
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
    result.visual=trimesh.visual.ColorVisuals(mesh=result)
    result.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
    data=result.export(file_type='glb')
    if len(data)>MAX_MESH_BYTES:raise ValueError('Reference candidate exceeds native byte budget')
    quality=reconstruction_quality(data)
    if not quality['watertight'] or quality['volume_mm3'] is None:
        raise ValueError('Reference candidate failed native reload')
    return {'available':True,'estimated':True,'geometry_only':True,'native_import':True,
            'glb':base64.b64encode(data).decode(),'artifact_sha256':hashlib.sha256(data).hexdigest(),
            'quality':quality,'reconstruction':receipt}


def optional_candidate(options,report,masks,projections,confirmed_absent):
    # An unqualified reference must not abort a valid measured reconstruction.
    try:return candidate(options,report,masks,projections,confirmed_absent)
    except (ValueError,TypeError,KeyError,np.linalg.LinAlgError) as exc:
        return {'available':False,'reconstruction':{'accepted':False,
                 'reason':str(exc),'observed_reconstruction_replaced':False}}
