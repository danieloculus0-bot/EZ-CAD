import copy
import csv
import io
import unittest
from xml.etree import ElementTree as ET
from ezcad.drawing_export import execute
from ezcad.drawing_fair import native_rows
from test_drawing_native_export import model


class HoleLocationTests(unittest.TestCase):
    def fixture(self):
        part=model()
        part['features'][-1]['x']=-6.35
        part['features'].append(dict(part['features'][-1],id='h2',x=6.35))
        return {'model':part,'drawing':{'scale':1,'hole_locations':[
            dict(id='base',kind='baseline',axis='X',datum='min',feature_id='h',line_in=2.7,plus=.005,minus=.002),
            dict(id='ord',kind='ordinate',axis='Y',datum='min',feature_id='h',line_in=.8,plus=.003,minus=.003),
            dict(id='space',kind='spacing',axis='X',feature_id='h',target_id='h2',line_in=2.95,plus=.004,minus=.004)]}}

    def test_locations_spacing_and_exports(self):
        request=self.fixture();before=copy.deepcopy(request)
        result=execute(dict(request,format='DRAWING_PREVIEW'))
        self.assertEqual([d['nominal_text'] for d in result['dimensions']],['0.250','0.250','0.500'])
        self.assertEqual([d['kind'] for d in result['dimensions']],['HOLE_BASELINE','HOLE_ORDINATE','HOLE_SPACING'])
        root=ET.fromstring(result['svg'])
        self.assertEqual(len(root.findall(".//*[@data-hole-location]")),3)
        self.assertEqual(len(root.findall(".//*[@data-ordinate-zero='true']")),1)
        rows,excluded=native_rows(result)
        self.assertEqual(excluded,[])
        self.assertEqual([r['type'] for r in rows],['LINEAR']*3)
        self.assertEqual([(r['lsl'],r['usl']) for r in rows],[(.248,.255),(.247,.253),(.496,.504)])
        csv_rows=list(csv.DictReader(io.StringIO(execute(dict(request,format='INSPECTION_CSV'))[0].decode())))
        self.assertEqual([r['TYPE'] for r in csv_rows],['HOLE_BASELINE','HOLE_ORDINATE','HOLE_SPACING'])
        self.assertEqual(request,before)
        request['model']['features'][-1]['x']=5.08
        self.assertEqual(execute(dict(request,format='DRAWING_PREVIEW'))['dimensions'][-1]['nominal_text'],'0.450')

    def test_reject_missing_and_invalid_references(self):
        for key,value in [('target_id','missing'),('axis','Z'),('line_in',100)]:
            req=self.fixture();req['drawing']['hole_locations'][-1][key]=value
            with self.assertRaises(ValueError):
                execute(dict(req,format='DRAWING_PREVIEW'))

    def test_datum_cannot_be_imaginary(self):
        from ezcad.drawing_hole_locations import _datum
        projected={'TOP':([[(0,0),(1,1)]],[],(0,0),(1,1))}
        with self.assertRaisesRegex(ValueError,'No straight datum edge'):
            _datum(projected,'TOP',0,(.5,.5),'min')
