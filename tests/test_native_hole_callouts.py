"""Hole and thread callouts generated from native hole features.

Each generated callout is read back by the strict drawing-callout parser and
must reproduce the native values: the text is an engineering statement, not
a decoration.
"""
import unittest

from ezcad.hole_callouts import parse_hole_callout
from ezcad.kernel import preview, rebuild
from ezcad.native_hole_callouts import (callout, clearance_catalog, hole_standards, length, model_callouts,
                                        thread_catalog, thread_designation)

IN = 25.4


def plate(t, *features, units='in'):
    return dict(version=1, units=units, features=[
        dict(type='sketch', id='s', kind='rectangle', x=0, y=0, w=4 * IN, h=2 * IN),
        dict(type='extrude', id='e', sketch='s', distance=t * IN), *features])


def hole(**kw):
    return dict(type='hole', id='h', x=-1.5 * IN, y=0, offset=.5 * IN, diameter=.25 * IN,
                depth=.5 * IN, start='surface', extent='through_all') | kw


def callouts(model):
    holes = {}
    shape = rebuild(model, holes=holes)
    return model_callouts(model, shape, holes)


class Text(unittest.TestCase):
    def check(self, model, text, units=None, **expected):
        [row] = callouts(model)
        self.assertEqual(row['text'], text)
        parsed = parse_hole_callout(text, units or model['units'])
        self.assertIsNotNone(parsed, text)
        for key, value in expected.items():
            actual = parsed[key]
            if isinstance(actual, dict):
                actual = actual.get('value_mm', actual.get('designation'))
            if isinstance(value, float):
                self.assertAlmostEqual(actual, value, places=3, msg=key)
            else:
                self.assertEqual(actual, value, key)
        return row

    def test_plain_through_and_blind(self):
        self.check(plate(.5, hole()), 'Ø.250 THRU', hole_kind='plain', through=True, diameter=6.35)
        self.check(plate(1, hole(extent='distance', depth=.3 * IN)), 'Ø.250 ↧ .30',
                   through=False, depth=.3 * IN)

    def test_through_follows_thickness(self):
        for t in (.25, .5, 1.5):
            with self.subTest(t=t):
                self.check(plate(t, hole()), 'Ø.250 THRU', through=True)

    def test_pattern_and_mirror_quantity(self):
        pattern = dict(type='linear_pattern', id='p', source='h', axis='X', spacing=1 * IN, count=3)
        mirror = dict(type='mirror', id='m', source='h', axis='Y', offset=0)
        self.check(plate(.5, hole(), pattern), '3X Ø.250 THRU', quantity=3)
        self.check(plate(.5, hole(y=.5 * IN), mirror), '2X Ø.250 THRU', quantity=2)
        self.check(plate(.5, hole(), dict(pattern, suppressed=True)), 'Ø.250 THRU', quantity=1)

    def test_counterbore_and_countersink(self):
        self.check(plate(.75, hole(diameter=.266 * IN, hole_kind='counterbore', head_diameter=.438 * IN, head_depth=.25 * IN)),
                   'Ø.266 THRU ⌴ Ø.438 ↧ .25', hole_kind='counterbore', head_diameter=.438 * IN, head_depth=.25 * IN)
        self.check(plate(.5, hole(diameter=.266 * IN, hole_kind='countersink', head_diameter=.5 * IN, included_angle=82)),
                   'Ø.266 THRU ⌵ Ø.500 X 82°', hole_kind='countersink', head_diameter=.5 * IN, included_angle_deg=82.0)

    def test_unified_threads(self):
        row = self.check(plate(.5, hole(diameter=.201 * IN, hole_kind='tapped', major_diameter=.25 * IN, pitch=IN / 20)),
                         '1/4-20 UNC-2B THRU', hole_kind='tapped', through=True)
        self.assertEqual(row['notes'], [])
        row = self.check(plate(1, hole(diameter=.159 * IN, hole_kind='tapped', major_diameter=.19 * IN, pitch=IN / 32,
                                       extent='distance', depth=.38 * IN)),
                         '#10-32 UNF-2B ↧ .38', depth=.38 * IN)
        self.assertEqual(row['lines'], ['Ø.159 ↧ .38', '#10-32 UNF-2B ↧ .38'])
        self.assertIn('Thread depth equals the modeled drill depth.', row['notes'])

    def test_metric_thread_depth_stays_in_drawing_units(self):
        m6 = hole(diameter=5, hole_kind='tapped', major_diameter=6, pitch=1, extent='distance', depth=12)
        self.check(plate(1, m6, units='mm'), 'M6X1-6H ↧ 12', depth=12.0)
        # In an inch drawing a unit-less 12 would read as twelve inches.
        self.check(plate(1, m6), 'M6X1-6H ↧ .472', depth=.472 * IN)

    def test_wrong_tap_drill_is_flagged(self):
        [row] = callouts(plate(.5, hole(diameter=6, hole_kind='tapped', major_diameter=.25 * IN, pitch=IN / 20)))
        self.assertIn('differs from the #7 (Ø.201) tap drill for 1/4-20', row['notes'][0])

    def test_nonstandard_thread_is_flagged_not_guessed(self):
        self.assertEqual(thread_designation(6.2, 1.1), (None, None, None))
        [row] = callouts(plate(.5, hole(diameter=5, hole_kind='tapped', major_diameter=6.2, pitch=1.1)))
        self.assertIn('not a standard', row['notes'][0])

    def test_buried_legacy_hole_is_flagged(self):
        legacy = {k: v for k, v in hole().items() if k not in ('start', 'extent')}
        [row] = callouts(plate(1, legacy))
        self.assertTrue(row.get('buried_entry'))
        self.assertIn('Part surface', row['notes'][0])
        [ok] = callouts(plate(.5, legacy))
        self.assertNotIn('buried_entry', ok)
        self.assertEqual(ok['text'], 'Ø.250 THRU')

    def test_formatting(self):
        self.assertEqual(length(.25 * IN, 'in'), '.250')
        self.assertEqual(length(.5 * IN, 'in', 'depth'), '.50')
        self.assertEqual(length(.375 * IN, 'in', 'depth'), '.375')
        self.assertEqual(length(1.5 * IN, 'in'), '1.500')
        self.assertEqual(length(6.6, 'mm'), '6.6')
        with self.assertRaises(ValueError):
            callout(hole(), True, quantity=0)


