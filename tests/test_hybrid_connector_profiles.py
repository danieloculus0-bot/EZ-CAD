import math
import unittest
import numpy as np
import trimesh
from ezcad.hybrid_connectors import connected_cut
from ezcad.hybrid_dowels import dowel_cut
from ezcad.hybrid_connector_profiles import PROFILES
from ezcad.hybrid_edits import topology_key, apply_edits


class ConnectorProfiles(unittest.TestCase):
    def setUp(self):
        self.mesh = trimesh.creation.box(extents=[20]*3)
        self.spec = dict(center_mm=[0,0],diameter_mm=4,depth_mm=3,clearance_mm=.2)

    def test_profiles_and_rotation(self):
        before = topology_key(self.mesh)
        for name, n in PROFILES.items():
            spec = dict(self.spec,profile=name,rotation_deg=15)
            area = n/2*4*math.sin(2*math.pi/n)
            socket_area = n/2*(2+.2/math.cos(math.pi/n))**2*math.sin(2*math.pi/n)
            a,b = connected_cut(self.mesh,2,0,[spec])
            x,y,pin = dowel_cut(self.mesh,2,0,[spec])
            self.assertTrue(all(p.is_volume for p in (a,b,x,y,pin)))
            np.testing.assert_allclose([a.volume,b.volume,x.volume,y.volume,pin.volume],
                [4000+3*area,4000-3.2*socket_area,4000-3.2*socket_area,4000-3.2*socket_area,6*area],
                rtol=0,atol=.001)
        self.assertEqual(topology_key(self.mesh),before)

    def test_taper_all_axes(self):
        s = dict(self.spec,profile='square',rotation_deg=15,taper_deg=10)
        tip = 2-3*math.tan(math.radians(10))
        expected = 4000+2*(4+2*tip+tip**2)
        for axis in range(3):
            a,b = connected_cut(self.mesh,axis,0,[s])
            self.assertTrue(a.is_volume and b.is_volume)
            self.assertAlmostEqual(a.volume,expected,places=3)
            self.assertAlmostEqual(a.bounds[1,axis],3,places=6)
            edit = dict(type='plane_cut',axis=axis,offset_mm=0,side='negative',connectors=[s],
                        topology=topology_key(self.mesh))
            replay = apply_edits(self.mesh,[edit])
            self.assertAlmostEqual(replay.volume,a.volume,places=6)

    def test_legacy_round_and_invalid_parameters(self):
        implicit=connected_cut(self.mesh,2,0,[self.spec])
        explicit=connected_cut(self.mesh,2,0,[dict(self.spec,profile='round',rotation_deg=0,taper_deg=0)])
        for a,b in zip(implicit,explicit):
            self.assertEqual(topology_key(a),topology_key(b))
        for change in (dict(profile='unknown'),dict(taper_deg=30,depth_mm=10),dict(rotation_deg=float('nan'))):
            with self.assertRaises(ValueError):
                connected_cut(self.mesh,2,0,[dict(self.spec,**change)])
        with self.assertRaises(ValueError):
            dowel_cut(self.mesh,2,0,[dict(self.spec,taper_deg=5)])
