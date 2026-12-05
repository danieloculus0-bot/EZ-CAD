import copy
import json
import math
import unittest

import cadquery as cq

from ezcad.kernel import rebuild
from ezcad.mechanical_turned_parametric import fields, regenerate
from ezcad.parameters import resolve


def fixture(mode='parallel_axial_equal_radius_blend'):
    sketch={'id':'sk','type':'sketch','kind':'polygon','plane':'XZ',
        'turned_recipe':mode,'turn_branch':1,'turn_left_length':25.,
        'turn_start_diameter':40.,'turn_radius':50.}
    if mode=='parallel_axial_equal_radius_blend':
        sketch.update(turn_blend_length=50.,turn_right_length=25.)
    else:
        sketch.update(turn_left_length=40.,turn_arc_length=40.,
                      turn_start_diameter=50.,turn_junction_diameter=50.)
    regenerate(sketch)
    return {'version':1,'units':'in','features':[sketch,
        {'id':'rev','type':'revolve','sketch':'sk','angle':360,'operation':'join'}],
        'parameters':{key.removeprefix('turn_'):{'feature':'sk','field':key,'expression':''}
                      for key in sorted(fields(sketch))}}


class ParametricTurned(unittest.TestCase):
    def verify_geometry(self,model,radius,count,length):
        resolved,_=resolve(model)
        sketch=resolved['features'][0]
        expected=regenerate(copy.deepcopy(sketch))
        solid=rebuild(model)
        self.assertTrue(solid.isValid())
        self.assertEqual(len(solid.Solids()),1)
        self.assertAlmostEqual(solid.BoundingBox().zlen,length,places=5)
        self.assertAlmostEqual(solid.Volume(),expected,places=5)
        plane=cq.Plane.XZ()
        vec=lambda p:plane.toWorldCoords(tuple(p))
        edges=[]
        for entity in sketch['curve_loops'][0]['entities']:
            a,b=vec(entity['start']),vec(entity['end'])
            if entity['kind']=='arc':
                edges.append(cq.Edge.makeThreePointArc(a,vec(entity['mid']),b))
            else:edges.append(cq.Edge.makeLine(a,b))
        arcs=[e for e in edges if e.geomType()=='CIRCLE']
        self.assertEqual(len(arcs),count)
        for arc in arcs:self.assertAlmostEqual(arc.radius(),radius,places=7)
        for a,b in zip(edges[1:-3],edges[2:-2]):
            self.assertGreater(a.tangentAt(1).dot(b.tangentAt(0)),1-1e-10)
        return solid.Volume()

    def test_edit_shared_radius_and_equation_reopen(self):
        model=fixture();before=copy.deepcopy(model)
        old=self.verify_geometry(model,50,2,100)
        self.assertEqual(model,before)
        model=json.loads(json.dumps(model))
        model['parameters']['radius']['expression']='=65 mm'
        model['parameters']['left_length']['expression']='=30 mm'
        model['parameters']['right_length']['expression']='=left_length'
        edited=copy.deepcopy(model)
        new=self.verify_geometry(model,65,2,110)
        self.assertNotAlmostEqual(old,new)
        self.assertEqual(model,edited)

    def test_line_arc_and_invalid_edit(self):
        model=fixture('line_arc_tangent')
        self.verify_geometry(model,50,1,80)
        model['parameters']['radius']['expression']='=65 mm'
        model['parameters']['junction_diameter']['expression']='=48 mm'
        self.verify_geometry(model,65,1,80)
        model=fixture()
        model['parameters']['radius']['expression']='=20 mm'
        with self.assertRaisesRegex(ValueError,'Half blend length'):
            rebuild(model)

    def test_without_parameter_table_and_nonrecipe_field_rejected(self):
        model=fixture()
        del model['parameters']
        model['features'][0]['turn_radius']=65.
        self.verify_geometry(model,65,2,100)
        plain={'version':1,'units':'in','features':[{'id':'s','type':'sketch','kind':'circle',
               'x':0,'y':0,'r':5,'turn_radius':3}],
               'parameters':{'radius':{'feature':'s','field':'turn_radius','expression':''}}}
        with self.assertRaisesRegex(ValueError,'Invalid parameter target'):resolve(plain)
