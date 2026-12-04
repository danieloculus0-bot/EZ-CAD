import unittest
import numpy as np
import cv2
from ezcad.regional_photo_quality import assess,pair_score


class RegionalPhotoQuality(unittest.TestCase):
    def fixture(self):
        rng=np.random.default_rng(42)
        gray=rng.integers(30,225,(512,512),dtype=np.uint8)
        mask=np.ones_like(gray,bool)
        P=np.array([[800.,0,256,0],[0,800.,256,0],[0,0,1.,0]])
        a=np.array([-5.,0,40]);b=np.array([5.,0,40])
        return gray,mask,P,a,b

    def test_sharp_blur_and_clipping(self):
        g,m,P,a,b=self.fixture()
        sharp=assess(g,m,P,a,b)
        blur=assess(cv2.GaussianBlur(g,(21,21),5),m,P,a,b)
        clipped=assess(np.full_like(g,255),m,P,a,b)
        self.assertTrue(sharp['usable'])
        self.assertGreater(sharp['score'],blur['score'])
        self.assertGreater(blur['score'],clipped['score'])
        self.assertEqual(clipped['clipped_fraction'],1.)
        print('quality scores',sharp['score'],blur['score'],clipped['score'])

    def test_resolution_and_foreground_coverage(self):
        g,m,P,a,b=self.fixture()
        full=assess(g,m,P,a,b)
        far=assess(g,m,P,a+[0,0,160],b+[0,0,160])
        m[:,:256]=False
        partial=assess(g,m,P,a,b)
        self.assertGreater(full['score'],far['score'])
        self.assertLess(partial['foreground_occupancy'],full['foreground_occupancy'])
        self.assertFalse(assess(g,np.zeros_like(m),P,a,b)['usable'])
        print('full/far pixels',full['foreground_pixels'],far['foreground_pixels'])

    def test_behind_camera_and_pair_ranking(self):
        g,m,P,a,b=self.fixture()
        self.assertFalse(assess(g,m,P,a-[0,0,80],b-[0,0,80])['usable'])
        self.assertGreater(pair_score(16,.9,.9),pair_score(12,.9,.2))
        self.assertGreater(pair_score(12,.9,.9),pair_score(25,.9,.9))


if __name__=='__main__':unittest.main()
