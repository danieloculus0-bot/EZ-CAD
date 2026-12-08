"""Synthetic native drawing through the pinned real EZ FAIR writer."""
import copy
import hashlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from pathlib import Path

from ezcad.drawing_export import execute
from ezcad.drawing_fair import native_rows, title_metadata, export_native_fai
from ezcad.drawing_title_block import default_block


def fixture():
    model = {'version':1,'units':'in','features':[
        dict(id='s',type='sketch',kind='rectangle',x=0,y=0,w=50.8,h=25.4),
        dict(id='e',type='extrude',sketch='s',distance=6.35),
    ]}
    block = default_block('Synthetic inspection bracket','C')
    fields = {'PART NO.':'TEST-P001','DRAWING NO.':'TEST-D001'}
    for row in block['rows']:
        for cell in row['cells']:
            if cell.get('label') in fields:
                cell['text'] = fields[cell['label']]
    dims = [
        dict(id='width',axis='X',precision=3,plus=.005,minus=.002),
        dict(id='depth',axis='Y',precision=4,notation='stacked',plus=.0015,minus=.0015),
        dict(id='thickness',axis='Z',precision=6,notation='limits',plus=.000125,minus=.000250),
    ]
    annotations = [
        dict(id='datum-a',kind='datum',letter='A',at=[.55,.35]),
        dict(id='position',kind='frame',characteristic='position',tolerance=.01,
             precision=3,diameter=True,modifier='M',
             datums=[{'letter':'A'},{'letter':'B','modifier':'M'},{'letter':'C'}],
             at=[3.0,.35]),
    ]
    return {'model':model,'drawing':dict(sheet='A',scale=1,title_block=block,
                                         dimensions=dims,annotations=annotations)}


