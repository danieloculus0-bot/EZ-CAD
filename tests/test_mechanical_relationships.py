import copy
import json
import math
import unittest

from ezcad.mechanical_reconstruct import compile_assembly
from ezcad.mechanical_relationships import apply
from ezcad.kernel import rebuild
from ezcad.parameters import resolve
from ezcad.motion import Assembly


def fixture():
    def m(v):return {'value':v,'unit':'mm','basis':'observed','note':'Reviewed synthetic geometry'}
    req={'reviewed':True,'measurements':{k:m(v) for k,v in {
        'zero':0,'d':10,'shaft_h':20,'collar_h':10,'od':20,'cross_x':100,'cross_d':4,'cross_h':4}.items()},
        'parts':[{'id':'shaft','kind':'cylinder','dimensions':{'diameter':'d','height':'shaft_h'}},
                 {'id':'collar','kind':'tube','dimensions':{'diameter':'od','bore':'d','height':'collar_h'}},
                 {'id':'cross','kind':'cylinder','dimensions':{'diameter':'cross_d','height':'cross_h'}}],
        'instances':[{'id':pid,'part':pid,'translation':xyz,'rotation_deg':rot,
                      'placement_basis':'observed','placement_note':'Reviewed datum placement'}
                      for pid,xyz,rot in [('shaft',['zero']*3,[0,0,0]),
                        ('collar',['zero','zero','shaft_h'],[0,0,0]),
                        ('cross',['cross_x','zero','zero'],[90,0,0])]],
        'mechanical_relationships':{'dimensions':[{'id':'fit','value_mm':10,'members':[
            {'component':'shaft','parameter':'outer_radius','factor':.5},
            {'component':'collar','parameter':'bore_diameter','factor':1}]}],
            'axes':[{'kind':'coaxial','a':'shaft','b':'collar','axis_a':'Z','axis_b':'Z'},
                    {'kind':'parallel','a':'shaft','b':'collar','axis_a':'Z','axis_b':'Z'},
                    {'kind':'perpendicular','a':'shaft','b':'cross','axis_a':'Z','axis_b':'Z'}]}}
    return req


class MechanicalRelationships(unittest.TestCase):
    def test_linked_dimensions_persist_and_regenerate(self):
        req=fixture();before=copy.deepcopy(req)
        out=compile_assembly(req,'fixture')
        self.assertEqual(req,before)
        self.assertEqual(out['native_solids'],3)
        self.assertEqual(out['relationship_receipts'][1]['axis_offset_mm'],0)
        self.assertAlmostEqual(out['relationship_receipts'][3]['axis_angle_deg'],90)
        model=json.loads(json.dumps(out['model']))
        self.assertAlmostEqual(rebuild(model).Volume(),math.pi*(25*20+75*10+16),places=5)
        model['mechanical_relationships']['dimensions'][0]['value_mm']=12
        before=copy.deepcopy(model);resolved,_=apply(model)
        self.assertAlmostEqual(resolve(resolved['features'][0]['document'])[1]['outer_radius']['mm'],6)
        self.assertAlmostEqual(resolve(resolved['features'][1]['document'])[1]['bore_diameter']['mm'],12)
        shape=rebuild(model)
        self.assertTrue(shape.isValid())
        self.assertEqual(len(shape.Solids()),3)
        self.assertAlmostEqual(shape.Volume(),math.pi*(36*20+64*10+16),places=5)
        self.assertEqual(model,before)
        self.assertAlmostEqual(Assembly(model,rebuild).compound().Volume(),shape.Volume(),places=5)

    def test_conflicts_fail_closed_at_compile_and_rebuild(self):
        req=fixture();req['mechanical_relationships']['dimensions'][0]['value_mm']=11
        with self.assertRaisesRegex(ValueError,'disagrees'):compile_assembly(req,'fixture')
        model=compile_assembly(fixture(),'fixture')['model']
        model['features'][1]['tx']=1
        with self.assertRaisesRegex(ValueError,'Unsatisfied coaxial'):rebuild(model)
        model['features'][1]['tx']=0;model['features'][2]['rx']=80
        with self.assertRaisesRegex(ValueError,'Unsatisfied perpendicular'):rebuild(model)
        model['features'][2]['rx']=90
        model['features'][0]['document']['parameters']['outer_radius']['expression']='=5 mm'
        with self.assertRaisesRegex(ValueError,'independent named parameter'):rebuild(model)

    def test_duplicate_target_and_suppression_rejected(self):
        model=compile_assembly(fixture(),'fixture')['model']
        group=copy.deepcopy(model['mechanical_relationships']['dimensions'][0])
        group['id']='duplicate'
        model['mechanical_relationships']['dimensions'].append(group)
        with self.assertRaisesRegex(ValueError,'Duplicate shared dimension target'):rebuild(model)
        model['mechanical_relationships']['dimensions'].pop()
        model['features'][1]['suppressed']=True
        with self.assertRaisesRegex(ValueError,'missing or suppressed'):rebuild(model)
