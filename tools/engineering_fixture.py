"""Synthetic matched engineering benchmark; no private images or model weights."""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import trimesh
from PIL import Image


def fixture_mesh():
    # A through-bored stepped flange: CAD Z up, dimensions in mm.
    profile = [[12, 0], [40, 0], [40, 8], [25, 8], [25, 30], [12, 30], [12, 0]]
    mesh = trimesh.creation.revolve(profile, sections=96)
    if not mesh.is_volume:
        raise ValueError('Fixture did not form a closed positive volume')
    return mesh


def render_fixture(mesh, yaw=35, elevation=32, size=512):
    """Deterministic orthographic z-buffer rendering with a transparent background."""
    az, el = np.radians([yaw, elevation])
    forward = np.array([np.cos(el)*np.cos(az), np.cos(el)*np.sin(az), np.sin(el)])
    right = np.array([-np.sin(az), np.cos(az), 0.])
    up = np.cross(forward, right)
    xyz = mesh.vertices @ np.array([right, up, forward]).T
    lo, hi = xyz.min(axis=0), xyz.max(axis=0)
    scale = size*.78/max(hi[:2]-lo[:2])
    uv = (xyz[:, :2]-(lo[:2]+hi[:2])/2)*scale
    uv[:, 0] += size/2
    uv[:, 1] = size/2-uv[:, 1]
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    depth = np.full((size, size), -np.inf)
    light = np.array([.3, -.4, .85]); light /= np.linalg.norm(light)
    for face, normal in zip(mesh.faces, mesh.face_normals):
        a,b,c = uv[face]
        x0,y0 = np.maximum(0, np.floor(np.min([a,b,c],axis=0)).astype(int))
        x1,y1 = np.minimum(size-1, np.ceil(np.max([a,b,c],axis=0)).astype(int))
        den = (b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
        if abs(den)<1e-12: continue
        yy,xx = np.mgrid[y0:y1+1,x0:x1+1]
        u = ((b[1]-c[1])*(xx+.5-c[0])+(c[0]-b[0])*(yy+.5-c[1]))/den
        v = ((c[1]-a[1])*(xx+.5-c[0])+(a[0]-c[0])*(yy+.5-c[1]))/den
        t = 1-u-v
        z = u*xyz[face[0],2]+v*xyz[face[1],2]+t*xyz[face[2],2]
        d = depth[y0:y1+1,x0:x1+1]
        mask = (u>=-1e-9)&(v>=-1e-9)&(t>=-1e-9)&(z>d)
        d[mask] = z[mask]
        tone = .42+.58*max(0., float(normal@light))
        rgba[y0:y1+1,x0:x1+1][mask] = [int(174*tone),int(190*tone),int(205*tone),255]
    buffer = io.BytesIO(); Image.fromarray(rgba).save(buffer,format='PNG')
    return buffer.getvalue()


def generate(output):
    mesh = fixture_mesh()
    image = render_fixture(mesh)
    second = render_fixture(mesh, yaw=125, elevation=20)
    stl = mesh.export(file_type='stl')
    analytic = math.pi*((40**2-12**2)*8+(25**2-12**2)*22)
    assert abs(mesh.volume-analytic)/analytic < .001
    assert np.allclose(mesh.extents,[80,80,30])
    assert image == render_fixture(mesh) and image != second
    with Image.open(io.BytesIO(image)) as im:
        assert im.mode=='RGBA' and im.getchannel('A').getextrema()==(0,255)
    loaded = trimesh.load_mesh(io.BytesIO(stl),file_type='stl',process=True)
    assert loaded.is_volume and abs(loaded.volume-mesh.volume)/mesh.volume < 1e-6
    output.mkdir(parents=True,exist_ok=False)
    assets = {'input.png':image,'held-out.png':second,'reference.stl':stl}
    for name,data in assets.items(): (output/name).write_bytes(data)
    receipt = {'synthetic_fixture':True,'actual_neural_inference':False,'units':'mm',
        'dimensions_mm':{'flange_diameter':80,'neck_diameter':50,'bore_diameter':24,'flange_thickness':8,'overall_height':30},
        'analytic_volume_mm3':analytic,'reference_volume_mm3':float(mesh.volume),'reference_triangles':len(mesh.faces),
        'input_camera':{'yaw_deg':35,'elevation_deg':32,'projection':'orthographic'},
        'held_out_camera':{'yaw_deg':125,'elevation_deg':20,'projection':'orthographic'},
        'hashes':{name:hashlib.sha256(data).hexdigest() for name,data in assets.items()},
        'limitations':'Reference is in CAD axes. Inferred orientation is not guaranteed; fixed-axis surface metrics include orientation error. The held-out image is not supplied to inference.'}
    (output/'fixture.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
    return receipt


def main():
    p=argparse.ArgumentParser(); p.add_argument('--output',type=Path,required=True)
    p.add_argument('--engine',type=Path,help='Optional configured real TripoSR engine for matched acceptance')
    p.add_argument('--device',default='cpu',choices=['cpu','auto','cuda:0'])
    a=p.parse_args(); print(json.dumps(generate(a.output),indent=2))
    if a.engine:
        subprocess.run([sys.executable,'-m','tools.accept_triposr','--engine',str(a.engine),
            '--image',str(a.output/'input.png'),'--reference',str(a.output/'reference.stl'),
            '--output',str(a.output/'inference'),'--device',a.device,'--resolutions','128','256',
            '--fixture',str(a.output/'fixture.json'),
            '--framing-trials','--threshold-trials'],check=True)


if __name__=='__main__': main()