class NativeFairMappingTests(unittest.TestCase):
    def test_unverified_engine_fails_closed(self):
        # Refuse export before touching a PDF or workbook, even with writer modules installed.
        with patch.dict('sys.modules', {'ezcad.fair_engine': None}):
            with self.assertRaisesRegex(ValueError,'verified owner-approved FAIR engine'):
                export_native_fai({})

    def test_mapping(self):
        request = fixture()
        original = copy.deepcopy(request)
        result = execute(dict(request,format='DRAWING_PREVIEW'))
        rows, excluded = native_rows(result)
        self.assertEqual(len(rows),4)
        self.assertEqual(excluded,[])
        self.assertEqual(request,original)
        self.assertEqual(title_metadata(result['title_block']),{
            'part_no':'TEST-P001','drawing_no':'TEST-D001',
            'part_name':'Synthetic inspection bracket','revision':'C'})
        expected = [(1,'TOP X ALL',1.998,2.0,2.005,'LINEAR'),
                    (2,'TOP Y ALL',.9985,1.0,1.0015,'LINEAR'),
                    (3,'RIGHT Z ALL',.249750,.25,.250125,'LINEAR'),
                    (4,'SHEET GD&T',None,'position DIAMETER 0.010 M | A | B M | C',None,'GD&T')]
        fields = ('char_number','reference_location','lsl','nominal','usl','type')
        self.assertEqual([tuple(row[k] for k in fields) for row in rows],expected)
        for row in rows:
            self.assertEqual((row['actual'],row['tooling'],row['comments']),('','',''))
            x0,y0,x1,y1 = row['rect']
            self.assertTrue(0<=x0<x1<=792 and 0<=y0<y1<=612)
        self.assertTrue(rows[-1]['metadata']['review_required'])

    def test_group_member_identity_survives_reorder_and_revision(self):
        from test_drawing_native_export import model
        part=model()
        part['features'][0].update(w=50.8,h=25.4)
        part['features'][-1]['x']=-6.35
        part['features'].append(dict(part['features'][-1],id='h2',x=6.35))
        spec=dict(id='group',feature_id='h',role='bore',members=['h','h2'],
                  at=[3.5,1.1],precision=3,plus=.005,minus=.002)
        def mapped():
            return native_rows(execute(dict(model=part,format='DRAWING_PREVIEW',
                                drawing=dict(scale=1,hole_dimensions=[spec]))))[0]
        a=mapped()
        self.assertEqual(len(a),2)
        self.assertEqual([r['metadata']['native_drawing_id'] for r in a],['group','group'])
        keys={r['metadata']['member_feature_id']:r['metadata']['native_characteristic_key'] for r in a}
        self.assertEqual(len(set(keys.values())),2)
        spec.update(feature_id='h2',members=['h2','h'])
        for f in part['features'][-2:]:
            f.update(diameter=5)
        b=mapped()
        self.assertEqual({r['metadata']['member_feature_id']:r['metadata']['native_characteristic_key'] for r in b},keys)
        self.assertEqual([r['metadata']['member_feature_id'] for r in b],['h2','h'])
        self.assertEqual([r['metadata']['nominal_text'] for r in b],['0.197','0.197'])
        self.assertEqual([r['metadata']['lower_text'] for r in b],['0.195','0.195'])
        self.assertEqual([r['metadata']['upper_text'] for r in b],['0.202','0.202'])
        self.assertTrue(all(r['actual']=='' and r['tooling']=='' for r in b))

    def test_auxiliary_dimension_handoff_uses_native_size_and_identity(self):
        from test_drawing_rib_benchmark import rib_bracket
        import math
        part=rib_bracket()
        opts=dict(scale=1)
        initial=execute(dict(model=part,format='DRAWING_PREVIEW',drawing=opts))
        edge=next(t['edge'] for t in initial['point_targets'] if t['view']=='FRONT'
                  and t['kind']=='midpoint' and abs(math.dist(*t['edge'])-math.hypot(38.1,25.4))<1e-5)
        ref=dict(view='FRONT',edge=edge,reverse=False)
        opts['auxiliary_views']=[dict(kind='inclined',label='A',slot=0,scale=.5,spec=ref)]
        preview=execute(dict(model=part,format='DRAWING_PREVIEW',drawing=opts))
        targets=[t for t in preview['point_targets'] if t['view']=='AUXILIARY A' and t['kind']=='endpoint']
        a=next(t for t in targets if math.dist(*t['edge'])>12.7)
        b=next(t for t in targets if t['edge']==a['edge'] and t['t']!=a['t'])
        at=[(a['point'][i]+b['point'][i])/2 for i in (0,1)]
        opts['point_dimensions']=[dict(id='aux-inspection',view='AUXILIARY A',auxiliary_ref=ref,
            first=dict(edge=a['edge'],t=a['t']),second=dict(edge=b['edge'],t=b['t']),
            at=at,direction='aligned',precision=4,plus=.005,minus=.002,notation='stacked')]
        result=execute(dict(model=part,format='DRAWING_PREVIEW',drawing=opts))
        rows,excluded=native_rows(result)
        self.assertEqual(len(rows),1)
        self.assertEqual(excluded,[])
        row=rows[0]
        self.assertEqual(row['metadata']['native_characteristic_key'],'["aux-inspection",null]')
        self.assertEqual(row['metadata']['nominal_text'],format(math.dist(*a['edge'])/25.4,'.4f'))
        self.assertEqual(row['metadata']['notation'],'stacked')
        self.assertTrue(row['reference_location'].startswith('AUXILIARY A'))
        self.assertEqual(row['actual'],'')
        self.assertAlmostEqual((row['rect'][0]+row['rect'][2])/144,at[0],places=5)
        self.assertAlmostEqual((row['rect'][1]+row['rect'][3])/144,at[1],places=5)

    def test_basic_reference_suppression_and_conflict(self):
        request = fixture()
        request['drawing']['dimensions'] = [dict(id='ref',axis='X'),
            dict(id='basic',axis='Y',notation='basic')]
        result = execute(dict(request,format='DRAWING_PREVIEW'))
        rows, excluded = native_rows(result)
        self.assertEqual([r['metadata']['native_drawing_id'] for r in rows],['position'])
        self.assertEqual([e['id'] for e in excluded],['ref','basic'])
        block = copy.deepcopy(result['title_block'])
        block['visible'] = False
        self.assertEqual(title_metadata(block),{})
        block['visible'] = True
        block['rows'][0]['cells'].append({'label':'PART NUMBER','text':'DIFFERENT'})
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            title_metadata(block)


