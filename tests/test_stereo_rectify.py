import unittest
import cv2
import numpy as np
from ezcad.stereo_rectify import rectify

class Rectify(unittest.TestCase):
    def fixture(self):
        K=np.array([[480.,0,200],[0,475.,120],[0,0,1.]])
        d=np.array([.015,-.005,.001,-.001,0.])
        R=cv2.Rodrigues(np.array([.01,-.04,.025]))[0];t=np.array([-10.,.3,.15])
        world=np.eye(4);world[:3,3]=[10,20,30]
        c={'left_intrinsic':K.tolist(),'right_intrinsic':K.tolist(),'left_distortion':d.tolist(),'right_distortion':d.tolist(),'right_from_left_rotation':R.tolist(),'right_from_left_translation_mm':t.tolist(),'left_camera_to_world':world.tolist()}
        a=np.zeros((240,400),np.uint8);mask=a.copy();mask[30:-30,50:-50]=1
        return a,mask,c,K,d,R,t,world
    def test_epipolar_and_metric(self):
        a,m,c,K,d,R,t,world=self.fixture();out,g,report=rectify(a,a,m,m,c)
        points=np.array([[-20,-10,220],[10,15,300],[25,-12,260]],float)
        left=cv2.projectPoints(points,np.zeros(3),np.zeros(3),K,d)[0]
        right=cv2.projectPoints(points,cv2.Rodrigues(R)[0],t,K,d)[0]
        R1,R2,P1,P2=[np.asarray(report[k]) for k in ('left_rectification','right_rectification','left_projection','right_projection')]
        ul=cv2.undistortPoints(left,K,d,R=R1,P=P1[:,:3]).reshape(-1,2)
        ur=cv2.undistortPoints(right,K,d,R=R2,P=P2[:,:3]).reshape(-1,2)
        z=g['focal_px']*g['baseline_mm']/(ul[:,0]-ur[:,0]);xyz=np.column_stack(((ul[:,0]-g['cx'])*z/g['focal_px'],(ul[:,1]-g['cy'])*z/g['focal_px'],z))
        W=np.array(g['camera_to_world']);recovered=xyz@W[:3,:3].T+W[:3,3]
        err=np.linalg.norm(recovered-(points+world[:3,3]),axis=1)
        print('max vertical epipolar residual px',abs(ul[:,1]-ur[:,1]).max(),'max world error mm',err.max())
        self.assertLess(abs(ul[:,1]-ur[:,1]).max(),1e-6);self.assertLess(err.max(),1e-5)
        self.assertTrue(all(v.shape==a.shape for v in out));self.assertEqual(a.sum(),0)
    def test_invalid(self):
        a,m,c,*_=self.fixture()
        for t in ([10,0,0],[0,10,0],[0,0,0]):
            with self.assertRaises(ValueError):rectify(a,a,m,m,{**c,'right_from_left_translation_mm':t})
        with self.assertRaises(ValueError):rectify(a,a,m,m,{**c,'right_from_left_rotation':np.diag([-1,1,1]).tolist()})
    def test_native_stereo_api(self):
        import base64,io,copy
        from PIL import Image
        from ezcad.multiview import execute
        rng=np.random.default_rng(73)
        left=cv2.GaussianBlur(rng.integers(0,256,(240,400),dtype=np.uint8),(3,3),.65)
        right=np.zeros_like(left);right[:,:-16]=left[:,16:]
        mask=np.zeros_like(left);mask[10:-10,80:-80]=255
        K=[[480.,0,200],[0,480.,120],[0,0,1.]]
        cfg={'left_intrinsic':K,'right_intrinsic':K,'left_distortion':[0.]*5,'right_distortion':[0.]*5,
             'right_from_left_rotation':np.eye(3).tolist(),'right_from_left_translation_mm':[-10.,0,0],
             'left_camera_to_world':np.eye(4).tolist()}
        req={'operation':'human_dense_patch','allow_estimate':True,'neutral_pair_confirmed':True,'stereo_calibration':cfg}
        for key,p in zip(('left','right','mask_left','mask_right'),(left,right,mask,mask)):
            b=io.BytesIO();Image.fromarray(p).save(b,format='PNG');req[key]=base64.b64encode(b.getvalue()).decode()
        before=copy.deepcopy(req);result=execute(req)
        self.assertEqual(req,before)
        self.assertTrue(result['surface_only'])
        self.assertAlmostEqual(result['reconstruction']['median_depth_mm'],300.,delta=1.)
        self.assertEqual(result['reconstruction']['rectification']['method'],'calibrated_stereo_rectification')
        with self.assertRaisesRegex(ValueError,'either'):execute({**req,'focal_px':480.})
if __name__=='__main__':unittest.main()
