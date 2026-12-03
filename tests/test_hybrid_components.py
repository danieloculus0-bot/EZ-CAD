import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import trimesh
from ezcad.hybrid import load_body, preview, export
from ezcad.hybrid_components import components, extract_component, split_options
from ezcad.hybrid_edits import topology_key, translate_region


def fixture():
    a=trimesh.creation.box(extents=[10]*3)
    b=trimesh.creation.box(extents=[4]*3)
    b.apply_translation([30,0,0])
    return trimesh.util.concatenate([a,b])


class ComponentSeparation(unittest.TestCase):
    def test_independent_closed_shells(self):
        m=fixture()
        groups=components(m)
        self.assertEqual(len(groups),2)
        self.assertAlmostEqual(sum(p.volume for _,p in groups),1064)
        self.assertTrue(all(p.is_volume for _,p in groups))
        self.assertEqual(sorted(p.volume for _,p in groups),[64,1000])
        for seed,part in groups:
            np.testing.assert_array_equal(extract_component(m,seed).bounds,part.bounds)

    def test_save_replay_and_edit_one_child(self):
        raw=fixture().export(file_type='stl')
        f=dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),
               size_mm=37,tx=7,ty=9,tz=11)
        doc=dict(version=1,units='in',features=[f])
        m,digest=load_body(f)
        p=preview(doc)
        options=p['hybrid']['bodies'][0]['split_components']
        self.assertEqual(len(options),2)
        children=[]
        for i,opt in enumerate(options):
            child=copy.deepcopy(f)
            child['id']='mesh' if i==0 else 'mesh2'
            child['mesh_edits']=[dict(type='extract_component',seed=opt['seed'],topology=topology_key(m))]
            children.append(child)
        separated={**doc,'features':children}
        q=preview(separated)
        self.assertEqual(len(q['hybrid']['bodies']),2)
        for child,opt in zip(children,options):
            part,sha=load_body(child)
            np.testing.assert_allclose(part.bounds,opt['bounds_mm'])
            self.assertAlmostEqual(part.volume,opt['volume_mm3'])
            self.assertEqual(sha,digest)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'split.ezcad'
            path.write_text(json.dumps(separated),encoding='utf-8')
            opened=json.loads(path.read_text(encoding='utf-8'))
            first,_=load_body(opened['features'][0])
            old_second,_=load_body(opened['features'][1])
            edited=translate_region(opened,'mesh','vertex',list(range(len(first.vertices))),[0,0,2])
            moved,_=load_body(edited['features'][0])
            second,_=load_body(edited['features'][1])
            np.testing.assert_allclose(moved.bounds,first.bounds+[0,0,2])
            np.testing.assert_array_equal(second.bounds,old_second.bounds)
            self.assertEqual(edited['features'][0]['source'],f['source'])
            export(edited,Path(tmp)/'split.glb','GLB')
            self.assertEqual(len(trimesh.load_scene(Path(tmp)/'split.glb').graph.nodes_geometry),2)

    def test_reject_nonindependent_shells_and_invalid_seed(self):
        m=fixture()
        self.assertEqual(split_options({'format':'glb'},m),[])
        with self.assertRaises(ValueError):
            extract_component(m,999)
        a=trimesh.creation.box(extents=[10]*3)
        b=trimesh.creation.box(extents=[4]*3)
        self.assertEqual(components(trimesh.util.concatenate([a,b])),[])
        self.assertEqual(components(a),[])
