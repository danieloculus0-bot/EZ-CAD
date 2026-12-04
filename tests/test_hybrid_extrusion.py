import base64
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import trimesh
from ezcad.hybrid import load_body, preview, export
from ezcad.hybrid_edits import topology_key, translate_region
from ezcad.hybrid_extrusion import extrude_region


def fixture(fmt='stl'):
    raw=trimesh.creation.box(extents=[10]*3).export(file_type=fmt)
    return dict(id='mesh',type='mesh_body',format=fmt,source=base64.b64encode(raw).decode(),
                source_sha256=hashlib.sha256(raw).hexdigest(),size_mm=10)


class RegionExtrusion(unittest.TestCase):
    def test_full_and_partial_face(self):
        m=trimesh.creation.box(extents=[10]*3)
        ids=np.flatnonzero(m.face_normals[:,2]>.99).tolist()
        for selection, volume, faces in [(ids,1200,20),(ids[:1],1100,18)]:
            o=extrude_region(m,selection,2)
            self.assertTrue(o.is_volume)
            self.assertAlmostEqual(o.volume,volume)
            self.assertEqual(len(o.faces),faces)
        self.assertAlmostEqual(m.volume,1000)

    def test_replay_source_export_and_further_edit(self):
        f=fixture()
        m,digest=load_body(f)
        ids=np.flatnonzero(m.face_normals[:,2]>.99).tolist()
        f['mesh_edits']=[dict(type='extrude_region',selection='face',indices=ids,
                              distance_mm=2,topology=topology_key(m))]
        doc=dict(version=1,units='in',features=[f])
        before=copy.deepcopy(doc)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'part.ezcad'
            p.write_text(json.dumps(doc))
            reopened=json.loads(p.read_text())
            o,d=load_body(reopened['features'][0])
            self.assertEqual(d,digest)
            self.assertAlmostEqual(o.volume,1200)
            self.assertAlmostEqual(o.bounds[1,2],12)
            top=np.flatnonzero(o.vertices[:,2]>11).tolist()
            reopened=translate_region(reopened,'mesh','vertex',top,[0,0,1])
            o,d=load_body(reopened['features'][0])
            self.assertAlmostEqual(o.volume,1300)
            self.assertEqual(reopened['features'][0]['source'],f['source'])
            export(reopened,Path(tmp)/'part.stl','STL')
            self.assertAlmostEqual(trimesh.load_mesh(Path(tmp)/'part.stl').volume,1300)
        self.assertEqual(doc,before)

    def test_fail_closed(self):
        m=trimesh.creation.box(extents=[10]*3)
        ids=np.flatnonzero(m.face_normals[:,2]>.99).tolist()
        for selection,distance in [(ids,0),(ids+[0],2),(ids+ids,2)]:
            with self.assertRaises(ValueError):
                extrude_region(m,selection,distance)
        f=fixture('glb')
        m,_=load_body(f)
        f['mesh_edits']=[dict(type='extrude_region',selection='face',indices=[0],
                              distance_mm=2,topology=topology_key(m))]
        with self.assertRaisesRegex(ValueError,'STL only'):
            load_body(f)
