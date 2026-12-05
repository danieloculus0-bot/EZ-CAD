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
# Bound concurrent request payloads before allocating or decoding them.
POST_SLOTS = threading.BoundedSemaphore(4)
GENERATION_SLOT = threading.BoundedSemaphore(1)
GENERATION_ROUTES = ('/api/generation', '/api/multiview')
# Native sketch fitting, reviewed mechanical plans and PDF-to-solid operations
# share the OCCT lock. Local neural inference itself does not hold that lock.
NON_CAD_GENERATION = frozenset(('photo_mesh', 'status', 'image_info',
    'mechanical_dimensions', 'mechanical_scale_inference', 'photo_reference',
    'pdf_inspect'))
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
    def local_origin_ok(self):
        # Exact loopback authority prevents DNS rebinding, including requests
        # without an Origin header. Duplicate authorities are ambiguous.
        hosts = self.headers.get_all('Host', [])
        origins = self.headers.get_all('Origin', [])
        allowed = (f'127.0.0.1:{self.server.server_port}',
                   f'localhost:{self.server.server_port}')
        return (len(hosts) == 1 and hosts[0] in allowed
                and (not origins or (len(origins) == 1
                                     and origins[0] == 'http://' + hosts[0])))

    def require_local_origin(self):
        if self.local_origin_ok():
            return True
        # Reject before reading any body or dispatching expensive operations.
        self.close_connection = True
        self.send(403, b'{"error":"Local application origin required"}',
                  'application/json')
        return False

    def do_GET(self):
        if not self.require_local_origin():
            return
        if self.path == '/api/component-library':
            from .component_library import status
            from .hardware import available_catalog
            self.send(200,json.dumps({**status(),'catalog':available_catalog()},allow_nan=False).encode(),'application/json')
        elif self.path == '/api/workbenches':
            from .workbenches import status
            self.send(200, json.dumps(status()).encode(), 'application/json')
        elif self.path == '/workbenches.js':
            self.send(200, HTML.with_name('workbenches.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/drawing_editor.js':
            self.send(200, HTML.with_name('drawing_editor.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/hybrid-region.js':
            self.send(200, HTML.with_name('hybrid-region.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/api/hole-standards':
            from .native_hole_callouts import hole_standards
            self.send(200, json.dumps(hole_standards()).encode(), 'application/json')
        elif self.path == '/polish.js':
            self.send(200, HTML.with_name('polish.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/desktop-shell.js':
            self.send(200, HTML.with_name('desktop-shell.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/assembly-mates.js':
            self.send(200, HTML.with_name('assembly-mates.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/workshop.js':
            self.send(200, HTML.with_name('workshop.js').read_bytes(), 'application/javascript; charset=utf-8')
        elif self.path == '/':
            self.send(200, HTML.read_bytes(), 'text/html; charset=utf-8')
        else:
            self.send(404, b'Not found', 'text/plain')
    def busy(self):
        self.close_connection = True
        self.send(429, b'{"error":"Local workspace is busy; retry after the current request finishes"}',
                  'application/json')

    def do_POST(self):
        if not self.require_local_origin():
            return
        if not POST_SLOTS.acquire(blocking=False):
            self.busy()
            return
        try:
            self.handle_local_post()
        finally:
            POST_SLOTS.release()

    def handle_local_post(self):
        try:
            if self.headers.get('Content-Type','').split(';')[0] != 'application/json':
                raise ValueError('Expected JSON')
            lengths = self.headers.get_all('Content-Length', [])
            if (len(lengths) != 1 or not lengths[0].isascii()
                    or not lengths[0].isdigit() or len(lengths[0]) > 9
                    or self.headers.get_all('Transfer-Encoding', [])):
                raise ValueError('Invalid request framing')
            n = int(lengths[0])
            if not 0 < n < (35_000_000 if self.path=='/api/fair' else 90_000_000 if self.path=='/api/multiview' else 14_000_000 if self.path=='/api/generation' else 16_000_000 if self.path in ('/api/rebuild','/api/export','/api/fea','/api/interchange') else 4_000_000):
                raise ValueError('Invalid request size')
            previous_timeout = self.connection.gettimeout()
            try:
                self.connection.settimeout(30)
                raw = self.rfile.read(n)
            finally:
                self.connection.settimeout(previous_timeout)
            if len(raw) != n:
                raise ValueError('Incomplete request body')
            data = json.loads(raw)
            del raw
            if self.path in GENERATION_ROUTES:
                op = data.get('operation')
                # Classify after bounded JSON admission: a long inference must
                # not prevent ordinary sketch editing or native reconstruction.
                # All non-status multiview work remains mutually exclusive.
                heavy = (self.path == '/api/multiview' and op != 'status'
                         or self.path == '/api/generation' and op == 'photo_mesh')
                if heavy and not GENERATION_SLOT.acquire(blocking=False):
                    self.busy()
                    return
                try:
                    if self.path == '/api/multiview':
                        from .multiview import execute
                        result = execute(data)
                    else:
                        from .generation import execute
                        if op in NON_CAD_GENERATION:
                            result = execute(data)
                        else:
                            with LOCK:
                                result = execute(data)
                    body = json.dumps(result,allow_nan=False).encode()
                finally:
                    if heavy:
                        GENERATION_SLOT.release()
                # The computation slot must be available before the client
                # observes completion, including when sending a large mesh.
                self.send(200,body,'application/json')
                return
            if self.path=='/api/mechdesign':
                # Natural-language mechanical design: transactional commands with receipts.
                from .mechdesign.commands import session
                cmd=data.get('command')
                if not isinstance(cmd,dict) or set(data)-{'command','session'}:
                    raise ValueError('Expected {"command": {...}, "session"?: string}')
                if cmd.get('operation')=='design.export':
                    # The local server chooses the folder; requests cannot name arbitrary paths.
                    import time as _t
                    from pathlib import Path as _P
                    name=str(_t.strftime('%Y%m%d-%H%M%S'))
                    cmd={'operation':'design.export','parameters':{'output_dir':str(_P.home()/'EZ-CAD Designs'/name),'zip':True}}
                heavy=cmd.get('operation') in ('design.generate','design.verify','design.set_parameter','design.export')
                if heavy and not GENERATION_SLOT.acquire(blocking=False):
                    self.busy();return
                try:
                    receipt=session(str(data.get('session','default'))[:64]).execute(cmd)
                finally:
                    if heavy:
                        GENERATION_SLOT.release()
                self.send(200,json.dumps(receipt,default=str).encode(),'application/json');return
            if self.path=='/api/component-library':
                from .component_library import install,remove
                from .hardware import available_catalog
                if set(data)!={'operation','pack_id'} or data['operation'] not in ('install','remove'):
                    raise ValueError('Unsupported library operation')
                fn=install if data['operation']=='install' else remove
                result=fn(data['pack_id'])
                self.send(200,json.dumps({**result,'catalog':available_catalog()},allow_nan=False).encode(),'application/json');return
            with LOCK:
                if self.path=='/api/interchange':
                    from .interchange import execute
                    self.send(200,json.dumps(execute(data),allow_nan=False).encode(),'application/json')
                elif self.path=='/api/hardware':
                    from .agent import execute
                    if data.get('operation') not in ('hardware_stack_plan','hardware_stack_place','bolt_pattern_place','gear_pair_place','hardware_mate_detach','radial_support_plan','radial_support_place','mate_faces','mate_suggest','mate_solve','mate_save','mate_remove','mate_refresh','mate_pick_geometry','mate_motion_info','mate_motion_move','loop_save','loop_refresh','loop_remove','loop_drive_info','loop_drive'):
                        raise ValueError('Unsupported hardware operation')
                    self.send(200,json.dumps(execute(data),allow_nan=False).encode(),'application/json')
                elif self.path == '/api/fea':
                    from .fea_handoff import handle
                    result = handle(data)
                    if isinstance(result, bytes):
                        self.send(200, result, 'application/octet-stream', 'EZ-FEA-part.step')
                    else:
                        self.send(200, json.dumps(result, allow_nan=False).encode(), 'application/json')
                elif self.path in ('/api/fair','/api/cam'):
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
                elif self.path == '/api/inspect-native':
                    from .inspection import inspect
                    from .kernel import rebuild
                    from .hybrid import active
                    if active(data['model']):raise ValueError('Native inspection excludes mesh documents')
                    result=inspect(data['model'],rebuild)
                    self.send(200,json.dumps(result,allow_nan=False).encode(),'application/json')
                elif self.path == '/api/sketch-chain-offset':
                    from .sketch_chain import offset_closed_chain
                    result=offset_closed_chain(data['segments'],data['distance'],data.get('side',1))
                    self.send(200,json.dumps({'entities':result},allow_nan=False).encode(),'application/json')
                elif self.path == '/api/sketch-projection':
                    from .sketch_projection import projection_preview
                    result=projection_preview(data['model'],data['target'],data['source'])
                    self.send(200,json.dumps({'regions':result['regions'],'region_partition':result['region_partition']},allow_nan=False).encode(),'application/json')
                elif self.path == '/api/sketch-edge-projection':
                    from .solid_edge_projection import projection_source,edge_candidates,materialize_edge_projection
                    target=data['target']
                    shape,prefix=projection_source(data['model'],target,data['source'])
                    if 'refs' in data:
                        target={**target,'region_edge_refs':data['refs'],'region_edge_mode':data.get('mode','reference')}
                        result=materialize_edge_projection(shape,prefix,target)
                        payload={'entities':result['region_projected_entities'],'regions':result.get('regions',[])}
                    else:
                        payload={'candidates':edge_candidates(shape,prefix,target)}
                    self.send(200,json.dumps(payload,allow_nan=False).encode(),'application/json')
                elif self.path == '/api/sketch-constraints':
                    from .entity_constraints import solve_entities
                    entities,report=solve_entities(data['segments'],data['constraints'],drag=data.get('drag'),projected=data.get('projected'))
                    self.send(200,json.dumps({'entities':entities,'report':report},allow_nan=False).encode(),'application/json')
                elif self.path == '/api/sketch-regions':
                    from .region_arrangement import detect_regions
                    entities=data['segments']
                    report=None
                    if data.get('constraints'):
                        from .entity_constraints import solve_entities
                        entities,report=solve_entities(entities,data['constraints'],projected=data.get('projected'))
                    from .sketch_patterns import expand_patterns
                    expanded=expand_patterns(entities,data.get('patterns',[])) if data.get('patterns') else entities
                    if isinstance(expanded,list) and any(isinstance(e,dict) for e in expanded):
                        from .curved_arrangement import detect_curved_regions
                        rows=detect_curved_regions(expanded)
                    else:
                        rows=detect_regions(expanded)
                    previous=data.get('previous')
                    if isinstance(previous,dict):
                        from .region_identity import retain_line_region_ids
                        rows=retain_line_region_ids(previous.get('entities'),previous.get('regions'),expanded,rows)
                    self.send(200,json.dumps({'regions':rows,'entities':entities,'expanded':expanded,'report':report},allow_nan=False).encode(),'application/json')
                elif self.path == '/api/rebuild':
                    model=data['model']
                    if model.get('closed_loop') is not None:
                        from .closed_loop import refresh_loop
                        model=refresh_loop(model)
                    if model.get('assembly_mates'):
                        from .persistent_mates import refresh_mates
                        model=refresh_mates(model)
                    if model.get('hardware_mates'):
                        from .hardware import refresh_hardware
                        model=refresh_hardware(model)
                    geometry_model={k:v for k,v in model.items() if k not in ('hardware_mates','assembly_mates','closed_loop')}
                    result = preview(geometry_model, before_feature=data.get('before_feature'), history_before=data.get('history_before'))
                    if model.get('hardware_mates') or model.get('assembly_mates') or model.get('closed_loop'):
                        result['resolved_model']=model
                    self.send(200, json.dumps(result).encode(), 'application/json')
                elif self.path == '/api/gear':
                    from .gears import dimensions, pair
                    result = pair(data['gear'],data['mate']) if 'mate' in data else dimensions(data['gear'])
                    self.send(200,json.dumps(result).encode(),'application/json')
                elif self.path == '/api/motion':
                    from .agent import execute
                    if data.get('operation') not in ('motion_scan','fourbar','inverse_kinematics','motion_sequence','swept_envelope','cartesian_path','closed_loop_scan','trajectory_plan','timed_trajectory'): raise ValueError('Unsupported motion operation')
                    self.send(200, json.dumps(execute(data)).encode(), 'application/json')
                elif self.path == '/api/export':
                    fmt = data['format']
                    if fmt not in ('STEP','STL','SVG','DXF','FLAT_DXF','FLAT_DXF_BENDS','SHEET_SVG','OBJ','GLB','3MF'):
                        raise ValueError('Unsupported format')
                    name = {'FLAT_DXF':'flat-pattern.dxf','FLAT_DXF_BENDS':'flat-pattern-bends.dxf','SHEET_SVG':'drawing-a3.svg'}.get(fmt,'part.'+fmt.lower())
                    with tempfile.TemporaryDirectory() as tmp:
                        p = Path(tmp)/name
                        export_model(data['model'], p, fmt, data.get('sketch'), data.get('view','iso'), body_id=data.get('body_id'))
                        self.send(200, p.read_bytes(), 'application/octet-stream', name)
                else:
                    self.send(404, b'Not found', 'text/plain')
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as exc:
            self.close_connection = True
            try:
                self.send(400, json.dumps({'error': str(exc)}).encode(), 'application/json')
            except (BrokenPipeError, ConnectionResetError):
                pass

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
