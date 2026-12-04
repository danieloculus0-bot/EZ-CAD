"""Regression for independent sweep targets and retained path dependencies."""
import base64
import copy
import json
import unittest
import trimesh
from ezcad.hybrid import preview
from ezcad.hybrid_targets import options


class SweepTargetRegression(unittest.TestCase):
    def test_path_target_roundtrip_and_independent_edit(self):
        raw = trimesh.creation.box(extents=[10,10,10]).export(file_type='stl')
        doc = dict(version=1, units='in', features=[
            dict(id='mesh',type='mesh_body',format='stl',
                 source=base64.b64encode(raw).decode(),size_mm=10),
            dict(id='profile',type='sketch',kind='rectangle',plane='XY',
                 x=0,y=0,w=4,h=4,offset=0),
            dict(id='route',type='path',path=[[0,0,0],[0,0,8]],curve='polyline'),
            dict(id='sweep',type='sweep',sketch='profile',path_id='route',operation='join'),
            dict(id='far',type='sketch',kind='rectangle',plane='XY',
                 x=30,y=0,w=4,h=4,offset=0),
            dict(id='extrude',type='extrude',sketch='far',distance=5)])
        targets = {x['id']:x for x in options(doc)}
        self.assertEqual(set(targets), {'sweep','extrude'})
        self.assertAlmostEqual(targets['sweep']['volume_mm3'],128,places=5)
        doc['features'][0].update(mesh_operation='intersection',native_target='sweep')
        snapshot=copy.deepcopy(doc)
        result=preview(doc)
        self.assertAlmostEqual(result['hybrid']['bodies'][0]['volume'],128,places=3)
        self.assertEqual(doc,snapshot)
        reopened=json.loads(json.dumps(doc))
        reopened['features'][-1]['distance']=7
        self.assertAlmostEqual(preview(reopened)['hybrid']['bodies'][0]['volume'],128,places=3)
        self.assertAlmostEqual({x['id']:x for x in options(reopened)}['extrude']['volume_mm3'],112,places=5)
        reopened['features'][2]['path'][1][2]=6
        self.assertAlmostEqual(preview(reopened)['hybrid']['bodies'][0]['volume'],96,places=3)
        self.assertEqual(reopened['features'][0]['source'],snapshot['features'][0]['source'])
