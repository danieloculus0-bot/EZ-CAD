import unittest
import cadquery as cq
from ezcad.drawing_dimensions import resolve_dimensions


class ZeroPrecisionTests(unittest.TestCase):
    def test_signed_zero_is_a_valid_zero_tolerance(self):
        pose = {'part': cq.Workplane('XY').box(25.4, 12.7, 6.35).val()}
        for notation in ('inline', 'stacked', 'limits'):
            for plus, minus in ((-0.0, .002), (.002, -0.0), (-0.0, -0.0)):
                with self.subTest(notation=notation, plus=plus, minus=minus):
                    d = resolve_dimensions(pose, [dict(id='d', axis='X', notation=notation,
                                                         plus=plus, minus=minus)])[0]
                    self.assertEqual(d['plus_text'], f'+{abs(plus):.3f}')
                    self.assertEqual(d['minus_text'], f'-{abs(minus):.3f}')
                    self.assertEqual(d['upper_text'], f'{1+plus:.3f}')
                    self.assertEqual(d['lower_text'], f'{1-minus:.3f}')

    def test_positive_thin_geometry_never_displays_as_zero(self):
        pose = {'part': cq.Workplane('XY').box(25.4, 12.7, .01016).val()}
        for notation in ('inline', 'basic', 'stacked', 'limits'):
            spec = dict(id='d', axis='Z', notation=notation, precision=3)
            if notation in ('stacked', 'limits'):
                spec.update(plus=0, minus=0)
            with self.subTest(notation=notation):
                with self.assertRaisesRegex(ValueError, 'Positive dimension rounds to zero'):
                    resolve_dimensions(pose, [spec])
                spec['precision'] = 4
                d = resolve_dimensions(pose, [spec])[0]
                self.assertEqual(d['nominal_text'], '0.0004')
                self.assertAlmostEqual(d['nominal_in'], .0004)
