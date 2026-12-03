import base64
import copy
import json
import math
import unittest
import numpy as np
import trimesh
from ezcad.hybrid import load_body, preview
from ezcad.hybrid_dowels import dowel_cut, dowel_side
from ezcad.hybrid_edits import topology_key, translate_region


def spec(**changes):
    return {**dict(center_mm=[0,0],diameter_mm=4,depth_mm=3,clearance_mm=.2),**changes}


class DowelConnectors(unittest.TestCase):
    def test_closed_mating_bodies_and_pin(self):
        mesh=trimesh.creation.box(extents=[20]*3)
        original=topology_key(mesh)
        area=16*(2+.2/math.cos(math.pi/32))**2*math.sin(2*math.pi/32)
        pin_area=16*4*math.sin(2*math.pi/32)
        for axis in range(3):
            a,b,pin=dowel_cut(mesh,axis,0,[spec()])
            self.assertTrue(all(p.is_volume for p in (a,b,pin)))
            np.testing.assert_allclose([a.volume,b.volume,pin.volume],
                                       [4000-area*3.2,4000-area*3.2,pin_area*6],atol=.001)
            self.assertAlmostEqual(pin.extents[axis],6)
            self.assertAlmostEqual(pin.extents[(axis+1)%3],4)
            transverse=next(i for i in range(3) if i!=axis)
            self.assertGreater(pin.bounds[0,transverse],mesh.bounds[1,transverse])
        self.assertEqual(topology_key(mesh),original)

    def test_multiple_dowels_and_validation(self):
        mesh=trimesh.creation.box(extents=[20]*3)
        a,b,p,q=dowel_cut(mesh,2,0,[spec(center_mm=[-5,0]),spec(center_mm=[5,0])])
        self.assertAlmostEqual(a.volume,3903.225036,places=3)
        self.assertAlmostEqual(b.volume,3903.225036,places=3)
        self.assertGreater(q.bounds[0,0],p.bounds[1,0])
        for bad in ([spec(),spec()],[spec(center_mm=[9,0])],[spec(depth_mm=12)],[spec(clearance_mm=-1)]):
            with self.assertRaises(ValueError):
                dowel_cut(mesh,2,0,bad)
        with self.assertRaises(ValueError):
            dowel_side(mesh,2,0,[spec()],'dowel',1)

    def test_roundtrip_and_pin_edit(self):
        raw=trimesh.creation.box(extents=[20]*3).export(file_type='stl')
        f=dict(id='mesh',type='mesh_body',format='stl',source=base64.b64encode(raw).decode(),size_mm=20)
        m,digest=load_body(f)
        children=[]
        for i,side in enumerate(['negative','positive','dowel']):
            child=copy.deepcopy(f)
            child['id']='mesh'+str(i)
            edit=dict(type='plane_cut',axis=2,offset_mm=10,side=side,connector_type='dowel',
                      connectors=[spec()],topology=topology_key(m))
            if side=='dowel':
                edit['pin_index']=0
            child['mesh_edits']=[edit]
            children.append(child)
        doc=dict(version=1,units='in',features=children)
        reopened=json.loads(json.dumps(doc))
        a,b,p=preview(reopened)['hybrid']['bodies']
        self.assertAlmostEqual(a['volume'],3951.612518,places=3)
        self.assertAlmostEqual(b['volume'],3951.612518,places=3)
        self.assertAlmostEqual(p['volume'],74.914684,places=3)
        self.assertTrue(all(load_body(c)[1]==digest for c in reopened['features']))
        pin,_=load_body(reopened['features'][2])
        edited=translate_region(reopened,'mesh2','vertex',list(range(len(pin.vertices))),[0,0,2])
        moved,_=load_body(edited['features'][2])
        np.testing.assert_allclose(moved.bounds,pin.bounds+[0,0,2],atol=1e-7)
        self.assertEqual(edited['features'][:2],reopened['features'][:2])
        self.assertEqual(doc,reopened)
