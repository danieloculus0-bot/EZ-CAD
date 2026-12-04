import unittest
from copy import deepcopy
from ezcad.persistent_mates import set_mates,refresh_mates,remove_mates
from ezcad.assembly_mates import faces
from ezcad.kernel import rebuild
from ezcad.motion import Assembly
from test_assembly_mates import model,box,face

def seating(m,moving,fixed):
    return [
        {'kind':'coincident','moving_ref':face(m,moving,[0,0,-1]),'fixed_id':fixed,'fixed_ref':face(m,fixed,[0,0,1])},
        {'kind':'flush','moving_ref':face(m,moving,[1,0,0]),'fixed_id':fixed,'fixed_ref':face(m,fixed,[1,0,0])},
        {'kind':'flush','moving_ref':face(m,moving,[0,1,0]),'fixed_id':fixed,'fixed_ref':face(m,fixed,[0,1,0])}
    ]

class PersistentMates(unittest.TestCase):
    def test_resize_chain(self):
        m=model()
        m['features'].append({'id':'third','type':'component','document':box(),'tx':50,'tz':40})
        m=set_mates(m,'moving',seating(m,'moving','fixed'))['model']
        m=set_mates(m,'third',seating(m,'third','moving'))['model']
        m['features'][0]['document']['features'][1]['distance']=15
        before=deepcopy(m)
        # Reverse record order to exercise topological ordering.
        m['assembly_mates'].reverse()
        before['assembly_mates'].reverse()
        r=refresh_mates(m)
        self.assertEqual(m,before)
        p=Assembly(r,rebuild).pose()
        self.assertAlmostEqual(p['moving'].BoundingBox().zmin,15,places=5)
        self.assertAlmostEqual(p['third'].BoundingBox().zmin,25,places=5)
        self.assertEqual(len(rebuild(m).Solids()),3)

    def test_cycle_and_stale_fail_atomically(self):
        m=model()
        m=set_mates(m,'moving',seating(m,'moving','fixed'))['model']
        old=deepcopy(m)
        with self.assertRaisesRegex(ValueError,'Circular'):
            set_mates(m,'fixed',seating(m,'fixed','moving'))
        self.assertEqual(m,old)
        m['features'][0]['suppressed']=True
        old=deepcopy(m)
        with self.assertRaisesRegex(ValueError,'Assembly mate'):
            refresh_mates(m)
        self.assertEqual(m,old)

    def test_remove(self):
        m=model()
        m=set_mates(m,'moving',seating(m,'moving','fixed'))['model']
        r=remove_mates(m,'moving')['model']
        self.assertNotIn('assembly_mates',r)
        self.assertEqual(r['features'],m['features'])
