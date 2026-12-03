import base64
import copy
import json
import unittest
import numpy as np
import trimesh
from ezcad.hybrid import load_body, preview
from ezcad.hybrid_edits import translate_region, apply_edits

def body(id, tx=0):
    raw=trimesh.creation.box(extents=[10,10,10]).export(file_type="stl")
    return dict(id=id,type="mesh_body",format="stl",source=base64.b64encode(raw).decode(),size_mm=10,tx=tx)

class RegionTests(unittest.TestCase):
    def test_roundtrip_and_isolation(self):
        model=dict(version=1,features=[body("a"),body("b",30)])
        original=copy.deepcopy(model)
        mesh,_=load_body(model["features"][0])
        ids=np.flatnonzero(mesh.vertices[:,2]>9).tolist()
        candidate=translate_region(model,"a","vertex",ids,[0,0,2])
        self.assertEqual(model,original)
        self.assertEqual(candidate["features"][1],original["features"][1])
        self.assertEqual(candidate["features"][0]["source"],original["features"][0]["source"])
        restored=json.loads(json.dumps(candidate))
        edited,_=load_body(restored["features"][0])
        self.assertAlmostEqual(edited.volume,1200)
        self.assertAlmostEqual(edited.extents[2],12)
        self.assertEqual(len(preview(restored)["hybrid"]["bodies"]),2)
        again=translate_region(restored,"a","vertex",ids,[0,0,1])
        self.assertAlmostEqual(load_body(again["features"][0])[0].volume,1300)

    def test_invalid_edit_is_transactional(self):
        model=dict(version=1,features=[body("a")])
        original=copy.deepcopy(model)
        with self.assertRaises(ValueError):
            translate_region(model,"a","vertex",[999],[0,0,1])
        self.assertEqual(model,original)

    def test_malformed_replay_is_rejected_without_mutation(self):
        for edits in ({}, None, "", [None], [1], [dict()] * 65):
            with self.subTest(edits=edits):
                feature=body("a")
                feature["mesh_edits"]=edits
                original=copy.deepcopy(feature)
                with self.assertRaisesRegex(ValueError, "Invalid mesh edit"):
                    load_body(feature)
                self.assertEqual(feature, original)
        feature=body("a")
        feature["mesh_edits"]=[]
        self.assertAlmostEqual(load_body(feature)[0].volume,1000)
        mesh,_=load_body(feature)
        with self.assertRaisesRegex(ValueError, "Invalid mesh edit record"):
            apply_edits(mesh,[None])
        self.assertAlmostEqual(mesh.volume,1000)

    def test_combined_source_region_is_not_editable(self):
        model=dict(version=1,features=[body("a")])
        model["features"][0]["mesh_operation"]="intersection"
        original=copy.deepcopy(model)
        with self.assertRaisesRegex(ValueError,"Separate"):
            translate_region(model,"a","vertex",[0],[0,0,1])
        self.assertEqual(model,original)

    def test_stale_selection(self):
        mesh,_=load_body(body("a"))
        with self.assertRaises(ValueError):
            apply_edits(mesh,[dict(type="translate_region",topology="stale")])
