import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import trimesh
from ezcad.hybrid import load_body, preview, export
from ezcad.hybrid_edits import topology_key, translate_region, apply_edits
from ezcad.hybrid_refinement import refine_region


class LocalRefinement(unittest.TestCase):
    def test_all_local_split_patterns(self):
        m=trimesh.creation.box(extents=[10]*3)
        original=topology_key(m)
        # Exhaust every nonempty subset of faces; all one-, two- and
        # three-edge transition patterns must remain conforming.
        for mask in range(1,1 << len(m.faces)):
            ids=[i for i in range(len(m.faces)) if mask >> i & 1]
            out=refine_region(m,ids)
            self.assertTrue(out.is_volume)
            self.assertAlmostEqual(out.volume,1000)
            self.assertAlmostEqual(out.area,600)
            np.testing.assert_array_equal(out.bounds,m.bounds)
        self.assertEqual(topology_key(m),original)
        self.assertEqual(len(refine_region(m,[0]).faces),18)
        self.assertEqual(len(refine_region(m,list(range(12))).faces),48)

    def test_open_shell_and_invalid_selection(self):
        m=trimesh.creation.box()
        opened=trimesh.Trimesh(vertices=m.vertices,faces=m.faces[:-1],process=False)
        out=refine_region(opened,[0])
        self.assertFalse(out.is_watertight)
        self.assertTrue(out.is_winding_consistent)
        self.assertAlmostEqual(out.area,opened.area)
        for ids in ([],[0,0],[99]):
            with self.assertRaises(ValueError):
                refine_region(m,ids)
        with self.assertRaisesRegex(ValueError,'stale'):
            apply_edits(m,[dict(type='refine_region',selection='face',indices=[0],topology='bad')])

    def test_source_replay_and_independent_edit(self):
        raw=trimesh.creation.box(extents=[10]*3).export(file_type='stl')
        f=dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10)
        m,digest=load_body(f)
        f['mesh_edits']=[dict(type='refine_region',selection='face',indices=[0],topology=topology_key(m))]
        doc=dict(version=1,units='in',features=[f])
        before=copy.deepcopy(doc)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'refined.ezcad'
            path.write_text(json.dumps(doc),encoding='utf-8')
            reopened=json.loads(path.read_text(encoding='utf-8'))
            out,sha=load_body(reopened['features'][0])
            self.assertEqual(sha,digest)
            self.assertEqual(preview(reopened)['hybrid']['mesh_triangles'],18)
            moved=translate_region(reopened,'mesh','vertex',list(range(len(out.vertices))),[0,0,2])
            edited,_=load_body(moved['features'][0])
            np.testing.assert_allclose(edited.bounds,out.bounds+[0,0,2])
            self.assertEqual(moved['features'][0]['source'],f['source'])
            export(moved,Path(tmp)/'refined.stl','STL')
            self.assertAlmostEqual(trimesh.load_mesh(Path(tmp)/'refined.stl').volume,1000)
        self.assertEqual(doc,before)
