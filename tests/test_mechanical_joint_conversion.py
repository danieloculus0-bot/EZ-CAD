import copy
import json
import math
import unittest
import numpy as np
from scipy.spatial.transform import Rotation
from ezcad.generation import execute
from ezcad.kernel import rebuild
from ezcad.motion import Assembly
from ezcad.mechanical_relationships import apply
from ezcad.mechanical_joint_conversion import candidate


def fixture():
    def part(i,r,h,t):
        d={'version':1,'units':'mm','features':[
            {'id':'s','type':'sketch','kind':'circle','plane':'XY','x':0,'y':0,'r':r},
            {'id':'e','type':'extrude','sketch':'s','distance':h,'operation':'join'}]}
        return {'id':i,'type':'component','document':d,'tx':float(t[0]),'ty':float(t[1]),'tz':float(t[2]),
                'rx':30,'ry':20,'rz':15,'joint':{'kind':'fixed'}}
    parent=np.array([10.,5.,2.]);r=Rotation.from_euler('xyz',[30,20,15],degrees=True)
    child=parent+r.apply([0,0,24])
    def row(kind,a,b,offset=0):return {'kind':kind,'a':'a','b':'b','datum_a':a,'datum_b':b,'offset_mm':offset}
    model={'version':1,'units':'mm','features':[part('b',10,10,child),part('a',5,20,parent)],
           'mechanical_relationships':{'axes':[],'dimensions':[],'simultaneous':{'grounded':['a'],
                'constraints':[row('coaxial','Z','Z')]}}}
    return model,row,r


class NativeJointConversion(unittest.TestCase):
    def test_slider_parent_local_axis_and_native_drive(self):
        model,row,r=fixture()
        self.assertEqual(candidate(apply(model)[1][0])['kind'],'cylindrical')
        model['mechanical_relationships']['simultaneous']['constraints'].append(row('parallel','X','X'))
        before=copy.deepcopy(model)
        out=execute({'operation':'mechanical_joint_conversion','model':model,
                     'joint':{'kind':'slider','min':-10,'max':15,'samples':5}})
        self.assertEqual(model,before)
        self.assertEqual(out['conversion']['interfering_samples'],1)
        self.assertAlmostEqual(out['conversion']['frames'][0]['interferences'][0]['volume_mm3'],math.pi*25*6,places=5)
        result=json.loads(json.dumps(out['model']))
        self.assertNotIn('mechanical_relationships',result)
        self.assertEqual([f['id'] for f in result['features']],['a','b'])
        child=result['features'][1];self.assertEqual(child['parent'],'a')
        self.assertEqual(child['joint']['kind'],'slider')
        np.testing.assert_allclose(child['joint']['axis'],[0,0,1],atol=1e-7)
        asm=Assembly(result,rebuild)
        delta=np.array(asm.pose({'b':15})['b'].Center().toTuple())-np.array(asm.pose()['b'].Center().toTuple())
        np.testing.assert_allclose(delta,r.apply([0,0,15]),atol=1e-6)
        with self.assertRaises(ValueError):asm.pose({'b':16})
        self.assertAlmostEqual(rebuild(result).Volume(),math.pi*1500,places=5)

    def test_fully_constrained_pair_becomes_rigid_native_joint(self):
        model,row,_=fixture()
        model['document_kind']='assembly'
        model['features'][0]['grounded']=False
        model['features'][1]['grounded']=True
        model['mechanical_relationships']['simultaneous']['constraints'].extend([
            row('mate','top','base',4),row('parallel','X','X')])
        before=copy.deepcopy(model)
        self.assertEqual(candidate(apply(model)[1][0])['kind'],'fixed')
        out=execute({'operation':'mechanical_joint_conversion','model':model,
                     'joint':{'kind':'fixed','min':0,'max':0,'samples':1}})
        self.assertEqual(model,before)
        child=out['model']['features'][1]
        self.assertEqual(child['joint']['kind'],'fixed')
        self.assertFalse(child['grounded'])
        self.assertTrue(out['model']['features'][0]['grounded'])
        self.assertEqual(child['parent'],'a')
        self.assertEqual(len(out['conversion']['frames']),1)
        self.assertLess(out['conversion']['max_position_difference_mm'],1e-6)
        self.assertTrue(rebuild(out['model']).isValid())

    def test_revolute_and_fail_closed_conversion(self):
        model,row,r=fixture()
        model['mechanical_relationships']['simultaneous']['constraints'].append(row('mate','top','base',4))
        args={'operation':'mechanical_joint_conversion','model':model,
              'joint':{'kind':'revolute','min':-90,'max':90,'samples':5}}
        out=execute(args);self.assertEqual(out['conversion']['interfering_samples'],0)
        self.assertEqual(out['model']['features'][1]['joint']['kind'],'revolute')
        asm=Assembly(out['model'],rebuild)
        self.assertTrue(asm.compound({'b':90}).isValid())
        args['joint']['kind']='slider'
        with self.assertRaisesRegex(ValueError,'does not match'):execute(args)
        args['joint']['kind']='revolute';model['mechanical_relationships']['axes']=[{}]
        with self.assertRaisesRegex(ValueError,'discard independent'):execute(args)
