import csv
import io
import unittest
from ezcad.drawing_inspection import inspection_csv


class InspectionHandoffTests(unittest.TestCase):
    def test_requirements_and_blank_results(self):
        d = dict(id='=formula',component_id=None,axis='X',nominal_text='1.250',
                 plus_text='+0.005',minus_text='-0.002',upper_text='1.255',
                 lower_text='1.248',notation='stacked',label='1.250 +0.005/-0.002')
        dims = [d,dict(d,id='ref',notation='inline',label='1.250 (REF)'),
                dict(d,id='basic',notation='basic',label='1.250'),
                dict(d,id='limit',notation='limits',label='1.255 / 1.248')]
        frame = dict(id='frame',kind='frame',characteristic='position',diameter=True,
                     tolerance=.01,precision=3,modifier='M',datums=[dict(letter='A',modifier='')])
        rows = list(csv.DictReader(io.StringIO(inspection_csv(dims,[frame,dict(kind='datum')]))))
        self.assertEqual(len(rows),5)
        self.assertEqual(rows[0]['ID'],"'=formula")
        self.assertEqual((rows[0]['LOWER IN'],rows[0]['UPPER IN']),('1.248','1.255'))
        for row in rows[1:3]:
            self.assertEqual((row['LOWER IN'],row['UPPER IN']),('',''))
        self.assertEqual(rows[3]['LOWER IN'],'1.248')
        self.assertIn('NO FEATURE ASSOCIATION',rows[4]['REVIEW'])
        self.assertTrue(all(not r['ACTUAL'] and not r['RESULT'] for r in rows))
