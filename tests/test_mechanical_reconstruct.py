import base64
import io
import json
import math
import tempfile
import unittest
from pathlib import Path
from PIL import Image,ImageDraw
from ezcad.generation import execute
from ezcad.kernel import rebuild,export_model

class MechanicalAssembly(unittest.TestCase):
    def fixture(self):
        im=Image.new('RGB',(400,250),'white');d=ImageDraw.Draw(im)
        d.rectangle((40,160,360,200),outline='black',width=2);d.rectangle((170,40,230,160),outline='black',width=2)
        d.text((100,210),'4 in',fill='black');d.text((240,80),'1.5 in',fill='black')
        b=io.BytesIO();im.save(b,format='PNG')
        def m(v,basis='observed'):return {'value':v,'unit':'in','basis':basis,'note':'Reviewed synthetic reference'}
        return {'operation':'mechanical_assembly_plan','source':base64.b64encode(b.getvalue()).decode(),'reviewed':True,
          'measurements':{'zero':m(0),'width':m(4),'length':m(3,'assumed'),'thickness':m(.5),'bore':m(1),'outer':m(1.5),'height':m(1.5),'shaft':m(.75),'shaft_height':m(2,'inferred')},
          'parts':[{'id':'base','kind':'plate','dimensions':{'width':'width','length':'length','height':'thickness'},'holes':[{'x':'zero','y':'zero','diameter':'bore'}]},
                   {'id':'collar','kind':'tube','dimensions':{'diameter':'outer','bore':'bore','height':'height'}},
                   {'id':'shaft','kind':'cylinder','dimensions':{'diameter':'shaft','height':'shaft_height'}}],
          'instances':[{'id':pid,'part':pid,'translation':['zero','zero',z],'rotation_deg':[0,0,0],'placement_basis':'inferred','placement_note':'Reviewed coaxial placement'} for pid,z in [('base','zero'),('collar','thickness'),('shaft','zero')]]}
    def test_native_assembly(self):
        import cadquery as cq
        req=self.fixture();r=execute(req);model=r['model']
        self.assertEqual(r['native_solids'],3);self.assertEqual(r['interferences'],[])
        self.assertFalse(r['automatic_image_interpretation']);self.assertEqual(r['measurements']['length']['basis'],'assumed')
        self.assertEqual(r['source_sha256'],__import__('hashlib').sha256(base64.b64decode(req['source'])).hexdigest())
        self.assertAlmostEqual(r['bounds_mm'][0],101.6,places=5)
        self.assertAlmostEqual(r['bounds_mm'][2],50.8,places=5)
        self.assertEqual(len(rebuild(json.loads(json.dumps(model))).Solids()),3)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'assembly.step';export_model(model,path,'STEP')
            restored=cq.importers.importStep(str(path)).val()
            self.assertEqual(len(restored.Solids()),3)
        model['features'][0]['document']['features'][0]['w']=127.
        self.assertAlmostEqual(rebuild(model).BoundingBox().xlen,127.,places=5)
        self.assertEqual(len(rebuild(model).Solids()),3)
    def test_review_and_missing_measurements(self):
        req=self.fixture();req['reviewed']=False
        with self.assertRaises(ValueError):execute(req)
        req['reviewed']=True;del req['measurements']['length']
        with self.assertRaises(ValueError):execute(req)
