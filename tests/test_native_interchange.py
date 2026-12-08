import base64
import copy
import math
import tempfile
import unittest
from pathlib import Path
import cadquery as cq
from ezcad.interchange import execute, imported_shape
from ezcad.kernel import rebuild, export_model

class NativeInterchange(unittest.TestCase):
    def feature(self, shape, directory, fmt='step'):
        path=Path(directory)/('source.'+fmt)
        if fmt=='step':
            cq.exporters.export(shape,str(path),exportType='STEP')
        elif fmt=='brep':
            shape.exportBrep(str(path))
        else:
            from OCP.IGESControl import IGESControl_Writer
            w=IGESControl_Writer('MM',0)
            self.assertTrue(w.AddShape(shape.wrapped))
            self.assertTrue(w.Write(str(path)))
        result=execute({'format':fmt,'mode':'solid' if len(shape.Solids())>1 else 'auto','source':base64.b64encode(path.read_bytes()).decode()})
        self.assertTrue(result['receipt']['step_roundtrip_verified'])
        self.assertFalse(result['receipt']['original_feature_history_recovered'])
        return dict(result['feature'],id='imported',name='Imported solid')

    def test_step_analytic_edit_and_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            feature=self.feature(cq.Workplane('XY').circle(4).extrude(20).val(),d)
            shape=imported_shape(feature)
            self.assertIn('CYLINDER',[f.geomType() for f in shape.Faces()])
            self.assertAlmostEqual(shape.Volume(),320*math.pi,places=5)
            model={'version':1,'units':'in','features':[feature,
                {'id':'hole','type':'hole','plane':'XY','x':0,'y':0,'offset':20,
                 'diameter':2,'depth':20,'hole_kind':'plain'}]}
            import json
            reopened=json.loads(json.dumps(model))
            result=rebuild(reopened)
            self.assertAlmostEqual(result.Volume(),300*math.pi,places=5)
            path=Path(d)/'edited.step'
            export_model(reopened,path,'STEP')
            self.assertAlmostEqual(cq.importers.importStep(str(path)).val().Volume(),result.Volume(),places=5)
            bad=copy.deepcopy(feature);bad['source_sha256']='wrong'
            with self.assertRaisesRegex(ValueError,'checksum'):
                imported_shape(bad)
            bad=copy.deepcopy(feature);bad['original_sha256']='wrong'
            with self.assertRaisesRegex(ValueError,'checksum'):
                imported_shape(bad)

    def test_brep_and_iges(self):
        with tempfile.TemporaryDirectory() as d:
            solid=cq.Workplane('XY').box(20,30,40).val()
            for fmt in ('brep','iges'):
                with self.subTest(fmt=fmt):
                    f=self.feature(solid,d,fmt)
                    self.assertAlmostEqual(imported_shape(f).Volume(),24000,places=5)

    def test_multisolid_preserves_locations(self):
        with tempfile.TemporaryDirectory() as d:
            a=cq.Workplane('XY').box(2,4,6).val()
            b=a.translate((20,0,0))
            f=self.feature(cq.Compound.makeCompound([a,b]),d)
            shape=rebuild({'version':1,'units':'in','features':[f]})
            self.assertEqual(len(shape.Solids()),2)
            self.assertAlmostEqual(shape.Volume(),96,places=5)
            self.assertAlmostEqual(shape.BoundingBox().xlen,22,places=5)
            self.assertAlmostEqual(shape.BoundingBox().center.x,10,places=5)

    def test_reject_bad_input(self):
        for source in ('not base64!',base64.b64encode(b'not STEP').decode()):
            with self.assertRaises(ValueError):
                execute({'format':'step','source':source})
        with self.assertRaises(ValueError):
            execute({'format':'ipt','source':'YQ=='})