class Catalog(unittest.TestCase):
    def test_catalog_entries_are_consistent(self):
        rows = thread_catalog()
        self.assertEqual(len({r['id'] for r in rows}), len(rows))
        for r in rows:
            with self.subTest(thread=r['id']):
                self.assertEqual(thread_designation(r['major_mm'], r['pitch_mm'])[0], r['designation'])
                self.assertLess(r['tap_mm'], r['major_mm'])
                # A hole drilled at the catalog tap size has no drill warning.
                [row] = callouts(plate(.5, hole(diameter=r['tap_mm'], hole_kind='tapped',
                                                major_diameter=r['major_mm'], pitch=r['pitch_mm'])))
                self.assertEqual(row['notes'], [])
                self.assertEqual(row['text'], r['designation'] + ' THRU')
        ids = [r['id'] for r in rows]
        self.assertLess(ids.index('1/4-20 UNC'), ids.index('1/4-28 UNF'))
        self.assertIn('M6x1', ids)


class Clearance(unittest.TestCase):
    def test_published_values(self):
        rows = {r['id']: r for r in clearance_catalog()}
        self.assertEqual(len(rows), len(clearance_catalog()))
        # Spot checks against ASME B18.2.8 and ISO 273 tables.
        for key, inches in (('1/4 close', .266), ('1/4 normal', .281), ('1/4 loose', .297), ('#10 normal', .221)):
            self.assertAlmostEqual(rows[key]['diameter_mm'], inches * IN, places=9)
        for key, mm in (('M6 fine', 6.4), ('M6 medium', 6.6), ('M6 coarse', 7.0), ('M10 medium', 11.0)):
            self.assertAlmostEqual(rows[key]['diameter_mm'], mm, places=9)
        self.assertEqual(rows['1/4 normal']['label'], '1/4 · normal fit · Ø.281')
        self.assertEqual(rows['M6 medium']['standard'], 'ISO 273')
        # Every clearance hole is larger than its screw.
        for r in rows.values():
            major = float(r['fastener'][1:]) if r['system'] == 'metric' else None
            if major:
                self.assertGreater(r['diameter_mm'], major)

    def test_clearance_hole_callout(self):
        [row] = callouts(plate(.5, hole(diameter=.281 * IN)))
        self.assertEqual(row['text'], 'Ø.281 THRU')
        self.assertEqual(set(hole_standards()), {'threads', 'clearance', 'heads'})


class Preview(unittest.TestCase):
    def test_preview_reports_callouts(self):
        result = preview(plate(.5, hole()))
        self.assertEqual([r['text'] for r in result['hole_callouts']], ['Ø.250 THRU'])
        self.assertEqual(preview(plate(.5))['hole_callouts'], [])


if __name__ == '__main__':
    unittest.main()
