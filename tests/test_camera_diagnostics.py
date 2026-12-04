import unittest
from unittest.mock import patch
import numpy as np
from ezcad.anchor_bootstrap import _seed,bootstrap
from ezcad.auto_camera import auto_bootstrap


class CameraDiagnostics(unittest.TestCase):
    def test_seed_reports_pose_consensus_without_changing_rejection(self):
        keys=[str(i) for i in range(12)]
        a={k:np.array([20.+i,40.+i]) for i,k in enumerate(keys)}
        K=np.array([[500.,0,100],[0,500.,100],[0,0,1.]])
        mask=np.ones((12,1),np.uint8)
        diagnostic={}
        with patch('ezcad.anchor_bootstrap.cv2.findEssentialMat',return_value=(np.eye(3),mask)),patch('ezcad.anchor_bootstrap.cv2.recoverPose',return_value=(2,np.eye(3),np.zeros((3,1)),mask)):
            self.assertIsNone(_seed(a,a,keys,K,K,2.,diagnostic))
        self.assertEqual(diagnostic,{'reason':'pose_inlier_count'})

    def test_pair_failure_reaches_auto_camera_caller(self):
        keys=[str(i) for i in range(12)]
        obs={k:[20.+i,40.+i] for i,k in enumerate(keys)}
        views=[{'dimensions':[200,200],'observations':obs} for _ in range(3)]
        def reject(a,b,keys,K,L,tolerance,diagnostic=None):
            diagnostic['reason']='pose_inlier_count'
            return None
        with patch('ezcad.anchor_bootstrap._seed',side_effect=reject):
            with self.assertRaisesRegex(ValueError,'pair outcomes: pose_inlier_count=3'):
                auto_bootstrap(views,keys,[0,1,2])

if __name__=='__main__':unittest.main()
