import unittest
import numpy as np
import trimesh
from ezcad.body_region_coverage import evaluate,regressions,raster


class RegionalCoverage(unittest.TestCase):
    def test_missing_hand_detected_without_global_extent_metric(self):
        torso=trimesh.creation.box(extents=[2,4,2])
        hand=trimesh.creation.box(extents=[1,1,1]);hand.apply_translation([3,0,0])
        full=trimesh.util.concatenate([torso,hand])
        P=np.array([[120.,0,100,1000],[0,120.,100,1000],[0,0,1,10.]])
        mask=raster(full,P,(200,200))
        anchors={'b15':[2.5,0,0],'b19':[3.3,0,0]}
        before=evaluate(full,[mask]*3,[P]*3,anchors)
        after=evaluate(torso,[mask]*3,[P]*3,anchors)
        self.assertEqual(before['left_hand']['recall'],1.)
        self.assertLess(after['left_hand']['recall'],.5)
        self.assertEqual(regressions(before,after),['left_hand'])
        self.assertEqual(after['right_foot']['status'],'insufficient_evidence')
        self.assertIsNone(after['right_foot']['recall'])

    def test_no_anatomical_evidence_no_claim(self):
        mesh=trimesh.creation.box()
        P=np.array([[120.,0,100,1000],[0,120.,100,1000],[0,0,1,10.]])
        result=evaluate(mesh,[np.ones((200,200),bool)]*3,[P]*3,{})
        self.assertTrue(all(v['status']=='insufficient_evidence' for v in result.values()))
