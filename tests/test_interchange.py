import base64
import io
import math
import tempfile
import unittest
from pathlib import Path
import cadquery as cq
import numpy as np
import trimesh
from ezcad.interchange import execute,imported_shape,mesh_to_solid,sha
from ezcad.kernel import rebuild,export_model

def enc(raw):return base64.b64encode(raw).decode()

class Interchange(unittest.TestCase):
    def test_stl_to_step_and_edit(self):
        mesh=trimesh.creation.box(extents=[40,30,10])
        mesh.apply_translation([0,0,5])
        raw=mesh.export(file_type='stl')
        response=execute({'source':enc(raw),'format':'stl','mode':'solid','unit':'mm'})
        f=response['feature'];f.update(id='import',name='Imported plate')
        self.assertEqual(f['original_sha256'],sha(raw))
        self.assertEqual(base64.b64decode(f['original_source']),raw)
        self.assertTrue(response['receipt']['step_roundtrip_verified'])
        shape=imported_shape(f)
        self.assertEqual(len(shape.Faces()),6)
        self.assertAlmostEqual(shape.Volume(),12000)
        doc={'version':1,'features':[f,{'id':'bore','type':'hole','plane':'XY',
                 'x':0,'y':0,'offset':10,'diameter':6,'depth':10,'hole_kind':'plain'}]}
        result=rebuild(doc)
        self.assertAlmostEqual(result.Volume(),12000-90*math.pi,places=5)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'edited.step'
            export_model(doc,p,'STEP')
            reread=cq.importers.importStep(str(p)).val()
            self.assertTrue(reread.isValid())
            self.assertAlmostEqual(reread.Volume(),result.Volume(),places=5)

    def test_native_step_analytic(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'cylinder.step'
            cq.exporters.export(cq.Workplane('XY').circle(4).extrude(20),str(p))
            raw=p.read_bytes()
        f=execute({'format':'stp','source':enc(raw)})['feature']
        shape=imported_shape(f)
        self.assertFalse(f['faceted'])
        self.assertIn('CYLINDER',[face.geomType() for face in shape.Faces()])
        self.assertAlmostEqual(shape.Volume(),320*math.pi,places=5)
        f['source_sha256']='wrong'
        with self.assertRaisesRegex(ValueError,'checksum'):imported_shape(f)

    def test_brep(self):
        stream=io.BytesIO()
        cq.Workplane('XY').box(5,4,3).val().exportBrep(stream)
        f=execute({'format':'brep','source':enc(stream.getvalue())})['feature']
        self.assertAlmostEqual(imported_shape(f).Volume(),60)

    def test_iges_closed_surface_transfer(self):
        from OCP.IGESControl import IGESControl_Writer
        solid=cq.Workplane('XY').box(20,30,40).val()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'block.iges'
            w=IGESControl_Writer('MM',0)
            self.assertTrue(w.AddShape(solid.wrapped))
            self.assertTrue(w.Write(str(p)))
            raw=p.read_bytes()
        f=execute({'format':'igs','source':enc(raw)})['feature']
        self.assertFalse(f['faceted'])
        self.assertAlmostEqual(imported_shape(f).Volume(),24000,places=5)

    def test_mesh_formats_and_units(self):
        from ezcad.hybrid import load_body
        m=trimesh.creation.box(extents=[2,1,.5])
        for fmt in ('obj','ply','off','stl','glb'):
            data=m.export(file_type=fmt)
            if isinstance(data,str):data=data.encode()
            response=execute({'format':fmt,'source':enc(data),'unit':'in','mode':'mesh'})
            f=response['feature']
            loaded,_=load_body(f)
            self.assertAlmostEqual(max(loaded.extents),50.8)
            self.assertEqual(f['original_sha256'],sha(data))
            self.assertTrue(loaded.is_volume)

    def test_conversion_preserves_pose(self):
        from ezcad.hybrid import load_body
        raw=trimesh.creation.box(extents=[1,2,3]).export(file_type='stl')
        f={'source':enc(raw),'format':'stl','size_mm':60,'rz':90,'tx':5,'ty':8,'tz':3}
        mesh,_=load_body(f)
        result=execute({'operation':'convert_mesh_body','body':f})
        b=imported_shape(result['feature']).BoundingBox()
        np.testing.assert_allclose([b.xlen,b.ylen,b.zlen],mesh.extents,atol=1e-6)
        np.testing.assert_allclose(b.center.toTuple(),mesh.bounds.mean(axis=0),atol=1e-6)

    def test_reject_open_and_large(self):
        m=trimesh.creation.box();m.update_faces(np.arange(len(m.faces))!=0)
        with self.assertRaisesRegex(ValueError,'closed'):mesh_to_solid(m)
        with self.assertRaisesRegex(ValueError,'2,000'):mesh_to_solid(trimesh.creation.icosphere(subdivisions=4))

if __name__=='__main__':unittest.main()
