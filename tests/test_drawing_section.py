import math
import unittest
import cadquery as cq
from ezcad.drawing_section import section_view

TOP = ((1,0,0),(0,1,0))
FRONT = ((1,0,0),(0,0,1))


class DrawingSectionTests(unittest.TestCase):
    def test_through_hole_hatch_excludes_void(self):
        solid = cq.Workplane('XY').box(20,20,10).faces('>Z').workplane().hole(6).val()
        before = solid.Volume()
        result = section_view([solid],TOP,0,spacing_mm=1)
        self.assertAlmostEqual(result['cut_area_mm2'],400-9*math.pi,places=6)
        self.assertTrue(result['visible'])
        self.assertTrue(result['hatch'])
        for a,b in result['hatch']:
            for i in range(21):
                p = [u+(v-u)*i/20 for u,v in zip(a,b)]
                self.assertGreaterEqual(math.hypot(*p),3-1e-7)
                self.assertLessEqual(max(abs(v) for v in p),10+1e-7)
        self.assertAlmostEqual(solid.Volume(),before,places=7)

    def test_translated_front_section(self):
        solid = cq.Workplane('XY').box(20,10,8).val().translate((30,40,50))
        result = section_view([solid],FRONT,-40,spacing_mm=2)
        self.assertAlmostEqual(result['cut_area_mm2'],160,places=6)
        points = [p for path in result['visible'] for p in path]
        for i,(lo,hi) in enumerate(((20,40),(46,54))):
            self.assertAlmostEqual(min(p[i] for p in points),lo,places=6)
            self.assertAlmostEqual(max(p[i] for p in points),hi,places=6)

    def test_retained_background_and_removed_foreground(self):
        middle = cq.Workplane('XY').box(10,10,10).val()
        rear = cq.Workplane('XY').box(4,4,2).val().translate((12,0,-6))
        front = rear.translate((20,0,12))
        result = section_view([middle,rear,front],TOP,0)
        self.assertAlmostEqual(result['cut_area_mm2'],100,places=6)
        self.assertAlmostEqual(max(p[0] for path in result['visible'] for p in path),14,places=6)

    def test_reject_tangent_outside_and_budget(self):
        solid = cq.Workplane('XY').box(20,20,10).val()
        for offset in (-5,5,6):
            with self.assertRaisesRegex(ValueError,'does not cross'):
                section_view([solid],TOP,offset)
        with self.assertRaisesRegex(ValueError,'budget'):
            section_view([solid],TOP,0,spacing_mm=.1,max_hatch_lines=2)
        with self.assertRaisesRegex(ValueError,'spacing'):
            section_view([solid],TOP,0,spacing_mm=0)
