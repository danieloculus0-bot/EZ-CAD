"""Explicit, pinned, data-only optional hardware library packs."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from urllib.request import build_opener, HTTPRedirectHandler

PACKS={
    'imperial-demo-v1': ('Imperial Hardware Pack','e8d0f825c9e8acade3ed50844b6964f1b7e07e1f'),
    'metric-demo-v1': ('Metric Hardware Pack','a4e678e329e492e84de338f6ed7b12fc2b59c952'),
}
BASE='https://raw.githubusercontent.com/danieloculus0-bot/EZ-CAD/55c9a6013550cf2f6b71a8d2ae983279408bad09/component-packs/'
MAX_BYTES=64*1024
LOCK=RLock()

def root():
    return Path(os.environ.get('EZCAD_LIBRARY_DIR') or Path.home()/'.ezcad'/'component-libraries')

def path_for(ident):
    if ident not in PACKS:
        raise ValueError('Unknown optional library pack')
    return root()/(ident+'.json')

def decode(ident, data):
    path_for(ident)
    if len(data)>MAX_BYTES:
        raise ValueError('Library pack exceeds size limit')
    digest=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\x00'+data).hexdigest()
    if digest!=PACKS[ident][1]:
        raise ValueError('Library pack integrity check failed')
    doc=json.loads(data)
    if doc.get('catalog_id')!=ident or doc.get('schema')!=1 or doc.get('basis')!='nominal_beta_demo_not_certified' or not isinstance(doc.get('entries'),list):
        raise ValueError('Invalid library pack schema')
    return [{**entry,'catalog_id':ident} for entry in doc['entries']]

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError('Unexpected library download redirect')

def fetch_pack(ident):
    path_for(ident)
    with build_opener(NoRedirect()).open(BASE+ident+'.json',timeout=8) as response:
        return response.read(MAX_BYTES+1)

def install(ident):
    dest=path_for(ident)
    with LOCK:
        data=fetch_pack(ident)
        decode(ident,data)
        dest.parent.mkdir(parents=True,exist_ok=True)
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:
                tmp=Path(f.name);f.write(data)
            os.replace(tmp,dest)
        finally:
            if tmp is not None and tmp.exists():tmp.unlink()
        return status()

def remove(ident):
    with LOCK:
        path_for(ident).unlink(missing_ok=True)
        return status()

def _read(ident):
    p=path_for(ident)
    if not p.exists():return []
    with p.open('rb') as f:
        return decode(ident,f.read(MAX_BYTES+1))

def entries():
    with LOCK:
        out=[]
        for ident in PACKS:
            try:
                out.extend(_read(ident))
            except (ValueError,OSError):
                # Corrupt optional files cannot supply geometry.
                continue
        return out

def status():
    with LOCK:
        rows=[]
        for ident,(name,_) in PACKS.items():
            try:
                count=len(_read(ident));state='installed' if count else 'available'
            except (ValueError,OSError):
                count=0;state='invalid'
            rows.append({'id':ident,'name':name,'state':state,'entry_count':count})
        return {'packs':rows}
