"""Generated-mesh insertion acceptance: document round trip and export.

The generated GLB is a synthetic corpus shape returned through the real
``/api/generation`` result builder (``execute``) with only the neural call
patched; no real-weight inference is claimed.
"""
import base64
import copy
import hashlib
import io
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import trimesh
from PIL import Image

from ezcad import generator_acceptance as ga
from ezcad.generation import execute
from ezcad.kernel import export_model, preview
from ezcad.threemf import export_model_3mf, read_3mf


def sha(data):
    return hashlib.sha256(data).hexdigest()


def photo():
    buf = io.BytesIO()
    Image.new('RGB', (32, 24), (90, 120, 30)).save(buf, format='PNG')
    return buf.getvalue()


def generated():
    """Corpus box exported like a generator would: glTF Y-up GLB."""
    box = ga.corpus()['box_100x60x40']['mesh'].copy()
    box.apply_transform(trimesh.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0]))
    glb = box.export(file_type='glb')
    raw = photo()
    with patch('ezcad.generation.photo_mesh', return_value=(glb, {'source_sha256': sha(raw)})):
        result = execute({'operation': 'photo_mesh', 'source': base64.b64encode(raw).decode(),
                          'allow_estimate': True})
    return result, raw


def inserted(result, size_mm=100):
    """Same feature record the UI's insertMeshData creates (workshop.js)."""
    return {'version': 1, 'units': 'mm', 'features': [{
        'id': 'gen-1', 'type': 'mesh_body', 'name': 'Generated Mesh', 'source': result['glb'],
        'format': 'glb', 'source_sha256': result['artifact_sha256'],
        'photo_sha256': result['source_sha256'], 'size_mm': size_mm,
        'tx': 0, 'ty': 0, 'tz': 0, 'rx': 0, 'ry': 0, 'rz': 0, 'mesh_operation': 'separate'}]}


def preview_mesh(p):
    return trimesh.Trimesh(np.asarray(p['vertices']), np.asarray(p['triangles']), process=False)


class MeshInsertion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result, cls.raw = generated()

    def test_generation_result_contract(self):
        r = self.result
        glb = base64.b64decode(r['glb'])
        self.assertEqual(r['artifact_sha256'], sha(glb))
        self.assertEqual(r['source_sha256'], sha(self.raw))
        self.assertTrue(r['estimated'])
        q = r['quality']
        self.assertEqual(q['source_sha256'], r['artifact_sha256'])
        self.assertTrue(q['watertight'])
        self.assertEqual(q['components'], 1)
        self.assertFalse(q['physical_scale_verified'])

    def test_document_round_trip_preserves_source_hash_and_geometry(self):
        doc = json.loads(json.dumps(inserted(self.result)))
        saved = json.dumps(doc, sort_keys=True)
        p = preview(doc)
        self.assertEqual(p['hybrid']['source_sha256'], self.result['artifact_sha256'])
        self.assertEqual(p['hybrid']['bodies'][0]['source_sha256'], self.result['artifact_sha256'])
        self.assertEqual(sha(base64.b64decode(doc['features'][0]['source'])), self.result['artifact_sha256'])
        self.assertEqual(doc['features'][0]['photo_sha256'], sha(self.raw))
        # Insertion grounds on Z=0, centres XY and keeps CAD Z-up orientation.
        mesh = preview_mesh(p)
        np.testing.assert_allclose(mesh.bounds, [[-50, -30, 0], [50, 30, 40]], atol=1e-9)
        report = ga.evaluate(mesh, 'box_100x60x40', alignment='none', samples=1024)['metrics']
        self.assertLess(report['deviation']['chamfer_l1_mm'], 1e-9)
        self.assertEqual(report['physical_scale']['status'], 'physical_match')
        self.assertTrue(report['candidate']['topology']['watertight'])
        # Preview does not alter the document.
        self.assertEqual(json.dumps(doc, sort_keys=True), saved)
        # Rescaling via size_mm changes geometry, never the stored source.
        half = preview(inserted(self.result, 50))
        self.assertEqual(half['hybrid']['source_sha256'], self.result['artifact_sha256'])
        np.testing.assert_allclose(preview_mesh(half).extents, [50, 30, 20], atol=1e-9)

    def test_tampered_source_rejected(self):
        doc = inserted(self.result)
        other = trimesh.creation.box(extents=[1, 2, 3]).export(file_type='glb')
        doc['features'][0]['source'] = base64.b64encode(other).decode()
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            preview(doc)

    def test_exports_keep_geometry_and_document(self):
        doc = inserted(self.result)
        saved = copy.deepcopy(doc)
        with tempfile.TemporaryDirectory() as tmp:
            stl, three = Path(tmp) / 'part.stl', Path(tmp) / 'part.3mf'
            export_model(doc, stl, 'STL')
            receipt = export_model_3mf(doc, three)
            from_stl = ga.load_mesh(stl.read_bytes(), 'stl')
            objects = read_3mf(three.read_bytes())
        self.assertEqual(doc, saved)
        self.assertEqual(receipt['objects'], 1)
        self.assertEqual(receipt['unit'], 'millimeter')
        self.assertEqual(receipt['closed_volumes'], [True])
        stl_report = ga.evaluate(from_stl, 'box_100x60x40', alignment='none', samples=1024)['metrics']
        self.assertLess(stl_report['deviation']['hausdorff_mm'], 1e-4)  # float32 STL
        v, f = objects[0]
        mf_report = ga.evaluate(trimesh.Trimesh(v, f, process=False), 'box_100x60x40',
                                alignment='none', samples=1024)['metrics']
        self.assertLess(mf_report['deviation']['hausdorff_mm'], 1e-9)  # exact float64 text
        self.assertEqual(mf_report['physical_scale']['status'], 'physical_match')


if __name__ == '__main__':
    unittest.main()
