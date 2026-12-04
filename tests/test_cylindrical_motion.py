import copy
import json
import math
import unittest
import numpy as np
from scipy.spatial.transform import Rotation
from ezcad.motion import Assembly,scan
from ezcad.kernel import rebuild
from ezcad.mechanisms import sequence,point_world,inverse_kinematics
from ezcad.mechanical_joint_conversion import convert
from test_mechanical_joint_conversion import fixture


class CylindricalMotion(unittest.TestCase):
    def test_conversion_and_mixed_sequence(self):
        model,row,r=fixture()
        before=copy.deepcopy(model)
        lo={'translation_mm':-10,'rotation_deg':-90}
        hi={'translation_mm':15,'rotation_deg':90}
        out=convert(model,{'kind':'cylindrical','min':lo,'max':hi,'samples':3})
        self.assertEqual(model,before)
        self.assertEqual(len(out['conversion']['frames']),12)
        self.assertEqual(out['conversion']['interfering_samples'],3)
        res=json.loads(json.dumps(out['model']))
        a=Assembly(res,rebuild)
        steps,_=a.frames({'b':hi})
        ct=np.array([10.,5.,2.])+r.apply([0,0,24])
        np.testing.assert_allclose(point_world([2,0,0],steps['b']),ct+r.apply([0,2,15]),atol=1e-6)
        self.assertAlmostEqual(a.compound({'b':hi}).Volume(),math.pi*1500,places=5)
        self.assertTrue(a.compound({'b':hi}).isValid())
        for bad in [1,{'translation_mm':16,'rotation_deg':0},
                    {'translation_mm':0,'rotation_deg':91},
                    {'translation_mm':False,'rotation_deg':0}]:
            with self.assertRaises(ValueError):a.pose({'b':bad})
        tip=copy.deepcopy(res['features'][0])
        tip.update(id='tip',parent='b',tx=40,ty=0,tz=0,rx=0,ry=0,rz=0,
                   joint={'kind':'slider','axis':[1,0,0],'value':0,'min':0,'max':10})
        res['features'].append(tip)
        a=Assembly(res,rebuild)
        report=sequence(a,[{'time':0,'joints':{'b':{'translation_mm':0,'rotation_deg':0},'tip':0}},
                           {'time':1,'joints':{'b':hi,'tip':10}}],3)
        self.assertEqual(report['frames'][1]['joints'],{'b':{'translation_mm':7.5,'rotation_deg':45},'tip':5})
        with self.assertRaises(ValueError):scan(a,'b',0,10,3)
        target=point_world([0,0,0],a.frames({'b':hi})[0]['tip']).tolist()
        fit=inverse_kinematics(a,'tip',[0,0,0],target,['b'],1e-6)
        self.assertTrue(fit['passed'])
        self.assertEqual(fit['coordinate_count'],2)
