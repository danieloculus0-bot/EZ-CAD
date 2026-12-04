import math
import unittest
import numpy as np
from ezcad.mechanical_turned_blend import parallel_blend
from ezcad.mechanical_turned_auto import junctions
from ezcad.mechanical_turned_curves import build_profile
from ezcad.kernel import rebuild


class ExactParallelBlend(unittest.TestCase):
    def fixture(self):
        x=np.arange(200)+.5
        a,b,R,r=50,150,100,40
        end=r+2*(R-math.sqrt(R*R-50**2))
        y=np.where(x<a,r,np.where(x<100,r+R-np.sqrt(np.maximum(0,R*R-(x-a)**2)),
                   np.where(x<b,end-R+np.sqrt(np.maximum(0,R*R-(x-b)**2)),end)))
        mask=np.zeros((200,200),bool)
        for i,v in enumerate(y):
            d=int(round(2*v));mask[(200-d)//2:(200-d)//2+d,i]=1
        seed=[dict(kind='line',end=[52,40]),dict(kind='arc',radius_px=98),
              dict(kind='arc',radius_px=102,end=[148,end]),dict(kind='line')]
        return mask,seed

    def test_shared_radius_and_three_exact_tangencies(self):
        mask,seed=self.fixture()
        fits=parallel_blend(mask,seed,1,100)
        self.assertEqual([f['radius_px'] for f in fits[1:3]],[100,100])
        self.assertEqual(fits[0]['start'][1],fits[0]['end'][1])
        self.assertEqual(fits[3]['start'][1],fits[3]['end'][1])
        self.assertLess(max(j['angle_mismatch_deg'] for j in junctions(fits,5)),1e-7)
        self.assertLess(max(f['max_radial_residual_px'] for f in fits),.4)
        self.assertAlmostEqual(fits[0]['end'][0],50,delta=.5)
        self.assertAlmostEqual(fits[2]['end'][0],150,delta=.5)
        points,entities,expected=build_profile(fits,.5)
        model={'version':1,'units':'in','features':[
            {'id':'sk','type':'sketch','kind':'polygon','plane':'XZ','points':points,
             'curve_loops':[{'anchors':points,'entities':entities}]},
            {'id':'rev','type':'revolve','sketch':'sk','angle':360,'operation':'join'}]}
        solid=rebuild(model)
        self.assertTrue(solid.isValid())
        self.assertEqual(len(solid.Solids()),1)
        self.assertAlmostEqual(solid.Volume(),expected,places=5)

    def test_free_radius_and_conflicting_fixed_radius(self):
        mask,seed=self.fixture()
        fits=parallel_blend(mask,seed,1)
        self.assertEqual(fits[1]['radius_px'],fits[2]['radius_px'])
        self.assertLess(max(j['angle_mismatch_deg'] for j in junctions(fits,5)),1e-7)
        with self.assertRaisesRegex(ValueError,'raster allowance'):
            parallel_blend(mask,seed,1,60)
