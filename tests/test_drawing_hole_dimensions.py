import copy
import csv
import io
import unittest
from xml.etree import ElementTree as ET
from ezcad.drawing_export import execute
from ezcad.drawing_fair import native_rows
from test_drawing_native_export import model


class HoleCalloutTests(unittest.TestCase):
    def fixture(self):
        return {'model':model(),'drawing':{'scale':1,'hole_dimensions':[
            {'id':'dia','feature_id':'h','at':[4,1.1],'precision':3,'plus':.005,'minus':.002}]}}

    def test_regenerate_and_inspection_parity(self):
        req=self.fixture()
        before=copy.deepcopy(req)
        result=execute(dict(req,format='DRAWING_PREVIEW'))
        d=result['dimensions'][0]
        self.assertEqual(d['kind'],'DIAMETER')
        self.assertEqual(d['label'],'Ø0.157 +0.005/-0.002')
        self.assertEqual((d['lower_text'],d['upper_text']),('0.155','0.162'))
        root=ET.fromstring(result['svg'])
        self.assertEqual(len(root.findall(".//*[@data-center-mark='true']")),2)
        self.assertIsNotNone(root.find(".//*[@data-diameter-leader='true']"))
        rows,excluded=native_rows(result)
        self.assertEqual((rows[0]['type'],rows[0]['nominal'],rows[0]['lsl'],rows[0]['usl']),('DIAMETER',.157,.155,.162))
        self.assertEqual(excluded,[])
        row=next(csv.DictReader(io.StringIO(execute(dict(req,format='INSPECTION_CSV'))[0].decode())))
        self.assertEqual((row['TYPE'],row['LOWER IN'],row['UPPER IN']),('DIAMETER','0.155','0.162'))
        self.assertEqual(req,before)
        req['model']['features'][-1]['diameter']=5
        self.assertEqual(execute(dict(req,format='DRAWING_PREVIEW'))['dimensions'][0]['nominal_text'],'0.197')

    def test_stale_duplicate_outside_rejected(self):
        for change in ('stale','duplicate','outside'):
            req=self.fixture()
            spec=req['drawing']['hole_dimensions'][0]
            if change=='stale': spec['feature_id']='missing'
            elif change=='duplicate': req['drawing']['hole_dimensions'].append(dict(spec,id='other'))
            else: spec['at']=[100,100]
            with self.assertRaises(ValueError):
                execute(dict(req,format='DRAWING_PREVIEW'))
