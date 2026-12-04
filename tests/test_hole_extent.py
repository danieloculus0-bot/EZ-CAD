"""Holes that start at the part surface and run Through All follow upstream
thickness changes; legacy absolute holes keep their stored meaning."""
import json
import math
import unittest

from ezcad.drawing_hole_references import references
from ezcad.kernel import rebuild

IN = 25.4
R = 0.125  # 1/4 in drill


def plate(t, *features, w=4, h=2):
    return dict(version=1, units='in', features=[
        dict(type='sketch', id='s', kind='rectangle', x=0, y=0, w=w * IN, h=h * IN),
        dict(type='extrude', id='e', sketch='s', distance=t * IN), *features])


def hole(**kw):
    base = dict(type='hole', id='h', x=-1.5 * IN, y=0, offset=0.5 * IN, diameter=2 * R * IN,
                depth=0.5 * IN, start='surface', extent='through_all')
    return base | kw


def vol(model):
    return rebuild(model).Volume() / IN ** 3


class FollowsThickness(unittest.TestCase):
    def test_through_all_follows_thickness_changes(self):
        for t in (0.25, 0.5, 0.625, 1.5):
            with self.subTest(t=t):
                self.assertAlmostEqual(vol(plate(t, hole())), 8 * t - math.pi * R ** 2 * t, places=9)
                [bore] = references(plate(t, hole()))['references']
                self.assertAlmostEqual(bore['cylindrical_span_in'], t, places=9)
                self.assertTrue(bore['through'])
                self.assertAlmostEqual(bore['center_mm'][2], t * IN, places=6)

    def test_legacy_absolute_hole_is_unchanged(self):
        legacy = {k: v for k, v in hole().items() if k not in ('start', 'extent')}
        # Stored offset 0.5 in, depth 0.5 in: a 1 in plate gets a blind
        # pocket from below the top surface, exactly as before.
        self.assertAlmostEqual(vol(plate(1.0, legacy)), 8 - math.pi * R ** 2 * 0.5, places=9)
        self.assertEqual(json.loads(json.dumps(legacy)), legacy)

    def test_blind_depth_measured_from_surface(self):
        for t in (0.5, 1.0):
            with self.subTest(t=t):
                m = plate(t, hole(extent='distance', depth=0.3 * IN))
                self.assertAlmostEqual(vol(m), 8 * t - math.pi * R ** 2 * 0.3, places=9)
                [bore] = references(m)['references']
                self.assertAlmostEqual(bore['cylindrical_span_in'], 0.3, places=9)
                self.assertFalse(bore['through'])

    def test_through_all_from_explicit_plane(self):
        # Entry plane at 0.25 in: cuts from that plane down through the part.
        m = plate(1.0, hole(start='plane', offset=0.25 * IN))
        self.assertAlmostEqual(vol(m), 8 - math.pi * R ** 2 * 0.25, places=9)

    def test_stepped_part_enters_at_local_surface(self):
        boss = [dict(type='sketch', id='b', kind='circle', x=-1.5 * IN, y=0, r=0.5 * IN, offset=0.5 * IN),
                dict(type='extrude', id='eb', sketch='b', distance=0.5 * IN)]
        m = plate(0.5, *boss, hole())
        expected = 4 + math.pi * 0.25 * 0.5 - math.pi * R ** 2 * 1.0
        self.assertAlmostEqual(vol(m), expected, places=9)
        [bore] = references(m)['references']
        self.assertAlmostEqual(bore['center_mm'][2], 1.0 * IN, places=6)

    def test_patterned_counterbore_through_all(self):
        cb = hole(hole_kind='counterbore', head_diameter=0.44 * IN, head_depth=0.25 * IN)
        pattern = dict(type='linear_pattern', id='p', source='h', axis='X', spacing=3 * IN, count=2)
        for t in (0.75, 1.0):
            with self.subTest(t=t):
                expected = 8 * t - 2 * (math.pi * R ** 2 * (t - 0.25) + math.pi * 0.22 ** 2 * 0.25)
                self.assertAlmostEqual(vol(plate(t, cb, pattern)), expected, places=9)

    def test_patterned_copy_reaches_higher_surface(self):
        # The copy lands on a raised boss; the through hole still passes.
        boss = [dict(type='sketch', id='b', kind='circle', x=1.5 * IN, y=0, r=0.5 * IN, offset=0.5 * IN),
                dict(type='extrude', id='eb', sketch='b', distance=0.5 * IN)]
        pattern = dict(type='linear_pattern', id='p', source='h', axis='X', spacing=3 * IN, count=2)
        m = plate(0.5, *boss, hole(), pattern)
        expected = 4 + math.pi * 0.25 * 0.5 - math.pi * R ** 2 * (0.5 + 1.0)
        self.assertAlmostEqual(vol(m), expected, places=9)

    def _axis_hits(self, shape, x):
        from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
        from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
        inter = BRepIntCurveSurface_Inter()
        inter.Init(shape.wrapped, gp_Lin(gp_Pnt(x, 0, 0), gp_Dir(0, 0, 1)), 1e-7)
        out = []
        while inter.More():
            out.append(round(inter.W() / IN, 6)); inter.Next()
        return sorted(out)

    def test_patterned_counterbore_recessed_into_raised_boss(self):
        # The seed sits on the 0.5 in plate; the copy lands on a boss whose
        # top is at 1.0 in. The copy's head must be a recess at the boss
        # top, not a void buried at the seed's height inside the boss.
        boss = [dict(type='sketch', id='b', kind='circle', x=1.5 * IN, y=0, r=0.5 * IN, offset=0.5 * IN),
                dict(type='extrude', id='eb', sketch='b', distance=0.5 * IN)]
        cb = hole(hole_kind='counterbore', head_diameter=0.44 * IN, head_depth=0.25 * IN)
        for pattern in (dict(type='linear_pattern', id='p', source='h', axis='X', spacing=3 * IN, count=2),
                        dict(type='circular_pattern', id='p', source='h', axis='Z', angle=180, count=2)):
            with self.subTest(pattern=pattern['type']):
                shape = rebuild(plate(0.5, *boss, cb, pattern))
                self.assertEqual(self._axis_hits(shape, -1.3 * IN), [0.0, 0.25])
                self.assertEqual(self._axis_hits(shape, 1.7 * IN), [0.0, 0.75])
                self.assertEqual(self._axis_hits(shape, 1.6 * IN), [])
                expected = 4 + math.pi * .25 * .5 - math.pi * .22 ** 2 * .5 - math.pi * R ** 2 * (.25 + .75)
                self.assertAlmostEqual(shape.Volume() / IN ** 3, expected, places=9)

    def test_patterned_countersink_on_raised_boss(self):
        boss = [dict(type='sketch', id='b', kind='circle', x=1.5 * IN, y=0, r=0.5 * IN, offset=0.5 * IN),
                dict(type='extrude', id='eb', sketch='b', distance=0.5 * IN)]
        cs = hole(hole_kind='countersink', head_diameter=0.5 * IN, included_angle=90)
        pattern = dict(type='linear_pattern', id='p', source='h', axis='X', spacing=3 * IN, count=2)
        shape = rebuild(plate(0.5, *boss, cs, pattern))
        # At r = 0.2 in a 90-degree countersink of 0.5 in diameter is 0.05 in deep.
        self.assertEqual(self._axis_hits(shape, -1.3 * IN), [0.0, 0.45])
        self.assertEqual(self._axis_hits(shape, 1.7 * IN), [0.0, 0.95])

    def test_equation_driven_thickness(self):
        m = plate(0.5, hole())
        m['parameters'] = {'W': {'feature': 's', 'field': 'w', 'expression': ''},
                           'T': {'feature': 'e', 'field': 'distance', 'expression': 'W/8'}}
        m['features'][0]['w'] = 6 * IN
        self.assertAlmostEqual(vol(m), 6 * 2 * 0.75 - math.pi * R ** 2 * 0.75, places=9)

    def test_missing_input_is_named(self):
        with self.assertRaisesRegex(ValueError, 'Missing required value: included angle'):
            rebuild(plate(0.5, hole(hole_kind='countersink', head_diameter=0.5 * IN)))

    def test_errors(self):
        with self.assertRaisesRegex(ValueError, 'does not lie over the solid'):
            rebuild(plate(0.5, hole(x=10 * IN)))
        with self.assertRaisesRegex(ValueError, 'Hole start'):
            rebuild(plate(0.5, hole(start='face')))
        with self.assertRaisesRegex(ValueError, 'termination'):
            rebuild(plate(0.5, hole(extent='to_face')))
        with self.assertRaisesRegex(ValueError, 'starts below the solid'):
            rebuild(plate(0.5, hole(start='plane', offset=-1 * IN)))


if __name__ == '__main__':
    unittest.main()
