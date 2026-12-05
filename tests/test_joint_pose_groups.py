import unittest
import numpy as np
import cv2
from ezcad.joint_pose_groups import SEGMENTS,evaluate


class JointPoseGroups(unittest.TestCase):
    def test_reviewed_segment_capture_group(self):
        anchors={'b13':[0.,0.,0.],'b15':[10.,0.,0.]}
        points={**anchors,'side':[4.,2.,0.],'check':[7.,0.,1.5],'sample':[6.,.8,.5]}
        R=np.array([[0.,-1.,0.],[1.,0.,0.],[0.,0.,1.]])
        t=np.array([3.,-4.,8.])
        posed={k:R@v+t for k,v in points.items()}
        K=np.array([[1200.,0,700],[0,1200.,700],[0,0,1.]])
        cameras=[]
        for rv in ([0.,0.,0.],[0.,.9,0.],[.9,0.,0.]):
            Q=cv2.Rodrigues(np.array(rv))[0]
            cameras.append(K@np.column_stack((Q,[0,0,40])))
        def obs(P,pts):
            return {k:(lambda q:(q[:2]/q[2]).tolist())(P@np.r_[v,1.]) for k,v in pts.items()}
        canonical=[{'view':i,'observations':obs(P,points)} for i,P in enumerate(cameras)]
        alternate=[{'view':i+3,'projection':P.tolist(),'observations':obs(P,posed)} for i,P in enumerate(cameras)]
        spec={'segment':'left_forearm','same_local_shape_reviewed':True,'same_scale_reviewed':True,
              'orientation_marker':'side','holdout_marker':'check','sample_labels':['sample'],
              'canonical_views':canonical,'posed_views':alternate}
        masks=[np.ones((1400,1400),bool)]*6
        result=evaluate([spec],anchors,[0,1,2],dict(enumerate(cameras)),masks)
        r=result['segments'][0]
        self.assertTrue(r['accepted'],r)
        np.testing.assert_allclose(r['normalized_samples']['sample'],points['sample'],atol=1e-8)
        self.assertFalse(result['mesh_modified'])
        self.assertEqual(len(SEGMENTS),38)
        spec['posed_views'][0]['view']=0
        rejected=evaluate([spec],anchors,[0,1,2],dict(enumerate(cameras)),masks)
        self.assertFalse(rejected['segments'][0]['accepted'])
