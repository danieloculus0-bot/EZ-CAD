"""Hidden lines that coincide with visible lines are suppressed (ASME Y14.2)."""
import math
import unittest

from ezcad.drawing_projection import project_edges, suppress_coincident_hidden
from ezcad.drawing_sheet import VIEWS
from ezcad.kernel import rebuild

IN = 25.4


def block(*features):
    return {'version': 1, 'units': 'in', 'features': [
        {'id': 's', 'type': 'sketch', 'kind': 'rectangle', 'plane': 'XY', 'offset': 0, 'x': 0, 'y': 0, 'w': 2*IN, 'h': IN},
        {'id': 'e', 'type': 'extrude', 'sketch': 's', 'distance': .5*IN, 'operation': 'join'}, *features]}


def on_visible(point, visible, tol=1e-6):
    from ezcad.drawing_projection import _segment_distance
    return any(_segment_distance(point, line[i], line[i+1]) <= tol for line in visible for i in range(len(line)-1))


class CoincidentHidden(unittest.TestCase):
    def test_block_principal_views_have_no_hidden_edges(self):
        shape = rebuild(block())
        for name in ('TOP', 'FRONT', 'RIGHT'):
            self.assertEqual(project_edges([shape], VIEWS[name])['hidden'], [], name)
        self.assertTrue(project_edges([shape], VIEWS['ISO'])['hidden'])

    def test_blind_hole_stays_hidden_in_side_view_and_no_hidden_on_visible(self):
        shape = rebuild(block({'id': 'h', 'type': 'hole', 'x': 0, 'y': 0, 'offset': .5*IN, 'diameter': .25*IN, 'depth': .3*IN}))
        front = project_edges([shape], VIEWS['FRONT'])
        xs = sorted({round(p[0], 6) for line in front['hidden'] for p in line})
        self.assertIn(round(-.125*IN, 6), xs)
        self.assertIn(round(.125*IN, 6), xs)
        for name in VIEWS:
            paths = project_edges([shape], VIEWS[name])
            for line in paths['hidden']:
                for a, b in zip(line, line[1:]):
                    mid = ((a[0]+b[0])/2, (a[1]+b[1])/2)
                    self.assertFalse(on_visible(mid, paths['visible'], 1e-7) and on_visible(a, paths['visible'], 1e-7)
                                     and on_visible(b, paths['visible'], 1e-7), name)

    def test_partial_overlap_keeps_uncovered_portion(self):
        visible = [[(0, 0), (4, 0)]]
        hidden = [[(-2, 0), (6, 0)], [(1, 1), (3, 1)]]
        out = suppress_coincident_hidden(visible, hidden)
        spans = sorted(tuple(sorted((round(a[0], 9), round(b[0], 9)))) for a, b in (l for l in out if l[0][1] == 0))
        self.assertEqual(spans, [(-2, 0), (4, 6)])
        self.assertIn([(1, 1), (3, 1)], out)

    def test_coincident_sampled_curve_removed(self):
        circle = lambda n, phase: [(math.cos(phase+2*math.pi*i/n), math.sin(phase+2*math.pi*i/n)) for i in range(n+1)]
        self.assertEqual(suppress_coincident_hidden([circle(64, 0)], [circle(64, .03)]), [])
        concentric = [[(1.5*x, 1.5*y) for x, y in circle(64, 0)]]
        self.assertEqual(suppress_coincident_hidden([circle(64, 0)], concentric), concentric)


    def test_wireframe_omits_end_on_edges(self):
        import re
        from ezcad.drawing_sheet import render_sheet
        model = block({'id': 'h', 'type': 'hole', 'x': 0, 'y': 0, 'offset': .5*IN, 'diameter': .25*IN, 'depth': .3*IN})
        svg = render_sheet(model, {'part': rebuild(model)}, display_mode='wireframe')
        svg = svg if isinstance(svg, str) else svg['svg']
        lines = re.findall(r'data-edge="wireframe" points="([^"]+)"|points="([^"]+)"[^>]*data-edge="wireframe"', svg)
        self.assertTrue(lines)
        for pair in lines:
            pts = (pair[0] or pair[1]).split()
            self.assertGreater(len(set(pts)), 1, pts)


    def test_center_marks_on_end_view_holes_only(self):
        from xml.etree import ElementTree as ET
        from ezcad.drawing_sheet import render_sheet
        model = block({'id': 'h', 'type': 'hole', 'x': .5*IN, 'y': 0, 'offset': .5*IN, 'diameter': .25*IN, 'depth': .3*IN,
                       'hole_kind': 'counterbore', 'head_diameter': .44*IN, 'head_depth': .1*IN})
        result = render_sheet(model, {'part': rebuild(model)}, scale=1)
        root = ET.fromstring(result['svg'] if isinstance(result, dict) else result)
        marks = [e for e in root.iter() if e.get('data-auto-center-mark')]
        # One concentric counterbore = one mark (cross + four extensions) in TOP only.
        self.assertEqual({e.get('data-auto-center-mark') for e in marks}, {'TOP'})
        self.assertEqual(len(marks), 6)
        xs = [float(e.get(k)) for e in marks for k in ('x1', 'x2')]
        span = max(xs) - min(xs)
        # Extensions reach 1/16 in past the 0.44 in head at 1:1.
        self.assertAlmostEqual(span, .44 + 2*.0625, places=6)


if __name__ == '__main__':
    unittest.main()
