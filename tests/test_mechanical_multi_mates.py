import copy
import json
import math
import unittest

from ezcad.kernel import rebuild
from ezcad.mechanical_reconstruct import compile_assembly
from ezcad.mechanical_relationships import apply
from ezcad.motion import Assembly


def row(kind,da,db,offset=0):
    return {'kind':kind,'a':'a','b':'b','datum_a':da,'datum_b':db,'offset_mm':offset}


def fixture():
    def m(v):return {'value':v,'unit':'mm','basis':'observed','note':'Synthetic reviewed datum'}
    return {'reviewed':True,'measurements':{k:m(v) for k,v in {
        'x':10,'y':5,'z':2,'bx':55,'by':30,'bz':30,'ha':20,'hb':10,'da':10,'db':20}.items()},
        'parts':[{'id':i,'kind':'cylinder','dimensions':{'diameter':'d'+i,'height':'h'+i}} for i in 'ab'],
        'instances':[{'id':i,'part':i,'translation':xyz,'rotation_deg':rot,
            'placement_basis':'assumed','placement_note':'Reviewed seed pose'}
            for i,xyz,rot in [('a',['x','y','z'],[0,0,0]),('b',['bx','by','bz'],[45,0,20])]],
        'mechanical_relationships':{'axes':[],'dimensions':[],'simultaneous':{
            'grounded':['a'],'constraints':[row('coaxial','Z','Z')]}}}


class SimultaneousMates(unittest.TestCase):
    def test_mobility_and_native_regeneration(self):
        req=fixture();rows=req['mechanical_relationships']['simultaneous']['constraints']
        for dof,next_row in [(2,row('mate','top','base',2)),(1,row('parallel','X','X')),(0,None)]:
            out=compile_assembly(req,'synthetic')
            receipt=out['relationship_receipts'][0]
            self.assertEqual(receipt['remaining_dof'],dof)
            self.assertLess(receipt['max_position_residual_mm'],1e-6)
            self.assertLess(receipt['max_orientation_residual'],1e-8)
            self.assertEqual(out['native_solids'],2)
            if next_row:rows.append(next_row)
        model=json.loads(json.dumps(out['model']));before=copy.deepcopy(model)
        solved,_=apply(model)
        self.assertEqual(model,before)
        self.assertAlmostEqual(solved['features'][1]['tz'],24,places=6)
        shape=rebuild(model)
        self.assertTrue(shape.isValid())
        self.assertAlmostEqual(shape.Volume(),math.pi*1500,places=5)
        model['features'][0]['document']['parameters']['height']['expression']='=25 mm'
        self.assertAlmostEqual(Assembly(model,rebuild).pose()['b'].BoundingBox().zmin,29,places=6)
        model['mechanical_relationships']['simultaneous']['constraints'].append(row('coaxial','Z','Z'))
        self.assertEqual(apply(model)[1][0]['remaining_dof'],0)

    def test_conflict_and_unanchored_rejection(self):
        req=fixture();spec=req['mechanical_relationships']['simultaneous']
        spec['constraints'].append(row('perpendicular','Z','Z'))
        with self.assertRaisesRegex(ValueError,'Conflicting or unresolved'):compile_assembly(req,'synthetic')
        spec['constraints'].pop();spec['grounded']=[]
        with self.assertRaisesRegex(ValueError,'grounded'):compile_assembly(req,'synthetic')

    def test_explicit_local_point_datum(self):
        req=fixture();spec=req['mechanical_relationships']['simultaneous']
        spec['constraints']=[row('point',{'point_mm':[0,0,20],'direction':[0,0,1]},
                                     {'point_mm':[0,0,0],'direction':[0,0,1]})]
        out=compile_assembly(req,'synthetic')
        self.assertEqual(out['relationship_receipts'][0]['remaining_dof'],3)
        solved,_=apply(out['model'])
        for key,value in [('tx',10),('ty',5),('tz',22)]:
            self.assertAlmostEqual(solved['features'][1][key],value,places=6)
