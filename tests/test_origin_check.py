"""Local HTTP trust boundary regression tests using the actual server."""
import http.client
import json
import threading
import unittest

from ezcad.__main__ import Handler, ThreadingHTTPServer


class OriginCheck(unittest.TestCase):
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

    def request(self, method, path, headers=None, body=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_same_origin_and_cli(self):
        for host in (f'127.0.0.1:{self.port}', f'localhost:{self.port}'):
            for headers in ({'Host': host},
                            {'Host': host, 'Origin': 'http://' + host}):
                with self.subTest(headers=headers):
                    self.assertEqual(self.request('GET', '/', headers)[0], 200)
                    code, raw = self.request('POST', '/api/rebuild',
                        {**headers, 'Content-Type': 'application/json'},
                        json.dumps({'model': {'version': 1, 'features': [
                            {'id': 's', 'type': 'sketch', 'kind': 'rectangle',
                             'x': 0, 'y': 0, 'w': 20, 'h': 30},
                            {'id': 'e', 'type': 'extrude', 'sketch': 's',
                             'distance': 10}]}}))
                    self.assertEqual(code, 200, raw)
                    self.assertAlmostEqual(json.loads(raw)['properties']['volume'], 6000)

    def test_all_routes_block_untrusted_authority(self):
        get_routes = ('/', '/api/workbenches', '/workbenches.js',
                      '/workshop.js', '/drawing_editor.js', '/hybrid-region.js', '/polish.js', '/api/hole-standards',
                      '/unknown')
        post_routes = ('/api/rebuild', '/api/export', '/api/generation',
                       '/api/multiview', '/api/parameters', '/api/gear',
                       '/api/motion', '/api/fair', '/api/cam', '/api/drawing',
                       '/unknown')
        host = f'127.0.0.1:{self.port}'
        invalid = ({'Host': f'evil.example:{self.port}'},
                   {'Host': host, 'Origin': 'http://evil.example'},
                   {'Host': host, 'Origin': 'null'},
                   {'Host': host, 'Origin': f'http://localhost:{self.port}'},
                   {'Host': host, 'Origin': 'https://' + host},
                   {'Host': '127.0.0.1'},
                   {'Host': f'127.0.0.1.evil.example:{self.port}'})
        for method, routes in (('GET', get_routes), ('POST', post_routes)):
            for route in routes:
                for headers in invalid:
                    with self.subTest(method=method, route=route, headers=headers):
                        status, _ = self.request(method, route, headers)
                        self.assertEqual(status, 403)

    def test_rejects_duplicate_or_missing_authority_before_body(self):
        host = f'127.0.0.1:{self.port}'
        cases = ([], [('Host', host), ('Host', host)],
                 [('Host', host), ('Origin', 'http://' + host),
                  ('Origin', 'http://' + host)],
                 [('Host', 'evil.example')])
        for headers in cases:
            with self.subTest(headers=headers):
                connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
                try:
                    connection.putrequest('POST', '/api/multiview', skip_host=True)
                    for key, value in headers:
                        connection.putheader(key, value)
                    # No body is sent: rejection must precede any body read.
                    connection.putheader('Content-Length', '80000000')
                    connection.putheader('Content-Type', 'application/json')
                    connection.endheaders()
                    response = connection.getresponse()
                    self.assertEqual(response.status, 403)
                    response.read()
                finally:
                    connection.close()


if __name__ == '__main__':
    unittest.main()
