import unittest
import numpy as np
import cv2
from itertools import product
from ezcad.calibration import recover_pose,detect_pose

class CameraCalibration(unittest.TestCase):
    def test_known_distorted_pose(self):
        world=np.array(list(product([-10.,10.],[-8.,8.],[-6.,6.])))
        K=np.array([[850.,0,320],[0,850.,240],[0,0,1.]])
        d=np.array([.04,-.01,.001,-.002,0.]);r=np.array([.2,-.13,.04]);t=np.array([3.,-2.,100.])
        p=cv2.projectPoints(world,r,t,K,d)[0].reshape(-1,2)
        result=recover_pose(world,p,K,d,(640,480))
        self.assertLess(result['inlier_rms_px'],1e-5)
        self.assertLess(np.linalg.norm(np.array(result['translation_mm'])-t),1e-5)
        self.assertLess(np.linalg.norm(np.array(result['rotation_world_to_camera'])-cv2.Rodrigues(r)[0]),1e-5)
        with self.assertRaisesRegex(ValueError,'noncoplanar'):recover_pose(world*np.array([1,1,0]),p,K,d,(640,480))
    def test_automatic_marker_detection(self):
        K=np.array([[850.,0,320],[0,850.,240],[0,0,1.]])
        d=np.zeros(5);r=np.array([.08,-.13,.04]);t=np.array([3.,-2.,120.])
        gray=np.full((480,640),255,np.uint8);target={}
        dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        for i,(x,y,z) in enumerate([(-27,-16,0),(2,-16,8),(-12,12,4)]):
            xyz=np.array([[x,y,z],[x+16,y,z],[x+16,y+16,z],[x,y+16,z]],float)
            target[str(i)]=xyz.tolist()
            uv=cv2.projectPoints(xyz,r,t,K,d)[0].reshape(-1,2).astype(np.float32)
            marker=cv2.aruco.generateImageMarker(dictionary,i,200)
            M=cv2.getPerspectiveTransform(np.array([[0,0],[199,0],[199,199],[0,199]],np.float32),uv)
            gray=np.minimum(gray,cv2.warpPerspective(marker,M,(640,480),flags=cv2.INTER_NEAREST,borderValue=255))
        result=detect_pose(gray,target,K,d)
        self.assertEqual(set(result['marker_ids']),{0,1,2})
        self.assertLess(result['inlier_rms_px'],1)
        self.assertLess(np.linalg.norm(np.array(result['translation_mm'])-t),.5)
        self.assertLess(np.linalg.norm(np.array(result['rotation_world_to_camera'])-cv2.Rodrigues(r)[0]),.01)
        with self.assertRaisesRegex(ValueError,'No calibration markers'):detect_pose(np.full_like(gray,255),target,K,d)
