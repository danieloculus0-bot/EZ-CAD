import unittest
from copy import deepcopy
from ezcad.component_patterns import refresh_patterns
from ezcad.kernel import rebuild, preview
from test_document_kind import NestedOccurrenceTests
from test_fasteners import BoltPatterns

class ComponentPatterns(unittest.TestCase):
    def base(self):
        model=NestedOccurrenceTests().fixture()
        model['features'].pop()
        return model

    def test_rectangular_nested_seed_and_stable_ids(self):
        model=self.base()
        model['component_patterns']=[dict(id='grid',seed='left',kind='rectangular',nx=2,ny=2,dx=250,dy=150,plane='XY')]
        original=deepcopy(model)
        expanded=refresh_patterns(model)
        self.assertEqual(model,original)
        self.assertEqual([f['id'] for f in expanded['features']],['left','grid@0-1','grid@1-0','grid@1-1'])
        self.assertEqual(len(rebuild(model).Solids()),8)
        self.assertEqual(len(preview(model)['occurrence_meshes']),4)
        self.assertTrue(all(f['source_link']==expanded['features'][0]['source_link'] for f in expanded['features']))
        self.assertFalse(any(f['grounded'] for f in expanded['features'][1:]))
        expanded['component_patterns'][0]['dx']=300
        expanded['features'][0]['tx']=12.7
        changed=refresh_patterns(expanded)
        self.assertEqual([f['id'] for f in changed['features']],[f['id'] for f in expanded['features']])
        self.assertAlmostEqual(changed['features'][-1]['tx'],312.7)

    def test_circular_pose_and_partial_angle(self):
        model=self.base()
        model['features'][0]['tx']=200
        model['component_patterns']=[dict(id='ring',seed='left',kind='circular',count=4,angle=360,axis='Z')]
        expanded=refresh_patterns(model)
        self.assertEqual(len(expanded['features']),4)
        for f,(x,y) in zip(expanded['features'],[(200,0),(0,200),(-200,0),(0,-200)]):
            self.assertAlmostEqual(f['tx'],x,places=6)
            self.assertAlmostEqual(f.get('ty',0),y,places=6)
        model['component_patterns'][0].update(count=3,angle=180)
        self.assertAlmostEqual(refresh_patterns(model)['features'][-1]['tx'],-200,places=6)

    def test_hole_pattern_spacing_follows_driver(self):
        model=BoltPatterns.pattern_stack()
        model['document_kind']='assembly'
        model['features'].append(dict(id='seed',type='component',document=self.base()['features'][0]['document']['features'][0]['document'],tz=40))
        model['component_patterns']=[dict(id='holes',seed='seed',kind='hole',driver='top',feature='p')]
        expanded=refresh_patterns(model)
        self.assertEqual([f['tx'] for f in expanded['features'] if f.get('pattern_owner')],[15,30])
        expanded['features'][1]['document']['features'][-1]['spacing']=20
        updated=refresh_patterns(expanded)
        self.assertEqual([f['tx'] for f in updated['features'] if f.get('pattern_owner')],[20,40])
        self.assertEqual([f['id'] for f in updated['features']],[f['id'] for f in expanded['features']])

    def test_invalid_seed_does_not_mutate(self):
        model=self.base()
        model['component_patterns']=[dict(id='bad',seed='missing',kind='rectangular',nx=2,ny=1,dx=20,dy=0)]
        before=deepcopy(model)
        with self.assertRaisesRegex(ValueError,'seed'):
            refresh_patterns(model)
        self.assertEqual(model,before)
