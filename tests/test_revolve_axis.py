"""Native revolve axes and region solids; verify numerical design intent."""
import math
import unittest

from ezcad.kernel import rebuild


class RevolveAxisTests(unittest.TestCase):
    def test_region_revolves_about_selected_construction_line(self):
        sketch = dict(id='s',type='sketch',kind='regions',plane='XY',
                      regions=[dict(id='r',outer=[[2,0],[4,0],[4,5],[2,5]],holes=[])],
                      region_construction=[[[1,-5],[1,10]]])
        feature = dict(id='r1',type='revolve',sketch='s',angle=360,operation='join',
                       axis_ref=dict(kind='construction',index=0))
        doc = dict(version=1,units='mm',features=[sketch,feature])
        shape = rebuild(doc)
        self.assertTrue(shape.isValid())
        self.assertAlmostEqual(shape.Volume(),40*math.pi,places=5)
        sketch['region_construction'][0]=[[0,-5],[0,10]]
        self.assertAlmostEqual(rebuild(doc).Volume(),60*math.pi,places=5)

    def test_polygon_selected_edge_and_legacy_axis(self):
        sketch = dict(id='s',type='sketch',kind='polygon',plane='XY',
                      points=[[2,0],[4,0],[4,5],[2,5]])
        feature = dict(id='r1',type='revolve',sketch='s',angle=360,operation='join')
        doc = dict(version=1,units='mm',features=[sketch,feature])
        self.assertAlmostEqual(rebuild(doc).Volume(),60*math.pi,places=5)
        feature['axis_ref']=dict(kind='polygon',index=3)
        self.assertAlmostEqual(rebuild(doc).Volume(),20*math.pi,places=5)
        feature['axis_ref']['index']=99
        with self.assertRaises(ValueError):
            rebuild(doc)
