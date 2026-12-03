import unittest
from types import SimpleNamespace
from ezcad.drawing_dimensions import resolve_dimensions

class Shape:
    def BoundingBox(self):
        return SimpleNamespace(xmin=0, xmax=25.4)

class PrecisionGuardTests(unittest.TestCase):
    def resolve(self, **kwargs):
        return resolve_dimensions({'part': Shape()}, [dict(id='d', axis='X', **kwargs)])[0]

    def test_nonzero_tolerance_cannot_disappear(self):
        for notation in ('inline', 'stacked', 'limits'):
            for plus, minus in ((.0001, .0001), (.001, .0001), (.0001, 0)):
                with self.subTest(notation=notation, plus=plus, minus=minus):
                    with self.assertRaisesRegex(ValueError, 'rounds to zero'):
                        self.resolve(notation=notation, plus=plus, minus=minus, precision=3)

    def test_increased_precision_preserves_requirement(self):
        d = self.resolve(plus=.0001, minus=.0001, precision=4)
        self.assertEqual((d['lower_text'], d['upper_text']), ('0.9999', '1.0001'))

    def test_intentional_zero_is_allowed(self):
        d = self.resolve(plus=.001, minus=0, precision=3)
        self.assertEqual((d['lower_text'], d['upper_text']), ('1.000', '1.001'))
