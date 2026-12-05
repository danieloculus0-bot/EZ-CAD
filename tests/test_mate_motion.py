import unittest
from copy import deepcopy
from ezcad.assembly_mates import faces
from ezcad.persistent_mates import set_mates
from ezcad.mate_motion import info,move
from ezcad.motion import Assembly
from ezcad.kernel import rebuild
from test_assembly_mates import model,face

class MateMotionIntegration(unittest.TestCase):
    def test_slide_and_collision_rollback(self):
        m=model()
        # Two flush planes separated in Z leave only Z translation.
        specs=[{'kind':'flush','moving_ref':face(m,'moving',axis),'fixed_id':'fixed',
                'fixed_ref':face(m,'fixed',axis)} for axis in ([1,0,0],[0,1,0])]
        m=set_mates(m,'moving',specs,accept_underconstrained=True)['model']
        before=deepcopy(m);s=info(m,'moving')
        self.assertEqual(s['joint_kind'],'slider')
        direction=s['axis'][2]
        r=move(m,'moving','slide',5*direction)
        self.assertEqual(m,before)
        p=Assembly(r['model'],rebuild).pose()['moving']
        self.assertAlmostEqual(p.BoundingBox().zmin,25,places=5)
        self.assertTrue(r['endpoint_collision_verified'])
        self.assertFalse(r['continuous_path_verified'])
        with self.assertRaisesRegex(ValueError,'interference'):
            move(m,'moving','slide',-15*direction)
        self.assertEqual(m,before)
