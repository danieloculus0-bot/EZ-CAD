"""Manufacturing benchmark: independently calculated straight-bend blank."""
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import ezdxf
from ezcad.sheetmetal import info,export_flat


def fixture():
    return {'version':1,'units':'in','features':[
        {'id':'root','type':'sheet_face','length':76.2,'width':50.8,'thickness':1.524,'k_factor':.42},
        {'id':'b1','type':'sheet_flange','length':25.4,'angle':90,'radius':2.54},
        {'id':'b2','type':'sheet_flange','length':19.05,'angle':-45,'radius':3.175,'k_factor':.38},
        {'id':'h','type':'sheet_hole','panel':'root','x':38.1,'y':0,'length':6.35}
    ]}


class SheetManufacturingBenchmark(unittest.TestCase):
    def test_independent_bend_schedule(self):
        m=fixture();r=info(m);t=1.524
        lengths=[math.pi/2*(2.54+.42*t),math.pi/4*(3.175+.38*t)]
        self.assertAlmostEqual(r['developed_length'],76.2+25.4+19.05+sum(lengths),places=6)
        self.assertAlmostEqual(r['area'],r['developed_length']*50.8-math.pi*3.175**2,places=6)
        for v,angle,allow,direction in zip(r['bends'],[90,-45],lengths,['UP','DOWN']):
            self.assertEqual(v['direction'],direction);self.assertAlmostEqual(v['angle_deg'],angle)
            self.assertAlmostEqual(v['allowance'],allow,places=7)
            self.assertAlmostEqual(v['bend_deduction'],2*(v['radius']+t)*math.tan(abs(math.radians(angle))/2)-allow)
            self.assertAlmostEqual(v['flat_center'],(v['flat_start']+v['flat_end'])/2)

    def test_dxf_manufacturing_roundtrip(self):
        m=fixture()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'flat.dxf';export_flat(m,p,True)
            doc=ezdxf.readfile(p);self.assertEqual(doc.units,4)
            entities=list(doc.modelspace())
            for bend in info(m)['bends']:
                e=[x for x in entities if x.dxf.layer=='BEND_'+bend['direction']]
                self.assertEqual(len(e),1);self.assertAlmostEqual(e[0].dxf.start.x,bend['flat_center'],places=6)
                self.assertAlmostEqual(abs(e[0].dxf.end.y-e[0].dxf.start.y),50.8,places=6)
            circles=[e for e in entities if e.dxftype()=='CIRCLE']
            self.assertEqual(len(circles),1);self.assertAlmostEqual(circles[0].dxf.radius,3.175,places=6)
            original=p.read_bytes()
            with patch('ezcad.sheetmetal.exporters.export',side_effect=RuntimeError('synthetic export failure')):
                with self.assertRaises(RuntimeError):export_flat(m,p,True)
            self.assertEqual(p.read_bytes(),original)

if __name__=='__main__':unittest.main()
