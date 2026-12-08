import copy
import json
import math
import unittest

from ezcad.kernel import rebuild
from ezcad.mechanical_reconstruct import compile_assembly
from ezcad.mechanical_relationships import apply
from ezcad.motion import Assembly, collisions


def fixture():
    def m(v):return {'value':v,'unit':'mm','basis':'observed','note':'Reviewed synthetic datum'}
    return {'reviewed':True,'measurements':{k:m(v) for k,v in {
        'zero':0,'x':10,'y':5,'z':2,'bad_x':55,'bad_y':30,'bad_z':30,
        'three':3,'ha':20,'hb':10,'hc':5,'da':10,'db':20,'dc':6}.items()},
        'parts':[{'id':i,'kind':'cylinder','dimensions':{'diameter':'d'+i,'height':'h'+i}} for i in 'abc'],
        'instances':[{'id':i,'part':i,'translation':xyz,'rotation_deg':rot,
            'placement_basis':'assumed','placement_note':'Reviewed starting pose'}
            for i,xyz,rot in [('a',['x','y','z'],[0,0,0]),('b',['bad_x','bad_y','bad_z'],[45,0,0]),
                ('c',['three']*3,[0,0,0])]],
        'mechanical_relationships':{'dimensions':[],'axes':[
            {'kind':'coaxial','a':'a','b':'b','axis_a':'Z','axis_b':'Z'}],
            'placements':[{'kind':'coaxial_mate','a':'b','b':'c','datum_a':'top','datum_b':'base','offset_mm':1},
                {'kind':'coaxial_mate','a':'a','b':'b','datum_a':'top','datum_b':'base','offset_mm':2}]}}


class DirectedMechanicalMates(unittest.TestCase):
    def test_chain_rebuild_and_follow_edited_height(self):
        req=fixture();original=copy.deepcopy(req)
        out=compile_assembly(req,'synthetic')
        self.assertEqual(req,original)
        self.assertEqual(out['native_solids'],3)
        self.assertFalse(out['interferences'])
        model=json.loads(json.dumps(out['model']))
        before=copy.deepcopy(model)
        solved,receipts=apply(model)
        self.assertEqual(model,before)
        self.assertEqual([[round(v,9) for v in r['solved_translation_mm']] for r in receipts[:2]],[[10,5,24],[10,5,35]])
        self.assertAlmostEqual(rebuild(model).Volume(),math.pi*1545,places=5)
        model['features'][0]['document']['parameters']['height']['expression']='=25 mm'
        model['features'][0]['tx']=12
        before=copy.deepcopy(model)
        posed=Assembly(model,rebuild).pose()
        self.assertAlmostEqual(posed['b'].BoundingBox().zmin,29,places=6)
        self.assertAlmostEqual(posed['c'].BoundingBox().zmin,40,places=6)
        self.assertAlmostEqual(posed['c'].Center().x,12,places=6)
        self.assertFalse(collisions(posed))
        self.assertTrue(rebuild(model).isValid())
        self.assertEqual(model,before)

    def test_cycles_multiple_drivers_and_datum_rejection(self):
        model=compile_assembly(fixture(),'synthetic')['model']
        rows=model['mechanical_relationships']['placements']
        rows.append({'kind':'coaxial','a':'c','b':'a','datum_a':'Z','datum_b':'Z','offset_mm':None})
        with self.assertRaisesRegex(ValueError,'Cyclic'):rebuild(model)
        rows.pop();rows.append(copy.deepcopy(rows[0]))
        with self.assertRaisesRegex(ValueError,'multiple placement drivers'):rebuild(model)
        rows.pop();rows[0]['datum_b']='unsupported'
        with self.assertRaisesRegex(ValueError,'base or top'):rebuild(model)

    def test_flush_and_coaxial_preserve_unconstrained_coordinates(self):
        model=compile_assembly(fixture(),'synthetic')['model']
        rel=model['mechanical_relationships'];rel['axes']=[]
        rel['placements']=[{'kind':'flush','a':'a','b':'b','datum_a':'top','datum_b':'base','offset_mm':0}]
        solved,_=apply(model);b=solved['features'][1]
        self.assertAlmostEqual(b['tx'],55)
        self.assertAlmostEqual(b['ty'],30)
        self.assertAlmostEqual(b['tz'],22)
        rel['placements']=[{'kind':'coaxial','a':'a','b':'b','datum_a':'Z','datum_b':'Z','offset_mm':None}]
        solved,_=apply(model);b=solved['features'][1]
        self.assertAlmostEqual(b['tx'],10)
        self.assertAlmostEqual(b['ty'],5)
        self.assertAlmostEqual(b['tz'],30)
