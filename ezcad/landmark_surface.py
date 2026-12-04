"""Local landmark-constrained deformation of an existing subject-specific mesh."""
import numpy as np
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree


def refine(mesh, anchors, radius_mm, max_shift_mm, snap_mm):
    for x in (radius_mm,max_shift_mm,snap_mm):
        if type(x) not in (int,float) or not np.isfinite(x) or not 0<x<=1000:
            raise ValueError('Invalid deformation distance')
    if max_shift_mm>radius_mm/2 or snap_mm>radius_mm/2:
        raise ValueError('Shift and snap limits must not exceed half the support radius')
    if not mesh.is_volume or not 4<=len(mesh.faces)<=250000 or len(mesh.vertices)>250000:
        raise ValueError('Require bounded closed positive-volume prior')
    v=np.asarray(mesh.vertices,dtype=float).copy();f=np.asarray(mesh.faces,dtype=np.int64)
    if not np.isfinite(v).all():raise ValueError('Nonfinite prior geometry')
    if not isinstance(anchors,list) or not 3<=len(anchors)<=64:raise ValueError('Require 3–64 corresponding landmarks')
    src=[];target=[];labels=[]
    for a in anchors:
        if not isinstance(a,dict) or not isinstance(a.get('label'),str) or not 1<=len(a['label'])<=64:raise ValueError('Invalid landmark label')
        labels.append(a['label']);src.append(a.get('source_mm'));target.append(a.get('target_mm'))
    src=np.asarray(src,dtype=float);target=np.asarray(target,dtype=float)
    if len(set(labels))!=len(labels) or src.shape!=(len(labels),3) or target.shape!=src.shape or not np.isfinite(src).all() or not np.isfinite(target).all():raise ValueError('Invalid landmark coordinates')
    snap,ids=cKDTree(v).query(src)
    if np.any(snap>snap_mm) or len(set(ids))!=len(ids):raise ValueError('Landmarks must match distinct nearby prior vertices')
    wanted=target-v[ids];before=np.linalg.norm(wanted,axis=1)
    if np.any(before>max_shift_mm):raise ValueError('Landmark correction exceeds maximum shift')
    edges=mesh.edges_unique;length=np.linalg.norm(v[edges[:,0]]-v[edges[:,1]],axis=1)
    if np.any(length<=0):raise ValueError('Degenerate prior edge')
    graph=coo_matrix((np.r_[length,length],(np.r_[edges[:,0],edges[:,1]],np.r_[edges[:,1],edges[:,0]])),shape=(len(v),len(v))).tocsr()
    # Compact support along the connected surface, not through nearby lips or shells.
    displacement=np.zeros_like(v);weights=np.zeros(len(v));covered=np.zeros(len(v),bool)
    for idx,delta in zip(ids,wanted):
        distance=dijkstra(graph,directed=False,indices=int(idx),limit=radius_mm)
        q=np.minimum(distance/radius_mm,1.);w=(1-q)**4*(4*q+1)
        displacement+=w[:,None]*delta;weights+=w;covered|=w>0
    displacement/=np.maximum(1.,weights)[:,None]
    displacement[ids]=wanted
    def normals(x):
        a,b,c=np.moveaxis(x[f],1,0);return np.cross(b-a,c-a)
    n=normals(v);n2=np.einsum('ij,ij->i',n,n)
    if np.any(n2<=1e-24):raise ValueError('Degenerate prior triangles')
    output=mesh.copy();factor=0.;after=before.copy()
    for step in (1.,.5,.25,.125,.0625):
        candidate=v+step*displacement
        dot=np.einsum('ij,ij->i',normals(candidate),n)
        if np.any(dot<.15*n2):continue
        error=np.linalg.norm(candidate[ids]-target,axis=1)
        if np.any(error>before+1e-9) or error.mean()>=before.mean()-1e-9:continue
        trial=trimesh.Trimesh(vertices=candidate,faces=f,process=False)
        if not trial.is_volume or not .75<=trial.volume/mesh.volume<=1.25:continue
        output=trial;factor=step;after=error;break
    moved=np.linalg.norm(output.vertices-v,axis=1)
    return output,{'method':'compact_geodesic_landmark_deformation','accepted_step':factor,'landmarks':len(ids),
        'mean_error_before_mm':float(before.mean()),'mean_error_after_mm':float(after.mean()),
        'max_error_before_mm':float(before.max()),'max_error_after_mm':float(after.max()),
        'max_displacement_mm':float(moved.max()),'moved_vertices':int(np.count_nonzero(moved>1e-9)),
        'support_vertices':int(covered.sum()),'faces_unchanged':True,'physical_accuracy_verified':False,
        'limitations':'Explicit matched landmarks on a prealigned prior; no hidden detail synthesis or self-intersection certification.'}


