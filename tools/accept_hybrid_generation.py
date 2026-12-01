"""Real neural mesh + exact parametric mounting plate acceptance.

This is a test fixture, not an assertion of recovered scale or automatic
semantic orientation. Original and separate colored mesh are preserved.
"""
import argparse
import base64
import copy
import hashlib
import json
import math
from pathlib import Path
import numpy as np
import trimesh
from ezcad.hybrid import load_body, evaluate, export, native
from ezcad.kernel import rebuild


def sha(data):
    return hashlib.sha256(data).hexdigest()


def mounting_document(raw):
    body={'id':'chair','name':'Generated chair','type':'mesh_body','format':'glb',
          'source':base64.b64encode(raw).decode(),'source_sha256':sha(raw),
          'size_mm':100,'rx':-90,'mesh_operation':'separate'}
    mesh,_=load_body(body)
    if not mesh.is_volume or len(mesh.split(only_watertight=False,repair=False))!=1:
        raise ValueError('Acceptance fixture requires one closed generated mesh')
    # Explicitly selected orientation of the upstream chair fixture.
    if mesh.extents[2]<max(mesh.extents[:2]):raise ValueError('Unexpected chair orientation')
    width,depth=map(float,mesh.extents[:2]+20)
    thickness=6.
    overlap=3.
    top=overlap
    features=[body,{'id':'plate_profile','type':'sketch','kind':'rectangle','x':0,'y':0,
                    'w':width,'h':depth,'plane':'XY','offset':top-thickness},
                   {'id':'plate','type':'extrude','sketch':'plate_profile','distance':thickness}]
    for i,(sx,sy) in enumerate(((-1,-1),(-1,1),(1,-1),(1,1)),1):
        features.append({'id':'mount_'+str(i),'type':'hole','x':sx*(width/2-5),
                         'y':sy*(depth/2-5),'offset':top,'diameter':4,
                         'depth':thickness,'hole_kind':'plain'})
    return {'version':1,'features':features},width,depth,thickness


def accept(directory):
    original=(directory/'reconstructed.glb').read_bytes()
    raw=(directory/'repaired.glb').read_bytes()
    rr=json.loads((directory/'repair-receipt.json').read_text())
    ir=json.loads((directory/'receipt.json').read_text())
    if (ir.get('actual_neural_inference') is not True or ir.get('output_sha256')!=sha(original) or
        ir.get('resolution')!=256 or rr.get('passed') is not True or
        rr.get('source_sha256')!=sha(original) or rr.get('output_sha256')!=sha(raw)):
        raise ValueError('Real 256-resolution inference and repair provenance required')
    doc,w,d,t=mounting_document(raw)
    exact=rebuild(native(doc))
    expected=t*(w*d-4*math.pi*2**2)
    if not exact.isValid() or len(exact.Solids())!=1 or not math.isclose(exact.Volume(),expected,rel_tol=1e-8):
        raise ValueError('Native mounting plate analytic volume check failed')
    # Keep native source independent, with exact STEP available for machining.
    from cadquery import exporters
    exporters.export(exact,str(directory/'mounting-plate.step'))
    (directory/'hybrid-document.json').write_text(json.dumps(doc,indent=2))
    export(doc,directory/'chair-and-plate.glb','GLB')
    scene=trimesh.load_scene(directory/'chair-and-plate.glb',process=False)
    if len(scene.geometry)!=2 or not any(m.visual.kind=='vertex' for m in scene.geometry.values()):
        raise ValueError('Separate export lost geometry or original vertex colors')
    doc['features'][0]['mesh_operation']='union'
    mesh,plate,joined,digest,engine=evaluate(doc)
    if engine!='manifold3d' or digest!=sha(raw) or joined is None:
        raise ValueError('Real high-resolution mesh union requires Manifold3D')
    if not joined.is_volume or len(joined.split(only_watertight=False,repair=False))!=1:
        raise ValueError('Union must produce one closed connected body')
    if not max(mesh.volume,plate.volume)<joined.volume<mesh.volume+plate.volume:
        raise ValueError('Union volume does not demonstrate an overlapping join')
    export(doc,directory/'chair-mounted.stl','STL')
    reopened=trimesh.load_mesh(directory/'chair-mounted.stl',process=True)
    if (not reopened.is_volume or len(reopened.split(only_watertight=False,repair=False))!=1 or
        not math.isclose(reopened.volume,joined.volume,rel_tol=1e-5) or
        not np.allclose(reopened.extents,joined.extents,rtol=1e-6,atol=1e-4)):
        raise ValueError('Fused STL round-trip failed')
    # Regenerate after a real native parameter edit, leaving source mesh untouched.
    edit=copy.deepcopy(doc)
    edit['features'][1]['w']+=4
    for f in edit['features'][3:]:
        f['x']+=math.copysign(2,f['x'])
    edited_exact=rebuild(native(edit))
    if not math.isclose(edited_exact.Volume()-exact.Volume(),4*d*t,rel_tol=1e-8):
        raise ValueError('Parametric plate edit failed exact volume check')
    _,_,edited,edited_digest,_=evaluate(edit)
    if (edited_digest!=digest or not edited.is_volume or
        len(edited.split(only_watertight=False,repair=False))!=1 or
        not math.isclose(edited.extents[0]-joined.extents[0],4,abs_tol=1e-4)):
        raise ValueError('Parametric edit did not regenerate the hybrid body')
    if (directory/'repaired.glb').read_bytes()!=raw or (directory/'reconstructed.glb').read_bytes()!=original:
        raise ValueError('Hybrid acceptance modified source artifacts')
    result={'passed':True,'engine':engine,'original_inference_sha256':sha(original),
            'repaired_source_sha256':sha(raw),'source_triangles':len(mesh.faces),
            'plate_dimensions_mm':[w,d,t],'mounting_holes':4,'hole_diameter_mm':4,
            'native_plate_exact_volume_mm3':exact.Volume(),'native_plate_edit_mm':4,
            'combined_volume_mm3':float(joined.volume),'combined_triangles':len(joined.faces),
            'stl_sha256':sha((directory/'chair-mounted.stl').read_bytes()),
            'single_connected_closed_body':True,'native_feature_edit_verified':True,
            'separate_glb_preserves_colors':True,'combined_stl_geometry_only':True,
            'fixture_orientation_explicit':True,'scale_recovered':False,
            'self_intersection_independently_checked':False}
    (directory/'hybrid-acceptance-receipt.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--directory',type=Path,required=True)
    accept(p.parse_args().directory)
