"""Open-corner sheet metal tray/enclosure validated against bend allowance math."""
import math
import tempfile
import unittest
from pathlib import Path

import ezdxf

from ezcad.sheetmetal import build, export_flat, info

T, R, K = 1.5, 2.0, .44


def tray(**edge):
    flange = dict(length=30, angle=90, radius=R) | edge
    return {'version': 1, 'units': 'in', 'features': [
        {'id': 'root', 'type': 'sheet_face', 'length': 100, 'width': 60, 'thickness': T, 'k_factor': K},
        {'id': 'end', 'type': 'sheet_flange', 'length': 30, 'angle': 90, 'radius': R},
        {'id': 'st', 'type': 'sheet_edge_flange', 'edge': 'start', **flange},
        {'id': 'l', 'type': 'sheet_edge_flange', 'edge': 'left', **flange},
        {'id': 'r', 'type': 'sheet_edge_flange', 'edge': 'right', **flange}]}


class Enclosure(unittest.TestCase):
    def test_flat_blank_matches_bend_allowance(self):
        ba = math.pi / 2 * (R + K * T)  # Machinery's Handbook BA, 90 degrees
        flat = build(tray(), True)
        bb = flat.BoundingBox()
        self.assertAlmostEqual(bb.xlen, 100 + 2 * (ba + 30), places=6)
        self.assertAlmostEqual(bb.ylen, 60 + 2 * (ba + 30), places=6)
        relief = T
        area = 100 * 60 + 2 * 60 * (ba + 30) + 2 * (100 - 2 * relief) * (ba + 30)
        self.assertAlmostEqual(flat.Volume() / T, area, places=4)
        for bend in info(tray())['bends']:
            self.assertAlmostEqual(bend['allowance'], ba, places=9)
            self.assertAlmostEqual(bend['bend_deduction'], 2 * (R + T) - ba, places=9)

    def test_folded_tray_is_one_valid_body_with_open_corners(self):
        shape = build(tray())
        self.assertTrue(shape.isValid())
        self.assertEqual(len(shape.Solids()), 1)
        sector = math.pi / 4 * ((R + T)**2 - R**2)
        expected = T * (100 * 60 + 2 * 60 * 30 + 2 * 97 * 30) + sector * (2 * 60 + 2 * 97)
        self.assertAlmostEqual(shape.Volume(), expected, places=4)
        bb = shape.BoundingBox()
        self.assertAlmostEqual(bb.xlen, 100 + 2 * (R + T), places=6)
        self.assertAlmostEqual(bb.ylen, 60 + 2 * (R + T), places=6)

    def test_dxf_bend_lines_for_every_flange(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'tray.dxf'
            export_flat(tray(), path, True)
            doc = ezdxf.readfile(path)
            lines = [e for e in doc.modelspace() if e.dxf.layer == 'BEND_UP']
            self.assertEqual(len(lines), 4)
            ba = math.pi / 2 * (R + K * T)
            ys = sorted(round(e.dxf.start.y, 6) for e in lines if abs(e.dxf.start.y - e.dxf.end.y) < 1e-9)
            self.assertEqual(ys, [round(-30 - ba / 2, 6), round(30 + ba / 2, 6)])

    def test_open_hem_and_invalid_edges(self):
        hem = {'version': 1, 'units': 'in', 'features': [
            {'id': 'root', 'type': 'sheet_face', 'length': 50, 'width': 20, 'thickness': 1, 'k_factor': .5},
            {'id': 'h', 'type': 'sheet_edge_flange', 'edge': 'right', 'length': 8, 'angle': 180, 'radius': 1}]}
        shape = build(hem)
        self.assertTrue(shape.isValid())
        self.assertAlmostEqual(info(hem)['bends'][0]['allowance'], math.pi * 1.5, places=9)
        bad = tray()
        bad['features'].append(dict(bad['features'][-1], id='r2'))
        with self.assertRaisesRegex(ValueError, 'one flange per'):
            build(bad)
        with self.assertRaisesRegex(ValueError, 'start, left or right'):
            build(tray(edge='end'))
        with self.assertRaisesRegex(ValueError, 'relief'):
            build(tray(relief=60))


if __name__ == '__main__':
    unittest.main()
