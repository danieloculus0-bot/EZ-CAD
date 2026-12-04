"""Competitive beta qualification gate. Run from an exact checkout.

This checks internal executable acceptance, never claims parity with a
competitor. Missing tests, skipped required tests and timeouts fail closed.
No confidential capture is uploaded or included in receipts.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
# Explicit paths prevent empty glob/discovery from being mistaken for success.
# Lane-only runs use the same tests on the source branch. Full qualification
# requires all groups on one integrated revision.
GROUPS={
 'parametric':{'reference':'FreeCAD','tests':['test_kernel.py','test_modeling.py','test_persistent_prism_references.py','test_end_of_part.py','test_named_sketch_dimensions.py','test_multi_region.py','test_parametric_reliability.py','test_final_constraint_polish.py','test_construction_boolean.py','test_native_split_face.py','test_reinforcement_finishing.py','test_native_surfaces.py']},
 'sketch':{'reference':'SolveSpace','tests':['test_entity_constraints.py','test_final_constraint_polish.py','test_sketch_topology.py','test_curved_regions.py','test_sketch_symmetry.py','test_solid_edge_projection.py','test_project_geometry.py'],'scripts':['sketch_smoke.py','multi_entity_smoke.py']},
 'usability':{'reference':'Inventor','tests':['test_parameter_ui_contract.py','test_request_admission.py'],'scripts':['browser_smoke.py','workshop_smoke.py','ribbon_smoke.py','imperial_smoke.py'],'node':['history_edit_test.cjs']},
 'sheet_metal':{'reference':'Fusion','tests':['test_sheetmetal.py','test_competitive_sheetmetal.py']},
 'assemblies':{'reference':'Inventor','tests':['test_motion.py','test_final_motion_polish.py','test_mechanisms.py','test_assembly_mates.py','test_persistent_mates.py','test_mixed_joint_ik.py','test_planned_clearance.py','test_trajectory_plan.py'],'scripts':['motion_smoke.py','gear_smoke.py']},
 'drawings':{'reference':'Inventor','tests':['test_drawing_dimensions.py','test_drawing_gdt_numeric.py','test_drawing_section.py','test_drawing_detail.py','test_drawing_break.py','test_drawing_snap.py','test_drawing_bom.py','test_drawing_native_export.py'],'scripts':['drawing_editor_smoke.py','drawing_snap_smoke.py']},
 'mesh':{'reference':'OrcaSlicer / Blender','tests':['test_hybrid_conversion.py','test_competitive_reference.py','test_hybrid_cut.py','test_hybrid_connectors.py','test_hybrid_edits.py','test_hybrid_emboss.py','test_hybrid_repair.py','test_hybrid_native_isolation.py','test_threemf.py'],'node':['test_hybrid_multi_body_ui.js','test_hybrid_region_picker.js']},
 'generator':{'reference':'Tripo3D','tests':['test_generation.py','test_final_photo_conditioning.py','test_generation_admission.py','test_generator_acceptance.py','test_generator_insertion.py','test_single_view_fidelity.py','test_view_selection.py','test_adaptive_detail.py','test_joint_camera.py'],'scripts':['generation_smoke.py']},
 'human':{'reference':'Tripo3D','tests':['test_human_generate.py','test_human_fidelity.py','test_face_reference_camera.py','test_body_reference_camera.py','test_body_prior_fit.py','test_joint_dense_correspondence.py','test_anatomical_repair_pipeline.py','test_figure_print_integrity.py','test_figure_thickness_repair.py','test_landmark_review.py','test_real_photo_benchmark.py']},
 'reverse_engineering':{'reference':'Fusion / FreeCAD','tests':['test_mechanical_beta_acceptance.py','test_mechanical_reconstruct.py','test_mechanical_photo_assembly.py','test_mechanical_candidate_native.py','test_mechanical_turned_parametric.py','test_vector_hole_patterns.py','test_final_vector_integrity.py','test_engineering_scale.py']},
 'fair':{'reference':'Commercial FAIR','tests':['test_drawing_inspection.py','test_drawing_native_fair.py','test_final_fair_integrity.py','test_drawing_title_block.py','test_drawing_hole_dimensions.py','test_drawing_dimension_notation.py']}
}
EXTERNAL={'generator':['real_local_inference','matched_competitor_reconstruction'],
          'human':['authorized_real_photo_capture','independent_reference_geometry','matched_competitor_reconstruction'],
          'fair':['approved_fair_runtime','independent_characteristic_reference']}
def sha(root):
    return subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()

def run_case(root,path,kind,timeout):
    start=time.monotonic();p=root/'tests'/path
    if not p.is_file():return {'path':path,'status':'missing','seconds':0}
    if kind=='tests':cmd=[sys.executable,'-m','unittest','discover','-s','tests','-p',path,'-v']
    elif kind=='node':cmd=['node',str(p)]
    else:cmd=[sys.executable,str(p)]
    env=dict(os.environ);env['PYTHONPATH']=str(root)+os.pathsep+env.get('PYTHONPATH','')
    try:
        done=subprocess.run(cmd,cwd=root,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout,errors='replace')
        log=done.stdout;match=re.search(r'Ran (\d+) tests? in ',log)
        skipped=re.search(r'skipped=(\d+)',log)
        status='passed' if done.returncode==0 else 'failed'
        if kind=='tests' and (not match or int(match[1])==0):status='no_tests'
        if skipped and int(skipped[1]):status='skipped'
        if kind!='tests' and re.search(r'(?im)^\s*(?:skip(?:ped)?\b|\[skip\])',log):status='skipped'
        return {'path':path,'status':status,'seconds':round(time.monotonic()-start,3),'exit_code':done.returncode,
                'test_count':int(match[1]) if match else None,'output_sha256':hashlib.sha256(log.encode()).hexdigest(),
                # Tail only on failure; never retain generated models or photo data.
                **({'failure_tail':log[-3000:]} if status!='passed' else {})}
    except subprocess.TimeoutExpired:return {'path':path,'status':'timeout','seconds':round(time.monotonic()-start,3)}
    except OSError as exc:return {'path':path,'status':'runtime_unavailable','reason':str(exc),'seconds':0}

def worktree(root,revision,directory,cache):
    if revision==sha(root):return root
    if not re.fullmatch(r'[0-9a-f]{40}',revision):raise ValueError('Snapshot must be a full commit SHA')
    if revision not in cache:
        p=directory/revision
        if subprocess.run(['git','cat-file','-e',revision+'^{commit}'],cwd=root,capture_output=True).returncode:
            subprocess.run(['git','fetch','--no-tags','origin',revision],cwd=root,check=True)
        subprocess.run(['git','worktree','add','--detach','--quiet',str(p),revision],cwd=root,check=True)
        if sha(p)!=revision:raise ValueError('Snapshot checkout identity mismatch')
        cache[revision]=p
    return cache[revision]


def evaluate(root,names,timeout,snapshots=None):
    revision=sha(root)
    dirty=bool(subprocess.check_output(['git','status','--porcelain','--untracked-files=no'],cwd=root,text=True).strip())
    groups={};cache={}
    if snapshots is not None and (not isinstance(snapshots,dict) or set(snapshots)!=set(GROUPS)):
        raise ValueError('Snapshot manifest must cover all benchmark groups')
    with tempfile.TemporaryDirectory(prefix='ezcad-benchmark-') as tmp:
        try:
            for name in names:
                config=GROUPS[name];cases=[]
                source=snapshots[name] if snapshots is not None else None
                if source is not None and (not isinstance(source,dict) or set(source)!={'default','overrides'}):
                    raise ValueError('Invalid snapshot group: '+name)
                for kind in ('tests','scripts','node'):
                    for path in config.get(kind,[]):
                        refs=source['overrides'].get(path,source['default']) if source else 'self'
                        if not isinstance(refs,list):refs=[refs]
                        if not refs:raise ValueError('Empty snapshot list: '+path)
                        for ref in refs:
                            requested=revision if ref=='self' else ref
                            target=worktree(root,requested,Path(tmp),cache)
                            case=run_case(target,path,kind,timeout);case['revision']=sha(target)
                            if subprocess.check_output(['git','status','--porcelain','--untracked-files=no'],cwd=target,text=True).strip():
                                case['status']='tracked_tree_changed'
                            cases.append(case)
                groups[name]={'competitor':config['reference'],'internal_passed':bool(cases) and all(c['status']=='passed' for c in cases),
                              'cases':cases,'external_evidence_required':EXTERNAL.get(name,[]),
                              'competitor_parity_verified':False}
        finally:
            for path in cache.values():
                subprocess.run(['git','worktree','remove','--force',str(path)],cwd=root,check=True)
    return {'schema':1,'revision':revision,'tracked_worktree_dirty':dirty,'groups':groups,
            'qualification_scope':'source_snapshots' if snapshots is not None else 'single_revision',
            'all_source_checks_passed':len(names)==len(GROUPS) and not dirty and all(g['internal_passed'] for g in groups.values()),
            'all_internal_passed':snapshots is None and len(names)==len(GROUPS) and not dirty and all(g['internal_passed'] for g in groups.values()),
            'competitive_parity_verified':False,'cam_fea_in_scope':False,
            'limitations':'Executable internal checks only. Separate source snapshots are not an integrated release. Actual identical-task competitor measurements, real local inference and independent real-human geometry must be qualified separately.'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--lane',choices=sorted(GROUPS),action='append');p.add_argument('--timeout',type=int,default=240)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--snapshot-manifest',type=Path)
    a=p.parse_args()
    if not 1<=a.timeout<=1800:p.error('timeout must be 1–1800 seconds')
    names=list(dict.fromkeys(a.lane or GROUPS));snapshots=json.loads(a.snapshot_manifest.read_text(encoding='utf-8')) if a.snapshot_manifest else None
    r=evaluate(a.root.resolve(),names,a.timeout,snapshots)
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2),encoding='utf-8')
    print(json.dumps({k:{'passed':v['internal_passed'],'failed':[c['path'] for c in v['cases'] if c['status']!='passed']} for k,v in r['groups'].items()},indent=2))
    return 0 if not r['tracked_worktree_dirty'] and all(g['internal_passed'] for g in r['groups'].values()) else 1
if __name__=='__main__':raise SystemExit(main())
