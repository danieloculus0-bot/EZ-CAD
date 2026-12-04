"""Installed Windows acceptance: real public portrait inference and synthetic 3D roundtrip."""
import base64
import hashlib
import io
import json
from pathlib import Path
import tempfile
import urllib.request
import numpy as np
from PIL import Image,ImageOps
import trimesh
from ezcad.human_runtime import runtime_status,foreground_session,foreground_mask
from ezcad.face_observations import detect
from ezcad.kernel import preview,export_model
from tools.synthetic_head import run_pipeline

state=runtime_status()
assert state['landmarks_ready'] and state['foreground_ready'] and state['anatomical_reference_ready'] and state['body_landmarks_ready'],state
from ezcad.makehuman_reference import load as load_reference
reference,reference_anchors,provenance=load_reference()
assert reference.is_volume and reference.body_count==1
assert len(reference.vertices)==13380 and len(reference.faces)==26756
assert len(reference_anchors)==12
print(json.dumps({'reference_asset_verified':True,'reference_provenance':provenance,
                  'reference_landmarks':len(reference_anchors),'reference_photographic_fit_verified':False}))
with urllib.request.urlopen('https://storage.googleapis.com/mediapipe-assets/portrait.jpg',timeout=30) as f:
    raw=f.read(10_000_001)
assert 0<len(raw)<=10_000_000
with Image.open(io.BytesIO(raw)) as im:
    image=ImageOps.exif_transpose(im).convert('RGB')
    image.thumbnail((1024,1024))
out=io.BytesIO();image.save(out,format='PNG')
ob=detect({'allow_estimate':True,'images':[base64.b64encode(out.getvalue()).decode()]})['views'][0]
assert ob['detected_faces']==1 and len(ob['candidates'])>=400,ob['status']
mask=foreground_mask(foreground_session(),image)
assert mask.shape==(image.height,image.width) and .01<float(mask.mean())<.99
# Independent 3D geometry reference, estimated camera pipeline without mocks.
result,report,*_=run_pipeline(64)
assert result['quality']['watertight'] and report['surface']['chamfer_mean_mm']<2.5
body={'id':'human','type':'mesh_body','name':'Synthetic human fixture','source':result['glb'],
      'format':'glb','source_sha256':result['artifact_sha256'],'size_mm':100,
      'tx':0,'ty':0,'tz':0,'rx':0,'ry':0,'rz':0,'mesh_operation':'separate'}
doc={'version':1,'units':'in','features':[body]}
before=preview(doc)
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/'part.ezcad'
    path.write_text(json.dumps(doc),encoding='utf-8')
    reopened=json.loads(path.read_text(encoding='utf-8'))
    reopened['features'][0]['size_mm']=127
    after=preview(reopened)
    assert before['hybrid']['source_sha256']==after['hybrid']['source_sha256']==result['artifact_sha256']
    stl=Path(tmp)/'human.stl'
    export_model(reopened,str(stl),'STL')
    mesh=trimesh.load_mesh(stl)
    assert mesh.is_volume and abs(float(max(mesh.extents))-127)<.01
print(json.dumps({'real_landmark_inference':True,'landmark_count':len(ob['candidates']),
                  'real_foreground_inference':True,'foreground_fraction':float(mask.mean()),
                  'public_fixture_sha256':hashlib.sha256(raw).hexdigest(),
                  'synthetic_3d_pipeline':True,'synthetic_chamfer_mm':report['surface']['chamfer_mean_mm'],
                  'native_roundtrip':True,'edited_export_extent_mm':127,'real_photo_3d_fidelity_verified':False}))
