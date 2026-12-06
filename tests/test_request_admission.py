"""Exercise local request admission with actual HTTP connections."""
import http.client
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from ezcad.__main__ import Handler, ThreadingHTTPServer


class RequestAdmission(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def post(self, path, payload):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            conn.request('POST', path, json.dumps(payload),
                         {'Content-Type': 'application/json'})
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()

    def test_busy_neural_does_not_block_cad_and_releases_slot(self):
        entered = threading.Event()
        release = threading.Event()

        from ezcad.generation import execute as native_execute

        def hold(req):
            if req['operation'] != 'photo_mesh':
                return native_execute(req)
            entered.set()
            if not release.wait(8):
                raise RuntimeError('Test synchronization timed out')
            return {'ok': True}

        model = {'version': 1, 'features': [
            {'id': 's', 'type': 'sketch', 'kind': 'rectangle',
             'x': 0, 'y': 0, 'w': 20, 'h': 30},
            {'id': 'e', 'type': 'extrude', 'sketch': 's', 'distance': 10}]}
        with patch('ezcad.generation.execute', side_effect=hold), \
             patch('ezcad.multiview.execute', return_value={'ok': True}), \
             ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.post, '/api/generation',
                                  {'operation': 'photo_mesh'})
            try:
                self.assertTrue(entered.wait(4))
                self.assertEqual(self.post('/api/multiview', {'operation': 'inspect'})[0], 429)
                self.assertEqual(self.post('/api/generation', {'operation': 'photo_mesh'})[0], 429)
                code, raw = self.post('/api/rebuild', {'model': model})
                self.assertEqual(code, 200, raw)
                self.assertAlmostEqual(json.loads(raw)['properties']['volume'], 6000)
                rel = {'operation': 'sketch_relations',
                       'points': [[0,0],[10,.2],[10,10],[0,10]],
                       'constraints': [{'type':'horizontal','i':0}]}
                code, raw = self.post('/api/generation', rel)
                self.assertEqual(code, 200, raw)
                points = json.loads(raw)['points']
                self.assertAlmostEqual(points[0][1], points[1][1])
                self.assertEqual(self.post('/api/generation', {'operation': 'status'})[0], 200)
                self.assertEqual(self.post('/api/multiview', {'operation': 'status'})[0], 200)
            finally:
                release.set()
            self.assertEqual(pending.result()[0], 200)
            self.assertEqual(self.post('/api/multiview', {'operation': 'inspect'})[0], 200)

    def test_invalid_framing_rejected_before_body_read(self):
        cases = ([], [('Content-Length', '20'), ('Content-Length', '20')],
                 [('Content-Length', '+20')], [('Content-Length', '999999999')],
                 [('Content-Length', '20'), ('Transfer-Encoding', 'chunked')])
        for headers in cases:
            with self.subTest(headers=headers):
                conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
                try:
                    conn.putrequest('POST', '/api/multiview')
                    conn.putheader('Content-Type', 'application/json')
                    for key, value in headers:
                        conn.putheader(key, value)
                    conn.endheaders()
                    resp = conn.getresponse()
                    self.assertEqual(resp.status, 400)
                    resp.read()
                finally:
                    conn.close()
        # Rejected requests must not consume a slot permanently.
        with patch('ezcad.multiview.execute', return_value={'ok': True}):
            self.assertEqual(self.post('/api/multiview', {'operation': 'status'})[0], 200)

    def test_exception_releases_generation_slot(self):
        with patch('ezcad.generation.execute', side_effect=ValueError('fixture')):
            self.assertEqual(self.post('/api/generation', {'operation': 'photo_mesh'})[0], 400)
        with patch('ezcad.multiview.execute', return_value={'ok': True}):
            # Exercise a heavy operation, not status (which bypasses the slot).
            self.assertEqual(self.post('/api/multiview', {'operation': 'inspect'})[0], 200)

    def test_generation_slot_released_before_response_transmission(self):
        entered = threading.Event()
        release = threading.Event()
        original_send = Handler.send

        def slow_send(handler, status, body, mime, filename=None):
            if handler.path == '/api/generation' and status == 200:
                entered.set()
                if not release.wait(8):
                    raise RuntimeError('Test synchronization timed out')
            return original_send(handler,status,body,mime,filename)

        with patch.object(Handler,'send',slow_send), \
             patch('ezcad.generation.execute',return_value={'ok':True}), \
             patch('ezcad.multiview.execute',return_value={'ok':True}), \
             ThreadPoolExecutor(max_workers=1) as pool:
            pending=pool.submit(self.post,'/api/generation',{'operation':'photo_mesh'})
            try:
                self.assertTrue(entered.wait(4))
                self.assertEqual(self.post('/api/multiview',{'operation':'inspect'})[0],200)
            finally:
                release.set()
            self.assertEqual(pending.result()[0],200)


if __name__ == '__main__':
    unittest.main()
