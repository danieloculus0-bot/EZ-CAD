import base64
import copy
import json
import math
import unittest
import numpy as np
import trimesh
from ezcad.hybrid import load_body, preview
from ezcad.hybrid_connectors import connected_cut
from ezcad.hybrid_edits import topology_key


def spec(**kwargs):
    return dict(center_mm=[0,0],diameter_mm=4,depth_mm=3,clearance_mm=.2,**kwargs) if not kwargs else {**spec(),**kwargs}


class CutConnectors(unittest.TestCase):
    def test_plug_and_socket_all_axes(self):
        mesh=trimesh.creation.box(extents=[20]*3)
        key=topology_key(mesh)
        r=2
        area=16*r*r*math.sin(2*math.pi/32)
        socket_area=16*(r+.2/math.cos(math.pi/32))**2*math.sin(2*math.pi/32)
        for axis in range(3):
            a,b=connected_cut(mesh,axis,0,[spec()])
            self.assertTrue(a.is_volume and b.is_volume)
            self.assertAlmostEqual(a.volume,4000+area*3,places=3)
            self.assertAlmostEqual(b.volume,4000-socket_area*3.2,places=3)
            self.assertAlmostEqual(a.bounds[1,axis],3)
            self.assertAlmostEqual(b.bounds[0,axis],0)
        self.assertEqual(topology_key(mesh),key)

    def test_multiple_plugs_and_invalid_placements(self):
        mesh=trimesh.creation.box(extents=[20]*3)
        a,b=connected_cut(mesh,2,0,[spec(center_mm=[-5,0]),spec(center_mm=[5,0])])
        self.assertTrue(a.is_volume and b.is_volume)
        self.assertAlmostEqual(a.volume,4074.91468,places=3)
        self.assertAlmostEqual(b.volume,3903.22504,places=3)
        for bad in ([spec(),spec()],[spec(center_mm=[9,0])],[spec(depth_mm=12)],[spec(clearance_mm=-1)]):
            with self.assertRaises(ValueError):
                connected_cut(mesh,2,0,bad)

    def test_explicit_document_roundtrip(self):
        raw=trimesh.creation.box(extents=[20]*3).export(file_type='stl')
        f=dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=20)
        m,digest=load_body(f)
        children=[]
        for i,side in enumerate(['negative','positive']):
            child=copy.deepcopy(f)
            child['id']='mesh' if i==0 else 'mesh2'
            child['mesh_edits']=[dict(type='plane_cut',axis=2,offset_mm=10,side=side,
                                     connectors=[spec()],topology=topology_key(m))]
            children.append(child)
        doc=dict(version=1,units='in',features=children)
        reopened=json.loads(json.dumps(doc))
        a,b=preview(reopened)['hybrid']['bodies']
        self.assertAlmostEqual(a['volume'],4037.45734,places=3)
        self.assertAlmostEqual(b['volume'],3951.61252,places=3)
        self.assertTrue(a['watertight'] and b['watertight'])
        self.assertTrue(all(load_body(c)[1]==digest for c in reopened['features']))
        self.assertEqual(reopened,doc)
