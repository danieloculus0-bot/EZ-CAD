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
from ezcad.hybrid_cut import cut_parts, cut_side


class PlaneCut(unittest.TestCase):
    def test_axis_cuts_conserve_volume(self):
        mesh=trimesh.creation.box(extents=[10]*3)
        original=topology_key(mesh)
        for axis in range(3):
            for offset in [-3,0,2]:
                a,b=cut_parts(mesh,axis,offset)
                self.assertTrue(a.is_volume and b.is_volume)
                self.assertAlmostEqual(a.volume,(offset+5)*100)
                self.assertAlmostEqual(b.volume,(5-offset)*100)
                self.assertAlmostEqual(a.bounds[1,axis],offset)
                self.assertAlmostEqual(b.bounds[0,axis],offset)
        self.assertEqual(topology_key(mesh),original)
        rotated=mesh.copy()
        rotated.apply_transform(trimesh.transformations.rotation_matrix(.4,[1,1,0]))
        a,b=cut_parts(rotated,2,.3)
        self.assertAlmostEqual(a.volume+b.volume,1000)

    def test_concave_prism(self):
        xy=np.array([[0,0],[4,0],[4,2],[2,2],[2,4],[0,4]],float)
        v=np.vstack([np.column_stack([xy,np.zeros(6)]),np.column_stack([xy,np.full(6,3)])])
        cap=[[0,1,3],[1,2,3],[0,3,5],[3,4,5]]
        f=[t[::-1] for t in cap]+[[x+6 for x in t] for t in cap]
        for i in range(6):
            j=(i+1)%6
            f.extend([[i,j,j+6],[i,j+6,i+6]])
        m=trimesh.Trimesh(vertices=v,faces=f,process=False)
        a,b=cut_parts(m,2,1)
        self.assertTrue(a.is_volume and b.is_volume)
        self.assertAlmostEqual(a.volume,12)
        self.assertAlmostEqual(b.volume,24)

    def test_invalid_planes_and_stale_replay(self):
        m=trimesh.creation.box(extents=[10]*3)
        for offset in [-5,5,6,float('nan')]:
            with self.assertRaises(ValueError):
                cut_parts(m,0,offset)
        with self.assertRaises(ValueError):
            cut_parts(m.subdivide(),0,0)
        with self.assertRaises(ValueError):
            cut_parts(m,3,0)
        with self.assertRaises(ValueError):
            cut_side(m,0,0,'both')
        with self.assertRaisesRegex(ValueError,'stale'):
            apply_edits(m,[dict(type='plane_cut',axis=0,offset_mm=0,side='positive',topology='bad')])

    def test_save_reopen_edit_and_export(self):
        raw=trimesh.creation.box(extents=[10]*3).export(file_type='stl')
        f=dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10)
        m,digest=load_body(f)
        children=[]
        for i,side in enumerate(['negative','positive']):
            child=copy.deepcopy(f)
            child['id']='mesh' if i==0 else 'mesh2'
            child['mesh_edits']=[dict(type='plane_cut',axis=2,offset_mm=3,side=side,topology=topology_key(m))]
            children.append(child)
        doc=dict(version=1,units='in',features=children)
        before=copy.deepcopy(doc)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'cut.ezcad'
            path.write_text(json.dumps(doc),encoding='utf-8')
            opened=json.loads(path.read_text(encoding='utf-8'))
            a,b=preview(opened)['hybrid']['bodies']
            self.assertAlmostEqual(a['volume'],300)
            self.assertAlmostEqual(b['volume'],700)
            first,sha=load_body(opened['features'][0])
            second,_=load_body(opened['features'][1])
            self.assertEqual(sha,digest)
            edited=translate_region(opened,'mesh','vertex',list(range(len(first.vertices))),[0,0,-2])
            moved,_=load_body(edited['features'][0])
            other,_=load_body(edited['features'][1])
            np.testing.assert_allclose(moved.bounds,first.bounds+[0,0,-2])
            np.testing.assert_array_equal(other.bounds,second.bounds)
            self.assertEqual(edited['features'][0]['source'],f['source'])
            export(edited,Path(tmp)/'cut.glb','GLB')
            self.assertEqual(len(trimesh.load_scene(Path(tmp)/'cut.glb').graph.nodes_geometry),2)
        self.assertEqual(doc,before)
