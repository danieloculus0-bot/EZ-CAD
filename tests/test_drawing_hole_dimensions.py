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


    def test_grouped_equal_bores_independent_inspection_and_single_label(self):
        req=self.fixture()
        m=req['model']
        m['features'][0].update(w=50.8,h=25.4)
        first=m['features'][-1];first.update(x=-12.7,y=0)
        m['features'].extend([dict(first,id='h2',x=0),dict(first,id='h3',x=12.7)])
        spec=req['drawing']['hole_dimensions'][0]
        spec.update(members=['h','h2','h3'],at=[4,1.1])
        result=execute(dict(req,format='DRAWING_PREVIEW'))
        d=result['dimensions'][0]
        self.assertEqual(d['label'],'3X Ø0.157 +0.005/-0.002')
        root=ET.fromstring(result['svg'])
        self.assertEqual(len(root.findall(".//*[@data-diameter-label='true']")),1)
        self.assertEqual(len(root.findall(".//*[@data-diameter-leader='true']")),1)
        self.assertEqual(len(root.findall(".//*[@data-center-mark='true']")),6)
        rows,excluded=native_rows(result)
        self.assertEqual(len(rows),3);self.assertEqual(excluded,[])
        self.assertEqual([r['metadata']['member_feature_id'] for r in rows],['h','h2','h3'])
        self.assertEqual(len(set(tuple(r['rect']) for r in rows)),3)
        self.assertTrue(all((r['nominal'],r['lsl'],r['usl'],r['actual'])==(.157,.155,.162,'') for r in rows))
        self.assertEqual([r['char_number'] for r in rows],[1,2,3])
        records=list(csv.DictReader(io.StringIO(execute(dict(req,format='INSPECTION_CSV'))[0].decode())))
        self.assertEqual(len(records),3)
        self.assertTrue(all((r['LOWER IN'],r['UPPER IN'],r['ACTUAL'])==('0.155','0.162','') for r in records))
        for invalid in ('duplicate','unequal','stale','overlap'):
            bad=copy.deepcopy(req)
            bs=bad['drawing']['hole_dimensions'][0]
            if invalid=='duplicate':bs['members']=['h','h','h3']
            elif invalid=='unequal':bad['model']['features'][-1]['diameter']=5
            elif invalid=='stale':bs['members']=['h','h2','missing']
            else:bad['drawing']['hole_dimensions'].append(dict(id='duplicate',feature_id='h2',at=[4,1.3]))
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                execute(dict(bad,format='DRAWING_PREVIEW'))
        spec.pop('plus');spec.pop('minus')
        self.assertEqual(native_rows(execute(dict(req,format='DRAWING_PREVIEW')))[0],[])
