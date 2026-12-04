import unittest
from types import SimpleNamespace
from ezcad.motion import collisions,scan
class FakeShape:
    def BoundingBox(self):
        return SimpleNamespace(xmin=0,xmax=1,ymin=0,ymax=1,zmin=0,zmax=1)
    def intersect(self,other):
        return SimpleNamespace(Volume=lambda:float('nan'))
class FinalMotionPolish(unittest.TestCase):
    def test_invalid_interference_not_reported_as_clear(self):
        with self.assertRaisesRegex(ValueError,'Invalid interference'):collisions({'a':FakeShape(),'b':FakeShape()})
    def test_scan_uses_exact_endpoints(self):
        class A:
            parts={'joint':(None,None,'slider')}
            def travel_limits(self,d):return (-100,100)
            def frames(self,v):return {},v
            def pose(self,v):return {}
        start,end=-.3,.1
        r=scan(A(),'joint',start,end,11)
        self.assertEqual(r['frames'][0]['value'],start)
        self.assertEqual(r['frames'][-1]['value'],end)
        self.assertEqual(r['interfering_frames'],0)
        self.assertIsNone(r['worst_interference'])
