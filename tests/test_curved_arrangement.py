import math
import unittest
from ezcad.curved_arrangement import detect_curved_regions
from ezcad.regions import extrude_regions

class CurvedArrangement(unittest.TestCase):
    def test_circle_split_and_union(self):
        entities=[{'circle':[0,0,10]},[[-10,0],[10,0]]]
        rows=detect_curved_regions(entities)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows,detect_curved_regions(list(reversed(entities))))
        s={'regions':rows,'region_partition':True}
        for row in rows:
            part=extrude_regions(s,[row['id']],3)
            self.assertAlmostEqual(part.Volume(),150*math.pi,places=5)
            self.assertTrue(any(f.geomType()=='CYLINDER' for f in part.Faces()))
        full=extrude_regions(s,[r['id'] for r in rows],3)
        self.assertEqual(len(full.Solids()),1)
        self.assertAlmostEqual(full.Volume(),300*math.pi,places=5)

    def test_overlapping_circles(self):
        rows=detect_curved_regions([{'circle':[0,0,10]},{'circle':[8,0,10]}])
        self.assertEqual(len(rows),3)
        s={'regions':rows,'region_partition':True}
        parts=[extrude_regions(s,[r['id']],1) for r in rows]
        lens=200*math.acos(.4)-4*math.sqrt(400-64)
        self.assertAlmostEqual(sum(p.Volume() for p in parts),200*math.pi-lens,places=5)

    def test_arc_and_chord(self):
        rows=detect_curved_regions([{'arc':[[-10,0],[0,10],[10,0]]},[[-10,0],[10,0]]])
        self.assertEqual(len(rows),1)
        part=extrude_regions({'regions':rows,'region_partition':True},[rows[0]['id']],2)
        self.assertAlmostEqual(part.Volume(),100*math.pi,places=5)

    def test_unused_curve_rejected(self):
        with self.assertRaisesRegex(ValueError,'Open or unused'):
            detect_curved_regions([{'circle':[0,0,10]},[[-12,0],[12,0]]])
