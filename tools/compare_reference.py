"""Measure actual reference STEP or mesh geometry, with no automatic alignment.

Local-only: file contents are never transmitted, and only file digests and
numeric metrics enter the receipt. A match is not a broad competitor rating.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import numpy as np


def digest(path):
    with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def step_compare(candidate,reference,tolerance_mm,material_fraction):
    import cadquery as cq
    shapes=[]
    for path in (candidate,reference):
        if Path(path).suffix.lower() not in ('.step','.stp'):raise ValueError('Use STEP for exact solid comparison')
        shape=cq.importers.importStep(str(path)).val()
        if not shape.isValid() or not shape.Solids() or not math.isfinite(shape.Volume()) or shape.Volume()<=0:
            raise ValueError('Reference and candidate must be valid positive-volume B-reps')
        shapes.append(shape)
    a,b=shapes
    def bounds(s):
        bb=s.BoundingBox();return np.array([bb.xmin,bb.ymin,bb.zmin,bb.xmax,bb.ymax,bb.zmax])
    delta=float(np.max(np.abs(bounds(a)-bounds(b))))
    extra=float(a.cut(b).Volume());missing=float(b.cut(a).Volume())
    if not all(math.isfinite(x) and x>=0 for x in (delta,extra,missing)):raise ValueError('Nonfinite Boolean comparison')
    frac=(extra+missing)/b.Volume()
    solids=[len(s.Solids()) for s in shapes]
    return {'method':'exact_occt_symmetric_material_difference','candidate_volume_mm3':float(a.Volume()),
            'reference_volume_mm3':float(b.Volume()),'extra_material_mm3':extra,'missing_material_mm3':missing,
            'symmetric_difference_fraction':frac,'max_bounds_error_mm':delta,'candidate_solids':solids[0],
            'reference_solids':solids[1],'tolerance_mm':tolerance_mm,'max_material_fraction':material_fraction,
            'matches_reference':solids[0]==solids[1] and delta<=tolerance_mm and frac<=material_fraction}


def mesh_compare(candidate,reference,tolerance_mm,min_fscore,samples):
    import trimesh
    from ezcad.human_fidelity import surface_deviation
    meshes=[]
    for path in (candidate,reference):
        if Path(path).suffix.lower() not in ('.stl','.ply','.obj'):raise ValueError('Use explicitly aligned STL, PLY or OBJ in millimetres')
        # OBJ may reference external material files. Load geometry only from
        # an in-memory byte stream with no resolver.
        import io
        raw=Path(path).read_bytes()
        if len(raw)>64_000_000:raise ValueError('Mesh exceeds benchmark byte limit')
        m=trimesh.load(io.BytesIO(raw),file_type=Path(path).suffix[1:].lower(),force='mesh',process=True,allow_remote=False,resolver=None)
        if not m.is_volume or len(m.faces)>250000:raise ValueError('Require closed positive-volume meshes within face budget')
        meshes.append(m)
    report=surface_deviation(*meshes,samples=samples,tolerances_mm=(tolerance_mm,),seed=0)
    f=report['f_scores'][0]['f_score']
    report.update(method='sampled_symmetric_exact_nearest_triangle',sample_count=samples,
                  tolerance_mm=tolerance_mm,minimum_f_score=min_fscore,matches_reference=f>=min_fscore,
                  continuous_hausdorff_verified=False)
    return report


def compare(candidate,reference,kind,tolerance_mm,material_fraction=.001,min_fscore=.95,samples=5000):
    if not math.isfinite(tolerance_mm) or not 0<tolerance_mm<=100:raise ValueError('Explicit positive tolerance in mm required')
    if not math.isfinite(material_fraction) or not 0<=material_fraction<=1:raise ValueError('Invalid material tolerance fraction')
    if not math.isfinite(min_fscore) or not 0<min_fscore<=1 or not 1000<=samples<=50000:raise ValueError('Invalid surface sampling settings')
    a,b=Path(candidate),Path(reference)
    if kind=='step':report=step_compare(a,b,tolerance_mm,material_fraction)
    elif kind=='mesh':report=mesh_compare(a,b,tolerance_mm,min_fscore,samples)
    else:raise ValueError('Choose step or mesh')
    return {'schema':1,'candidate_sha256':digest(a),'reference_sha256':digest(b),
            'coordinate_frame':'as supplied; millimetres; no automatic alignment or rescaling',
            'metrics':report,'competitor_parity_verified':False,
            'reference_provenance_verified':False}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--candidate',required=True,type=Path);p.add_argument('--reference',required=True,type=Path)
    p.add_argument('--kind',choices=['step','mesh'],required=True);p.add_argument('--tolerance-mm',type=float,required=True)
    p.add_argument('--material-fraction',type=float,default=.001);p.add_argument('--min-fscore',type=float,default=.95)
    p.add_argument('--samples',type=int,default=5000);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();r=compare(a.candidate,a.reference,a.kind,a.tolerance_mm,a.material_fraction,a.min_fscore,a.samples)
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps(r,indent=2,allow_nan=False));return 0 if r['metrics']['matches_reference'] else 1
if __name__=='__main__':raise SystemExit(main())
