import math, tempfile, unittest
from pathlib import Path
import cadquery as cq
from ezcad.kernel import rebuild,preview,export_model
from ezcad.inspection import inspect

def doc(*features):return {'version':1,'units':'mm','features':list(features)}
def feat(kind,id='f',**kw):return dict(id=id,type='surface_'+kind,**kw)
LINE=[[10,0,0],[20,0,0]]
PATCH=[[0,0,0],[10,0,0],[10,10,0],[0,10,0]]

class NativeSurfaceTests(unittest.TestCase):
    def test_open_surface_operations(self):
        for f,area in [(feat('extrude',points=LINE,direction=[0,0,10]),100),
                       (feat('revolve',points=LINE,angle=90),75*math.pi),
                       (feat('sweep',points=LINE,path=[[0,0,0],[0,0,10]]),100),
                       (feat('loft',sections=[LINE,[[10,0,10],[20,0,10]]]),100)]:
            with self.subTest(f=f):
                shape=rebuild(doc(f))
                self.assertTrue(shape.isValid());self.assertFalse(shape.Solids())
                self.assertAlmostEqual(shape.Area(),area,places=5)
                self.assertEqual(preview(doc(f))['properties']['volume'],0)
    def test_trim_extend_thicken_and_step(self):
        d=doc(feat('patch','p',points=PATCH),feat('trim','t',source='p',margins=[3,3,3,3]))
        self.assertAlmostEqual(rebuild(d).Area(),16)
        d['features'].append(feat('extend','e',source='t',margins=[3,3,3,3]))
        self.assertAlmostEqual(rebuild(d).Area(),100)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'surface.step'
            export_model(d,path,'STEP')
            imported=cq.importers.importStep(str(path)).val()
            self.assertFalse(imported.Solids());self.assertAlmostEqual(imported.Area(),100)
        d['features'].append(feat('thicken','s',source='e',thickness=2))
        self.assertAlmostEqual(rebuild(d).Volume(),200)
    def test_stitch_closed_shell(self):
        pts=[[0,0,0],[10,0,0],[10,10,0],[0,10,0],[0,0,10],[10,0,10],[10,10,10],[0,10,10]]
        sides=[[3,2,1,0],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]]
        d=doc(*(feat('patch',str(i),points=[pts[j] for j in side]) for i,side in enumerate(sides)),
              feat('stitch','join',sources=[str(i) for i in range(6)],make_solid=True))
        self.assertAlmostEqual(rebuild(d).Volume(),1000)
    def test_inspect_interference_and_clearance(self):
        a=cq.Workplane('XY').box(10,10,10).val()
        b=a.translate((5,0,0));c=a.translate((30,0,0))
        compound=cq.Compound.makeCompound([a,b,c])
        report=inspect({},lambda m:compound)
        self.assertEqual(report['solid_count'],3)
        self.assertAlmostEqual(report['pairs'][0]['overlap'],500)
        self.assertAlmostEqual(report['pairs'][1]['distance'],20)
        self.assertEqual(report['pairs'][0]['status'],'interference')
