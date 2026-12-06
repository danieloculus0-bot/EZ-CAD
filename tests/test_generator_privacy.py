"""Privacy and default acceptance for local generator paths.

Every file write in this process is observed with a ``sys.addaudithook`` hook
while a generator call runs. The external neural engines are replaced by
in-process fakes (no weights exist here); the fakes only stand in for the
subprocess, so all EZ-CAD-side handling of user source bytes is exercised for
real: decoding, conditioning, temp staging, receipts and cleanup.
"""
import base64
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import trimesh
from PIL import Image, ImageDraw

from ezcad import generation
from ezcad.generation import execute
# Import CAD dependencies before any capture: on first import, cadquery's
# ezdxf writes a font cache under ~/.cache/ezdxf. That is library state, not
# user data, and is not what these tests measure.
import ezcad.kernel  # noqa: E402,F401

_RECORDERS = []
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_PATH_EVENTS = {'os.mkdir': (0,), 'os.rename': (0, 1), 'os.replace': (0, 1), 'os.symlink': (1,),
                'os.link': (1,), 'os.truncate': (0,), 'shutil.copyfile': (1,),
                'shutil.copytree': (1,), 'shutil.move': (1,), 'os.chmod': (0,)}


def _audit(event, args):
    if not _RECORDERS:
        return
    try:
        if event == 'open':
            path, mode, flags = args
            if path is None or isinstance(path, int):
                return
            writes = (any(c in mode for c in 'wax+') if isinstance(mode, str)
                      else isinstance(flags, int) and bool(flags & _WRITE_FLAGS))
            if writes:
                _RECORDERS[-1].append(('open', os.fsdecode(os.fspath(path))))
        elif event in _PATH_EVENTS:
            for i in _PATH_EVENTS[event]:
                if len(args) > i and isinstance(args[i], (str, bytes, os.PathLike)):
                    _RECORDERS[-1].append((event, os.fsdecode(os.fspath(args[i]))))
    except Exception:  # an audit hook must never break the audited call
        _RECORDERS[-1].append(('unparsed', event))


sys.addaudithook(_audit)


def png(seed=0, size=(64, 48)):
    rng = np.random.default_rng(seed)
    im = Image.fromarray((rng.random((size[1], size[0], 3)) * 255).astype('uint8'))
    ImageDraw.Draw(im).rectangle((10, 10, 40, 30), fill=(seed % 255, 30, 200))
    buf = io.BytesIO()
    im.save(buf, format='PNG')
    return buf.getvalue()


def sha(data):
    return hashlib.sha256(data).hexdigest()


BOX_GLB = trimesh.creation.box(extents=[2, 4, 8]).export(file_type='glb')


class SandboxCase(unittest.TestCase):
    def setUp(self):
        self.sandbox = Path(tempfile.mkdtemp(prefix='ezcad-privacy-test-')).resolve()
        self.addCleanup(shutil.rmtree, self.sandbox, True)
        self.tmp = self.sandbox / 'tmp'
        self.home = self.sandbox / 'home'
        self.tmp.mkdir()
        self.home.mkdir()

    @contextlib.contextmanager
    def capture(self, env=None):
        writes = []
        environ = {'HOME': str(self.home), 'USERPROFILE': str(self.home), **(env or {})}
        with patch.object(tempfile, 'tempdir', str(self.tmp)), \
             patch.object(sys, 'dont_write_bytecode', True), \
             patch.dict(os.environ, environ):
            _RECORDERS.append(writes)
            try:
                yield writes
            finally:
                _RECORDERS.pop()

    def assert_confined(self, writes, prefix):
        """All writes inside one generator temp dir, and that dir removed."""
        tmp = os.path.realpath(self.tmp)
        violations = []
        for event, path in writes:
            real = os.path.realpath(path)
            inside = os.path.commonpath([tmp, real]) == tmp
            parts = Path(os.path.relpath(real, tmp)).parts if inside else ()
            if not (parts and parts[0].startswith(prefix)):
                violations.append((event, path))
        self.assertEqual(violations, [], 'writes outside the generator temp dir')
        self.assertEqual(list(self.tmp.iterdir()), [], 'generator temp dir not removed')
        self.assertEqual(list(self.home.iterdir()), [], 'generator wrote into the home directory')

    def assert_no_source_echo(self, result, raw):
        text = json.dumps(result)
        self.assertNotIn(base64.b64encode(raw).decode(), text)
        self.assertNotIn(str(self.sandbox), text)


