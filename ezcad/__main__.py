"""Local-only application server."""
import argparse
import json
import tempfile
import webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .kernel import preview, export_model
import threading

LOCK = threading.Lock()
HTML = Path(__file__).with_name('index.html')

class Handler(BaseHTTPRequestHandler):
    def send(self, status, body, mime, filename=None):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        if filename:
            self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path == '/api/workbenches':
            from .workbenches import status
            self.send(200, json.dumps(status()).encode(), 'application/json')
        elif self.path == '/workbenches.js':
            self.send(200, HTML.with_name('workbenches.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/drawing_editor.js':
            self.send(200, HTML.with_name('drawing_editor.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/hybrid-region.js':
            self.send(200, HTML.with_name('hybrid-region.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/workshop.js':
            self.send(200, HTML.with_name('workshop.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/':
            self.send(200, HTML.read_bytes(), 'text/html; charset=utf-8')
        else:
            self.send(404, b'Not found', 'text/plain')
    def do_POST(self):
        try:
            if self.headers.get('Content-Type','').split(';')[0] != 'application/json':
                raise ValueError('Expected JSON')
            n = int(self.headers.get('Content-Length','0'))
            if not 0 < n < (35_000_000 if self.path=='/api/fair' else 90_000_000 if self.path=='/api/multiview' else 14_000_000 if self.path=='/api/generation' else 16_000_000 if self.path in ('/api/rebuild','/api/export') else 4_000_000):
                raise ValueError('Invalid request size')
            data = json.loads(self.rfile.read(n))
            if self.path=='/api/multiview':
                from .multiview import execute
                self.send(200,json.dumps(execute(data),allow_nan=False).encode(),'application/json');return
            if self.path=='/api/generation':
                from .generation import execute
                self.send(200,json.dumps(execute(data)).encode(),'application/json');return
            with LOCK:
                if self.path in ('/api/fair','/api/cam'):
                    origin = self.headers.get('Origin')
                    host = self.headers.get('Host','')
                    if host != f'127.0.0.1:{self.server.server_port}' or (origin and origin != 'http://' + host):
                        raise ValueError('Local application origin required')
                    from .workbenches import fair, cam
                    result = fair(data) if self.path == '/api/fair' else cam(data)
                    if isinstance(result, bytes):
                        self.send(200,result,'application/zip','EZ-FAIR-report.zip')
                    else:
                        self.send(200,json.dumps(result,allow_nan=False,default=str).encode(),'application/json')
                elif self.path == '/api/drawing':
                    from .drawing_export import execute
                    result = execute(data)
                    if isinstance(result, tuple):
                        self.send(200, *result)
                    else:
                        self.send(200, json.dumps(result,allow_nan=False).encode(), 'application/json')
                elif self.path == '/api/parameters':
                    from .parameters import resolve
                    _, values = resolve(data['model'])
                    self.send(200, json.dumps(values,allow_nan=False).encode(), 'application/json')
                elif self.path == '/api/rebuild':
                    result = preview(data['model'], before_feature=data.get('before_feature'))
                    self.send(200, json.dumps(result).encode(), 'application/json')
                elif self.path == '/api/gear':
                    from .gears import dimensions, pair
                    result = pair(data['gear'],data['mate']) if 'mate' in data else dimensions(data['gear'])
                    self.send(200,json.dumps(result).encode(),'application/json')
                elif self.path == '/api/motion':
                    from .agent import execute
                    if data.get('operation') not in ('motion_scan','fourbar','inverse_kinematics','motion_sequence','swept_envelope'): raise ValueError('Unsupported motion operation')
                    self.send(200, json.dumps(execute(data)).encode(), 'application/json')
                elif self.path == '/api/export':
                    fmt = data['format']
                    if fmt not in ('STEP','STL','SVG','DXF','FLAT_DXF','FLAT_DXF_BENDS','SHEET_SVG','OBJ','GLB'):
                        raise ValueError('Unsupported format')
                    name = {'FLAT_DXF':'flat-pattern.dxf','FLAT_DXF_BENDS':'flat-pattern-bends.dxf','SHEET_SVG':'drawing-a3.svg'}.get(fmt,'part.'+fmt.lower())
                    with tempfile.TemporaryDirectory() as tmp:
                        p = Path(tmp)/name
                        export_model(data['model'], p, fmt, data.get('sketch'), data.get('view','iso'), body_id=data.get('body_id'))
                        self.send(200, p.read_bytes(), 'application/octet-stream', name)
                else:
                    self.send(404, b'Not found', 'text/plain')
        except Exception as exc:
            self.send(400, json.dumps({'error': str(exc)}).encode(), 'application/json')

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--port', type=int, default=8765)
    p.add_argument('--no-browser', action='store_true')
    a=p.parse_args()
    server=ThreadingHTTPServer(('127.0.0.1',a.port),Handler)
    url=f'http://127.0.0.1:{server.server_port}/'
    print(f'EZ-CAD: {url} (Ctrl+C to stop)',flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__=='__main__': main()
