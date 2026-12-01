import copy, math, tempfile, unittest
from pathlib import Path
import ezdxf
from ezcad.kernel import rebuild, preview, export_model
from ezcad.sheetmetal import build, info

def part():
    return {'version':1,'features':[dict(id='a',type='sheet_face',length=50,width=40,thickness=2,k_factor=.4),dict(id='b',type='sheet_flange',length=20,angle=90,radius=3),dict(id='c',type='sheet_flange',length=15,angle=-90,radius=3),dict(id='tab',type='sheet_tab',panel='c',edge='end',position=0,span=8,depth=5),dict(id='slot',type='sheet_slot',panel='a',x=25,y=0,length=10,width=4)]}

class SheetMetal(unittest.TestCase):
    def test_folded_and_developed(self):
        m=part();before=copy.deepcopy(m);f=rebuild(m);self.assertTrue(f.isValid());self.assertEqual(len(f.Solids()),1)
        p=preview({**m,'sheet_flat_view':True});self.assertTrue(p['sheet_flat_view']);self.assertEqual(m,before)
        self.assertAlmostEqual(p['properties']['bounds'][0],90+math.pi*3.8,places=6)
        self.assertAlmostEqual(p['properties']['bounds'][2],2,places=6)
        area=(85+math.pi*3.8)*40+40-(6*4+math.pi*4)
        self.assertAlmostEqual(info(m)['area'],area,places=6)
        self.assertAlmostEqual(f.Volume(),2*((85+math.pi*4)*40+40-(6*4+math.pi*4)),places=6)
    def test_dxf_and_bend_layers(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'blank.dxf';export_model(part(),p,'FLAT_DXF');doc=ezdxf.readfile(p);entities=list(doc.modelspace())
            self.assertEqual({e.dxftype() for e in entities},{'LINE','ARC'});self.assertEqual(sum(e.dxftype()=='ARC' for e in entities),2)
            self.assertTrue(all(e.dxf.layer not in ('BEND_UP','BEND_DOWN') for e in entities))
            p=Path(d)/'bends.dxf';export_model(part(),p,'FLAT_DXF_BENDS');doc=ezdxf.readfile(p)
            self.assertEqual(sum(e.dxf.layer=='BEND_UP' for e in doc.modelspace()),1);self.assertEqual(sum(e.dxf.layer=='BEND_DOWN' for e in doc.modelspace()),1)
    def test_parametric_edit_and_hole(self):
        m=part();m['features'][1]['angle']=45;m['features'].append(dict(id='hole',type='sheet_hole',panel='b',x=10,y=8,length=4));p=info(m)
        self.assertAlmostEqual(p['developed_length'],85+math.radians(135)*3.8)
        self.assertTrue(rebuild(m).isValid())
    def test_invalid_tab_and_cut(self):
        m=part();m['features'][3]['panel']='a';self.assertRaises(ValueError,rebuild,m)
        m=part();m['features'][4]['x']=1;self.assertRaises(ValueError,rebuild,m)
    def test_flat_face(self):
        m=part();m['features']=m['features'][:1];self.assertAlmostEqual(rebuild(m).Volume(),4000);self.assertAlmostEqual(info(m)['area'],2000)
