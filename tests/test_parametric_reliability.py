"""Representative native CAD reliability acceptance (analytic/synthetic fixtures)."""
import copy
import json
import math
import tempfile
import unittest
from pathlib import Path
import cadquery as cq
from ezcad.kernel import rebuild, preview, export_model
from ezcad.drafting import constrained_polygon

def rect(id='s',**kw):
    return dict(id=id,type='sketch',kind='rectangle',plane='XY',offset=0,x=0,y=0,w=80,h=40)|kw

def circle(id='circle',**kw):
    return dict(id=id,type='sketch',kind='circle',plane='XY',offset=0,x=0,y=0,r=3)|kw

def ext(id='e',sketch='s',**kw):
    return dict(id=id,type='extrude',sketch=sketch,distance=10)|kw

def doc(*f):
    return dict(version=1,units='in',features=list(f))

class ParametricReliability(unittest.TestCase):
    def test_patterned_hole_rim_chamfer_and_step(self):
        hole=dict(id='h',type='hole',plane='XY',x=-20,y=0,offset=10,diameter=6,depth=10)
        pattern=dict(id='p',type='linear_pattern',source='h',axis='X',count=3,spacing=20)
        model=doc(rect(),ext(),hole,pattern)
        data=preview(model)
        ref=next(r for r in data['edge_refs'] if r.get('topology',{}).get('scheme')=='through-cut-ring-v1'
                 and r['topology']['ring']['role'][0]=='p'
                 and r['topology']['ring']['role'][-2:]==[2,'max'])
        model['features'].append(dict(id='c',type='chamfer',size=1,edge_refs=[ref]))
        model['parameters']={'spacing':dict(feature='p',field='spacing',expression='3/4 in'),
                             'width':dict(feature='s',field='w',expression='4 in'),
                             'diameter':dict(feature='h',field='diameter',expression='1/4 in')}
        reopened=json.loads(json.dumps(model))
        shape=rebuild(reopened)
        radius=3.175
        expected=101.6*40*10-3*math.pi*radius**2*10-math.pi*((radius+1)**2+(radius+1)*radius+radius**2)/3+math.pi*radius**2
        self.assertTrue(shape.isValid())
        self.assertAlmostEqual(shape.Volume(),expected,places=4)
        self.assertFalse(shape.isInside(cq.Vector(18.1+radius+.2,0,9.8),1e-6))
        self.assertTrue(shape.isInside(cq.Vector(-20+radius+.2,0,9.8),1e-6))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'plate.step'
            export_model(reopened,path,'STEP')
            self.assertAlmostEqual(cq.importers.importStep(str(path)).val().Volume(),expected,places=4)
        invalid=copy.deepcopy(reopened);invalid['features'][3]['count']=2
        with self.assertRaisesRegex(ValueError,'provenance changed'):
            rebuild(invalid)

    def test_cut_outer_corner_and_circle_rim(self):
        model=doc(rect(),ext(),circle(x=5),ext('cut','circle',operation='cut'))
        data=preview(model)
        corner=next(r for r in data['edge_refs'] if r.get('topology',{}).get('role')==['min','max','mid'])
        self.assertEqual(sum(r.get('topology',{}).get('scheme')=='through-cut-ring-v1' for r in data['edge_refs']),2)
        model['features'].append(dict(id='c',type='chamfer',size=1,edge_refs=[corner]))
        model['features'][0]['w']=100
        self.assertAlmostEqual(rebuild(model).Volume(),100*40*10-math.pi*9*10-5,places=4)

    def test_offset_plane_projection_and_dependency(self):
        model=doc(rect(w=20,h=10),dict(id='d',type='datum_plane',plane='XY',offset=20),
                  rect('linked',datum_ref='d',profile_ref='s',offset=0),ext('e','linked',distance=5))
        model['parameters']={'height':dict(feature='d',field='offset',expression='1 in'),
                             'width':dict(feature='s',field='w',expression='2 in')}
        original=copy.deepcopy(model)
        shape=rebuild(model)
        self.assertAlmostEqual(shape.Volume(),50.8*10*5)
        self.assertAlmostEqual(shape.Center().z,27.9)
        self.assertEqual(model,original)
        self.assertAlmostEqual(preview(model)['datums'][0]['offset'],25.4)
        for i in (0,1):
            invalid=copy.deepcopy(model);invalid['features'][i]['suppressed']=True
            with self.assertRaisesRegex(ValueError,'earlier active'):
                rebuild(invalid)

    def test_multibody_targeted_cut_and_pattern(self):
        model=doc(rect(w=20,h=20),ext(),rect('s2',w=20,h=20,offset=20),ext('e2','s2'),
                  dict(id='h',type='hole',plane='XY',x=-4,y=0,offset=30,diameter=4,depth=30,body_target='e2'),
                  dict(id='p',type='linear_pattern',source='h',axis='X',count=2,spacing=8))
        shape=rebuild(model)
        self.assertEqual(len(shape.Solids()),2)
        self.assertAlmostEqual(shape.Volume(),8000-2*math.pi*4*10,places=5)
        self.assertTrue(shape.isInside(cq.Vector(-4,0,5),1e-6))
        self.assertFalse(shape.isInside(cq.Vector(-4,0,25),1e-6))
        broken=copy.deepcopy(model);broken['features'][4]['body_target']='missing'
        with self.assertRaisesRegex(ValueError,'Body target reference'):
            rebuild(broken)

    def test_local_constraint_rank_and_vertex_dimensions(self):
        points=[[0,0],[20,0],[20,10],[0,10]]
        constraints=[dict(type='fixed',i=0,x=0,y=0),dict(type='horizontal',i=0),dict(type='vertical',i=1),
                     dict(type='horizontal',i=2),dict(type='vertical',i=3),
                     dict(type='distance_x',i=0,j=1,value=20),dict(type='distance_y',i=1,j=2,value=10)]
        solved,report=constrained_polygon(points,constraints,report=True)
        self.assertEqual(report['degrees_of_freedom'],0)
        self.assertEqual(report['rank'],8)
        self.assertLess(report['max_residual'],1e-6)
        self.assertEqual(constrained_polygon(points,[],report=True)[1]['degrees_of_freedom'],8)
        self.assertAlmostEqual(solved[2][0],20)