class HarnessControl(SandboxCase):
    def test_hook_detects_stray_write(self):
        with self.capture() as writes:
            (Path.home() / 'autosave.png').write_bytes(b'user bytes')
        self.assertEqual(writes, [('open', str(self.home / 'autosave.png'))])
        with self.assertRaises(AssertionError):
            self.assert_confined(writes, 'ezcad-photo-')


class TripoSRPath(SandboxCase):
    def engine(self):
        root, weights = self.sandbox / 'engine', self.sandbox / 'weights'
        root.mkdir()
        weights.mkdir()
        (root / 'run.py').write_text('')
        (weights / 'config.yaml').write_text('')
        (weights / 'model.ckpt').write_bytes(b'0')
        py = self.sandbox / 'python'
        py.write_text('')
        return {'EZCAD_TRIPOSR_ROOT': str(root), 'EZCAD_TRIPOSR_PYTHON': str(py),
                'EZCAD_TRIPOSR_WEIGHTS': str(weights)}

    def fake_engine(self, calls, returncode=0, log=b''):
        def run(cmd, **kw):
            calls.append(list(cmd))
            if returncode:
                kw['stdout'].write(log)
                return subprocess.CompletedProcess(cmd, returncode)
            out = Path(cmd[cmd.index('--output-dir') + 1])
            (out / '0' / 'mesh.glb').write_bytes(BOX_GLB)
            Path(cmd[cmd.index('--receipt') + 1]).write_text(json.dumps({'density_threshold': 25}))
            return subprocess.CompletedProcess(cmd, 0)
        return run

    def run_photo_mesh(self, request, calls, **fake):
        env = self.engine()
        with patch('ezcad.generation.probe_device', return_value='cpu'), \
             patch('ezcad.generation.subprocess.run', side_effect=self.fake_engine(calls, **fake)), \
             self.capture(env) as writes:
            try:
                return execute(request), writes
            except ValueError as exc:
                return exc, writes

    def test_geometry_only_default_and_temp_confinement(self):
        raw = png(1)
        calls = []
        result, writes = self.run_photo_mesh(
            {'operation': 'photo_mesh', 'source': base64.b64encode(raw).decode(),
             'allow_estimate': True, 'remove_background': False}, calls)
        self.assertIsInstance(result, dict, result)
        self.assertEqual(len(calls), 1)
        self.assertIn('--geometry-only', calls[0])
        self.assertEqual(result['source_sha256'], sha(raw))
        self.assertEqual(result['artifact_sha256'], sha(BOX_GLB))
        self.assertEqual(base64.b64decode(result['glb']), BOX_GLB)
        self.assertEqual(result['input_preparation']['source_sha256'], sha(raw))
        self.assertFalse(result['quality']['physical_scale_verified'])
        # The source really was staged (inside the temp dir), then removed.
        self.assertTrue(any(p.endswith('source.png') for _, p in writes))
        self.assert_confined(writes, 'ezcad-photo-')
        self.assert_no_source_echo(result, raw)

    def test_explicit_color_opt_in_only(self):
        calls = []
        result, _ = self.run_photo_mesh(
            {'operation': 'photo_mesh', 'source': base64.b64encode(png(2)).decode(),
             'allow_estimate': True, 'remove_background': False, 'geometry_only': False}, calls)
        self.assertIsInstance(result, dict, result)
        self.assertNotIn('--geometry-only', calls[0])

    def test_engine_failure_cleans_up_without_leaking_paths(self):
        raw = png(3)
        calls = []
        secret = str(self.sandbox / 'private' / 'holiday.png').encode()
        error, writes = self.run_photo_mesh(
            {'operation': 'photo_mesh', 'source': base64.b64encode(raw).decode(),
             'allow_estimate': True, 'remove_background': False}, calls,
            returncode=1, log=b'Traceback ' + secret + b'\nCUDA out of memory')
        self.assertIsInstance(error, ValueError)
        self.assertIn('Insufficient inference memory', str(error))
        self.assertNotIn(str(self.sandbox), str(error))
        self.assert_confined(writes, 'ezcad-photo-')

    def test_photo_mesh_python_signature_default(self):
        import inspect
        self.assertIs(inspect.signature(generation.photo_mesh).parameters['geometry_only'].default, True)