@unittest.skipUnless(importlib.util.find_spec('fai_template_writer') is not None,
                     'Pinned FAIR writer not installed; dedicated native FAI CI required')
class NativeFairWorkbookTests(unittest.TestCase):
    def test_angular_workbook_preserves_degree_requirements(self):
        from openpyxl import load_workbook
        from test_drawing_angles import angular_request
        request=angular_request()
        package,_,_=execute(dict(request,format='FAIR_NATIVE_ZIP'))
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            receipt=json.loads(archive.read('review.json'))
            row=receipt['rows'][0]
            self.assertEqual(row['metadata']['units'],'deg')
            self.assertEqual(row['type'],'ANGULAR')
            self.assertEqual(row['nominal'],90)
            book=load_workbook(io.BytesIO(archive.read('drawing_FAI.xlsx')),data_only=False)
            try:
                ws=book['FAI FORM']
                self.assertEqual(ws['D24'].value,90)
                self.assertEqual(ws['F24'].value,'ANGULAR')
                self.assertIn('(deg)',ws['B24'].value)
                self.assertEqual(ws['C24'].value,'=D24-0.25')
                self.assertEqual(ws['E24'].value,'=D24+0.5')
                for col in 'CDE':
                    self.assertEqual(ws[f'{col}24'].number_format,'0.00"°"')
                self.assertIsNone(ws['J24'].value)
                self.assertIn('NOT(ISNUMBER(J24))',ws['K24'].value)
            finally:
                book.close()

    def test_radius_workbook_preserves_six_decimal_requirements(self):
        from openpyxl import load_workbook
        from test_drawing_native_export import model
        request=dict(model=model(),drawing=dict(scale=1,hole_dimensions=[
            dict(id='r',feature_id='h',role='bore',measure='radius',at=[4,1.1],
                 precision=6,plus=.000005,minus=.000002)]))
        package,_,_=execute(dict(request,format='FAIR_NATIVE_ZIP'))
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            row=json.loads(archive.read('review.json'))['rows'][0]
            self.assertEqual(row['type'],'RADIUS')
            self.assertEqual(row['metadata']['nominal_text'],'0.078740')
            self.assertEqual(row['metadata']['lower_text'],'0.078738')
            self.assertEqual(row['metadata']['upper_text'],'0.078745')
            book=load_workbook(io.BytesIO(archive.read('drawing_FAI.xlsx')),data_only=False)
            try:
                ws=book['FAI FORM']
                self.assertEqual(ws['D24'].value,.078740)
                self.assertEqual(ws['F24'].value,'RADIUS')
                self.assertEqual(ws['C24'].value,'=D24-0.000002')
                self.assertEqual(ws['E24'].value,'=D24+0.000005')
                for col in 'CDE':
                    self.assertEqual(ws[f'{col}24'].number_format,'0.000000')
                self.assertIsNone(ws['J24'].value)
            finally:
                book.close()

    def test_real_workbook_and_ballooned_drawing(self):
        import pymupdf
        from openpyxl import load_workbook
        request = fixture()
        before = copy.deepcopy(request)
        package,mime,filename = execute(dict(request,format='FAIR_NATIVE_ZIP'))
        self.assertEqual((mime,filename),('application/zip','drawing-FAI.zip'))
        self.assertEqual(request,before)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(set(archive.namelist()),{'drawing.pdf','drawing_BALLOONED.pdf','drawing_FAI.xlsx','review.json'})
            receipt=json.loads(archive.read('review.json'))
            from ezcad.fair_engine import source_lock, verify_fair_engine
            self.assertEqual(receipt['fair_engine'],verify_fair_engine())
            self.assertEqual(receipt['fair_engine']['revision'],source_lock()['revision'])
            self.assertTrue(receipt['fair_engine']['source_verified'])
            self.assertEqual(receipt['source_sha256'],hashlib.sha256(archive.read('drawing.pdf')).hexdigest())
            book=load_workbook(io.BytesIO(archive.read('drawing_FAI.xlsx')),data_only=False)
            try:
                ws=book['FAI FORM']
                expected_headers={'B6':'TEST-P001','K6':'Synthetic inspection bracket',
                                  'K8':'TEST-D001','K10':'C'}
                for cell,value in expected_headers.items():
                    self.assertEqual(ws[cell].value,value,cell)
                for cell in ('B8','B10','B12','K12','B14','K14'):
                    self.assertIsNone(ws[cell].value,cell)
                expected=[
                    (1,'TOP X ALL',2,'LINEAR','=D24-0.002','=D24+0.005','0.000'),
                    (2,'TOP Y ALL',1,'LINEAR','=D25-0.0015','=D25+0.0015','0.0000'),
                    (3,'RIGHT Z ALL',.25,'LINEAR','=D26-0.00025','=D26+0.000125','0.000000'),
                    (4,'SHEET GD&T','position DIAMETER 0.010 M | A | B M | C','GD&T',None,None,None),
                ]
                for row,(number,location,nominal,kind,low,high,fmt) in enumerate(expected,24):
                    for col,value in zip('ABDFCE',(number,location,nominal,kind,low,high)):
                        self.assertEqual(ws[f'{col}{row}'].value,value,f'{col}{row}')
                    if fmt:
                        for col in 'CDE':
                            self.assertEqual(ws[f'{col}{row}'].number_format,fmt)
                    for col in 'GHIJMN':
                        self.assertIsNone(ws[f'{col}{row}'].value,f'{col}{row}')
                    formula=ws[f'K{row}'].value
                    self.assertIn(f'J{row}=""',formula)
                    self.assertIn(f'C{row}=""',formula)
                    self.assertIn(f'E{row}=""',formula)
                    self.assertIn(f'NOT(ISNUMBER(J{row}))',formula)
                for row in range(28,49):
                    for col in 'ABCDEFGHIJKMN':
                        self.assertIsNone(ws[f'{col}{row}'].value,f'{col}{row}')
                self.assertEqual(ws.page_setup.orientation,'landscape')
            finally:
                book.close()
            with pymupdf.open(stream=archive.read('drawing.pdf'),filetype='pdf') as original, \
                 pymupdf.open(stream=archive.read('drawing_BALLOONED.pdf'),filetype='pdf') as ballooned:
                self.assertEqual(len(original),1)
                self.assertEqual(len(ballooned),1)
                self.assertEqual(tuple(original[0].rect),(0,0,792,612))
                self.assertEqual(original[0].rect,ballooned[0].rect)
                self.assertGreater(len(ballooned[0].get_drawings()),len(original[0].get_drawings()))
                self.assertIn('TEST-P001',original[0].get_text())
                self.assertIn('TEST-D001',original[0].get_text())
                # Render both PDFs to exercise the actual vector output.
                for doc in (original,ballooned):
                    pix=doc[0].get_pixmap()
                    self.assertEqual((pix.width,pix.height),(792,612))
            artifact_dir=os.environ.get('EZCAD_FAI_TEST_ARTIFACTS')
            if artifact_dir:
                out=Path(artifact_dir)
                out.mkdir(parents=True,exist_ok=True)
                for name in archive.namelist():
                    (out/name).write_bytes(archive.read(name))
                (out/'drawing-FAI.zip').write_bytes(package)
        print('Native FAI: 4 title fields, 4 characteristics, blank actual/admin/unused cells, exact bound formulas, six-place precision, PDF size and balloon geometry checked')


if __name__=='__main__':
    unittest.main()
