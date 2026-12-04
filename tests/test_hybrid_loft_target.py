import unittest
from ezcad.hybrid_targets import options, partition
from ezcad.kernel import rebuild

class LoftTarget(unittest.TestCase):
    def test_independent_loft_and_extrusion(self):
        def sketch(id,x,z,w):
            return dict(id=id,type='sketch',kind='rectangle',plane='XY',x=x,y=0,w=w,h=w,offset=z)
        doc=dict(version=1,units='in',features=[
            sketch('a',0,0,10),sketch('b',0,10,6),
            dict(id='loft',type='loft',sections=['a','b'],ruled=True),
            sketch('c',40,0,4),dict(id='extrude',type='extrude',sketch='c',distance=5)])
        part=rebuild(doc)
        self.assertEqual(len(part.Solids()),2)
        self.assertEqual({x['id'] for x in options(doc,part)},{'loft','extrude'})
        target,rest=partition(doc,part,'loft')
        self.assertAlmostEqual(target.Volume(), 1960/3, places=4)
        self.assertAlmostEqual(rest.Volume(),80,places=5)
        doc['features'][-1]['distance']=7
        target,rest=partition(doc,rebuild(doc),'loft')
        self.assertAlmostEqual(target.Volume(),1960/3,places=4)
        self.assertAlmostEqual(rest.Volume(),112,places=5)
