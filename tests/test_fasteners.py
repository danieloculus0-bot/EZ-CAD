import math
import unittest
from ezcad.agent import execute
from ezcad.fasteners import plan_stack,place_bolt

def plate(diameter=7.1374,depth=5):
    return {'version':1,'features':[
        {'id':'s','type':'sketch','kind':'rectangle','x':0,'y':0,'w':30,'h':30},
        {'id':'e','type':'extrude','sketch':'s','distance':5},
        {'id':'h','type':'hole','plane':'XY','x':0,'y':0,'offset':5,'diameter':diameter,'depth':depth}]}

def stack():
    return {'version':1,'units':'in','features':[
        {'type':'component','id':'bottom','document':plate()},
        {'type':'component','id':'top','document':plate(),'tz':5}]}

class Fasteners(unittest.TestCase):
    def test_plan_and_place(self):
        model=stack()
        params=dict(component_id='top',feature_id='h')
        plan=execute(dict(version=1,operation='bolt_stack_plan',model=model,parameters=params))
        self.assertEqual([h['component_id'] for h in plan['stack']],['top','bottom'])
        self.assertAlmostEqual(plan['grip_mm'],10,places=5)
        self.assertEqual(plan['candidates'][0]['designation'],'1/4')
        self.assertTrue(plan['unique_size'])
        placed=execute(dict(version=1,operation='bolt_stack_place',model=model,parameters={
            **params,'bolt_id':'bolt','head_flats_mm':11,'head_height_mm':4,'length_mm':12}))
        self.assertEqual(len(model['features']),2)
        self.assertEqual(len(placed['model']['features']),3)
        self.assertTrue(placed['collision_verified'])
        self.assertAlmostEqual(placed['protrusion_mm'],2,places=5)
        expected=math.pi*(6.35/2)**2*12+math.sqrt(3)/2*11**2*4
        self.assertAlmostEqual(placed['bolt_volume_mm3'],expected,places=4)
        self.assertFalse(placed['associative_mate'])

    def test_reject_misalignment_blind_and_short(self):
        model=stack();model['features'][0]['tx']=1
        with self.assertRaisesRegex(ValueError,'No contiguous'):
            plan_stack(model,'top','h')
        model=stack();model['features'][0]['document']=plate(depth=3)
        with self.assertRaisesRegex(ValueError,'No contiguous'):
            plan_stack(model,'top','h')
        with self.assertRaisesRegex(ValueError,'length'):
            place_bolt(stack(),'top','h','bolt',11,4,8)
        model=stack();model['features'][0]['document']=plate(diameter=6)
        plan=plan_stack(model,'top','h')
        self.assertFalse(plan['unique_size'])
        with self.assertRaisesRegex(ValueError,'compatible'):
            place_bolt(model,'top','h','bolt',11,4,12)

    def test_metric_and_rotated_stack(self):
        model=stack()
        for f in model['features']:
            f['document']=plate(diameter=6.6);f['ry']=90
        model['features'][1].update(tz=0,tx=5)
        r=place_bolt(model,'top','h','m6',10,4,12,system='metric')
        self.assertEqual(r['selected']['designation'],'M6')
        self.assertAlmostEqual(r['direction'][0],-1,places=6)
        self.assertTrue(r['collision_verified'])
