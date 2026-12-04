import math
import unittest
from types import SimpleNamespace as NS

from ezcad.beam_preview import solve
from ezcad.cam_review import summarize

class WorkbenchPolishTests(unittest.TestCase):
    def test_cantilever_matches_closed_form(self):
        props = {"bounds": [100, 10, 10], "volume": 10000, "area": 4200, "solids": 1}
        setup = {"axis": "X", "load_axis": "Y", "force_n": 100, "youngs_mpa": 200000, "yield_mpa": 250}
        result = solve(props, setup)
        self.assertAlmostEqual(result["tip_displacement_mm"], .2, places=10)
        self.assertAlmostEqual(result["root_bending_stress_mpa"], 60)
        self.assertAlmostEqual(result["root_reaction_n"], -100)
        self.assertAlmostEqual(result["root_moment_n_mm"], -10000)
        self.assertAlmostEqual(result["nominal_yield_ratio"], 250/60)

    def test_nonrectangular_and_invalid_axes_rejected(self):
        props = {"bounds": [100, 10, 10], "volume": 9990, "area": 4200, "solids": 1}
        setup = {"axis": "X", "load_axis": "Y", "force_n": 100, "youngs_mpa": 200000, "yield_mpa": 250}
        with self.assertRaises(ValueError):
            solve(props, setup)
        with self.assertRaises(ValueError):
            solve({**props, "volume": 10000}, {**setup, "load_axis": "X"})

    def test_cam_center_coordinates_and_time(self):
        plan = NS(setup=NS(width_mm=20, height_mm=10, offset_xy=lambda: (-10,-5)),
                  moves=[NS(mode="rapid", x=0,y=0,z=5,feed=None),
                         NS(mode="feed",x=0,y=0,z=-1,feed=60),
                         NS(mode="feed",x=20,y=0,z=-1,feed=120),
                         NS(mode="rapid",x=20,y=0,z=5,feed=None)])
        result = summarize(plan)
        self.assertEqual(result["stock_xy_mm"], [-10,-5,20,10])
        self.assertEqual(result["moves"][0]["x"], -10)
        self.assertEqual(result["moves"][2]["x"], 10)
        self.assertAlmostEqual(result["feed_minutes"], 6/60+20/120)
        self.assertAlmostEqual(result["feed_distance_mm"], 26)
        self.assertAlmostEqual(result["rapid_distance_mm"], 6)
        self.assertIn("3,feed,10.000000,-5.000000,-1.000000,120.000000", result["move_csv"])