class TripoSGPath(SandboxCase):
    def test_temp_confinement(self):
        from ezcad import triposg_adapter as tg
        root, weights = self.sandbox / 'tg', self.sandbox / 'tgw'
        (root / 'triposg' / 'pipelines').mkdir(parents=True)
        (root / 'triposg' / 'pipelines' / 'pipeline_triposg.py').write_text('')
        weights.mkdir()
        (weights / 'model_index.json').write_text('{}')
        py = self.sandbox / 'python'
        py.write_text('')
        cfg = self.sandbox / 'triposg.json'
        cfg.write_text(json.dumps({'license_reviewed': True, 'source_revision': tg.SOURCE_REVISION,
                                   'weight_revision': tg.WEIGHT_REVISION, 'root': str(root),
                                   'python': str(py), 'weights': str(weights)}))
        raw = png(4)

        def run(cmd, **kw):
            staged = Path(cmd[cmd.index('--input') + 1]).read_bytes()
            Path(cmd[cmd.index('--output') + 1]).write_bytes(BOX_GLB)
            Path(cmd[cmd.index('--receipt') + 1]).write_text(json.dumps({
                'source_sha256': sha(staged), 'artifact_sha256': sha(BOX_GLB),
                'actual_neural_inference': True, 'source_revision': tg.SOURCE_REVISION,
                'weight_revision': tg.WEIGHT_REVISION}))
            return subprocess.CompletedProcess(cmd, 0)
        with patch('ezcad.triposg_adapter.subprocess.run', side_effect=run), \
             self.capture({'EZCAD_TRIPOSG_CONFIG': str(cfg)}) as writes:
            result = execute({'operation': 'photo_mesh', 'engine': 'triposg', 'allow_estimate': True,
                              'source': base64.b64encode(raw).decode(), 'remove_background': False})
        self.assertEqual(result['source_sha256'], sha(raw))
        self.assertTrue(any(p.endswith('source') for _, p in writes))
        self.assert_confined(writes, 'ezcad-triposg-')
        self.assert_no_source_echo(result, raw)


class InMemoryOperations(SandboxCase):
    def test_lightweight_operations_write_nothing(self):
        raw = png(5)
        source = base64.b64encode(raw).decode()
        requests = [{'operation': 'image_info', 'source': source},
                    {'operation': 'photo_reference', 'source': source, 'width_mm': 100},
                    {'operation': 'status'},
                    {'operation': 'text_plan', 'prompt': 'plate 100 x 80 x 10 mm'},
                    {'operation': 'sketch_relations', 'points': [[0, 0], [10, 1], [11, 10], [0, 10]],
                     'constraints': [{'type': 'horizontal', 'i': 0}]}]
        for request in requests:
            with self.subTest(op=request['operation']), self.capture() as writes:
                execute(request)
            self.assertEqual(writes, [], request['operation'])
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_multiview_inspect_temp_confinement(self):
        from ezcad.multiview import execute as multiview
        photos = [png(10 + i, (160, 120)) for i in range(8)]
        with self.capture() as writes:
            result = multiview({'operation': 'inspect', 'source_kind': 'photos',
                                'images': [base64.b64encode(p).decode() for p in photos]})
        self.assertEqual(result['source_hashes'], [sha(p) for p in photos])
        self.assertEqual(sum(p.endswith('.png') for e, p in writes if e == 'open'), 8)
        self.assert_confined(writes, 'ezcad-frames-')
        text = json.dumps(result)
        self.assertFalse(any(base64.b64encode(p).decode() in text for p in photos))


class UserInterfaceDefaults(unittest.TestCase):
    """Static checks: no browser persistence of sources; geometry-only checked."""

    def test_no_browser_storage_and_geometry_only_checked(self):
        root = Path(generation.__file__).parent
        for name in ('index.html', 'workshop.js', 'workbenches.js', 'drawing_editor.js',
                     'hybrid-region.js', 'polish.js'):
            text = (root / name).read_text(encoding='utf-8')
            with self.subTest(file=name):
                self.assertIsNone(re.search(r'localStorage|sessionStorage|indexedDB|caches\.open', text))
        ui = (root / 'workshop.js').read_text(encoding='utf-8')
        self.assertRegex(ui, r'id="gen_geometry_only" checked')
        self.assertRegex(ui, r'id="gen_estimate">')  # estimate opt-in stays unchecked


if __name__ == '__main__':
    unittest.main()
