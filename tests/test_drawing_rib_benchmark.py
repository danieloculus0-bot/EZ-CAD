"""Independent rib-bracket acceptance geometry; not a training-book dataset."""
import copy
import csv
import io
import math
import unittest
from xml.etree import ElementTree as ET

from ezcad.kernel import rebuild
from ezcad.drawing_export import execute
from ezcad.drawing_section import section_view
from ezcad.drawing_sheet import VIEWS

NS='{http://www.w3.org/2000/svg}'


def rib_bracket():
    # 2 x 1.5 x .25 in plate, centered .25 in thick triangular web;
    # web rises 1 in over a 1.5 in run, normal to the XZ sketch.
    return {'version':1,'units':'in','document_kind':'part','document_id':'c'*32,'features':[
        dict(id='base-sketch',type='sketch',kind='rectangle',plane='XY',x=25.4,y=0,w=50.8,h=38.1),
        dict(id='base',type='extrude',sketch='base-sketch',distance=6.35,operation='join'),
        dict(id='rib-sketch',type='sketch',kind='polygon',plane='XZ',offset=-3.175,
             points=[[0,6.35],[38.1,6.35],[0,31.75]]),
        dict(id='rib',type='extrude',sketch='rib-sketch',distance=6.35,operation='join')]}


def drawing_options():
    return {'sheet':'A','scale':1,'display_mode':'hidden','title':'Rib bracket benchmark',
            'section':{'view':'FRONT','offset_in':0},
            'dimensions':[dict(id='overall-width',axis='X',precision=3,plus=.005,minus=.002,notation='stacked'),
                          dict(id='overall-height',axis='Z',precision=3,plus=.003,minus=.003)],
            'annotations':[dict(id='flatness-frame',kind='frame',at=[7.4,6.1],
                                characteristic='flatness',tolerance=.004,precision=3)]}


class RibDrawingBenchmark(unittest.TestCase):
    def test_native_rib_orthographic_section_and_exports(self):
        import ezdxf
        import pymupdf
        part=rib_bracket()
        original=copy.deepcopy(part)
        shape=rebuild(part)
        self.assertEqual(len(shape.Solids()),1)
        self.assertAlmostEqual(shape.Volume(),15362.8725,places=5)
        cut=section_view([shape],VIEWS['FRONT'],0,spacing_mm=2.54)
        self.assertAlmostEqual(cut['cut_area_mm2'],806.45,places=5)
        self.assertTrue(cut['hatch'])
        for a,b in cut['hatch']:
            for f in (0,.25,.5,.75,1):
                x,z=(a[i]+f*(b[i]-a[i]) for i in (0,1))
                self.assertGreaterEqual(x,-1e-6)
                self.assertLessEqual(x,50.8+1e-6)
                self.assertGreaterEqual(z,-1e-6)
                self.assertLessEqual(z,max(6.35,31.75-x*25.4/38.1)+1e-6)
        opts=drawing_options()
        request={'model':part,'drawing':opts}
        result=execute(dict(request,format='DRAWING_PREVIEW'))
        expected={'TOP':(2,1.5),'FRONT':(2,1.25),'RIGHT':(1.5,1.25)}
        for view,(w,h) in expected.items():
            f=result['view_frames'][view]
            self.assertAlmostEqual(f['max_in'][0]-f['min_in'][0],w,places=6)
            self.assertAlmostEqual(f['max_in'][1]-f['min_in'][1],h,places=6)
        root=ET.fromstring(result['svg'])
        self.assertEqual(root.get('viewBox'),'0 0 11 8.5')
        self.assertEqual(len(root.findall(".//*[@data-cutting-arrowhead='A-A']")),2)
        self.assertEqual(len(root.findall(".//*[@data-section-hatch='A-A']")),len(cut['hatch']))
        self.assertTrue(root.findall(".//*[@data-view='SECTION A-A'][@data-edge='visible']"))
        self.assertTrue(root.findall(".//*[@data-edge='hidden'][@stroke-dasharray]"))
        self.assertIsNotNone(root.find(".//*[@data-gdt='flatness-frame']"))
        dims={d['id']:d for d in result['dimensions']}
        self.assertEqual((dims['overall-width']['nominal_text'],dims['overall-width']['lower_text'],
                          dims['overall-width']['upper_text']),('2.000','1.998','2.005'))
        self.assertEqual(dims['overall-height']['nominal_text'],'1.250')
        svg,_,_=execute(dict(request,format='ANSI_A_SVG'))
        self.assertEqual(svg,result['svg'].encode('utf-8'))
        pdf,_,_=execute(dict(request,format='ANSI_A_PDF'))
        with pymupdf.open(stream=pdf,filetype='pdf') as doc:
            self.assertEqual(len(doc),1)
            self.assertAlmostEqual(doc[0].rect.width,792,places=5)
            self.assertAlmostEqual(doc[0].rect.height,612,places=5)
        raw,_,_=execute(dict(request,format='ANSI_A_DXF'))
        doc=ezdxf.read(io.StringIO(raw.decode('utf-8')))
        self.assertEqual(doc.units,1)
        layers={e.dxf.layer for e in doc.modelspace()}
        self.assertTrue({'VISIBLE','HIDDEN','HATCH','CUTTING_PLANE','DIMENSIONS','GDT'}<=layers)
        inspection,_,_=execute(dict(request,format='INSPECTION_CSV'))
        rows={r['ID']:r for r in csv.DictReader(io.StringIO(inspection.decode()))}
        self.assertEqual((rows['overall-width']['LOWER IN'],rows['overall-width']['UPPER IN']),('1.998','2.005'))
        self.assertEqual(rows['overall-width']['ACTUAL'],'')
        self.assertEqual(rows['flatness-frame']['TYPE'],'GD&T')
        self.assertEqual(part,original)
        revised=copy.deepcopy(part)
        revised['features'][0].update(w=63.5,x=31.75)
        updated=execute(dict(request,model=revised,format='DRAWING_PREVIEW'))
        d={v['id']:v for v in updated['dimensions']}['overall-width']
        self.assertEqual((d['nominal_text'],d['lower_text'],d['upper_text']),('2.500','2.498','2.505'))
        self.assertEqual(updated['section'],result['section'])
        self.assertEqual(updated['annotations'],result['annotations'])
        self.assertEqual(part,original)


if __name__=='__main__':
    unittest.main()
