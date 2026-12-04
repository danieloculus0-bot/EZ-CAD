"""Finding G-1: a held neural generation slot blocks cheap generation ops.

``POST /api/generation`` acquires ``GENERATION_SLOT`` for every operation, so
while a long TripoSR/TripoSG job holds it, cheap synchronous operations such as
``sketch_relations`` (sketch constraint solving) are rejected with 429.
The fix belongs to lane P5 in ``ezcad/__main__.py`` (admit only neural/heavy
generation operations through the slot); this lane must not edit that file.
"""
import http.client
import json
import threading
import unittest

import ezcad.__main__ as app
from ezcad.__main__ import Handler, ThreadingHTTPServer

RELATIONS = {'operation': 'sketch_relations', 'points': [[0, 0], [10, 1], [11, 10], [0, 10]],
             'constraints': [{'type': 'horizontal', 'i': 0}, {'type': 'vertical', 'i': 1}]}


class GenerationSlotAdmission(unittest.TestCase):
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

    def post(self, payload):
        body = json.dumps(payload)
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            conn.request('POST', '/api/generation', body,
                         {'Host': f'127.0.0.1:{self.port}', 'Content-Type': 'application/json'})
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()

    def hold_slot(self):
        # Simulate a long neural job holding the slot.
        self.assertTrue(app.GENERATION_SLOT.acquire(blocking=False))
        self.addCleanup(app.GENERATION_SLOT.release)

    def test_control_relations_admitted_when_idle(self):
        status, raw = self.post(RELATIONS)
        self.assertEqual(status, 200, raw)
        a, b, c, _ = json.loads(raw)['points']
        self.assertAlmostEqual(a[1], b[1], places=6)
        self.assertAlmostEqual(b[0], c[0], places=6)

    def test_second_neural_job_still_busy(self):
        # Must remain true after the P5 fix: one neural job at a time.
        self.hold_slot()
        status, _ = self.post({'operation': 'photo_mesh'})
        self.assertEqual(status, 429)

    # G-1: expected to fail until P5 narrows GENERATION_SLOT in __main__.py.
    # Remove this decorator with that fix; an unexpected success fails the run.
    @unittest.expectedFailure
    def test_g1_relations_not_blocked_by_neural_job(self):
        self.hold_slot()
        status, raw = self.post(RELATIONS)
        self.assertEqual(status, 200, raw)  # currently 429 Local workspace is busy


if __name__ == '__main__':
    unittest.main()
