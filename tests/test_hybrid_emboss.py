import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
import trimesh
from ezcad.hybrid import load_body, preview, export
from ezcad.hybrid_emboss import emboss, emboss_from_source
from ezcad.hybrid_edits import topology_key


class EmbossTest(unittest.TestCase):
    def test_raised_recessed_and_rejections(self):
        target=trimesh.creation.box(extents=[10]*3)
        tool=trimesh.creation.box(extents=[4]*3)
        tool.apply_translation([0,0,5])
        before=topology_key(target)
        a,b=emboss(target,tool,'raised'),emboss(target,tool,'recessed')
        self.assertTrue(a.is_volume and b.is_volume)
        self.assertAlmostEqual(a.volume,1032)
        self.assertAlmostEqual(b.volume,968)
        self.assertEqual(topology_key(target),before)
        for stamp,mode in [(trimesh.creation.box(),'raised'),(trimesh.creation.box(extents=[20]*3),'recessed'),(tool,'invalid')]:
            with self.assertRaises(ValueError):
                emboss(target,stamp,mode)
        tool.apply_translation([100,0,0])
        with self.assertRaises(ValueError):
            emboss(target,tool,'recessed')

    def test_snapshot_and_explicit_document_replay(self):
        def body(id,size,z):
            raw=trimesh.creation.box(extents=[size]*3).export(file_type='stl')
            return dict(id=id,type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),
                        size_mm=size,tz=z)
        target=body('target',10,0)
        tool=body('tool',4,8)
        m,digest=load_body(target)
        target['mesh_edits']=[dict(type='emboss',mode='recessed',tool=copy.deepcopy(tool),topology=topology_key(m))]
        tool['suppressed']=True
        doc=dict(version=1,units='in',features=[target,tool])
        original=copy.deepcopy(doc)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'emboss.ezcad'
            path.write_text(json.dumps(doc),encoding='utf-8')
            opened=json.loads(path.read_text(encoding='utf-8'))
            out,sha=load_body(opened['features'][0])
            self.assertEqual(sha,digest)
            self.assertAlmostEqual(out.volume,968)
            self.assertTrue(preview(opened)['hybrid']['mesh_watertight'])
            opened['features'][1]['tz']=100
            self.assertAlmostEqual(load_body(opened['features'][0])[0].volume,968)
            export(opened,Path(tmp)/'emboss.stl','STL')
            self.assertAlmostEqual(trimesh.load_mesh(Path(tmp)/'emboss.stl').volume,968)
        self.assertEqual(doc,original)
        tool['mesh_edits']=[dict(type='emboss')]
        with self.assertRaisesRegex(ValueError,'unedited'):
            emboss_from_source(m,tool,'raised')
