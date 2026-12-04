import copy
import math
import unittest
from ezcad.engineering_scale import infer


def project(x,y):
    # Independent forward camera model: perspective foreshortening in both axes.
    d=1+.002*x+.004*y
    return [(100+4*x+.6*y)/d,(90+.4*x+3*y)/d]


def fixture():
    return {'reviewed_planar_geometry':True,'rectification':{
        'corners_px':[project(0,0),project(100,0),project(100,80),project(0,80)],
        'width':100,'height':80,'unit':'mm','calibration_allowance_mm':.05},
        'targets':[{'id':'a','endpoints_px':[project(20,10),project(70,10)],'endpoint_error_px':.01},
                   {'id':'b','endpoints_px':[project(20,20),project(20,70)],'endpoint_error_px':.01}],
        'equal_dimension_groups':[{'id':'equal','members':['a','b']}]}


class MechanicalRectification(unittest.TestCase):
    def test_projective_metric_recovery(self):
        req=fixture(); before=copy.deepcopy(req)
        out=infer(req,1000,600,'synthetic')
        self.assertEqual(req,before)
        self.assertEqual(out['method'],'rectangular_perspective_reference')
        self.assertFalse(out['rectification']['independent_calibration_verified'])
        for m in out['measurements']:
            self.assertAlmostEqual(m['raw_mm'],50,places=8)
            self.assertLess(m['interval_mm'][0],49.9)
            self.assertGreater(m['interval_mm'][1],50.1)
            self.assertEqual(m['suggested_nominal']['value'],50)
        self.assertEqual(out['equal_dimension_groups'][0]['suggested_nominal']['value'],50)
        self.assertNotAlmostEqual(math.dist(*req['targets'][0]['endpoints_px']),
                                  math.dist(*req['targets'][1]['endpoints_px']),places=1)
        self.assertEqual(out['source_sha256'],'synthetic')

    def test_reject_outside_and_degenerate_reference(self):
        req=fixture()
        req['targets'][0]['endpoints_px'][0]=project(0,0)
        with self.assertRaisesRegex(ValueError,'outside'):
            infer(req,1000,600,'synthetic')
        req=fixture(); c=req['rectification']['corners_px'];c[1],c[2]=c[2],c[1]
        with self.assertRaisesRegex(ValueError,'convex'):
            infer(req,1000,600,'synthetic')
        req=fixture(); req['rectification'].pop('calibration_allowance_mm')
        with self.assertRaises(ValueError):
            infer(req,1000,600,'synthetic')
        req=fixture(); req['anchors']=[{'id':'extra'}]
        with self.assertRaisesRegex(ValueError,'either'):
            infer(req,1000,600,'synthetic')

    def test_calibration_allowance_widens_intervals(self):
        req=fixture(); narrow=infer(req,1000,600,'synthetic')['measurements'][0]
        req['rectification']['calibration_allowance_mm']=.5
        wide=infer(req,1000,600,'synthetic')['measurements'][0]
        self.assertEqual(wide['raw_mm'],narrow['raw_mm'])
        self.assertAlmostEqual(narrow['interval_mm'][0]-wide['interval_mm'][0],.9)
        self.assertAlmostEqual(wide['interval_mm'][1]-narrow['interval_mm'][1],.9)
