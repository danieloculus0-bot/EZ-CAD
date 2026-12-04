import copy
import json
import math
import unittest
from ezcad.mechanical_reconstruct import compile_assembly
from ezcad.kernel import rebuild
from ezcad.parameters import resolve


def fixture():
    def m(v):return {'value':v,'unit':'mm','basis':'observed','note':'Reviewed synthetic dimension'}
    return {'reviewed':True,
        'measurements':{k:m(v) for k,v in {'w':100,'l':50,'t':6,'d':10,'d2':10,'x1':-30,'x2':30,'zero':0}.items()},
        'parts':[{'id':'plate','kind':'plate','dimensions':{'width':'w','length':'l','height':'t'},
            'holes':[{'x':'x1','y':'zero','diameter':'d'},
                     {'x':'x2','y':'zero','diameter':'d'}]}],
        'instances':[{'id':'plate1','part':'plate','translation':['zero']*3,
            'rotation_deg':[0,0,0],'placement_basis':'observed','placement_note':'Reviewed origin'}]}


class MechanicalNamedDimensions(unittest.TestCase):
    def test_shared_holes_and_thickness_regenerate(self):
        req=fixture();before=copy.deepcopy(req)
        out=compile_assembly(req,'fixture')
        self.assertEqual(req,before)
        part=out['part_definitions']['plate']
        self.assertEqual(part['parameters']['hole2_diameter']['expression'],'=hole1_diameter')
        self.assertEqual(part['parameters']['hole1_offset']['expression'],'=height')
        self.assertEqual(part['parameters']['hole2_depth']['expression'],'=height')
        model=json.loads(json.dumps(part))
        model['parameters']['height']['expression']='=8 mm'
        model['parameters']['hole1_diameter']['expression']='=12 mm'
        resolved,receipt=resolve(model)
        self.assertAlmostEqual(receipt['hole2_diameter']['mm'],12)
        self.assertAlmostEqual(receipt['hole2_depth']['mm'],8)
        self.assertAlmostEqual(receipt['hole2_offset']['mm'],8)
        expected=(100*50-2*math.pi*6**2)*8
        self.assertAlmostEqual(rebuild(model).Volume(),expected,places=5)
        assembly=out['model']
        assembly['features'][0]['document']=model
        self.assertAlmostEqual(rebuild(assembly).Volume(),expected,places=5)
        self.assertAlmostEqual(rebuild(part).Volume(),(5000-2*math.pi*25)*6,places=5)

    def test_equal_values_are_not_implicitly_linked(self):
        req=fixture();req['parts'][0]['holes'][1]['diameter']='d2'
        model=compile_assembly(req,'fixture')['part_definitions']['plate']
        self.assertEqual(model['parameters']['hole2_diameter']['expression'],'')
        model['parameters']['hole1_diameter']['expression']='=12 mm'
        self.assertAlmostEqual(rebuild(model).Volume(),(5000-math.pi*(36+25))*6,places=5)

    def test_tube_depth_and_offset_follow_height(self):
        req=fixture()
        req['measurements']['od']={'value':50,'unit':'mm','basis':'observed','note':'Reviewed OD'}
        req['parts']=[{'id':'plate','kind':'tube','dimensions':{'diameter':'od','bore':'d','height':'t'}}]
        model=compile_assembly(req,'fixture')['part_definitions']['plate']
        model['parameters']['height']['expression']='=8 mm'
        model['parameters']['outer_radius']['expression']='=30 mm'
        self.assertEqual(model['parameters']['bore_depth']['expression'],'=height')
        self.assertAlmostEqual(rebuild(model).Volume(),math.pi*(30**2-5**2)*8,places=5)
