import base64
import copy
import unittest
import trimesh
from ezcad.hybrid import preview, native
from ezcad.hybrid_targets import options
from ezcad.kernel import rebuild

class RevolveTarget(unittest.TestCase):
    def test_independent_revolve_target_and_reedit(self):
        raw=trimesh.creation.box(extents=[10]*3).export(file_type='stl')
        body=dict(id='m',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=10)
        # Rectangle on XY, revolved around local Y; a separate extrusion
        # sits far away from the revolution and mesh.
        doc=dict(version=1,units='in',features=[
            dict(id='s',type='sketch',kind='rectangle',plane='XY',x=3,y=0,w=2,h=4),
            dict(id='r',type='revolve',sketch='s',angle=360,operation='join'),
            dict(id='s2',type='sketch',kind='rectangle',plane='XY',x=40,y=0,w=4,h=4),
            dict(id='e',type='extrude',sketch='s2',distance=5),
            body])
        self.assertEqual(len(rebuild(native(doc)).Solids()),2)
        self.assertEqual({x['id'] for x in options(doc)},{'r','e'})
        body.update(mesh_operation='intersection',native_target='r')
        before=copy.deepcopy(doc)
        p=preview(doc)
        self.assertGreater(p['hybrid']['bodies'][0]['volume'],0)
        self.assertEqual(p['hybrid']['bodies'][0]['native_target'],'r')
        self.assertEqual(doc,before)
        doc['features'][3]['distance']=8
        q=preview(doc)
        self.assertAlmostEqual(q['hybrid']['bodies'][0]['volume'],p['hybrid']['bodies'][0]['volume'],places=5)
        self.assertAlmostEqual(q['hybrid']['cad_bounds'][1][2],8,places=5)
        self.assertEqual(body['source'],before['features'][-1]['source'])
