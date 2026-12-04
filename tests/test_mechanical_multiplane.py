import copy
import unittest
from ezcad.engineering_scale import infer
from ezcad.kernel import rebuild


def top(x,y):
    d=1+.002*x+.004*y
    return [(100+4*x+.6*y)/d,(90+.4*x+3*y)/d]


def side(x,y):
    d=1+.001*x+.002*y
    return [500+(30+3*x+.5*y)/d,80+(20+.3*x+3*y)/d]


def face(axis,project,w,h,targets):
    return {'plane':axis,'rectification':{
        'corners_px':[project(0,0),project(w,0),project(w,h),project(0,h)],
        'width':w,'height':h,'unit':'mm','calibration_allowance_mm':.05},
        'targets':[{'id':tid,'dimension':dim,'endpoints_px':[project(*a),project(*b)],
                    'endpoint_error_px':.01} for tid,dim,a,b in targets]}


def fixture():
    return {'reviewed_planar_geometry':True,'profile':'metric','planes':[
        face('XY',top,100,80,[('top_w','width',(20,10),(70,10)),
                             ('top_l','length',(20,20),(20,60))]),
        face('XZ',side,100,60,[('side_w','width',(20,10),(70,10)),
                              ('side_h','height',(20,15),(20,45))])]}


class MechanicalMultiplane(unittest.TestCase):
    def test_two_faces_recover_native_editable_block(self):
        req=fixture();before=copy.deepcopy(req)
        result=infer(req,1000,600,'synthetic')
        self.assertEqual(req,before)
        self.assertEqual(result['cross_checked_dimensions'],['width'])
        for k,v in {'width':50,'length':40,'height':30}.items():
            self.assertAlmostEqual(result['dimensions'][k]['consensus_mm'],v,places=7)
            self.assertEqual(result['dimensions'][k]['suggested_nominal']['value'],v)
        req.update(reviewed_native_block=True,
                   accepted_dimensions_mm={'width':50,'length':40,'height':30})
        out=infer(req,1000,600,'synthetic')['native_block']
        part=out['model'];solid=rebuild(part)
        self.assertTrue(solid.isValid())
        self.assertAlmostEqual(solid.Volume(),60000,places=6)
        for a,b in zip(out['bounds_mm'],[50,40,30]):
            self.assertAlmostEqual(a,b,places=6)
        part['features'][1]['distance']=35
        self.assertAlmostEqual(rebuild(part).Volume(),70000,places=6)

    def test_conflicting_dimensions_and_explicit_review(self):
        req=fixture()
        req['planes'][1]['targets'][0]['endpoints_px'][1]=side(75,10)
        r=infer(req,1000,600,'synthetic')
        self.assertEqual(r['dimensions']['width']['status'],'conflicting_face_dimensions')
        req.update(reviewed_native_block=True,
                   accepted_dimensions_mm={'width':50,'length':40,'height':30})
        with self.assertRaisesRegex(ValueError,'missing or conflicting'):
            infer(req,1000,600,'synthetic')
        req=fixture();req['accepted_dimensions_mm']={'width':50,'length':40,'height':30}
        with self.assertRaisesRegex(ValueError,'Explicitly review'):
            infer(req,1000,600,'synthetic')
        req['reviewed_native_block']=True;req['accepted_dimensions_mm']['height']=35
        with self.assertRaisesRegex(ValueError,'outside reviewed'):
            infer(req,1000,600,'synthetic')

    def test_reject_diagonal_and_missing_depth(self):
        req=fixture();req['planes'][1]['targets'][1]['endpoints_px'][1]=side(25,45)
        with self.assertRaisesRegex(ValueError,'aligned'):
            infer(req,1000,600,'synthetic')
        req=fixture();req['planes'][1]['targets'].pop()
        self.assertEqual(infer(req,1000,600,'synthetic')['dimensions']['height']['status'],'missing_dimension')
        req.update(reviewed_native_block=True,
                   accepted_dimensions_mm={'width':50,'length':40,'height':30})
        with self.assertRaisesRegex(ValueError,'missing or conflicting'):
            infer(req,1000,600,'synthetic')
