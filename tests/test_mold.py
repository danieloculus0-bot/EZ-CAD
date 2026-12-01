import base64
import copy
import tempfile
import unittest
from pathlib import Path
import cadquery as cq
import trimesh
from ezcad.kernel import rebuild,export_model
from ezcad.mold import native,mesh_negative

def model():
    return {'version':1,'features':[
        {'id':'s','type':'sketch','kind':'rectangle','x':0,'y':0,'w':20,'h':30},
        {'id':'e','type':'extrude','sketch':'s','distance':10},
        {'id':'m','type':'mold','wall':10,'axis':'Z','gap':10,'split_fraction':.5}]}

class Mold(unittest.TestCase):
    def test_native_associativity(self):
        doc=model();shape=rebuild(doc)
        self.assertTrue(shape.isValid());self.assertEqual(len(shape.Solids()),2)
        self.assertAlmostEqual(shape.Volume(),54000,places=5)
        edit=copy.deepcopy(doc);edit['features'][0]['w']=24
        self.assertAlmostEqual(rebuild(edit).Volume(),44*50*30-24*30*10,places=5)
        doc['features'][-1]['suppressed']=True
        self.assertAlmostEqual(rebuild(doc).Volume(),6000)

    def test_halves_and_step(self):
        doc=model();doc['features'][-1].update(piece='lower',split_fraction=.3,axis='X')
        lower=rebuild(doc);self.assertEqual(len(lower.Solids()),1)
        doc['features'][-1]['piece']='upper';upper=rebuild(doc)
        self.assertAlmostEqual(lower.Volume()+upper.Volume(),54000,places=5)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'mold.step';export_model(doc,p,'STEP')
            reopened=cq.importers.importStep(str(p)).val()
            self.assertTrue(reopened.isValid())
            self.assertAlmostEqual(reopened.Volume(),upper.Volume(),places=5)

    def test_clearance_and_allowance(self):
        master=cq.Workplane('XY').box(20,30,10).val()
        for f in ({'clearance':.2},{'allowance_percent':2},{'axis':'X','gap':0}):
            result=native(master,f)
            self.assertTrue(result.isValid());self.assertEqual(len(result.Solids()),2)
        self.assertAlmostEqual(master.Volume(),6000)

    @unittest.skipUnless('manifold' in trimesh.boolean.engines_available,'Manifold3D required')
    def test_organic_mold(self):
        from ezcad.hybrid import evaluate
        raw=trimesh.creation.icosphere(subdivisions=2).export(file_type='glb')
        doc={'version':1,'features':[
            {'id':'mesh','type':'mesh_body','format':'glb','source':base64.b64encode(raw).decode(),'size_mm':20},
            {'id':'m','type':'mold','axis':'Z','wall':5,'gap':5}]}
        master,_,result,_,engine=evaluate(doc)
        self.assertEqual(engine,'manifold3d_mold');self.assertTrue(result.is_volume)
        self.assertEqual(len(result.split(only_watertight=False,repair=False)),2)
        self.assertAlmostEqual(result.volume- (30**3-master.volume),0,places=2)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'negative.stl';export_model(doc,p,'STL')
            self.assertTrue(trimesh.load_mesh(p,process=True).is_volume)
        doc['features'][-1]['clearance']=.2
        with self.assertRaisesRegex(ValueError,'clearance'):evaluate(doc)

if __name__=='__main__':unittest.main()
