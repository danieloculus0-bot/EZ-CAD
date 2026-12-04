"""Native solids export to STL, 3MF, OBJ and GLB at true scale, closed,
with bodies kept separate; files are reopened by independent parsers."""
import math
import tempfile
import unittest
from pathlib import Path

import trimesh

from ezcad.kernel import export_model, rebuild
from ezcad.threemf import read_3mf

IN = 25.4


def bracket(new_body=False):
    feats = [
        {'id': 's', 'type': 'sketch', 'kind': 'rectangle', 'plane': 'XY', 'offset': 0, 'x': 0, 'y': 0, 'w': 3*IN, 'h': 2*IN},
        {'id': 'e', 'type': 'extrude', 'sketch': 's', 'distance': .5*IN, 'operation': 'join'},
        {'id': 'h', 'type': 'hole', 'x': 0, 'y': 0, 'offset': .5*IN, 'diameter': .5*IN, 'depth': .5*IN,
         'start': 'surface', 'extent': 'through_all'},
    ]
    if new_body:
        feats += [{'id': 's2', 'type': 'sketch', 'kind': 'circle', 'plane': 'XY', 'offset': 0, 'x': 4*IN, 'y': 0, 'r': .5*IN},
                  {'id': 'e2', 'type': 'extrude', 'sketch': 's2', 'distance': IN, 'operation': 'new_body'}]
    return {'version': 1, 'units': 'in', 'features': feats}


def parse_obj(text):
    """Minimal independent OBJ reader: one mesh per "o" object, global
    1-based vertex indices (texture/normal indices ignored)."""
    verts, objects = [], []
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == 'v':
            verts.append([float(v) for v in parts[1:4]])
        elif parts[0] == 'o' or (parts[0] == 'f' and not objects):
            objects.append([])
        if parts[0] == 'f':
            objects[-1].append([int(p.split('/')[0]) - 1 for p in parts[1:4]])
    meshes = []
    for faces in filter(None, objects):
        used = sorted({i for f in faces for i in f})
        remap = {old: new for new, old in enumerate(used)}
        meshes.append(trimesh.Trimesh([verts[i] for i in used], [[remap[i] for i in f] for f in faces]))
    return meshes


def reopen(path, fmt):
    if fmt == '3MF':
        return [trimesh.Trimesh(v, f) for v, f in read_3mf(Path(path).read_bytes())]
    if fmt == 'OBJ':
        return parse_obj(Path(path).read_text())
    loaded = trimesh.load(str(path), file_type=fmt.lower())
    if isinstance(loaded, trimesh.Scene):
        return list(loaded.dump()) if hasattr(loaded, 'dump') else list(loaded.geometry.values())
    return [loaded]


class NativeMeshExport(unittest.TestCase):
    def test_single_body_all_formats_true_scale_and_closed(self):
        model = bracket()
        exact = rebuild(model).Volume()
        for fmt in ('STL', '3MF', 'OBJ', 'GLB'):
            with self.subTest(fmt=fmt), tempfile.TemporaryDirectory() as d:
                path = Path(d) / f'bracket.{fmt.lower()}'
                info = export_model(model, path, fmt, quality='fine', name='Bracket')
                self.assertEqual(info['objects'], 1)
                [mesh] = reopen(path, fmt)
                mesh.merge_vertices()
                self.assertTrue(mesh.is_watertight, fmt)
                self.assertAlmostEqual(abs(mesh.volume) / exact, 1, delta=2e-3)
                for got, want in zip(sorted(mesh.extents), sorted((3*IN, 2*IN, .5*IN))):
                    self.assertAlmostEqual(got, want, delta=1e-3)

    def test_bodies_stay_separate(self):
        model = bracket(new_body=True)
        for fmt in ('3MF', 'OBJ', 'GLB'):
            with self.subTest(fmt=fmt), tempfile.TemporaryDirectory() as d:
                path = Path(d) / f'two.{fmt.lower()}'
                self.assertEqual(export_model(model, path, fmt)['objects'], 2)
                volumes = sorted(abs(m.volume) for m in reopen(path, fmt))
                self.assertEqual(len(volumes), 2)
                self.assertAlmostEqual(volumes[0], math.pi*(.5*IN)**2*IN, delta=volumes[0]*5e-3)

    def test_quality_controls_density(self):
        model = bracket()
        counts = {}
        for q in ('draft', 'standard', 'fine'):
            with tempfile.TemporaryDirectory() as d:
                counts[q] = export_model(model, Path(d)/'p.stl', 'STL', quality=q)['triangles']
        self.assertLess(counts['draft'], counts['standard'])
        self.assertLess(counts['standard'], counts['fine'])
        with self.assertRaisesRegex(ValueError, 'Mesh quality'):
            export_model(model, '/tmp/never.stl', 'STL', quality='ultra')


if __name__ == '__main__':
    unittest.main()
