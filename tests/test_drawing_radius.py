"""Radius requirements are measured from native hole geometry, not paper scale."""
import csv
import io
import unittest
from ezcad.drawing_export import execute
from ezcad.drawing_fair import native_rows
from test_drawing_native_export import model


class RadiusTests(unittest.TestCase):
    def test_radius_export_and_fair(self):
        m=model()
        spec=dict(id='r',feature_id='h',role='bore',measure='radius',at=[4,1.1],
                  precision=3,plus=.005,minus=.002)
        for scale in (.5,1):
            request=dict(model=m,drawing=dict(scale=scale,hole_dimensions=[spec]))
            result=execute(dict(request,format='DRAWING_PREVIEW'))
            d=result['dimensions'][0]
            self.assertEqual(d['kind'],'RADIUS')
            self.assertEqual(d['label'],'R0.079 +0.005/-0.002')
            self.assertEqual((d['lower_text'],d['upper_text']),('0.077','0.084'))
            row=native_rows(result)[0][0]
            self.assertEqual(row['type'],'RADIUS')
            self.assertEqual(row['nominal'],.079)
            payload,_,_=execute(dict(request,format='INSPECTION_CSV'))
            row=next(csv.DictReader(io.StringIO(payload.decode())))
            self.assertEqual((row['TYPE'],row['LOWER IN'],row['UPPER IN']),('RADIUS','0.077','0.084'))
        m['features'][-1]['diameter']=6
        result=execute(dict(request,format='DRAWING_PREVIEW'))
        self.assertEqual(result['dimensions'][0]['nominal_text'],'0.118')
