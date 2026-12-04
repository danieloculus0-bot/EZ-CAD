import unittest
from unittest.mock import patch
from ezcad.marker_reconstruction import execute

class MarkerReconstruction(unittest.TestCase):
    def test_pipeline_contract(self):
        req={'operation':'marker_hull','allow_estimate':True,'images':['a','b','c'],'masks':['d','e','f'],
             'marker_map':{},'intrinsic':[],'distortion':[],'bounds_mm':[[-1,-1,-1],[1,1,1]],'resolution':64}
        views=[{'source_sha256':str(i),'mask_source_sha256':str(i+3),'inlier_rms_px':.1*i} for i in range(3)]
        calibrated={'views':views,'cameras':['p','q','r'],'masks':['x','y','z'],'method':'fixed_3d_marker_pose_recovery'}
        with patch('ezcad.calibration.execute',return_value=calibrated) as cal,patch('ezcad.visual_hull.execute',return_value={'glb':'generated','quality':{'watertight':True}}) as hull:
            result=execute(req)
        cal.assert_called_once_with(req)
        hull.assert_called_once_with({'operation':'calibrated_hull','allow_estimate':True,'masks':['x','y','z'],'cameras':['p','q','r'],'bounds_mm':req['bounds_mm'],'resolution':64})
        self.assertEqual(result['kind'],'marker_hull')
        self.assertTrue(result['native_import'])
        self.assertAlmostEqual(result['calibration']['max_rms_px'],.2)
        self.assertNotIn('masks',result);self.assertNotIn('images',result)
        self.assertEqual(len(result['source_sha256']),64)
    def test_reject_without_consent(self):
        with patch('ezcad.calibration.execute') as cal:
            with self.assertRaises(ValueError):execute({'operation':'marker_hull'})
            cal.assert_not_called()
