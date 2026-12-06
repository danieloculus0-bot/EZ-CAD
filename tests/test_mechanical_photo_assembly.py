import copy
import json
import unittest
from ezcad.engineering_scale import infer
from ezcad.kernel import rebuild
from test_mechanical_multiplane import fixture as block_fixture, face, top, side


def fixture():
    a=block_fixture()['planes']
    # A second, physically smaller component has independently reviewed spans.
    # Shift both projected views into another image region.
    def top2(x,y):
        u,v=top(x,y);return [u+950,v]
    def side2(x,y):
        u,v=side(x,y);return [u+950,v]
    b=[face('XY',top2,100,80,[('bw','width',(20,10),(50,10)),
                              ('bl','length',(20,20),(20,40))]),
       face('XZ',side2,100,60,[('sw','width',(20,10),(50,10)),
                              ('sh','height',(20,15),(20,35))])]
    return {'reviewed_planar_geometry':True,'profile':'metric','components':[
        {'id':'base','planes':a,'accepted_dimensions_mm':{'width':50,'length':40,'height':30},
         'placement':{'reviewed':True,'translation_mm':[0,0,0],'rotation_deg':[0,0,0],
                      'basis':'observed','note':'Reviewed reference component origin'}},
        {'id':'cap','planes':b,'accepted_dimensions_mm':{'width':30,'length':20,'height':20},
         'placement':{'reviewed':True,'translation_mm':[0,0,30],'rotation_deg':[0,0,0],
                      'basis':'inferred','note':'Reviewed cap seated on base'}}]}


class MechanicalPhotoAssembly(unittest.TestCase):
    def test_separate_native_components_and_reedit(self):
        req=fixture(); before=copy.deepcopy(req)
        proposal=infer(req,2000,600,'fixture')
        self.assertNotIn('native_assembly',proposal)
        self.assertFalse(proposal['automatic_component_recognition'])
        self.assertEqual(req,before)
        req['reviewed_native_assembly']=True
        out=infer(req,2000,600,'fixture')['native_assembly']
        self.assertEqual(out['native_solids'],2)
        self.assertEqual([b['part_id'] for b in out['bom']],['base','cap'])
        self.assertAlmostEqual(out['bom'][0]['volume_mm3'],60000,places=5)
        self.assertAlmostEqual(out['bom'][1]['volume_mm3'],12000,places=5)
        self.assertAlmostEqual(rebuild(out['model']).Volume(),72000,places=5)
        self.assertEqual(out['source_sha256'],'fixture')
        saved=json.loads(json.dumps(out['model']))
        saved['features'][1]['document']['features'][1]['distance']=25
        self.assertAlmostEqual(rebuild(saved).Volume(),75000,places=5)
        self.assertEqual(saved['features'][0],out['model']['features'][0])
        self.assertEqual(len(rebuild(saved).Solids()),2)

    def test_no_unreviewed_placement_or_outside_dimension(self):
        req=fixture();req['reviewed_native_assembly']=True
        req['components'][1]['placement']['reviewed']=False
        with self.assertRaisesRegex(ValueError,'review assembly placement'):
            infer(req,2000,600,'fixture')
        req=fixture();req['reviewed_native_assembly']=True
        req['components'][1]['accepted_dimensions_mm']['height']=25
        with self.assertRaisesRegex(ValueError,'outside reviewed bounds'):
            infer(req,2000,600,'fixture')
        req=fixture();req['components'][1]['id']='base'
        with self.assertRaisesRegex(ValueError,'duplicate component'):
            infer(req,2000,600,'fixture')
