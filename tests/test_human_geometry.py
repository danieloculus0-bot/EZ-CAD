import unittest
import numpy as np
import cv2
from ezcad.human_geometry import triangulate,track_gray

class HumanGeometry(unittest.TestCase):
    def test_triangulation(self):
        K=np.array([[800.,0,320],[0,800.,240],[0,0,1.]])
        points={'nose':[0,0,5],'left':[-20,8,0],'right':[20,8,0],'chin':[0,-30,-3]}
        cameras=[];views=[]
        for x in (-35,-15,15,35,55):
            P=K@np.column_stack([np.eye(3),[-x,0,240]])
            cameras.append(P.tolist());view={}
            for k,v in points.items():
                q=P[:,:3]@v+P[:,3];view[k]=(q[:2]/q[2]).tolist()
            views.append(view)
        views[-1]['nose'][0]+=30
        report=triangulate(cameras,views)
        self.assertEqual(len(report['landmarks']),4)
        self.assertEqual(report['landmarks']['nose']['inlier_views'],[0,1,2,3])
        err=max(np.linalg.norm(np.array(report['landmarks'][k]['xyz_mm'])-v) for k,v in points.items())
        self.assertLess(err,1e-7)
        self.assertEqual(len(triangulate([cameras[0]]*3,[views[0]]*3)['landmarks']),0)
    def test_tracking(self):
        rng=np.random.default_rng(9);gray=cv2.GaussianBlur(rng.integers(0,256,(256,256),dtype=np.uint8),(5,5),1)
        frames=[gray]+[cv2.warpAffine(gray,np.float32([[1,0,i*3],[0,1,i*2]]),(256,256)) for i in (1,2)]
        seed={'a':[90,90],'b':[120,110],'c':[150,140]}
        r=track_gray(frames,seed)
        err=max(np.linalg.norm(np.array(r['observations'][-1][k])-np.array(p)-[6,4]) for k,p in seed.items())
        self.assertLess(err,.2)
        with self.assertRaises(ValueError):track_gray(frames,{'a':[-1,0]})
