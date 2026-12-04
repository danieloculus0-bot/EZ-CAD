"""Socket and flat head cap screw presets: published values and real holes."""
import math
import unittest

from ezcad.kernel import rebuild
from ezcad.native_hole_callouts import hole_standards, model_callouts
from ezcad.screw_heads import FHCS_INCH, FHCS_METRIC, SHCS_INCH, SHCS_METRIC, head_catalog

IN = 25.4


def presets():
    return {r['id']: r for r in head_catalog()}


class PublishedValues(unittest.TestCase):
    def test_spot_values(self):
        p = presets()
        # Inch SHCS counterbore (Machinery's Handbook / ASME B18.3).
        for key, dia, depth in (('#10 SHCS', 3 / 8, .190), ('1/4 SHCS', 7 / 16, .250),
                                ('1/2 SHCS', 13 / 16, .500), ('3/4 SHCS', 1 + 3 / 16, .750)):
            self.assertAlmostEqual(p[key]['head_diameter_mm'], dia * IN, places=9)
            self.assertAlmostEqual(p[key]['head_depth_mm'], depth * IN, places=9)
        # Metric SHCS counterbore (ASME B18.3.1M), depth = ISO 4762 k max = d.
        for key, dia, depth in (('M3 SHCS', 6.5, 3), ('M6 SHCS', 11.25, 6), ('M10 SHCS', 17.25, 10)):
            self.assertAlmostEqual(p[key]['head_diameter_mm'], dia)
            self.assertAlmostEqual(p[key]['head_depth_mm'], depth)
        # Flat heads: ASME B18.3 82 deg, ISO 10642 90 deg.
        self.assertAlmostEqual(p['1/4 FHCS']['head_diameter_mm'], .531 * IN)
        self.assertEqual(p['1/4 FHCS']['included_angle'], 82.0)
        self.assertAlmostEqual(p['M6 FHCS']['head_diameter_mm'], 13.44)
        self.assertEqual(p['M6 FHCS']['included_angle'], 90.0)
        # Drill comes from the clearance tables.
        self.assertAlmostEqual(p['1/4 SHCS']['drill_mm'], .281 * IN)
        self.assertAlmostEqual(p['M6 SHCS']['drill_mm'], 6.6)
        self.assertIsNone(p['1 SHCS']['drill_mm'])
        self.assertEqual(p['1/4 SHCS']['label'], '1/4 · C’BORE Ø7/16 × .250')

    def test_tables_are_self_consistent(self):
        from ezcad.screw_heads import fraction_in
        sizes = list(SHCS_INCH)
        dias = [fraction_in(SHCS_INCH[s][0]) for s in sizes]
        self.assertEqual(dias, sorted(dias))
        for d, x in SHCS_METRIC.items():
            self.assertGreater(x, 1.5 * d)  # counterbore clears the head
        for d, (dk, k) in FHCS_METRIC.items():
            self.assertLess(k, d)
        for s, (a, h) in FHCS_INCH.items():
            self.assertGreater(a, 2 * h)
        rows = head_catalog()
        self.assertEqual(len({r['id'] for r in rows}), len(rows))
        self.assertIn('heads', hole_standards())


class Geometry(unittest.TestCase):
    def plate(self, t, hole):
        return dict(version=1, units='in', features=[
            dict(type='sketch', id='s', kind='rectangle', x=0, y=0, w=4 * IN, h=2 * IN),
            dict(type='extrude', id='e', sketch='s', distance=t * IN),
            dict(type='hole', id='h', x=-1.5 * IN, y=0, offset=0, depth=1, start='surface',
                 extent='through_all', **hole)])

    def test_every_preset_cuts_a_valid_hole(self):
        for r in head_catalog():
            if r['drill_mm'] is None:
                continue
            with self.subTest(preset=r['id']):
                hole = dict(diameter=r['drill_mm'], hole_kind=r['kind'], head_diameter=r['head_diameter_mm'])
                if r['kind'] == 'counterbore':
                    hole['head_depth'] = r['head_depth_mm']
                    t = max(.5, 2 * r['head_depth_mm'] / IN)
                else:
                    hole['included_angle'] = r['included_angle']
                    t = max(.5, 2 * r['head_height_mm'] / IN)
                width = max(4, 3 + 2 * r['head_diameter_mm'] / IN)
                m = self.plate(t, hole)
                m['features'][0]['w'] = width * IN
                m['features'][0]['h'] = max(2, 2 * r['head_diameter_mm'] / IN) * IN
                holes = {}
                shape = rebuild(m, holes=holes)
                self.assertTrue(shape.isValid())
                [row] = model_callouts(m, shape, holes)
                self.assertNotIn('error', row)
                self.assertTrue(row['through'])

    def test_quarter_inch_shcs_volume(self):
        p = presets()['1/4 SHCS']
        shape = rebuild(self.plate(.5, dict(diameter=p['drill_mm'], hole_kind='counterbore',
                                            head_diameter=p['head_diameter_mm'], head_depth=p['head_depth_mm'])))
        expected = 4 - (math.pi * (.281 / 2) ** 2 * .25 + math.pi * (7 / 32) ** 2 * .25)
        self.assertAlmostEqual(shape.Volume() / IN ** 3, expected, places=9)


if __name__ == '__main__':
    unittest.main()
