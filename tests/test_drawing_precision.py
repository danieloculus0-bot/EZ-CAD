import csv
import io
import unittest
from types import SimpleNamespace
from ezcad.drawing_dimensions import resolve_dimensions
from ezcad.drawing_inspection import inspection_csv


class DrawingPrecisionTests(unittest.TestCase):
    def test_rounding_boundary_all_notations(self):
        shape = SimpleNamespace(BoundingBox=lambda: SimpleNamespace(xmin=0, xmax=1.2346*25.4))
        for precision, expected in [(3, ('1.234','1.236')), (4, ('1.2340','1.2352'))]:
            for notation in ('inline','stacked','limits'):
                with self.subTest(precision=precision, notation=notation):
                    d = resolve_dimensions({'part':shape},[dict(id='d',axis='X',precision=precision,
                        notation=notation,plus=.0006,minus=.0006)])[0]
                    row = next(csv.DictReader(io.StringIO(inspection_csv([d],[]))))
                    self.assertEqual((d['lower_text'],d['upper_text']),expected)
                    self.assertEqual((row['LOWER IN'],row['UPPER IN']),expected)

    def test_asymmetric_rounding_boundary(self):
        shape = SimpleNamespace(BoundingBox=lambda: SimpleNamespace(xmin=0,xmax=1.2346*25.4))
        for notation in ('inline','stacked','limits'):
            for plus, minus, expected in (
                (.0016, .0004, ('1.2342','1.2362')),
                (.0004, .0016, ('1.2330','1.2350')),
            ):
                with self.subTest(notation=notation, plus=plus, minus=minus):
                    spec = dict(id='d',axis='X',notation=notation,plus=plus,minus=minus)
                    with self.assertRaisesRegex(ValueError, 'Nonzero tolerance rounds to zero'):
                        resolve_dimensions({'part':shape},[dict(spec,precision=3)])
                    d = resolve_dimensions({'part':shape},[dict(spec,precision=4)])[0]
                    row = next(csv.DictReader(io.StringIO(inspection_csv([d],[]))))
                    self.assertEqual((d['lower_text'],d['upper_text']),expected)
                    self.assertEqual((row['LOWER IN'],row['UPPER IN']),expected)
