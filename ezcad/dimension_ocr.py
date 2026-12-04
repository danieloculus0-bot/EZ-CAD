"""Local dimension annotation candidates; never silently convert OCR to CAD truth."""
import csv
from fractions import Fraction
import hashlib
import io
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

NUMBER = r'(?:\d+\s+\d+/\d+|\d+-\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|\.\d+)'
UNIT = r'(?:mm|cm|inches|inch|in|["″])'
ANNOTATION = re.compile(r'^\s*(?:(?P<count>\d{1,2})\s*[xX×]\s*(?=[Øø⌀]|DIA\b))?(?P<prefix>[Øø⌀]|DIA\b|R(?=\s|\d|\.))?\s*(?P<value>'+NUMBER+r')\s*(?P<unit>'+UNIT+r')?\s*(?:\(\s*(?P<alt>'+NUMBER+r')\s*(?P<altunit>'+UNIT+r')\s*\))?\s*$',re.I)


def parse_annotation(text):
    if not isinstance(text,str) or len(text)>160:return None
    # Normalize only unambiguous typographic forms; preserve verbatim source separately.
    text_norm=text.replace('⁄','/').replace('’',"'").replace('”','"').replace('−','-')
    for char,repl in {'½':'1/2','¼':'1/4','¾':'3/4','⅛':'1/8','⅜':'3/8','⅝':'5/8','⅞':'7/8','⅓':'1/3','⅔':'2/3'}.items():
        text_norm=re.sub(r'(\d)'+char,r'\1 '+repl,text_norm).replace(char,repl)
    m=ANNOTATION.fullmatch(text_norm)
    if not m:return None
    def number(x):
        return float(sum(Fraction(p) for p in x.replace('-',' ').split()))
    def unit(x):
        if x is None:return None
        x=x.lower();return x if x in ('mm','cm') else 'in'
    def mm(x,u):return x*{'mm':1.,'cm':10.,'in':25.4}[u]
    try:
        v=number(m['value']);u=unit(m['unit']);count=int(m['count'] or 1)
        if not math.isfinite(v) or not 0<v<=1e6 or not 1<=count<=99:return None
        prefix=(m['prefix'] or '').lower();kind='radius' if prefix=='r' else 'diameter' if prefix else 'linear'
        out={'value':v,'unit':u,'value_mm':mm(v,u) if u else None,'kind':kind,'quantity':count,'review_required':True,'status':'candidate' if u else 'unit_unknown'}
        if m['alt']:
            alt=number(m['alt']);au=unit(m['altunit'])
            if not math.isfinite(alt) or not 0<alt<=1e6:return None
            out['alternate']={'value':alt,'unit':au,'value_mm':mm(alt,au)}
            if u:
                delta=abs(out['value_mm']-out['alternate']['value_mm']);out['dual_unit_delta_mm']=delta
                # Disagreement flag, not a manufacturing tolerance or a correction.
                if delta>.1:out['status']='dual_unit_disagreement'
        if out['value_mm'] is not None and out['value_mm']>1e6:return None
        return out
    except (ValueError,ZeroDivisionError,OverflowError):return None


def candidates_from_tsv(tsv,width,height):
    if len(tsv)>2_000_000:raise ValueError('OCR output exceeds candidate budget')
    groups={}
    for row in csv.DictReader(io.StringIO(tsv),delimiter='\t'):
        if row.get('level')!='5' or not (row.get('text') or '').strip():continue
        try:
            x,y,w,h=[int(row[k]) for k in ('left','top','width','height')];confidence=float(row['conf'])
            key=tuple(int(row[k]) for k in ('page_num','block_num','par_num','line_num'))
        except (ValueError,TypeError,KeyError):continue
        if x<0 or y<0 or w<=0 or h<=0 or x+w>width or y+h>height or not math.isfinite(confidence) or not 0<=confidence<=100:continue
        groups.setdefault(key,[]).append((row['text'].strip(),x,y,w,h,confidence))
    candidates=[]
    for words in groups.values():
        if len(words)>24:continue
        # Preserve grouped text as evidence. Do not extract arbitrary numbers from prose.
        text=' '.join(w[0] for w in words);parsed=parse_annotation(text)
        if parsed is None:
            # Hole callouts (THRU/DEEP/CBORE/CSK/thread) stay unit_unknown unless units are stated.
            from .hole_callouts import parse_hole_callout
            parsed=parse_hole_callout(text)
        if parsed is None:continue
        x=min(w[1] for w in words);y=min(w[2] for w in words);right=max(w[1]+w[3] for w in words);bottom=max(w[2]+w[4] for w in words)
        confidence=min(w[5] for w in words)
        candidates.append({'text':text,'bbox_px':[x,y,right,bottom],'ocr_min_word_confidence':confidence,**parsed})
    candidates.sort(key=lambda c:(c['bbox_px'][1],c['bbox_px'][0],c['text']))
    if len(candidates)>128:raise ValueError('Too many dimension candidates; inspect a smaller image')
    for i,c in enumerate(candidates):c['id']=f'dim-{i+1}'
    return candidates


def inspect(raw):
    from PIL import Image
    exe=os.environ.get('EZCAD_TESSERACT') or shutil.which('tesseract')
    if not exe or not Path(exe).is_absolute() or not Path(exe).is_file():raise ValueError('Local Tesseract OCR is not configured; install it or set EZCAD_TESSERACT to its executable')
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ('PNG','JPEG') or not 0<im.width*im.height<=12_000_000 or im.getexif().get(274,1)!=1:raise ValueError('Choose an orientation-normalized PNG/JPEG up to 12 megapixels')
        size=im.size;buf=io.BytesIO();im.convert('L').save(buf,format='PNG')
    try:
        result=subprocess.run([exe,'stdin','stdout','-l','eng','--psm','11','tsv'],input=buf.getvalue(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=25,check=False)
    except (OSError,subprocess.TimeoutExpired) as e:raise ValueError('Local OCR failed or exceeded its time budget') from e
    if result.returncode:raise ValueError('Local OCR failed; verify the English traineddata installation')
    candidates=candidates_from_tsv(result.stdout.decode('utf-8',errors='replace'),*size)
    from .dimension_association import inspect_lines
    associations=inspect_lines(raw,candidates)
    return {'kind':'mechanical_dimensions','source_sha256':hashlib.sha256(raw).hexdigest(),'image_size_px':list(size),'candidates':candidates,'engine':'local_tesseract','review_required':True,'automatic_feature_association':False,'dimension_line_hypotheses':associations,'limitations':'OCR candidates only; hole callouts are parsed without positions or patterns; unknown units and disagreements remain unresolved. Linear dimension-line hypotheses require review; no certified feature endpoints, tolerance, leader-line association, hidden geometry or native solid inference.'}
