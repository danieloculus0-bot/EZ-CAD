import base64
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

from ezcad.hybrid import load_body, preview, export, native
from ezcad.hybrid_edits import translate_region
from ezcad.hybrid_scene_edits import deform_scene
from ezcad.kernel import rebuild


def textured_scene():
    mesh = trimesh.creation.box(extents=[10, 10, 10])
    mesh.visual = trimesh.visual.texture.TextureVisuals(
        uv=np.arange(len(mesh.vertices)*2).reshape(-1, 2)/20,
        image=Image.new('RGB', (4, 4), (200, 120, 30)))
    scene = trimesh.Scene()
    scene.add_geometry(mesh, geom_name='shared', node_name='first')
    scene.graph.update(frame_to='second', geometry='shared',
                       matrix=trimesh.transformations.translation_matrix([30, 0, 0]))
    scene.graph.update(frame_to='parent',
                       matrix=trimesh.transformations.translation_matrix([0, 30, 0]))
    scene.graph.update(frame_from='parent', frame_to='third', geometry='shared',
                       matrix=trimesh.transformations.rotation_matrix(.3, [0, 0, 1]))
    return scene


def body():
    raw = textured_scene().export(file_type='glb')
    return dict(id='mesh', type='mesh_body', format='glb',
                source=base64.b64encode(raw).decode(),
                source_sha256=hashlib.sha256(raw).hexdigest(), size_mm=40)


def texture(mesh):
    mat = mesh.visual.material
    return np.asarray(getattr(mat, 'baseColorTexture', None) or mat.image)


class GLBEdits(unittest.TestCase):
    def test_nested_instances_and_material(self):
        scene = textured_scene()
        merged = trimesh.util.concatenate(scene.dump())
        before = trimesh.Trimesh(vertices=merged.vertices, faces=merged.faces, process=True)
        after = before.copy()
        ids = (after.vertices[:, 0] < 10) & (after.vertices[:, 1] < 10) & (after.vertices[:, 2] > 4)
        after.vertices[ids] += [0, 0, 2]
        out = deform_scene(scene, before, after)
        for node in scene.graph.nodes_geometry:
            w, g = scene.graph[node]
            ww, gg = out.graph[node]
            np.testing.assert_allclose(w, ww)
            np.testing.assert_array_equal(scene.geometry[g].visual.uv, out.geometry[gg].visual.uv)
            np.testing.assert_array_equal(texture(scene.geometry[g]), texture(out.geometry[gg]))
            np.testing.assert_array_equal(scene.geometry[g].faces, out.geometry[gg].faces)
            if node != 'first':
                np.testing.assert_array_equal(scene.geometry[g].vertices, out.geometry[gg].vertices)
        self.assertAlmostEqual(out.geometry[out.graph['first'][1]].volume, 1200)

    def test_native_file_roundtrip_and_reedit(self):
        doc = dict(version=1, units='in', features=[body(),
            dict(id='s1', type='sketch', kind='circle', r=3, x=60, y=0, plane='XY', offset=0),
            dict(id='e1', type='extrude', sketch='s1', distance=4),
            dict(id='s2', type='sketch', kind='circle', r=4, x=85, y=0, plane='XY', offset=0),
            dict(id='e2', type='extrude', sketch='s2', distance=5)])
        original = copy.deepcopy(doc)
        before, digest, scene = load_body(doc['features'][0], retain_scene=True)
        ids = np.flatnonzero(np.isclose(before.vertices[:, 2], before.bounds[1, 2])).tolist()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'mixed.ezcad'
            edited = translate_region(doc, 'mesh', 'vertex', ids, [0, 0, 1])
            self.assertFalse(path.exists())
            self.assertEqual(doc, original)
            # Same JSON wire format as explicit browser Save.
            path.write_text(json.dumps(edited), encoding='utf-8')
            saved = path.read_bytes()
            reopened = json.loads(saved)
            self.assertEqual(reopened, edited)
            self.assertEqual(reopened['units'], 'in')
            self.assertEqual(reopened['features'][0]['source'], original['features'][0]['source'])
            m, d2, edited_scene = load_body(reopened['features'][0], retain_scene=True)
            self.assertEqual(digest, d2)
            self.assertAlmostEqual(m.bounds[1, 2], before.bounds[1, 2]+1)
            self.assertTrue(m.is_volume)
            for node in scene.graph.nodes_geometry:
                w, g = scene.graph[node]
                ww, gg = edited_scene.graph[node]
                np.testing.assert_allclose(w, ww)
                np.testing.assert_array_equal(scene.geometry[g].visual.uv, edited_scene.geometry[gg].visual.uv)
                np.testing.assert_array_equal(texture(scene.geometry[g]), texture(edited_scene.geometry[gg]))
            self.assertEqual(len(rebuild(native(reopened)).Solids()), 2)
            volume = rebuild(native(reopened)).Volume()
            reopened['features'][2]['distance'] = 8
            self.assertGreater(rebuild(native(reopened)).Volume(), volume)
            again = translate_region(reopened, 'mesh', 'vertex', ids, [0, 0, 1])
            self.assertAlmostEqual(load_body(again['features'][0])[0].bounds[1, 2], before.bounds[1, 2]+2)
            self.assertEqual(path.read_bytes(), saved)
            self.assertTrue(preview(again)['hybrid']['has_cad'])
            glb = Path(d)/'mixed.glb'
            export(again, glb, 'GLB')
            result = trimesh.load_scene(glb)
            self.assertTrue(any(g.visual.kind == 'texture' for g in result.geometry.values()))

    def test_selected_glb_retains_edited_texture_and_instances(self):
        from ezcad.kernel import export_model
        first=body()
        second=copy.deepcopy(first)
        second.update(id='other',tx=200)
        doc=dict(version=1,units='in',features=[first,second])
        mesh,_,_=load_body(first,retain_scene=True)
        ids=np.flatnonzero(np.isclose(mesh.vertices[:,2],mesh.bounds[1,2])).tolist()
        edited=translate_region(doc,'mesh','vertex',ids,[0,0,1])
        snapshot=copy.deepcopy(edited)
        _,_,expected=load_body(edited['features'][0],retain_scene=True)
        expected.apply_scale(.001)
        expected.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'selected.glb'
            export_model(edited,path,'GLB',body_id='mesh')
            result=trimesh.load_scene(path,process=False)
            self.assertEqual(len(result.graph.nodes_geometry),3)
            np.testing.assert_allclose(result.bounds,expected.bounds,atol=1e-7)
            for node in expected.graph.nodes_geometry:
                _,g=expected.graph[node]
                _,gg=result.graph[node]
                self.assertEqual(result.geometry[gg].visual.kind,'texture')
                np.testing.assert_allclose(result.geometry[gg].visual.uv,expected.geometry[g].visual.uv,atol=1e-6)
                np.testing.assert_array_equal(texture(result.geometry[gg]),texture(expected.geometry[g]))
        self.assertEqual(edited,snapshot)
        self.assertEqual(edited['features'][0]['source'],first['source'])