def execute(req):
    import base64,hashlib
    from .hybrid import load_body,MAX_MESH_BYTES
    from .human_geometry import triangulate
    from .generation import reconstruction_quality
    if req.get('allow_estimate') is not True:raise ValueError('Confirm estimated geometry')
    prior=req.get('prior')
    if not isinstance(prior,dict) or any(k not in prior for k in ('source','format','size_mm','tx','ty','tz','rx','ry','rz')):
        raise ValueError('Explicit prior scale and placement required')
    if any(type(prior[k]) not in (int,float) or not np.isfinite(prior[k]) for k in ('size_mm','tx','ty','tz','rx','ry','rz')):
        raise ValueError('Invalid prior placement')
    expression=None
    if req.get('operation')=='human_expression_refine':
        from .expression_geometry import execute as separate
        expression=separate(req)
        points=expression
    else:
        points=triangulate(req.get('cameras'),req.get('observations'),req.get('max_error_px',2.))
    source=req.get('source_landmarks')
    if not isinstance(source,dict) or not 3<=len(source)<=64 or not set(source)<=set(points['landmarks']):
        raise ValueError('Supply 3–64 prior landmarks with consistent triangulated correspondences')
    if expression is not None:
        # The existing prior must be explicitly prealigned to the first reviewed
        # neutral capture. Stable points protect anatomy from nearby deformation.
        if req.get('prior_reference_capture')!=expression['neutral_reference'] or type(req.get('prior_reference_capture')) is not int:
            raise ValueError('Prior must be aligned to the reviewed neutral reference capture')
        if not set(req['stable_labels'])<=set(source):
            raise ValueError('Include all stable landmarks as prior deformation anchors')
    anchors=[{'label':label,'source_mm':p,'target_mm':points['landmarks'][label]['xyz_mm']} for label,p in source.items()]
    mesh,digest=load_body(prior)
    result,receipt=refine(mesh,anchors,req.get('radius_mm'),req.get('max_shift_mm'),req.get('snap_mm'))
    export=result.copy();export.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
    data=export.export(file_type='glb')
    if len(data)>MAX_MESH_BYTES:raise ValueError('Refined geometry exceeds native byte budget')
    quality=reconstruction_quality(data)
    if not quality['watertight'] or quality['volume_mm3'] is None:raise ValueError('Refinement failed native round trip')
    receipt.update(prior_source_sha256=digest,actual_neural_inference=False)
    if expression is None:
        receipt['max_observed_rms_px']=max(points['landmarks'][k]['rms_px'] for k in source)
    else:
        receipt.update(expression_method=expression['method'],neutral_reference=expression['neutral_reference'],
                       neutral_indices=expression['neutral_indices'],
                       accepted_captures=sum(c['accepted'] for c in expression['captures']),
                       max_observed_expression_displacement_mm=max(points['landmarks'][k]['max_expression_displacement_mm'] for k in source),
                       expression_variable_anchors=sum(points['landmarks'][k]['expression_variable'] for k in source),
                       excluded_landmark_count=len(expression['excluded']),
                       prior_alignment_user_confirmed=True)
    return {'kind':'human_expression_refine' if expression is not None else 'human_refine','glb':base64.b64encode(data).decode(),'artifact_sha256':hashlib.sha256(data).hexdigest(),
            'estimated':True,'native_import':True,'calibrated_longest_extent_mm':float(max(result.extents)),
            'calibrated_bounds_mm':result.bounds.tolist(),'quality':quality,'reconstruction':receipt}
