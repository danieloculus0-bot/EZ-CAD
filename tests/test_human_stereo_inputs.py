import unittest
import cv2
import numpy as np
from ezcad.human_stereo_inputs import normalize_pair,pair_candidates,next_pair
from ezcad.stereo_rectify import rectify
from ezcad.dense_surface import reconstruct


class HumanStereoInputs(unittest.TestCase):
    def test_mixed_resolution_actual_stereo_depth(self):
        rng=np.random.default_rng(73)
        left=cv2.GaussianBlur(rng.integers(0,256,(240,400),dtype=np.uint8),(3,3),.65)
        right=np.zeros_like(left);right[:,:-16]=left[:,16:]
        mask=np.zeros_like(left,dtype=bool);mask[10:-10,80:-80]=True
        K=np.array([[480.,0,200],[0,480.,120],[0,0,1.]])
        A=np.array([[2.,0,.5],[0,2.,.5],[0,0,1.]])
        large=cv2.resize(right,(800,480),interpolation=cv2.INTER_NEAREST)
        lm=cv2.resize(mask.astype(np.uint8),(800,480),interpolation=cv2.INTER_NEAREST)>0
        rows=[{'gray':left,'mask':mask},{'gray':large,'mask':lm}]
        out,receipt=normalize_pair(*rows,K,A@K)
        (lg,lmask,L),(rg,rmask,R)=out
        np.testing.assert_array_equal(lg,left);np.testing.assert_array_equal(rg,right)
        np.testing.assert_allclose(R,K,atol=1e-12)
        cfg={'left_intrinsic':L.tolist(),'right_intrinsic':R.tolist(),'left_distortion':[0.]*5,
             'right_distortion':[0.]*5,'right_from_left_rotation':np.eye(3).tolist(),
             'right_from_left_translation_mm':[-10.,0,0],'left_camera_to_world':np.eye(4).tolist()}
        images,geo,_=rectify(lg,rg,lmask,rmask,cfg)
        patch,report=reconstruct(*images,geo['focal_px'],geo['baseline_mm'],geo['cx'],geo['cy'],32,2)
        self.assertGreater(len(patch.faces),100)
        self.assertAlmostEqual(report['median_depth_mm'],300.,delta=1.)
        self.assertEqual(receipt[1]['source_dimensions'],[800,480])
        self.assertEqual(rows[1]['gray'].shape,(480,800))

    def test_mixed_aspect_pixel_projection(self):
        K=np.array([[480.,0,200],[0,480.,120],[0,0,1.]])
        L=np.array([[360.,0,80],[0,360.,250],[0,0,1.]])
        a={'gray':np.zeros((240,400),np.uint8),'mask':np.ones((240,400),bool)}
        b={'gray':np.zeros((500,160),np.uint8),'mask':np.ones((500,160),bool)}
        out,receipt=normalize_pair(a,b,K,L)
        self.assertEqual(out[0][0].shape,out[1][0].shape)
        point=np.array([12.,4.,200.])
        for (im,mask,M),original,r in zip(out,(K,L),receipt):
            expected=np.asarray(r['pixel_transform'])@(original@point)
            np.testing.assert_allclose(M@point,expected)
            self.assertEqual(im.shape,mask.shape)

    def test_pair_schedule_covers_separate_camera_clusters(self):
        cameras={}
        for i,angle in enumerate((0,12,24,120,132,240,252)):
            W=np.eye(4);a=np.deg2rad(angle);W[:3,3]=[500*np.cos(a),0,500*np.sin(a)];cameras[i]=W
        options=pair_candidates(list(cameras),cameras,[0,0,0])
        first=next_pair(options,set(),[])
        remaining=[p for p in options if p[:2]!=first[:2]]
        second=next_pair(remaining,set(first[:2]),[first[3]])
        self.assertFalse(set(first[:2])&set(second[:2]))
        self.assertLess(float(first[3]@second[3]),-.1)
