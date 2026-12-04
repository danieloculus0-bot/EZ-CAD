import unittest
import numpy as np
import cv2
from ezcad.mechanical_background import color_mask


class ColorBackground(unittest.TestCase):
    def test_equal_luminance_components(self):
        rgba=np.full((180,320,4),[0,130,0,255],dtype=np.uint8)
        rgba[20:81,20:121,:3]=[255,0,0]
        rgba[30:101,180:251,:3]=[255,0,0]
        gray=cv2.cvtColor(rgba[:,:,:3],cv2.COLOR_RGB2GRAY)
        self.assertEqual(int(gray.min()),int(gray.max()))
        used,mask,bg=color_mask(rgba)
        self.assertEqual(bg,[0.,130.,0.])
        self.assertEqual(used,12.)
        self.assertEqual(cv2.connectedComponents(mask)[0]-1,2)
        self.assertEqual(int(np.count_nonzero(mask)),61*101+71*71)

    def test_background_noise_and_transparency(self):
        rgba=np.full((100,100,4),[220,220,220,255],dtype=np.uint8)
        rgba[20:40,20:40]=[0,0,0,0]
        rgba[50:70,50:70]=[100,100,100,255]
        _,mask,_=color_mask(rgba)
        self.assertEqual(int(np.count_nonzero(mask)),400)
        rgba[:,:50,:3]=[0,0,0]
        with self.assertRaisesRegex(ValueError,'not uniform'):
            color_mask(rgba)
