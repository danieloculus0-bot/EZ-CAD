"""Real upstream inference acceptance. No substitute geometry or mocked weights."""
import argparse,base64,hashlib,json,os,time,sys
from pathlib import Path
import trimesh
import numpy as np
from PIL import Image
from ezcad.generation import execute, engine_config, probe_device
from ezcad.hybrid import load_body, MAX_MESH_BYTES
from ezcad import single_view_fidelity

def surface_fidelity(candidate, reference, samples=2048):
    """Compare two already aligned CAD meshes, in normalized millimetres.

    Deterministic samples and bounded nearest-sample search approximate surface
    distance; this is not exact point-to-triangle distance or physical accuracy.
    """
    if type(samples) is not int or not 256 <= samples <= 4096:
        raise ValueError('Sample count must be 256–4096')
    def points(mesh, seed):
        if not len(mesh.faces) or not np.isfinite(mesh.vertices).all() or not np.isfinite(mesh.area) or mesh.area<=0:
            raise ValueError('Benchmark requires finite, nonempty surfaces')
        p,_=trimesh.sample.sample_surface(mesh,samples,seed=seed)
        return p
    a,b=points(candidate,17),points(reference,29)
    def directed(src,dst):
        d=np.concatenate([np.sqrt(np.min(np.sum((block[:,None,:]-dst[None,:,:])**2,axis=2),axis=1)) for block in np.array_split(src,(len(src)+127)//128)])
        return {'mean_mm':float(d.mean()),'p95_mm':float(np.percentile(d,95)),'max_mm':float(d.max())}
    ab,ba=directed(a,b),directed(b,a)
    return {'method':'bidirectional_nearest_surface_samples','samples_per_surface':samples,
            'candidate_to_reference':ab,'reference_to_candidate':ba,
            'symmetric_mean_mm':(ab['mean_mm']+ba['mean_mm'])/2,
            'symmetric_p95_mm':max(ab['p95_mm'],ba['p95_mm']),
            'extent_error_mm':(candidate.extents-reference.extents).tolist(),
            'volume_error_mm3':float(candidate.volume-reference.volume) if candidate.is_volume and reference.is_volume else None,
            'alignment':'CAD axes, centered XY, grounded Z, independent longest extent 100 mm; no fitted rotation',
            'physical_scale_verified':False}

def axis_orientation_fidelity(candidate, reference, samples=2048):
    """Separate coarse rigid orientation error from shape error.

    Search the 24 proper signed-axis rotations with bounding-box-center
    translation only. No reflection, deformation, anisotropic scaling or ICP.
    Rank on one deterministic sample set and evaluate on independent samples.
    This is diagnostic reference-assisted alignment, not a predicted pose.
    """
    from itertools import permutations, product
    from scipy.spatial import cKDTree
    if type(samples) is not int or not 256 <= samples <= 4096:
        raise ValueError('Sample count must be 256–4096')
    for mesh in (candidate, reference):
        if not len(mesh.faces) or not np.isfinite(mesh.vertices).all() or not np.isfinite(mesh.area) or mesh.area <= 0:
            raise ValueError('Benchmark requires finite, nonempty surfaces')
    cc, rc = candidate.bounds.mean(axis=0), reference.bounds.mean(axis=0)
    a = trimesh.sample.sample_surface(candidate,samples,seed=41)[0]-cc
    b = trimesh.sample.sample_surface(reference,samples,seed=43)[0]-rc
    tree = cKDTree(b)
    rotations = [np.eye(3)]
    for perm in permutations(range(3)):
        for signs in product((-1,1),repeat=3):
            m = np.eye(3)[list(perm)] * np.array(signs)[:,None]
            if np.linalg.det(m)>0 and not np.array_equal(m,np.eye(3)):
                rotations.append(m)
    assert len(rotations)==24
    scores=[]
    for m in rotations:
        q=a@m.T
        score=(tree.query(q)[0].mean()+cKDTree(q).query(b)[0].mean())/2
        scores.append(float(score))
    winner=int(np.argmin(scores))
    m=rotations[winner]
    transform=np.eye(4)
    transform[:3,:3]=m
    transform[:3,3]=rc-m@cc
    aligned=candidate.copy()
    aligned.apply_transform(transform)
    # The fixed-axis report is retained separately; no fitted dimensions.
    measured=surface_fidelity(aligned,reference,samples)
    measured['alignment']='reference-assisted 24 proper axis rotations; bounding-box center translation only; independent evaluation samples'
    return {'method':'proper_signed_axis_rotation_search','trials':24,
            'rotation_matrix':m.tolist(),'translation_mm':transform[:3,3].tolist(),
            'determinant':float(np.linalg.det(m)),
            'search_mean_mm':scores[winner],'identity_search_mean_mm':scores[0],
            'independent_evaluation':measured,
            'limitations':'No arbitrary-angle pose fitting; reference-assisted diagnostic, not automatic reconstruction accuracy or pose estimation.'}


def orientation_self_test():
    reference=trimesh.creation.box(extents=[100,60,20])
    reference.apply_translation([0,0,10])
    rotated=reference.copy()
    rotated.apply_transform(trimesh.transformations.rotation_matrix(np.pi/2,[1,0,0]))
    rotated.apply_translation([20,30,-7])
    original=rotated.vertices.copy()
    fixed=surface_fidelity(rotated,reference)
    report=axis_orientation_fidelity(rotated,reference)
    assert report['trials']==24 and report['determinant']==1
    fit=report['independent_evaluation']
    assert np.allclose(fit['extent_error_mm'],[0,0,0],atol=1e-8)
    assert fit['symmetric_mean_mm'] < fixed['symmetric_mean_mm']/2
    assert np.array_equal(original,rotated.vertices)
    assert report==axis_orientation_fidelity(rotated,reference)
    altered=trimesh.creation.box(extents=[100,60,10])
    altered_report=axis_orientation_fidelity(altered,reference)
    assert altered_report['independent_evaluation']['volume_error_mm3'] < -59000
    assert max(abs(x) for x in altered_report['independent_evaluation']['extent_error_mm']) >= 9.99
    return {'rotated_box_fixed':fixed,'rotated_box_aligned':report,'wrong_thickness_aligned':altered_report}


def fidelity_self_test():
    reference=trimesh.creation.box(extents=[100,60,40])
    reference.apply_translation([0,0,20])
    changed=trimesh.creation.box(extents=[100,60,20])
    changed.apply_translation([0,0,10])
    same=surface_fidelity(reference,reference)
    different=surface_fidelity(changed,reference)
    assert same==surface_fidelity(reference,reference)
    assert different['symmetric_mean_mm']>same['symmetric_mean_mm']+3
    assert different['extent_error_mm']==[0.0,0.0,-20.0]
    assert abs(different['volume_error_mm3']+120000)<1e-6
    return {'actual_neural_inference':False,'same_geometry':same,'reduced_height_geometry':different}

def fixture_views(path):
    """Named orthographic views from an engineering_fixture.json receipt."""
    if path is None:return []
    if not 0<path.stat().st_size<=65536:raise ValueError('Fixture receipt must be 1 byte to 64 KiB')
    data=json.loads(path.read_text(encoding='utf-8'))
    views=[]
    for key,name in (('input_camera','fixture_input'),('held_out_camera','fixture_held_out')):
        cam=data.get(key)
        if cam is None:continue
        if not isinstance(cam,dict) or cam.get('projection')!='orthographic':raise ValueError('Fixture cameras must be orthographic')
        views.append((name,cam['yaw_deg'],cam['elevation_deg']))
    return views

def reference_metrics(candidate, reference, samples=2048, extra_views=(), orientation=None):
    """Objective reference metrics on fixed CAD axes and, if supplied, after the
    reference-assisted proper-axis rotation reported by axis_orientation_fidelity.

    Exact sample-to-triangle Chamfer, F-score, normal consistency and fixed
    orthographic silhouette IoU. No fitting beyond the reported diagnostic.
    """
    views=tuple(single_view_fidelity.DEFAULT_VIEWS)+tuple(extra_views)
    report={'fixed_axes':single_view_fidelity.compare(candidate,reference,samples,views=views)}
    if orientation is not None:
        transform=np.eye(4)
        transform[:3,:3]=np.asarray(orientation['rotation_matrix'],dtype=float)
        transform[:3,3]=np.asarray(orientation['translation_mm'],dtype=float)
        aligned=candidate.copy()
        aligned.apply_transform(transform)
        report['orientation_aligned']=single_view_fidelity.compare(aligned,reference,samples,views=views)
        report['orientation_aligned']['alignment']='reference-assisted proper signed-axis rotation and bounding-box-centre translation from orientation_diagnostic'
    return report

def topology_metrics(mesh):
    """Measure edge incidence and component area without repairing geometry."""
    counts=np.bincount(mesh.edges_unique_inverse,minlength=len(mesh.edges_unique))
    areas=[float(part.area) for part in mesh.split(only_watertight=False,repair=False)]
    total=float(mesh.area)
    return {'boundary_edges':int(np.count_nonzero(counts==1)),
            'nonmanifold_edges':int(np.count_nonzero(counts>2)),
            'largest_component_area_fraction':max(areas,default=0)/total if total>0 else None,
            'face_connected_components':len(areas)}

def topology_self_test():
    box=trimesh.creation.box()
    closed=topology_metrics(box)
    assert closed['boundary_edges']==0 and closed['nonmanifold_edges']==0
    assert closed['face_connected_components']==1
    opened=box.copy();opened.update_faces(np.arange(len(opened.faces)-1))
    hole=topology_metrics(opened)
    assert hole['boundary_edges']==3 and hole['nonmanifold_edges']==0
    two=trimesh.util.concatenate([box,box.copy().apply_translation([4,0,0])])
    disconnected=topology_metrics(two)
    assert disconnected['face_connected_components']==2
    assert abs(disconnected['largest_component_area_fraction']-.5)<1e-12
    return {'closed_box':closed,'missing_triangle':hole,'two_boxes':disconnected}

def reconstruct(a,cfg,raw,actual_device,resolution,output,foreground_ratio=.85,density_threshold=25):
    output.mkdir(parents=True,exist_ok=False)
    start=time.monotonic()
    result=execute({'operation':'photo_mesh','source':base64.b64encode(raw).decode(),'allow_estimate':True,'device':actual_device,'resolution':resolution,'foreground_ratio':foreground_ratio,'density_threshold':density_threshold,'geometry_only':not getattr(a,'color',False)})
    data=base64.b64decode(result['glb'],validate=True)
    output.mkdir(parents=True,exist_ok=True);path=output/'reconstructed.glb';path.write_bytes(data)
    scene=trimesh.load_scene(path,process=False)
    parts=scene.dump()
    if not len(parts) or any(not isinstance(m,trimesh.Trimesh) for m in parts):raise ValueError('Invalid mesh output')
    mesh=trimesh.util.concatenate(parts)
    mesh.merge_vertices()
    if len(mesh.faces)<100 or not np.isfinite(mesh.vertices).all() or min(mesh.extents)<=1e-6:raise ValueError('No meaningful 3D mesh')
    assert result['source_sha256']==hashlib.sha256(raw).hexdigest()
    assert result['artifact_sha256']==hashlib.sha256(data).hexdigest()
    receipt={'actual_neural_inference':True,'source_revision':cfg['source_revision'],'checkpoint_sha256':cfg['checkpoint_sha256'],'source_sha256':result['source_sha256'],'output_sha256':result['artifact_sha256'],'vertices':len(mesh.vertices),'triangles':len(mesh.faces),'bounds':mesh.extents.tolist(),'watertight':bool(mesh.is_watertight),'vertex_color':mesh.visual.kind=='vertex','elapsed_seconds':round(time.monotonic()-start,2),'device':actual_device,'resolution':resolution,'estimated_geometry':True,'fits_native_mesh_limits':len(data)<=8_000_000 and len(mesh.faces)<=250_000,'positive_volume':bool(mesh.is_volume),'connected_components':len(mesh.split(only_watertight=False))}
    receipt['geometry_only_requested']=not getattr(a,'color',False)
    receipt['native_quality']=result['quality']
    receipt['input_preparation']=result.get('input_preparation')
    receipt['foreground_ratio']=foreground_ratio
    receipt['density_threshold']=density_threshold
    receipt['extraction']=result['input_preparation']['extraction']
    candidate,_=load_body({'format':'glb','source':result['glb'],'size_mm':100,'source_sha256':result['artifact_sha256']})
    receipt['topology']=topology_metrics(candidate)
    # Raw engine axes are meaningful here: identify open edges on extreme planes.
    edges=mesh.edges_unique[np.bincount(mesh.edges_unique_inverse,minlength=len(mesh.edges_unique))==1]
    points=mesh.vertices[edges] if len(edges) else np.empty((0,2,3))
    tolerance=max(mesh.extents)*1e-5
    receipt['boundary_extreme_planes']={axis+side:int(np.count_nonzero(np.all(np.abs(points[:,:,i]-mesh.bounds[j,i])<=tolerance,axis=1))) for i,axis in enumerate('xyz') for j,side in enumerate(('min','max'))}
    if a.reference:
        if a.reference.suffix.lower() not in ('.stl','.glb') or not 0<a.reference.stat().st_size<=MAX_MESH_BYTES:
            raise ValueError('Reference must be an STL or self-contained GLB within native mesh limits')
        reference_raw=a.reference.read_bytes()
        reference,reference_hash=load_body({'format':a.reference.suffix.lower()[1:],'source':base64.b64encode(reference_raw).decode(),'size_mm':100})
        candidate,candidate_hash=load_body({'format':'glb','source':result['glb'],'size_mm':100,'source_sha256':result['artifact_sha256']})
        receipt['fidelity']=surface_fidelity(candidate,reference,a.samples)
        receipt['fidelity']['reference_sha256']=reference_hash
        receipt['fidelity']['candidate_sha256']=candidate_hash
        receipt['fidelity']['reference_sampling_baseline_mm']=surface_fidelity(reference,reference,a.samples)['symmetric_mean_mm']
        receipt['orientation_diagnostic']=axis_orientation_fidelity(candidate,reference,a.samples)
        receipt['reference_metrics']=reference_metrics(candidate,reference,a.samples,fixture_views(a.fixture),receipt['orientation_diagnostic'])
    else:
        receipt['fidelity']=None
        receipt['fidelity_limitation']='No matched ground truth supplied; topology is not reconstruction accuracy.'
    (output/'receipt.json').write_text(json.dumps(receipt,indent=2,allow_nan=False));print(json.dumps(receipt,indent=2,allow_nan=False))
    # Export real inferred geometry, not a substitute mesh. STL is geometry-only.
    mesh.export(output/'reconstructed.stl')
    return receipt

def main():
    if sys.argv[1:]==['--self-test']:
        result=fidelity_self_test()
        result['orientation']=orientation_self_test()
        result['topology']=topology_self_test()
        from ezcad.triposr_extract import grid_self_test
        result['grid']=grid_self_test()
        from ezcad.refine_surface import refinement_self_test
        result['subvoxel_refinement']=refinement_self_test()
        from ezcad.triposr_extract import boundary_statistics,validate_threshold
        assert boundary_statistics([0.,20.,25.,40.],25)=={'samples':4,'at_or_above_threshold':2,'fraction':.5,'max_density':40.}
        assert boundary_statistics([0.,20.,25.,40.],35)['at_or_above_threshold']==1
        for bad in (True,0,61,float('nan'),float('inf')):
            try:validate_threshold(bad)
            except ValueError:pass
            else:raise AssertionError('Invalid extraction threshold accepted')
        result['boundary_statistics_self_test']='passed'
        result['single_view_fidelity']=single_view_fidelity.self_test()
        print(json.dumps(result,indent=2));return
    p=argparse.ArgumentParser()
    p.add_argument('--engine',type=Path,required=True)
    p.add_argument('--image',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--device',default='cpu')
    p.add_argument('--color',action='store_true',help='Explicitly benchmark color sampling; default matches geometry-only CAD generation')
    p.add_argument('--reference',type=Path,help='Optional matched ground-truth STL/GLB, already aligned in CAD orientation')
    p.add_argument('--samples',type=int,default=2048)
    p.add_argument('--fixture',type=Path,help='Optional engineering_fixture.json; adds its input and held-out orthographic views to silhouette metrics')
    p.add_argument('--resolutions',type=int,nargs='+',choices=[128,192,256,384],default=[128,192,256])
    p.add_argument('--threshold-trials',type=float,nargs='*',default=[15,35],help='Additional 128-resolution isovalue trials; baseline 25 is unchanged')
    p.add_argument('--framing-trials',type=float,nargs='*',default=[.70,.60],help='Additional 128-resolution trials with reduced foreground occupancy')
    a=p.parse_args()
    if len(a.framing_trials)!=len(set(a.framing_trials)) or any(not .55<=v<.85 for v in a.framing_trials):p.error('Use unique framing trials from .55 to below .85')
    if len(a.resolutions)!=len(set(a.resolutions)):p.error('Choose each resolution only once')
    from ezcad.triposr_extract import validate_threshold
    if len(a.threshold_trials)!=len(set(a.threshold_trials)) or 25 in a.threshold_trials:p.error('Choose unique nonbaseline thresholds')
    for threshold in a.threshold_trials:validate_threshold(threshold)
    cfg=json.loads(a.engine.read_text())
    for key in ('root','python','weights'):os.environ['EZCAD_TRIPOSR_'+key.upper()]=cfg[key]
    raw=a.image.read_bytes()
    with (Path(cfg['weights'])/'model.ckpt').open('rb') as f:actual_sha=hashlib.file_digest(f,'sha256').hexdigest()
    if actual_sha!=cfg['checkpoint_sha256']:raise ValueError('Checkpoint digest mismatch')
    actual_device=probe_device(engine_config(),a.device)
    a.output.mkdir(parents=True,exist_ok=True)
    if (a.output/'comparison.json').exists() or any((a.output/str(r)).exists() for r in a.resolutions):
        raise ValueError('Choose an unused benchmark output directory')
    results=[]
    for resolution in a.resolutions:
        try:
            receipt=reconstruct(a,cfg,raw,actual_device,resolution,a.output/str(resolution))
            results.append({'resolution':resolution,'receipt':receipt,'closed_volume_gate':receipt['positive_volume'] and receipt['native_quality']['volume_mm3'] is not None and receipt['fits_native_mesh_limits']})
        except Exception as exc:
            # Preserve successful earlier outputs and report failure without logging source contents.
            results.append({'resolution':resolution,'closed_volume_gate':False,'error_type':type(exc).__name__,'error':str(exc) if isinstance(exc,ValueError) else 'Reconstruction or measurement failed'})
        summary={'results':results,'all_requested_passed':len(results)==len(a.resolutions) and all(r['closed_volume_gate'] for r in results),'fidelity_limitation':'Higher resolution and topology alone do not prove reconstruction accuracy.'}
        (a.output/'comparison.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
    framing=[]
    for ratio in a.framing_trials:
        try:
            receipt=reconstruct(a,cfg,raw,actual_device,128,a.output/('framing-'+str(round(ratio*100))),foreground_ratio=ratio)
            framing.append({'foreground_ratio':ratio,'receipt':receipt,'closed_volume_gate':receipt['positive_volume'] and receipt['native_quality']['volume_mm3'] is not None and receipt['fits_native_mesh_limits']})
        except Exception as exc:
            framing.append({'foreground_ratio':ratio,'closed_volume_gate':False,'error_type':type(exc).__name__,'error':str(exc) if isinstance(exc,ValueError) else 'Reconstruction or measurement failed'})
        summary['framing_trials']=framing
        (a.output/'comparison.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
    trials=[]
    for threshold in a.threshold_trials:
        try:
            receipt=reconstruct(a,cfg,raw,actual_device,128,a.output/('threshold-'+str(threshold)),density_threshold=threshold)
            trials.append({'density_threshold':threshold,'receipt':receipt,'closed_volume_gate':receipt['positive_volume'] and receipt['native_quality']['volume_mm3'] is not None and receipt['fits_native_mesh_limits']})
        except Exception as exc:
            trials.append({'density_threshold':threshold,'closed_volume_gate':False,'error_type':type(exc).__name__})
        summary['threshold_trials']=trials
        (a.output/'comparison.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
    print(json.dumps(summary,indent=2,allow_nan=False))
    if not summary['all_requested_passed']:raise SystemExit('One or more resolutions failed the existing closed-volume acceptance gate')
if __name__=='__main__':main()
