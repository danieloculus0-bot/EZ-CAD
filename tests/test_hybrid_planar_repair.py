import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import trimesh
from ezcad.hybrid_planar_repair import fill_planar_loop
from ezcad.hybrid_edits import topology_key
from ezcad.hybrid import load_body, preview, export


def open_cube():
    cube=trimesh.creation.box(extents=[10]*3)
    keep=cube.face_normals[:,2]<.99
    ids=np.unique(cube.faces[~keep]).tolist()
    return trimesh.Trimesh(vertices=cube.vertices,faces=cube.faces[keep],process=False),ids


def open_concave_prism():
    xy=np.array([[0,0],[4,0],[4,2],[2,2],[2,4],[0,4]],float)
    v=np.vstack([np.column_stack([xy,np.zeros(6)]),np.column_stack([xy,np.full(6,3)])])
    cap=[[0,1,3],[1,2,3],[0,3,5],[3,4,5]]
    f=[t[::-1] for t in cap]
    for i in range(6):
        j=(i+1)%6
        f.extend([[i,j,j+6],[i,j+6,i+6]])
    return trimesh.Trimesh(vertices=v,faces=f,process=False)


class PlanarRepair(unittest.TestCase):
    def test_square_and_concave_cap(self):
        mesh,ids=open_cube()
        before=topology_key(mesh)
        out=fill_planar_loop(mesh,ids[::-1])
        self.assertTrue(out.is_volume)
        self.assertEqual(len(out.faces),12)
        self.assertAlmostEqual(out.volume,1000)
        self.assertEqual(topology_key(mesh),before)
        mesh=open_concave_prism()
        out=fill_planar_loop(mesh,[8,6,10,7,11,9])
        self.assertTrue(out.is_volume)
        self.assertEqual(len(out.faces),20)
        self.assertAlmostEqual(out.volume,36)

    def test_invalid_caps(self):
        m=open_concave_prism()
        with self.assertRaises(ValueError):
            fill_planar_loop(m,[6,7,8])
        closed=fill_planar_loop(m,list(range(6,12)))
        with self.assertRaises(ValueError):
            fill_planar_loop(closed,list(range(6,12)))
        m.vertices[6,2]+=1
        with self.assertRaises(ValueError):
            fill_planar_loop(m,list(range(6,12)))

    def test_explicit_save_replay_and_export(self):
        m,_=open_cube()
        raw=m.export(file_type='stl')
        f=dict(id='mesh',type='mesh_body',format='stl',
               source=base64.b64encode(raw).decode(),size_mm=10)
        m,digest=load_body(f)
        ids=np.flatnonzero(m.vertices[:,2]>9).tolist()
        f['mesh_edits']=[dict(type='fill_planar_loop',selection='vertex',indices=ids,
                              topology=topology_key(m))]
        doc=dict(version=1,units='in',features=[f])
        original=copy.deepcopy(doc)
        self.assertTrue(preview(doc)['hybrid']['mesh_watertight'])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'repaired.ezcad'
            path.write_text(json.dumps(doc),encoding='utf-8')
            reopened=json.loads(path.read_text(encoding='utf-8'))
            out,sha=load_body(reopened['features'][0])
            self.assertEqual(sha,digest)
            self.assertAlmostEqual(out.volume,1000)
            export(reopened,Path(tmp)/'repaired.stl','STL')
            self.assertTrue(trimesh.load_mesh(Path(tmp)/'repaired.stl').is_volume)
        self.assertEqual(doc,original)
