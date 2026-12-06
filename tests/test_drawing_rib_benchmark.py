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
    def test_intersecting_cylinders_exact_native_edges_and_projection(self):
        import cadquery as cq
        from ezcad.drawing_projection import project_edges
        r,L=6.35,38.1
        a=cq.Solid.makeCylinder(r,L,cq.Vector(0,0,-L/2),cq.Vector(0,0,1))
        b=cq.Solid.makeCylinder(r,L,cq.Vector(-L/2,0,0),cq.Vector(1,0,0))
        shape=a.fuse(b).clean()
        self.assertEqual(len(shape.Solids()),1)
        self.assertAlmostEqual(shape.Volume(),2*math.pi*r*r*L-16*r**3/3,places=5)
        curves=[e for e in shape.Edges() if e.geomType()=='ELLIPSE']
        self.assertTrue(curves)
        for edge in curves:
            for i in range(17):
                x,y,z=edge.positionAt(i/16).toTuple()
                self.assertAlmostEqual(math.hypot(x,y),r,places=6)
                self.assertAlmostEqual(math.hypot(y,z),r,places=6)
        for view,extents in {'TOP':(L,2*r),'FRONT':(L,L),'RIGHT':(2*r,L)}.items():
            paths=project_edges([shape],VIEWS[view])
            points=[p for path in paths['visible']+paths['hidden'] for p in path]
            for i,v in enumerate(extents):
                self.assertAlmostEqual(max(p[i] for p in points)-min(p[i] for p in points),v,places=5)
        self.assertTrue(any(len(path)>2 for path in project_edges([shape],VIEWS['ISO'])['visible']))

    def test_inclined_auxiliary_true_length_and_stale_reference(self):
        part=rib_bracket()
        original=copy.deepcopy(part)
        opts={'scale':1,'display_mode':'hidden'}
        initial=execute(dict(model=part,format='DRAWING_PREVIEW',drawing=opts))
        edge=next(t['edge'] for t in initial['point_targets'] if t['view']=='FRONT' and t['kind']=='midpoint'
                  and abs(math.dist(*t['edge'])-math.hypot(38.1,25.4))<1e-5)
        spec={'view':'FRONT','edge':edge,'reverse':False}
        opts['auxiliary_views']=[dict(kind='inclined',label='A',slot=0,scale=.5,spec=spec)]
        result=execute(dict(model=part,format='DRAWING_PREVIEW',drawing=opts))
        receipt=result['inclined_view_receipts'][0]
        self.assertAlmostEqual(receipt['selected_edge_length_in'],math.hypot(1.5,1),places=6)
        self.assertAlmostEqual(sum(v*v for v in receipt['normal']),1,places=7)
        self.assertAlmostEqual(sum(a*b for a,b in zip(receipt['basis'][0],receipt['normal'])),0,places=7)
        root=ET.fromstring(result['svg'])
        self.assertTrue(root.findall(".//*[@data-view='AUXILIARY A'][@data-edge='visible']"))
        self.assertTrue(root.findall(".//*[@data-auxiliary-direction='A']"))
        self.assertEqual(result['auxiliary_views'][0]['spec'],spec)
        targets=[t for t in result['point_targets'] if t['view']=='AUXILIARY A' and t['kind']=='endpoint']
        a=next(t for t in targets if math.dist(*t['edge'])>12.7)
        b=next(t for t in targets if t['edge']==a['edge'] and t['t']!=a['t'])
        expected=math.dist(*a['edge'])/25.4
        dim=dict(id='aux-size',view='AUXILIARY A',auxiliary_ref=spec,first=dict(edge=a['edge'],t=a['t']),second=dict(edge=b['edge'],t=b['t']),direction='aligned',at=[(a['point'][i]+b['point'][i])/2 for i in (0,1)],precision=4,plus=.005,minus=.002)
        measured=execute(dict(model=part,format='DRAWING_PREVIEW',drawing=dict(opts,point_dimensions=[dim])))
        row=measured['dimensions'][0]
        self.assertAlmostEqual(row['nominal_in'],expected,places=7)
        self.assertEqual(row['id'],'aux-size')
        self.assertNotAlmostEqual(row['nominal_in'],math.dist(a['point'],b['point']),places=4)
        wrong=copy.deepcopy(dim);wrong['auxiliary_ref']['reverse']=True
        with self.assertRaisesRegex(ValueError,'Stale auxiliary dimension source'):
            execute(dict(model=part,format='DRAWING_PREVIEW',drawing=dict(opts,point_dimensions=[wrong])))
        with self.assertRaisesRegex(ValueError,'Parent view unavailable'):
            execute(dict(model=part,format='DRAWING_PREVIEW',drawing=dict(opts,auxiliary_views=[],point_dimensions=[dim])))
        self.assertEqual(part,original)
        revised=copy.deepcopy(part);revised['features'][2]['points'][-1][1]=38.1
        with self.assertRaisesRegex(ValueError,'Stale inclined auxiliary edge'):
            execute(dict(model=revised,format='DRAWING_PREVIEW',drawing=opts))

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
