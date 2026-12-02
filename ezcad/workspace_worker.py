"""Private subprocess worker for separately installed EZ FAIR and EZ CAM engines."""
import base64
import dataclasses
import hashlib
import io
import json
import math
import sys
import tempfile
import zipfile
from pathlib import Path

def digest(data):return hashlib.sha256(data).hexdigest()
def decode(value,limit):
    if not isinstance(value,str) or len(value)>limit*4//3+8:raise ValueError('Input exceeds limit')
    raw=base64.b64decode(value,validate=True)
    if not raw or len(raw)>limit:raise ValueError('Invalid source size')
    return raw

def fair(req):
    from hybrid_extraction import extract_pdf_dimensions_hybrid
    from ez_fair_enhancements import ExtractionSettings
    from extractor_active import Characteristic,add_pdf_balloons
    from fai_template_writer import fill_fai_template_pages
    from default_fai_template import create_neutral_fai_template
    import pymupdf
    op=req['operation']
    if op=='status':return {'available':True,'engine':'EZ FAIR','ocr_optional':True}
    raw=decode(req['pdf'],10_000_000)
    sha=digest(raw)
    with tempfile.TemporaryDirectory(prefix='ezfair-') as td:
        root=Path(td);pdf=root/'drawing.pdf';pdf.write_bytes(raw)
        with pymupdf.open(pdf) as doc:
            if doc.needs_pass or not 1<=len(doc)<=100:raise ValueError('PDF must be unlocked and contain 1–100 pages')
            pages=[tuple(p.rect) for p in doc]
        if op=='extract':
            settings=ExtractionSettings.load()
            settings.enable_ocr_fallback=req.get('ocr',False) is True
            rows=extract_pdf_dimensions_hybrid(pdf,settings)
            if len(rows)>1000:raise ValueError('More than 1000 candidates; split the drawing')
            return {'source_sha256':sha,'rows':[dataclasses.asdict(x) for x in rows],
                    'review_required':True,'ocr_requested':settings.enable_ocr_fallback}
        if op!='report':raise ValueError('Unsupported EZ FAIR operation')
        if req.get('source_sha256')!=sha or req.get('reviewed') is not True:
            raise ValueError('Review characteristics against this exact PDF before export')
        rows=req['rows']
        if not isinstance(rows,list) or not 1<=len(rows)<=1000:raise ValueError('Select 1–1000 reviewed characteristics')
        chars=[]
        for i,row in enumerate(rows,1):
            p=row['page_index'];r=row['rect']
            if type(p) is not int or not 0<=p<len(pages) or len(r)!=4:raise ValueError('Invalid source reference')
            if any(not math.isfinite(float(x)) for x in r):raise ValueError('Invalid source rectangle')
            x0,y0,x1,y1=map(float,r);a,b,c,d=pages[p]
            if not(a<=x0<x1<=c+.1 and b<=y0<y1<=d+.1):raise ValueError('Source rectangle outside drawing')
            fields={k:row.get(k,'') for k in ('reference_location','nominal','lsl','usl','type','raw_text','tooling','comments')}
            for k,v in fields.items():
                if isinstance(v,str) and (len(v)>2000 or v.lstrip().startswith(('=','@'))):
                    raise ValueError('Invalid text or spreadsheet formula in characteristic')
                if k not in ('nominal','lsl','usl') and not isinstance(v,str):raise ValueError('Expected text')
                if k in ('nominal','lsl','usl') and v is not None and not isinstance(v,(str,int,float)):raise ValueError('Invalid requirement')
            meta=dict(row.get('metadata') or {})
            # Do not automatically promote inferred limits to verified ones.
            if row.get('limits_confirmed') is True:
                for k in ('lsl','usl'):
                    if fields[k] not in ('',None):
                        fields[k]=float(fields[k])
                        if not math.isfinite(fields[k]):raise ValueError('Invalid confirmed limit')
                if all(isinstance(fields[k],(float,int)) for k in ('lsl','nominal','usl')) and not fields['lsl']<=fields['nominal']<=fields['usl']:
                    raise ValueError('Nominal outside confirmed limits')
                meta.update(tolerance_status='explicit',tolerance_source='operator_confirmed',tolerance_review_required=False)
            chars.append(Characteristic(char_number=i,page_index=p,rect=tuple(r),actual='',metadata=meta,**fields))
        template=root/'template.xlsx'
        if req.get('template'):
            template.write_bytes(decode(req['template'],8_000_000))
        else:create_neutral_fai_template(template)
        balloon=Path(add_pdf_balloons(pdf,chars,root/'drawing_BALLOONED.pdf'))
        files=fill_fai_template_pages(template,chars,root/'drawing_FAI.xlsx')
        if len(files)!=1:raise ValueError('Expected one controlled workbook')
        report=io.BytesIO()
        with zipfile.ZipFile(report,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(balloon,'drawing_BALLOONED.pdf')
            z.write(files[0],'drawing_FAI.xlsx')
            z.writestr('review-receipt.json',json.dumps({'source_sha256':sha,'characteristics':len(chars),'review_acknowledged':True,'actuals_entered':False,'template_sha256':digest(template.read_bytes())},indent=2))
        out=report.getvalue()
        if len(out)>25_000_000:raise ValueError('Report exceeds 25 MB')
        return {'zip':base64.b64encode(out).decode(),'sha256':digest(out),'count':len(chars),'source_sha256':sha}

def cam(req):
    from ezcam.core import Setup,Tool,plan_facing
    from ezcam.stock_sim import simulate_facing
    from ezcam.post import export_plan_json
    if req['operation']=='status':return {'available':True,'engine':'EZ CAM','operation':'facing_preview'}
    if req['operation']!='face':raise ValueError('Unsupported CAM operation')
    setup=Setup(**req['setup']);tool=Tool(**req['tool'])
    if setup.width_mm+1e-6<req['bounds'][0] or setup.height_mm+1e-6<req['bounds'][1]:raise ValueError('Stock must contain the part XY bounds')
    plan=plan_facing(setup,tool,req['source_sha256'])
    if len(plan.moves)>20000:raise ValueError('Preview exceeds 20,000 moves')
    pitch=max(setup.width_mm,setup.height_mm)/100
    # Bound sampled work; never advertise it as machine verification.
    if len(plan.moves)*math.ceil(setup.width_mm/pitch)*math.ceil(setup.height_mm/pitch)>20_000_000:
        raise ValueError('Reduce operation complexity for the stock preview')
    preview=simulate_facing(plan,cell_mm=pitch,max_cells=11000)
    return {'plan':json.loads(export_plan_json(plan)), 'stock':dataclasses.asdict(preview),'machine_verified':False}

if __name__=='__main__':
    try:
        raw=sys.stdin.buffer.read(30_000_001)
        if len(raw)>30_000_000:raise ValueError('Request too large')
        request=json.loads(raw)
        result={'fair':fair,'cam':cam}[sys.argv[1]](request)
        print(json.dumps(result,allow_nan=False))
    except Exception as e:
        print(json.dumps({'error':str(e)}));sys.exit(1)
