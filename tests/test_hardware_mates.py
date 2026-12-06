import unittest
from copy import deepcopy
from unittest.mock import patch
from ezcad.hardware import place_hardware,refresh_hardware,detach_hardware
from ezcad.kernel import rebuild
from ezcad.drawing_bom import assembly_bom
from test_fasteners import stack

def increase_top(model, thickness):
    top=next(f for f in model['features'] if f['id']=='top')
    top['document']['features'][1]['distance']=thickness
    top['document']['features'][2].update(offset=thickness,depth=thickness)

class HardwareMates(unittest.TestCase):
    def test_resize_preserves_ids_and_embedded_catalog(self):
        m=place_hardware(stack(),'top','h','hw')['model']
        self.assertEqual(len(m['hardware_mates']),1)
        old=deepcopy(m)
        increase_top(m,15)
        edited=deepcopy(m)
        with patch('ezcad.hardware.available_catalog',side_effect=AssertionError('catalog should not be read')):
            r=refresh_hardware(m)
        self.assertEqual(m,edited)
        self.assertEqual(r['hardware_mates'][0]['ids'],old['hardware_mates'][0]['ids'])
        def bolt(doc):return next(f for f in doc['features'] if f['id']=='hw-bolt')
        self.assertAlmostEqual(bolt(old)['document']['features'][1]['distance'],22.225)
        self.assertAlmostEqual(bolt(r)['document']['features'][1]['distance'],31.75)
        self.assertNotEqual(bolt(old)['part_number'],bolt(r)['part_number'])
        self.assertEqual(len(rebuild(r).Solids()),6)
        self.assertEqual(refresh_hardware(r),r)

    def test_stale_source_rollback(self):
        m=place_hardware(stack(),'top','h','hw')['model']
        next(f for f in m['features'] if f['id']=='bottom')['tx']=2
        before=deepcopy(m)
        with self.assertRaisesRegex(ValueError,'Hardware mate hw'):
            refresh_hardware(m)
        self.assertEqual(m,before)
        with self.assertRaisesRegex(ValueError,'Hardware mate hw'):
            rebuild(m)

    def test_same_washers_group_in_bom(self):
        m=place_hardware(stack(),'top','h','hw')['model']
        rows=assembly_bom(m,include_anchors=False)['rows']
        washers=[r for r in rows if 'washer' in r['description']]
        self.assertEqual(len(washers),1)
        self.assertEqual(washers[0]['quantity'],2)

    def test_incomplete_hardware_rejected(self):
        m=place_hardware(stack(),'top','h','hw')['model']
        m['features']=[f for f in m['features'] if f['id']!='hw-nut']
        with self.assertRaisesRegex(ValueError,'incomplete'):
            refresh_hardware(m)


    def test_detach_and_remove(self):
        m=place_hardware(stack(),'top','h','hw')['model']
        detached=detach_hardware(m,'hw')
        self.assertNotIn('hardware_mates',detached)
        self.assertEqual(len(detached['features']),6)
        removed=detach_hardware(m,'hw',remove=True)
        self.assertEqual(len(removed['features']),2)
        self.assertEqual(len(m['features']),6)


class HardwarePatternMates(unittest.TestCase):
    def test_whole_pattern_stacks_and_spacing_regeneration(self):
        from test_fasteners import BoltPatterns
        from ezcad.hardware import plan_hardware_pattern,place_hardware_pattern
        model=BoltPatterns.pattern_stack()
        for f in model['features']:
            f['document']['features'][-1]['spacing']=20
        before=deepcopy(model)
        review=plan_hardware_pattern(model,'top','p')
        self.assertEqual(review['stack_count'],3)
        placed=place_hardware_pattern(model,'top','p','fasteners')
        self.assertEqual(model,before)
        self.assertEqual(len(placed['stack_ids']),3)
        self.assertEqual(len(placed['model']['hardware_mates']),3)
        self.assertEqual(len(rebuild(placed['model']).Solids()),14)
        updated=deepcopy(placed['model'])
        for f in updated['features']:
            if f['id'] in ('top','bottom'):f['document']['features'][-1]['spacing']=22
        regenerated=refresh_hardware(updated)
        self.assertEqual([r['ids'] for r in regenerated['hardware_mates']],[r['ids'] for r in placed['model']['hardware_mates']])
        bolts=[f for f in regenerated['features'] if f['id'].startswith('fasteners-') and f['id'].endswith('-bolt')]
        self.assertEqual([round(f['tx'],6) for f in bolts],[-15,7,29])

    def test_pattern_missing_mate_fails_atomically(self):
        from test_fasteners import BoltPatterns
        from ezcad.hardware import place_hardware_pattern
        model=BoltPatterns.pattern_stack()
        model['features'][0]['document']['features'][-1]['count']=2
        before=deepcopy(model)
        with self.assertRaises(ValueError):
            place_hardware_pattern(model,'top','p','fasteners')
        self.assertEqual(model,before)
