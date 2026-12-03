import copy
import unittest
import cadquery as cq
from ezcad.drawing_break import clip_side, draw_break, validate_break


class BreakTests(unittest.TestCase):
    def test_clip_both_sides(self):
        paths = [[(-5,0),(5,0)], [(1,1),(3,3)], [(4,0),(2,2)]]
        self.assertEqual(clip_side(paths,-2,True), [[(-5,0),(-2,0)]])
        self.assertEqual(clip_side(paths,2,False), [[(2,0),(5,0)],[(2,2),(3,3)],[(4,0),(2,2)]])

    def test_real_long_solid_and_unmodified_source(self):
        solid = cq.Workplane('XY').box(254,12.7,6.35).val()
        paths = [[e.positionAt(i).toTuple()[:2] for i in (0,1)] for e in solid.Edges()]
        projected = {'TOP': (paths, [], (-127,-6.35),(127,6.35))}
        before = copy.deepcopy(projected)
        elements, labels = [], []
        spec = validate_break(dict(view='TOP',start_in=-4,end_in=4,scale=1))
        draw_break(lambda tag,**a:elements.append((tag,a)),lambda *a,**k:labels.append((a,k)),
                   spec,projected,{'ISO':(0,0,3,2)},'visible')
        marks = [a for _,a in elements if 'data_break_mark' in a]
        self.assertEqual(len(marks),2)
        paths = [a['points'] for _,a in elements if a.get('data_view')=='BREAK']
        pts = [tuple(map(float,p.split(','))) for path in paths for p in path.split()]
        self.assertAlmostEqual(max(p[0] for p in pts)-min(p[0] for p in pts),2.16)
        self.assertAlmostEqual(max(p[1] for p in pts)-min(p[1] for p in pts),.5)
        self.assertTrue(all(p[0] <= 1.42+1e-8 or p[0] >= 1.58-1e-8 for p in pts))
        self.assertTrue(any('10.000 in FULL (REF)' in a for a,_ in labels))
        self.assertEqual(projected,before)
        self.assertAlmostEqual(solid.Volume(),254*12.7*6.35)
        with self.assertRaisesRegex(ValueError,'scale does not fit'):
            draw_break(lambda *a,**k:None,lambda *a,**k:None,dict(spec,scale=10),projected,{'ISO':(0,0,3,2)},'visible')

    def test_invalid(self):
        base=dict(view='TOP',start_in=-4,end_in=4,scale=1)
        for change in ({'view':'ISO'},{'start_in':4},{'scale':False},{'end_in':float('nan')}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_break(dict(base,**change))
