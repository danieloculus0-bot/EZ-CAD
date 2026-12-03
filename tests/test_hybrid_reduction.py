import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import trimesh
from ezcad.hybrid import load_body, preview, export
from ezcad.hybrid_edits import topology_key, apply_edits, translate_region
from ezcad.hybrid_reduction import reduce_planar


def subdivided_cube():
    cube=trimesh.creation.box(extents=[10]*3)
    v=cube.vertices.tolist()
    f=[]
    for a,b,c in cube.faces:
        j=len(v)
        v.append(cube.vertices[[a,b,c]].mean(axis=0).tolist())
        f.extend([[a,b,j],[b,c,j],[c,a,j]])
    return trimesh.Trimesh(vertices=v,faces=f,process=False)


class PlanarReduction(unittest.TestCase):
    def test_exact_planar_reduction(self):
        mesh=subdivided_cube()
        original=topology_key(mesh)
        out=reduce_planar(mesh,32)
        self.assertEqual(len(mesh.faces),36)
        self.assertEqual(len(out.faces),12)
        self.assertTrue(out.is_volume)
        self.assertAlmostEqual(out.volume,1000)
        self.assertAlmostEqual(out.area,600)
        np.testing.assert_array_equal(mesh.bounds,out.bounds)
        self.assertEqual(len(out.vertices),8)
        self.assertEqual(topology_key(mesh),original)
        self.assertEqual(len(reduce_planar(mesh,1).faces),34)

    def test_unsupported_and_stale_edits(self):
        for m in (trimesh.creation.box(),trimesh.creation.icosphere(subdivisions=1)):
            with self.assertRaises(ValueError):
                reduce_planar(m,32)
        m=subdivided_cube()
        for n in (0,33,1.5):
            with self.assertRaises(ValueError):
                reduce_planar(m,n)
        with self.assertRaisesRegex(ValueError,'stale'):
            apply_edits(m,[dict(type='reduce_planar',topology='bad',max_removals=32)])

    def test_source_preserving_replay_and_export(self):
        raw=subdivided_cube().export(file_type='stl')
        f=dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10)
        m,digest=load_body(f)
        f['mesh_edits']=[dict(type='reduce_planar',topology=topology_key(m),max_removals=32)]
        doc=dict(version=1,units='in',features=[f])
        before=copy.deepcopy(doc)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'reduced.ezcad'
            path.write_text(json.dumps(doc),encoding='utf-8')
            reopened=json.loads(path.read_text(encoding='utf-8'))
            out,sha=load_body(reopened['features'][0])
            self.assertEqual(sha,digest)
            self.assertEqual(len(out.faces),12)
            self.assertEqual(preview(reopened)['hybrid']['mesh_triangles'],12)
            moved=translate_region(reopened,'mesh','vertex',list(range(len(out.vertices))),[0,0,2])
            edited,_=load_body(moved['features'][0])
            np.testing.assert_allclose(edited.bounds,out.bounds+[0,0,2])
            self.assertEqual(moved['features'][0]['source'],f['source'])
            export(moved,Path(tmp)/'reduced.stl','STL')
            self.assertAlmostEqual(trimesh.load_mesh(Path(tmp)/'reduced.stl').volume,1000)
        self.assertEqual(doc,before)
