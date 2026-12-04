import copy
import unittest
from xml.etree import ElementTree as ET

from ezcad.drawing_gdt import NS, SYMBOLS, normalize_annotations, render_annotations


class DrawingGdtTests(unittest.TestCase):
    def fixture(self):
        return {'id':'f1','kind':'frame','at':[1,1],'leader':[2,3],
                'characteristic':'position','tolerance':.01,'diameter':True,
                'modifier':'M','datums':[{'letter':'A'},{'letter':'B','modifier':'M'},{'letter':'C'}]}

    def test_frame_vector_cells_and_modifiers(self):
        spec = self.fixture()
        original = copy.deepcopy(spec)
        root = ET.Element('{'+NS+'}svg')
        normalized = render_annotations(root,[spec],11,8.5)
        self.assertEqual(spec,original)
        group = root.find('{'+NS+'}g')
        self.assertEqual(group.get('data-gdt'),'f1')
        self.assertIsNotNone(group.find('{'+NS+'}path'))
        self.assertEqual([e.text for e in group.findall('{'+NS+'}text')],
                         ['0.010','M','A','B','M','C'])
        self.assertEqual(normalized[0]['datums'][1]['modifier'],'M')
        self.assertEqual(normalized[0]['leader'],[2,3])
        self.assertEqual(len(group.findall('{'+NS+'}circle')),3)
        self.assertIsNotNone(group.find('{'+NS+'}polygon'))

    def test_all_current_characteristic_vectors(self):
        self.assertEqual(len(SYMBOLS),12)
        for char in SYMBOLS:
            root=ET.Element('{'+NS+'}svg')
            spec=dict(self.fixture(),characteristic=char,diameter=False,modifier='',
                      datums=[] if char in ('straightness','flatness','circularity','cylindricity') else [{'letter':'A'}])
            render_annotations(root,[spec],11,8.5)
            self.assertEqual(root.find('.//{'+NS+'}path').get('d'),SYMBOLS[char])

    def test_reject_malformed_and_outside(self):
        base=self.fixture()
        for changed in ({'tolerance':float('nan')},{'tolerance':-.1},
                        {'characteristic':'concentricity'},{'characteristic':'flatness'},
                        {'datums':[{'letter':'A'},{'letter':'A'}]},
                        {'at':[10.7,1]},{'leader':[1,8.4]},
                        {'characteristic':'parallelism','diameter':False,'modifier':'','datums':[]}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                render_annotations(ET.Element('{'+NS+'}svg'),[dict(base,**changed)],11,8.5)
        with self.assertRaises(ValueError):
            normalize_annotations([base,base])

    def test_datum_and_frame_round_trip(self):
        data=[{'id':'datum1','kind':'datum','at':[.5,.5],'letter':'A','leader':[1,2]},self.fixture()]
        root=ET.Element('{'+NS+'}svg')
        first=render_annotations(root,data,11,8.5)
        again=ET.Element('{'+NS+'}svg')
        self.assertEqual(first,render_annotations(again,first,11,8.5))
        self.assertEqual(ET.tostring(root),ET.tostring(again))
        self.assertEqual(root.find('.//{'+NS+'}g[@data-kind="datum"]/{'+NS+'}text').text,'A')

    def test_nonzero_tolerance_must_survive_display_precision(self):
        for precision in range(6):
            tolerance = 10 ** (-precision-1)
            spec = dict(self.fixture(), tolerance=tolerance, precision=precision)
            with self.subTest(precision=precision), self.assertRaisesRegex(ValueError, 'rounds to zero'):
                normalize_annotations([spec])
            spec['precision'] += 1
            self.assertEqual(normalize_annotations([spec])[0]['tolerance'], tolerance)
        self.assertEqual(normalize_annotations([dict(self.fixture(), tolerance=0)])[0]['tolerance'], 0)


    def test_manufacturing_annotations(self):
        import csv
        import io
        from ezcad.drawing_fair import native_rows
        from ezcad.drawing_inspection import inspection_csv
        items=[dict(id='n',kind='note',at=[.5,5.7],text='DEBURR ALL EDGES\nREMOVE SHARP CORNERS'),
               dict(id='t',kind='general_tolerance',at=[.5,6.2],text='.XXX ±0.005 in\nAngles ±0.5 deg'),
               dict(id='s',kind='surface_finish',at=[6,5.7],ra_uin=63,process='removal_required',leader=[5,5])]
        root=ET.Element('{'+NS+'}svg',width='11in',height='8.5in')
        normalized=render_annotations(root,items,11,8.5)
        self.assertEqual(normalized,items)
        again=ET.Element(root.tag,root.attrib)
        self.assertEqual(render_annotations(again,normalized,11,8.5),items)
        self.assertEqual(ET.tostring(root),ET.tostring(again))
        self.assertEqual(root.find(".//*[@data-gdt='s']/{"+NS+"}text").text,'Ra 63 µin')
        rows,excluded=native_rows(dict(svg=ET.tostring(root,encoding='unicode'),title_block={'visible':False},dimensions=[],annotations=normalized))
        self.assertEqual(rows,[])
        self.assertEqual([e['id'] for e in excluded],['n','t','s'])
        records=list(csv.DictReader(io.StringIO(inspection_csv([],normalized))))
        self.assertTrue(all(r['LOWER IN']==r['UPPER IN']==r['ACTUAL']=='' for r in records))
        for bad in (dict(items[0],text='x'*81),dict(items[0],at=[10.9,5.7]),
                    dict(items[1],leader=[1,1]),dict(items[2],ra_uin=float('nan')),
                    dict(items[2],process='unknown')):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                render_annotations(ET.Element(root.tag),[bad],11,8.5)
