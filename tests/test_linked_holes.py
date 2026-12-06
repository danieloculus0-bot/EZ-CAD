"""Linked hole centers follow the actual source sketch during native rebuild."""
import math
import unittest
from ezcad.kernel import rebuild

class LinkedHoleTests(unittest.TestCase):
    def document(self):
        return dict(version=1,units='mm',features=[
            dict(id='plate',type='sketch',kind='rectangle',plane='XY',x=0,y=0,w=50,h=30),
            dict(id='base',type='extrude',sketch='plate',distance=10,operation='join'),
            dict(id='locations',type='sketch',kind='regions',plane='XY',offset=10,
                 regions=[dict(id='a',outer=dict(circle=[-10,0,1]),holes=[]),
                          dict(id='b',outer=dict(circle=[10,0,1]),holes=[])],
                 region_entities=[dict(circle=[-10,0,1]),dict(circle=[10,0,1])]),
            *[dict(id='h'+str(i),type='hole',hole_kind='plain',plane='XY',x=0,y=0,
                   offset=10,diameter=4,depth=10,start='surface',extent='through_all',
                   center_ref=dict(sketch='locations',index=i)) for i in range(2)]])
    def test_linked_centers_and_thickness(self):
        import cadquery as cq
        doc=self.document()
        receipt={}
        shape=rebuild(doc,holes=receipt)
        self.assertTrue(shape.isValid())
        self.assertAlmostEqual(shape.Volume(),15000-80*math.pi,places=5)
        self.assertEqual(receipt['h0']['x'],-10)
        self.assertEqual(receipt['h1']['x'],10)
        doc['features'][2]['region_entities'][1]['circle'][0]=16
        doc['features'][2]['regions'][1]['outer']['circle'][0]=16
        doc['features'][1]['distance']=15
        receipt={}
        shape=rebuild(doc,holes=receipt)
        self.assertAlmostEqual(shape.Volume(),22500-120*math.pi,places=5)
        self.assertEqual(receipt['h1']['x'],16)
        self.assertFalse(shape.isInside(cq.Vector(16,0,7),1e-7))
        self.assertTrue(shape.isInside(cq.Vector(10,0,7),1e-7))
    def test_missing_reference_rejected(self):
        doc=self.document()
        doc['features'][-1]['center_ref']['index']=99
        with self.assertRaises(ValueError):
            rebuild(doc)
