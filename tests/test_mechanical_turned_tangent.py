import math
import unittest
import numpy as np
from ezcad.mechanical_turned_tangent import tangent_fit
from ezcad.mechanical_turned_auto import junctions
from ezcad.mechanical_turned_curves import build_profile
from ezcad.kernel import rebuild


class ExactTurnedTangent(unittest.TestCase):
    def fixture(self):
        x=np.arange(160)+.5
        y=np.where(x<80,50,-50+np.sqrt(100**2-(x-80)**2))
        mask=np.zeros((160,160),bool)
        for i,r in enumerate(y):
            d=int(round(r*2));mask[(160-d)//2:(160-d)//2+d,i]=1
        seed=[dict(kind='line',start=[0,50],end=[87,50]),
              dict(kind='arc',circle=[80,-50,100,1],radius_px=100)]
        return mask,seed

    def test_exact_tangent_and_fixed_radius_native(self):
        mask,seed=self.fixture()
        free=tangent_fit(mask,seed,1)
        self.assertAlmostEqual(free[0]['end'][0],80,delta=.1)
        self.assertAlmostEqual(free[1]['radius_px'],100,delta=.1)
        fixed=tangent_fit(mask,seed,1,100)
        self.assertEqual(fixed[1]['radius_px'],100)
        self.assertEqual(fixed[0]['end'],fixed[1]['start'])
        self.assertLess(junctions(fixed,5)[0]['angle_mismatch_deg'],1e-7)
        self.assertLess(max(f['max_radial_residual_px'] for f in fixed),.3)
        points,entities,expected=build_profile(fixed,.5)
        model={'version':1,'units':'in','features':[
            {'id':'sk','type':'sketch','kind':'polygon','plane':'XZ','points':points,
             'curve_loops':[{'anchors':points,'entities':entities}]},
            {'id':'rev','type':'revolve','sketch':'sk','angle':360,'operation':'join'}]}
        solid=rebuild(model)
        self.assertTrue(solid.isValid())
        self.assertEqual(len(solid.Solids()),1)
        # OCC canonicalizes the fitted 5e-5 mm taper of the straight span to an
        # exact cylinder; that tolerance-level difference is ~1.3e-6 relative.
        self.assertAlmostEqual(solid.Volume(),expected,delta=expected*5e-6)

    def test_conflicting_radius_rejected(self):
        mask,seed=self.fixture()
        with self.assertRaisesRegex(ValueError,'raster allowance'):
            tangent_fit(mask,seed,1,60)
