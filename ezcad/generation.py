"""Local PDF profile reconstruction and source-preserving image workflows."""
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile

MAX_SOURCE = 10_000_000
def decode_source(value):
    if not isinstance(value,str) or len(value)>14_000_000:raise ValueError('Source exceeds 10 MB')
    data=base64.b64decode(value,validate=True)
    if not data or len(data)>MAX_SOURCE:raise ValueError('Invalid source size')
    return data
def sha(data):return hashlib.sha256(data).hexdigest()
def positive(value):
    x=float(value)
    if not math.isfinite(x) or not 0<x<=1e6:raise ValueError('Enter a positive dimension in mm')
    return x

def pdf_profiles(raw,page_index=0):
    import pdfplumber
    if not raw.startswith(b'%PDF-'):raise ValueError('Expected a PDF document')
    with pdfplumber.open(io.BytesIO(raw)) as doc:
        if type(page_index) is not int or not 0<=page_index<len(doc.pages):raise ValueError('Page not found')
        p=doc.pages[page_index]
        if max(p.width,p.height)>3000:raise ValueError('Page too large for bounded preview')
        candidates=[]
        def add(kind,bounds,points=None):
            if len(candidates)>=150:raise ValueError('Too many outlines; simplify the PDF view')
            if min(bounds[2]-bounds[0],bounds[3]-bounds[1])<.1:return
            if any(q['kind']==kind and all(abs(a-b)<.01 for a,b in zip(q['bounds_pt'],bounds)) for q in candidates):return
            candidates.append({'id':len(candidates),'kind':kind,'bounds_pt':list(bounds),'points_pt':points or []})
        for o in p.rects:add('rectangle',(o['x0'],o['top'],o['x1'],o['bottom']))
        for o in p.curves:
            path=o.get('path',[]);ops=[x[0] for x in path];b=(o['x0'],o['top'],o['x1'],o['bottom'])
            if not path or ops[0]!='m':continue
            if set(ops)<= {'m','l','h'} and ops.count('m')==1:
                pts=[list(x[1]) for x in path if x[0] in ('m','l')]
                if len(pts)>3 and math.dist(pts[0],pts[-1])<.01:pts.pop();closed=True
                else:closed=ops[-1]=='h'
                if closed and 3<=len(pts)<=500:add('polygon',b,pts)
            elif ops in (['m']+['c']*4,['m']+['c']*4+['h']):
                cx=(b[0]+b[2])/2;cy=(b[1]+b[3])/2;r=(b[2]-b[0])/2
                if r<=.05 or abs((b[3]-b[1])/2-r)>.005*r:continue
                start=path[0][1];last=start;ok=True
                for seg in path[1:5]:
                    a,c,d=seg[1:]
                    for i in range(17):
                        t=i/16;u=1-t;x=u**3*last[0]+3*u*u*t*a[0]+3*u*t*t*c[0]+t**3*d[0];y=u**3*last[1]+3*u*u*t*a[1]+3*u*t*t*c[1]+t**3*d[1]
                        if abs(math.hypot(x-cx,y-cy)-r)>.003*r:ok=False;break
                    last=d
                if ok and math.dist(start,last)<.01:add('circle',b)
        graph={}
        for o in p.lines:
            pts=o.get('pts',[])
            if len(pts)!=2:continue
            a,b=[tuple(round(v,3) for v in point) for point in pts]
            if a==b:continue
            graph.setdefault(a,set()).add(b);graph.setdefault(b,set()).add(a)
        seen=set()
        for first in graph:
            if first in seen:continue
            stack=[first];component=set()
            while stack:
                v=stack.pop()
                if v in component:continue
                component.add(v);stack.extend(graph[v]-component)
            seen.update(component)
            if not 3<=len(component)<=500 or any(len(graph[v])!=2 for v in component):continue
            pts=[first];prev=None;cur=first
            while True:
                nxt=sorted(graph[cur]-({prev} if prev is not None else set()))[0]
                if nxt==first:break
                if nxt in pts:break
                pts.append(nxt);prev,cur=cur,nxt
            if len(pts)!=len(component):continue
            xs,ys=zip(*pts);add('polygon',(min(xs),min(ys),max(xs),max(ys)),[list(v) for v in pts])
        img=p.to_image(resolution=100).original;buf=io.BytesIO();img.save(buf,format='PNG')
        return {'source_sha256':sha(raw),'page':page_index,'page_count':len(doc.pages),'page_size_pt':[p.width,p.height],'profiles':candidates,'text':(p.extract_text() or '')[:6000],'preview_png':base64.b64encode(buf.getvalue()).decode(),'raster_only':not candidates}

def blueprint(raw,page_index,outer_id,holes,reference_width_mm,thickness_mm):
    from .kernel import rebuild
    info=pdf_profiles(raw,page_index);profiles={p['id']:p for p in info['profiles']}
    if type(outer_id) is not int or outer_id not in profiles:raise ValueError('Select the outer profile')
    if not isinstance(holes,list) or len(holes)>30 or any(type(h) is not int or h not in profiles or h==outer_id for h in holes) or len(set(holes))!=len(holes):raise ValueError('Invalid cutout selection')
    outer=profiles[outer_id];x0,y0,x1,y1=outer['bounds_pt'];scale=positive(reference_width_mm)/(x1-x0);depth=positive(thickness_mm);cx=(x0+x1)/2;cy=(y0+y1)/2
    def sketch(p,i):
        a,b,c,d=p['bounds_pt'];s={'id':'pdf-s'+str(i),'name':'PDF profile '+str(p['id']+1),'type':'sketch','kind':p['kind'],'plane':'XY','offset':0,'x':((a+c)/2-cx)*scale,'y':(cy-(b+d)/2)*scale}
        if p['kind']=='rectangle':s.update(w=(c-a)*scale,h=(d-b)*scale)
        elif p['kind']=='circle':s['r']=(c-a)*scale/2
        else:s['points']=[[(x-cx)*scale,(cy-y)*scale] for x,y in p['points_pt']]
        return s
    features=[];previous=None
    for i,k in enumerate([outer_id]+holes):
        s=sketch(profiles[k],i);e={'type':'extrude','id':'pdf-e'+str(i),'name':'Extrusion' if not i else 'Through cut '+str(i),'sketch':s['id'],'distance':depth,'operation':'join' if not i else 'cut'}
        if i:
            tool=rebuild({'version':1,'features':[s,{**e,'operation':'join'}]})
            overlap=previous.intersect(tool).Volume()
            if abs(overlap-tool.Volume())>max(1e-6,tool.Volume()*1e-7):raise ValueError('Cutout overlaps the outside or another cutout')
        features.extend([s,e]);previous=rebuild({'version':1,'features':features})
    return {'model':{'version':1,'features':features,'generation':{'source_sha256':info['source_sha256'],'page':page_index,'outer_id':outer_id,'cutout_ids':holes,'mm_per_pdf_point':scale,'thickness_mm':depth,'review_required':True,'method':'selected_vector_profiles'}},'volume_mm3':previous.Volume(),'review_required':True}

def image_info(raw):
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ('PNG','JPEG'):raise ValueError('Choose a PNG or JPEG image')
        if im.width*im.height>24_000_000:raise ValueError('Image exceeds 24 megapixels')
        if getattr(im,'n_frames',1)!=1:raise ValueError('Animated images are unsupported')
        info={'width':im.width,'height':im.height,'mime':'image/png' if im.format=='PNG' else 'image/jpeg','source_sha256':sha(raw)};im.verify();return info

def photo_reference(raw,width_mm):
    """GLB plane with original image bytes, not an inferred human likeness."""
    info=image_info(raw);w=positive(width_mm)/1000;h=w*info['height']/info['width']
    positions=[-w/2,-h/2,0,w/2,-h/2,0,w/2,h/2,0,-w/2,h/2,0]
    data=struct.pack('<12f8f6H',*positions,0,1,1,1,1,0,0,0,0,1,2,0,2,3);start=len(data);data+=raw
    spec={'asset':{'version':'2.0','generator':'EZ-CAD photo reference','extras':{'source_sha256':info['source_sha256'],'kind':'photo_reference_plane'}},'extensionsUsed':['KHR_materials_unlit'],'scene':0,'scenes':[{'nodes':[0]}],'nodes':[{'mesh':0}],'meshes':[{'primitives':[{'attributes':{'POSITION':0,'TEXCOORD_0':1},'indices':2,'material':0}]}],'materials':[{'doubleSided':True,'pbrMetallicRoughness':{'baseColorTexture':{'index':0},'metallicFactor':0,'roughnessFactor':1},'extensions':{'KHR_materials_unlit':{}}}],'textures':[{'source':0}],'images':[{'bufferView':3,'mimeType':info['mime']}],'buffers':[{'byteLength':len(data)}],'bufferViews':[{'buffer':0,'byteOffset':0,'byteLength':48,'target':34962},{'buffer':0,'byteOffset':48,'byteLength':32,'target':34962},{'buffer':0,'byteOffset':80,'byteLength':12,'target':34963},{'buffer':0,'byteOffset':start,'byteLength':len(raw)}],'accessors':[{'bufferView':0,'componentType':5126,'count':4,'type':'VEC3','min':[-w/2,-h/2,0],'max':[w/2,h/2,0]},{'bufferView':1,'componentType':5126,'count':4,'type':'VEC2'},{'bufferView':2,'componentType':5123,'count':6,'type':'SCALAR'}]}
    j=json.dumps(spec,separators=(',',':')).encode();j+=b' '*(-len(j)%4);data+=b'\0'*(-len(data)%4)
    return struct.pack('<4sII',b'glTF',2,12+8+len(j)+8+len(data))+struct.pack('<I4s',len(j),b'JSON')+j+struct.pack('<I4s',len(data),b'BIN\0')+data

def engine_config():
    keys=('ROOT','PYTHON','WEIGHTS')
    supplied=[os.environ.get('EZCAD_TRIPOSR_'+k) for k in keys]
    if any(supplied):
        if not all(supplied):return None
    else:
        config=Path.home()/'.ezcad'/'triposr'/'engine.json'
        try:
            cfg=json.loads(config.read_text(encoding='utf-8'))
            supplied=[cfg[k.lower()] for k in keys]
        except (OSError,ValueError,KeyError,TypeError):return None
    try:root,py,weights=map(lambda p:Path(p).resolve(),supplied)
    except (TypeError,OSError,ValueError):return None
    if not ((root/'run.py').is_file() and py.is_file() and (weights/'config.yaml').is_file() and (weights/'model.ckpt').is_file()):return None
    return root,py,weights

def engine_env():
    return {**os.environ,'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','TORCH_FORCE_WEIGHTS_ONLY_LOAD':'1','PYTHONNOUSERSITE':'1'}

def probe_device(cfg,requested):
    root,py,weights=cfg
    try:
        p=subprocess.run([str(py),'-c','import torch; print("CUDA" if torch.cuda.is_available() else "CPU")'],cwd=root,env=engine_env(),stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=60,check=True)
    except (OSError,subprocess.SubprocessError) as e:
        raise ValueError('TripoSR PyTorch runtime failed its startup probe') from e
    gpu=p.stdout.strip().splitlines()[-1:] == ['CUDA']
    if requested=='cuda:0' and not gpu:raise ValueError('CUDA requested but unavailable; select CPU or Automatic')
    return 'cuda:0' if gpu and requested!='cpu' else 'cpu'

def reconstruction_quality(data):
    """Validate against the actual CAD insertion contract without changing source bytes."""
    import numpy as np
    from .hybrid import load_body, MAX_MESH_BYTES
    if len(data)>MAX_MESH_BYTES:
        raise ValueError('Reconstruction exceeds the CAD mesh byte budget; choose a lower resolution')
    mesh,digest=load_body({'format':'glb','source':base64.b64encode(data).decode(),'size_mm':100})
    areas=mesh.area_faces
    if not np.isfinite(areas).all() or not np.isfinite(mesh.extents).all():
        raise ValueError('Reconstruction contains non-finite geometry')
    if min(mesh.extents)<=1e-8 or not np.any(areas>1e-12):
        raise ValueError('Reconstruction has no usable three-dimensional surface')
    return {'source_sha256':digest,'bytes':len(data),'triangles':len(mesh.faces),
            'vertices':len(mesh.vertices),'components':int(mesh.body_count),
            'watertight':bool(mesh.is_watertight),'winding_consistent':bool(mesh.is_winding_consistent),
            'degenerate_faces':int(np.count_nonzero(areas<=1e-12)),
            'normalized_bounds_mm':mesh.extents.tolist(),
            'normalization_mm':100,'volume_mm3':float(mesh.volume) if mesh.is_volume else None,
            'physical_scale_verified':False}

from .photo_conditioning import prepare_photo_input

def photo_mesh(raw,allow_estimate=False,resolution=128,device='auto',return_preparation=False,remove_background=True,foreground_ratio=.85,density_threshold=25,geometry_only=True,export_only=False,adaptive_field=False,local_detail=False):
    if type(local_detail) is not bool or (local_detail and export_only is not True):raise ValueError('Local detail requires explicit export-only mode')
    if type(adaptive_field) is not bool or (adaptive_field and export_only is not True):raise ValueError('Adaptive field sampling requires explicit export-only mode')
    if type(export_only) is not bool:raise ValueError('Export-only must be boolean')
    if export_only and resolution!=384:raise ValueError('High-detail export requires 384 grid resolution')
    if export_only and geometry_only is not True:raise ValueError('High-detail export requires geometry-only mode')
    if type(resolution) is not int or resolution not in (128,192,256,384):raise ValueError('Choose mesh resolution 128, 192, 256 or 384')
    if type(geometry_only) is not bool:raise ValueError('Geometry-only mode must be true or false')
    if device not in ('auto','cpu','cuda:0'):raise ValueError('Choose auto, CPU or CUDA')
    info=image_info(raw)
    if allow_estimate is not True:raise ValueError('Estimated geometry requires explicit opt-in. Exact likeness cannot be guaranteed from one image.')
    cfg=engine_config()
    if cfg is None:raise ValueError('Local TripoSR runtime and weights are not configured')
    if type(remove_background) is not bool:raise ValueError('Background removal must be enabled or disabled')
    if type(foreground_ratio) not in (float,int) or not math.isfinite(foreground_ratio) or not .55<=foreground_ratio<=.85:
        raise ValueError('Foreground framing must be between 55 and 85 percent')
    from .triposr_extract import validate_threshold
    density_threshold=validate_threshold(density_threshold)
    prepared,preparation=prepare_photo_input(raw,foreground_ratio,remove_background)
    use_removal=preparation['requires_background_removal']
    if use_removal:
        mask_weights=cfg[2]/'u2net.onnx'
        if not mask_weights.is_file():raise ValueError('Local background-removal weights missing; run the engine setup or disable automatic background removal')
        with mask_weights.open('rb') as handle:
            if hashlib.file_digest(handle,lambda:hashlib.md5(usedforsecurity=False)).hexdigest()!='60024c5c889badc19c04ad937298a77b':
                raise ValueError('Local background-removal weights failed the upstream checksum; reinstall the engine')
    root,py,weights=cfg;actual=probe_device(cfg,device)
    with tempfile.TemporaryDirectory(prefix='ezcad-photo-') as tmp:
        t=Path(tmp);p=t/('source.png' if info['mime']=='image/png' else 'source.jpg');p.write_bytes(raw);inference=p
        if prepared!=raw:
            inference=t/'inference.png';inference.write_bytes(prepared)
        out=t/'output';(out/'0').mkdir(parents=True)
        cmd=[str(py),str(Path(__file__).with_name('triposr_extract.py').resolve()),'--upstream',str(root/'run.py'),'--receipt',str(t/'extraction.json'),'--density-threshold',str(density_threshold),str(inference),'--output-dir',str(out),'--pretrained-model-name-or-path',str(weights),'--model-save-format','glb','--no-remove-bg','--mc-resolution',str(resolution),'--device',actual,'--chunk-size','4096']
        if geometry_only:cmd.insert(2,'--geometry-only')
        if export_only:cmd.insert(2,'--export-only')
        if adaptive_field:cmd.insert(2,'--adaptive-field')
        if local_detail:cmd.insert(2,'--local-detail')
        env=engine_env()
        if use_removal:
            cmd.remove('--no-remove-bg')
            cmd.extend(['--foreground-ratio',str(foreground_ratio)])
            env['U2NET_HOME']=str(weights)
        with open(t/'engine.log','wb') as log:
            try:
                proc=subprocess.run(cmd,cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=1800,check=False)
            except subprocess.TimeoutExpired as e:raise ValueError('TripoSR exceeded its 30-minute inference limit') from e
        if proc.returncode:
            # Avoid returning arbitrary local filenames or input data to the UI.
            with (t/'engine.log').open('rb') as log:
                log.seek(max(0,(t/'engine.log').stat().st_size-65536));tail=log.read().decode('utf-8','replace').lower()
            hints=[('out of memory','Insufficient inference memory; lower resolution or select CPU'),('modulenotfounderror','A local inference dependency is missing'),('localentrynotfounderror','An offline model dependency is missing'),('no surface','No surface reconstructed; try an isolated object photo'),('selected triangle budget','High-detail mesh exceeds the selected triangle budget; select a lower resolution'),('250,000 triangle limit','High-detail mesh exceeds the native triangle budget; select 256 or 192')]
            reason=next((v for k,v in hints if k in tail),'Local neural runtime failed; check its installation')
            raise ValueError(reason+' (exit '+str(proc.returncode)+')')
        mesh=out/'0'/'mesh.glb'
        from .hybrid import MAX_MESH_BYTES
        if not mesh.is_file() or mesh.stat().st_size<=12:raise ValueError('Engine returned no supported GLB')
        if export_only:
            from .high_detail import MAX_EXPORT_BYTES
            byte_limit=MAX_EXPORT_BYTES
        else:byte_limit=MAX_MESH_BYTES
        if mesh.stat().st_size>byte_limit:raise ValueError('Reconstruction exceeds the selected output byte budget; choose a lower resolution')
        data=mesh.read_bytes()
        if data[:4]!=b'glTF' or struct.unpack_from('<II',data,4)!=(2,len(data)):raise ValueError('Invalid GLB output')
        if use_removal:
            normalized=out/'0'/'input.png'
            if not normalized.is_file():raise ValueError('Background removal did not produce its inference image')
            with normalized.open('rb') as handle:
                preparation.update(method='automatic_local_background_removal',inference_sha256=hashlib.file_digest(handle,'sha256').hexdigest(),foreground_ratio=foreground_ratio)
            from PIL import Image
            with Image.open(normalized) as image:
                preparation['inference_dimensions']=list(image.size)
        extraction=t/'extraction.json'
        if not extraction.is_file():raise ValueError('Local engine returned no extraction diagnostics')
        preparation['extraction']=json.loads(extraction.read_text(encoding='utf-8'))
        if p.read_bytes()!=raw:raise ValueError('Inference modified the original source bytes')
        return (data,preparation) if return_preparation else data

def text_flange_plan(prompt):
    """Dimension-driven turned flange: exact native radial sketch and revolution."""
    import re
    from fractions import Fraction
    from .kernel import rebuild
    n=r'(\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|\.\d+)'
    u=r'(inches|inch|in|mm|")?'
    pattern=(r'\s*(?:make\s+|create\s+)?(?:a\s+)?(?:stepped\s+)?flange\s+'+
             r'\s*[x×]\s*'.join([n]*5)+r'\s*'+u+
             r'(?:\s+with\s+(\d{1,2})\s+holes\s+diameter\s+'+n+r'\s*'+u+
             r'\s+on\s+'+n+r'\s*'+u+r'\s+bolt\s+circle)?\s*')
    m=re.fullmatch(pattern,prompt,re.I)
    if not m:
        raise ValueError('Use flange OD x NECK OD x BORE ID x FLANGE THICKNESS x OVERALL HEIGHT in or mm, optionally with 6 holes diameter 6 mm on 65 mm bolt circle')
    values=m.groups()[:5]
    unit,count,hole_d,hole_unit,pcd,pcd_unit=m.groups()[5:]
    def dimension(v,u):
        try:
            return positive(sum(float(Fraction(p)) for p in v.split())*(1 if u and u.lower()=='mm' else 25.4))
        except (ZeroDivisionError,OverflowError,ValueError) as exc:
            raise ValueError('Invalid flange dimension') from exc
    dims=[dimension(v,unit) for v in values]
    od,neck,bore,t,h=dims
    if not 0<bore<neck<od or not 0<t<h:
        raise ValueError('Require bore ID < neck OD < flange OD and flange thickness < overall height')
    ri,rn,ro=bore/2,neck/2,od/2
    sketch={'id':'text-s1','type':'sketch','name':'Stepped flange radial profile','kind':'polygon',
            'plane':'XZ','offset':0,'points':[[ri,0],[ro,0],[ro,t],[rn,t],[rn,h],[ri,h]]}
    revolve={'id':'text-e1','type':'revolve','name':'Stepped flange revolution','sketch':'text-s1',
             'angle':360,'operation':'join'}
    model={'version':1,'features':[sketch,revolve]}
    expected=math.pi*((ro*ro-ri*ri)*t+(rn*rn-ri*ri)*(h-t))
    assumptions=['Concentric through-bore, stepped cylindrical flange, no fillets unless added',
                 'XZ radial sketch revolved about Z; base at Z=0',
                 'Inches unless mm specified; explicit dimensions, no inferred measurements']
    labels=['Flange OD','Neck OD','Bore ID','Flange thickness','Overall height']
    bolt_pattern=None
    if count is not None:
        count=int(count)
        if not 2<=count<=32:
            raise ValueError('Use 2–32 equally spaced bolt holes')
        diameter=dimension(hole_d,hole_unit or unit)
        pitch=dimension(pcd,pcd_unit or unit)
        radius=pitch/2
        # Reject touching or overlapping edges and holes, including the neck.
        clearance=min(radius-diameter/2-rn,ro-radius-diameter/2,
                      (2*radius*math.sin(math.pi/count)-diameter)/2)
        if clearance<=max(1e-6,od*1e-8):
            raise ValueError('Bolt holes must fit entirely within the exposed flange ring without touching or overlapping')
        model['features'].extend([
            {'id':'text-bolt-hole','type':'hole','name':'Bolt circle seed hole','plane':'XY',
             'x':radius,'y':0,'offset':t,'diameter':diameter,'depth':t,'hole_kind':'plain'},
            {'id':'text-bolt-pattern','type':'circular_pattern','name':'Bolt circle',
             'source':'text-bolt-hole','axis':'Z','angle':360,'count':count}])
        expected-=count*math.pi*(diameter/2)**2*t
        bolt_pattern={'count':count,'diameter_mm':diameter,'pitch_circle_diameter_mm':pitch,
                      'start_angle_deg':0,'minimum_ligament_mm':clearance}
        dims.extend([diameter,pitch])
        labels.extend(['Bolt hole diameter','Bolt circle diameter'])
        assumptions.append(f'{count} equally spaced through-holes in flange only; first at positive X; native circular pattern')
    solid=rebuild(model)
    if not solid.isValid() or len(solid.Solids())!=1 or expected<=0 or abs(solid.Volume()-expected)>max(1e-6,expected*1e-7):
        raise ValueError('Flange did not produce the expected single native solid')
    bounds=solid.BoundingBox()
    if any(abs(a-b)>max(1e-6,b*1e-7) for a,b in zip((bounds.xlen,bounds.ylen,bounds.zlen),(od,od,h))):
        raise ValueError('Flange dimensions do not match the requested envelope')
    return {'model':model,'volume_mm3':solid.Volume(),'dimensions_mm':dims,
            'dimension_labels':labels,'bolt_pattern':bolt_pattern,'assumptions':assumptions,
            'method':'deterministic_text_grammar','review_required':True}


def text_plan(prompt):
    """Strict offline grammar: explicit dimensions, no generated code or prompt persistence."""
    import re
    if not isinstance(prompt,str) or len(prompt)>512:
        raise ValueError('Enter a modeling request of at most 512 characters')
    if re.match(r'\s*(?:make\s+|create\s+)?(?:a\s+)?(?:stepped\s+)?flange\b',prompt,re.I):
        return text_flange_plan(prompt)
    number=r'(\d+(?:\.\d+)?|\.\d+)'
    pattern=r'\s*(?:make\s+|create\s+)?(?:a\s+)?(box|plate|cylinder)\s+'+number+r'\s*[x×]\s*'+number+r'(?:\s*[x×]\s*'+number+r')?\s*(inches|inch|in|mm|")?\s*'
    m=re.fullmatch(pattern,prompt,re.IGNORECASE)
    if not m:
        raise ValueError('Use box or plate WIDTH x HEIGHT x THICKNESS, cylinder DIAMETER x HEIGHT, or flange OD x NECK OD x BORE ID x THICKNESS x HEIGHT; optional in or mm')
    kind,a,b,c,unit=m.groups()
    kind=kind.lower()
    if (kind=='cylinder') != (c is None):
        raise ValueError('Cylinder needs diameter and height; box or plate needs three dimensions')
    factor=1 if unit and unit.lower()=='mm' else 25.4
    dims=[positive(float(v)*factor) for v in (a,b,c) if v is not None]
    sketch={'id':'text-s1','type':'sketch','name':'Generated profile','plane':'XY','offset':0,'x':0,'y':0}
    if kind=='cylinder':
        sketch.update(kind='circle',r=dims[0]/2)
        depth=dims[1]
    else:
        sketch.update(kind='rectangle',w=dims[0],h=dims[1])
        depth=dims[2]
    extrusion={'id':'text-e1','type':'extrude','name':'Generated extrusion','sketch':'text-s1','distance':depth,'operation':'join'}
    model={'version':1,'features':[sketch,extrusion]}
    from .kernel import rebuild
    solid=rebuild(model)
    if not solid.isValid() or solid.Volume()<=0:
        raise ValueError('Generated solid is invalid')
    return {'model':model,'volume_mm3':solid.Volume(),'dimensions_mm':dims,'assumptions':['Centered XY profile','Positive Z extrusion','Inches unless mm specified'],'method':'deterministic_text_grammar','review_required':True}

def text_hole_plan(prompt, model):
    """Add a native XY through-hole, requiring explicit global coordinates or bounds center."""
    import copy
    import re
    from fractions import Fraction
    from .kernel import rebuild
    n=r'([+-]?(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|\.\d+))'
    u=r'(inches|inch|in|mm|")?'
    if not isinstance(prompt,str) or len(prompt)>512:
        raise ValueError('Enter a hole request of at most 512 characters')
    m=re.fullmatch(r'\s*add\s+(?:a\s+)?'+n+r'\s*'+u+r'\s+through[- ]hole\s+at\s+(?:the\s+)?(?:center|centre|'+n+r'\s*,\s*'+n+r'\s*'+u+r')\s*',prompt,re.I)
    if not m:
        raise ValueError('Use Add a 3/8 in through-hole at center or Add a 10 mm through-hole at 20, 30 mm')
    if not isinstance(model,dict) or model.get('version')!=1 or not isinstance(model.get('features'),list) or not 1<=len(model['features'])<500:
        raise ValueError('A native solid document is required')
    if any(f.get('type') in ('mesh_body','component','sheet_face','sheet_metal') for f in model['features']):
        raise ValueError('Through-hole prompts currently require an ordinary native solid')
    def mm(s,unit):
        try:
            sign=-1 if s.startswith('-') else 1
            v=sign*sum(float(Fraction(p)) for p in s.lstrip('+-').split())*(1 if unit and unit.lower()=='mm' else 25.4)
        except (ValueError,ZeroDivisionError,OverflowError):
            raise ValueError('Invalid hole dimension')
        if not math.isfinite(v) or abs(v)>1e6:raise ValueError('Hole dimension out of range')
        return v
    d,du,x,y,xyu=m.groups()
    diameter=positive(mm(d,du))
    before=rebuild(model)
    bb=before.BoundingBox()
    x=(bb.xmin+bb.xmax)/2 if x is None else mm(x,xyu or du)
    y=(bb.ymin+bb.ymax)/2 if y is None else mm(y,xyu or du)
    depth=positive(bb.zmax-bb.zmin)
    next_model=copy.deepcopy(model)
    ids={f['id'] for f in next_model['features']}
    i=1
    while 'text-hole-'+str(i) in ids:i+=1
    fid='text-hole-'+str(i)
    next_model['features'].append({'id':fid,'type':'hole','name':'Generated through-hole','plane':'XY','x':x,'y':y,'offset':bb.zmax,'diameter':diameter,'depth':depth,'hole_kind':'plain'})
    after=rebuild(next_model)
    removed=before.Volume()-after.Volume()
    expected=math.pi*(diameter/2)**2*depth
    if not after.isValid() or after.Volume()<=0 or abs(removed-expected)>max(1e-6,expected*1e-6):
        raise ValueError('Hole must remove a full cylinder through the solid; choose a different location or diameter')
    return {'model':next_model,'volume_mm3':after.Volume(),'previous_volume_mm3':before.Volume(),'dimensions_mm':[diameter,depth],
            'assumptions':['Global XY coordinates; drill along negative Z from bounding-box top','Full cylindrical removal verified; depth is fixed at review time'],
            'feature_id':fid,'method':'deterministic_text_hole','review_required':True}

def text_prism_plan(prompt, model):
    """Create an editable boss or through-cut on an ordinary native solid."""
    import copy
    import re
    from fractions import Fraction
    from .kernel import rebuild, profile
    n = r'([+-]?(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|\.\d+))'
    u = r'(inches|inch|in|mm|")?'
    pattern = r'\s*add\s+(?:a\s+)?(boss|rectangular\s+cutout)\s+'+n+r'\s*[x×]\s*'+n+r'\s*'+u+r'\s+at\s+(?:the\s+)?(?:center|centre|'+n+r'\s*,\s*'+n+r'\s*'+u+r')\s*'
    m = re.fullmatch(pattern,prompt,re.I) if isinstance(prompt,str) and len(prompt)<=512 else None
    if not m:
        raise ValueError('Use Add a boss DIAMETER x HEIGHT in at center, or Add a rectangular cutout WIDTH x HEIGHT mm at X, Y mm')
    if not isinstance(model,dict) or model.get('version')!=1 or not isinstance(model.get('features'),list) or not 1<=len(model['features'])<=198:
        raise ValueError('A native solid document with room for two features is required')
    if any(f.get('type') in ('mesh_body','component','sheet_face','sheet_metal') for f in model['features']):
        raise ValueError('This command requires an ordinary native solid')
    def mm(s,unit):
        try:
            sign = -1 if s.startswith('-') else 1
            value = sign*sum(float(Fraction(p)) for p in s.lstrip('+-').split())*(1 if unit and unit.lower()=='mm' else 25.4)
        except (ValueError,ZeroDivisionError,OverflowError):
            raise ValueError('Invalid dimension')
        if not math.isfinite(value) or abs(value)>1e6:
            raise ValueError('Dimension out of range')
        return value
    kind,a,b,unit,x,y,xyunit=m.groups()
    boss=kind.lower()=='boss'
    a,b=positive(mm(a,unit)),positive(mm(b,unit))
    before=rebuild(model)
    if before is None or not before.isValid() or len(before.Solids())!=1:
        raise ValueError('A single valid native solid is required')
    box=before.BoundingBox()
    x=(box.xmin+box.xmax)/2 if x is None else mm(x,xyunit or unit)
    y=(box.ymin+box.ymax)/2 if y is None else mm(y,xyunit or unit)
    thickness=positive(box.zmax-box.zmin)
    ids={f['id'] for f in model['features']}
    i=1
    while f'text-prism-s{i}' in ids or f'text-prism-e{i}' in ids:i+=1
    sid,fid=f'text-prism-s{i}',f'text-prism-e{i}'
    sketch={'id':sid,'type':'sketch','name':'Generated boss profile' if boss else 'Generated cutout profile',
            'plane':'XY','offset':box.zmax,'x':x,'y':y}
    if boss:
        sketch.update(kind='circle',r=a/2)
        distance=b
        area=math.pi*(a/2)**2
        # Check a thin inward witness prism so a tangential or floating boss
        # cannot pass merely because its independent volume is correct.
        witness_depth=min(thickness*.001, .01)
        witness=profile(sketch).extrude(-witness_depth,combine=False).val()
        contact=before.intersect(witness).Volume()
        if abs(contact-area*witness_depth)>max(1e-9,area*witness_depth*1e-5):
            raise ValueError('Boss footprint must lie on a fully supported top surface')
    else:
        sketch.update(kind='rectangle',w=a,h=b)
        distance=-thickness
        area=a*b
    extrude={'id':fid,'type':'extrude','name':'Generated boss' if boss else 'Generated through-cutout',
             'sketch':sid,'distance':distance,'operation':'join' if boss else 'cut'}
    next_model=copy.deepcopy(model)
    next_model['features'].extend([sketch,extrude])
    after=rebuild(next_model)
    expected=area*abs(distance)
    delta=(after.Volume()-before.Volume())*(1 if boss else -1)
    if not after.isValid() or len(after.Solids())!=1 or after.Volume()<=0 or not math.isfinite(delta) or abs(delta-expected)>max(1e-6,expected*1e-6):
        raise ValueError('Feature must produce one valid solid and the full requested volume change')
    return {'model':next_model,'volume_mm3':after.Volume(),'previous_volume_mm3':before.Volume(),
            'dimensions_mm':[a,b],'feature_id':fid,'placement_mm':[x,y,box.zmax],
            'assumptions':['Global XY coordinates; fixed top plane at review time','Full requested volume change and single solid verified'],
            'method':'deterministic_text_boss' if boss else 'deterministic_text_cutout','review_required':True}

def text_edit_plan(prompt, model, feature_id):
    if isinstance(prompt,str) and prompt.lstrip().lower().startswith('add '):
        import re
        if re.match(r'\s*add\s+(?:a\s+)?(?:boss|rectangular\s+cutout)\b',prompt,re.I):
            return text_prism_plan(prompt,model)
        return text_hole_plan(prompt,model)
    """Review a literal dimension edit to an explicitly chosen native feature."""
    import copy
    import re
    from .kernel import rebuild
    from .parameters import resolve
    if not isinstance(prompt, str) or len(prompt)>512:
        raise ValueError('Enter a dimensional edit of at most 512 characters')
    if not isinstance(model, dict) or model.get('version') != 1:
        raise ValueError('Expected a native version 1 document')
    features = model.get('features')
    if not isinstance(features, list) or not 1 <= len(features) <= 500:
        raise ValueError('Select a native feature in an existing document')
    if any(f.get('type') in ('mesh_body','component') for f in features):
        raise ValueError('Mixed and assembly document text edits are not supported yet')
    number = r'(\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|\.\d+)'
    match = re.fullmatch(r'\s*(?:set|change|increase|decrease|make)\s+(?:the\s+)?(?:plate\s+)?(width|height|thickness|distance|diameter|radius|depth|size)\s+(?:to\s+)?'+number+r'\s*(inches|inch|in|mm|")?\s*', prompt, re.I)
    if not match:
        raise ValueError('Use Set thickness to 0.5 in, Set width to 100 mm, or Set diameter to 3/8 in')
    dimension, literal, unit = match.groups()
    dimension = dimension.lower()
    candidates = [f for f in features if f.get('id') == feature_id and not f.get('suppressed')]
    if len(candidates)!=1:
        raise ValueError('Select exactly one active native feature')
    feature = candidates[0]
    fields = {
        ('sketch','rectangle'): {'width':'w','height':'h'},
        ('sketch','circle'): {'radius':'r','diameter':'r'},
        ('extrude',None): {'thickness':'distance','depth':'distance','distance':'distance'},
        ('hole',None): {'diameter':'diameter','depth':'depth'},
        ('chamfer',None): {'size':'size'},
        ('fillet',None): {'radius':'size','size':'size'},
    }
    key = (feature.get('type'), feature.get('kind') if feature.get('type')=='sketch' else None)
    field = fields.get(key, {}).get(dimension)
    if field is None or type(feature.get(field)) not in (int,float):
        raise ValueError('That dimension is not supported on the selected feature')
    if any(row.get('feature') == feature_id and row.get('field') == field and row.get('expression','').strip().removeprefix('=').strip() for row in model.get('parameters',{}).values()):
        raise ValueError('Selected dimension is equation-driven; edit its named equation instead')
    from fractions import Fraction
    try:
        value = sum(float(Fraction(part)) for part in literal.split())
    except (ValueError, ZeroDivisionError, OverflowError):
        raise ValueError('Invalid dimension')
    requested = positive(value * (1 if unit and unit.lower()=='mm' else 25.4))
    stored = requested / 2 if key==('sketch','circle') and dimension=='diameter' else requested
    original, _ = resolve(model)
    before = rebuild(original)
    next_model = copy.deepcopy(model)
    edited = next(f for f in next_model['features'] if f['id']==feature_id)
    edited[field] = stored
    resolved, _ = resolve(next_model)
    after = rebuild(resolved)
    if not after.isValid() or not math.isfinite(after.Volume()) or after.Volume()<=0:
        raise ValueError('Edit does not produce a valid positive-volume solid')
    old_value = feature[field] * (2 if key==('sketch','circle') and dimension=='diameter' else 1)
    return {'model':next_model,'volume_mm3':after.Volume(),'previous_volume_mm3':before.Volume(),
            'dimensions_mm':[requested],'assumptions':['Only the selected native dimension is changed; dependent features are rebuilt'],
            'change':{'feature_id':feature_id,'field':field,'dimension':dimension,'before_mm':old_value,'after_mm':requested},
            'method':'deterministic_text_edit','review_required':True}

def execute(req):
    op=req['operation']
    if op=='mechanical_joint_conversion':
        from .mechanical_joint_conversion import convert
        return convert(req.get('model'),req.get('joint'))
    if op=='mechanical_assembly_motion_preview':
        from .mechanical_motion_preview import motion_preview
        return motion_preview(req.get('model'),req.get('motion'))
    if op=='mechanical_assembly_mate_preview':
        from .mechanical_assembly_preview import inspect
        return inspect(req.get('model'))
    if op=='mechanical_face_datums':
        from .mechanical_face_datums import catalog
        from .kernel import rebuild
        from .parameters import resolve
        return catalog(req.get('document'),rebuild,resolve)
    if op=='text_plan':return text_plan(req.get('prompt'))
    if op=='text_edit_plan':return text_edit_plan(req.get('prompt'),req.get('model'),req.get('feature_id'))
    if op=='status':
        from .triposg_adapter import config
        return {'photo_engine_configured':engine_config() is not None,'photo_engine':'TripoSR','triposg_configured':config() is not None,'triposg_verified':False,'exact_photo_mode':'reference plane only'}
    if op=='sketch_relations':
        from .drafting import constrained_polygon
        from .sketch_validation import validate_polygon
        points=req['points'];constraints=req['constraints'];holes=req.get('holes',[])
        if not isinstance(points,list) or not 3<=len(points)<=100 or not isinstance(constraints,list) or len(constraints)>200 or not isinstance(holes,list) or len(holes)>30:
            raise ValueError('Relations require a closed polygon of 3–100 vertices')
        if any(not isinstance(p,list) or len(p)!=2 or any(not math.isfinite(float(x)) or abs(float(x))>1e6 for x in p) for p in points):
            raise ValueError('Invalid relation coordinates')
        solved,report=constrained_polygon(points,constraints,report=True)
        validate_polygon(solved,holes)
        return {'points':solved,'constraints':constraints,'constraint_report':report}
    raw=decode_source(req['source'])
    if op=='mechanical_turned_profile':
        from .mechanical_turned import reconstruct
        return reconstruct(raw,req)
    if op=='mechanical_native_candidates':
        from .mechanical_candidate_native import reconstruct
        return reconstruct(raw,req)
    if op=='mechanical_component_candidates':
        from .mechanical_segment import inspect
        return inspect(raw,req.get('foreground','auto'),req.get('threshold'),req.get('minimum_area_px',64))
    if op=='mechanical_scale_inference':
        info=image_info(raw)
        from PIL import Image
        with Image.open(io.BytesIO(raw)) as im:
            if im.getexif().get(274,1)!=1:raise ValueError('Use orientation-normalized image coordinates')
        from .engineering_scale import infer
        return infer(req,info['width'],info['height'],sha(raw))
    if op=='mechanical_dimensions':
        image_info(raw)
        from .dimension_ocr import inspect
        return inspect(raw)
    if op=='mechanical_assembly_plan':
        image_info(raw)
        from .mechanical_reconstruct import compile_assembly
        return compile_assembly(req,sha(raw))
    if op=='image_info':return image_info(raw)
    if op=='auto_sketch':
        from .auto_sketch import trace
        return trace(raw,**req['parameters'])
    if op=='pdf_inspect':
        info=pdf_profiles(raw,req.get('page',0))
        if req.get('hole_patterns') is not None:
            from .vector_hole_patterns import proposals
            options=req['hole_patterns']
            if not isinstance(options,dict):raise ValueError('Invalid hole pattern options')
            info['hole_patterns']=proposals(info['profiles'],info['text'],options.get('outer_id'),
                options.get('reference_width_mm'),options.get('drawing_units'),options.get('tolerance_mm',.1),options.get('reference_length_mm'),options.get('reviewed_associations'))
        return info
    if op=='pdf_native_plate':
        from .vector_hole_patterns import proposals,native_plate_plan
        from .mechanical_reconstruct import compile_assembly
        info=pdf_profiles(raw,req.get('page',0))
        p=proposals(info['profiles'],info['text'],req.get('outer_id'),req.get('reference_width_mm'),
                    req.get('drawing_units'),req.get('tolerance_mm',.1),req.get('reference_length_mm'),req.get('reviewed_associations'))
        result=compile_assembly(native_plate_plan(p,req.get('thickness_mm'),req.get('reviewed')),sha(raw))
        result['vector_evidence']={'page':info['page'],'outer_id':req.get('outer_id'),
                                   'scale_check':p['scale_check'],'scale_mm_per_pt':p['scale_mm_per_pt'],
                                   'proposals':p['proposals']}
        return result
    if op=='pdf_model':return blueprint(raw,req.get('page',0),req['outer_id'],req.get('holes',[]),req['reference_width_mm'],req['thickness_mm'])
    if op=='photo_reference':data=photo_reference(raw,req['width_mm'])
    elif op=='photo_mesh' and req.get('engine')=='triposg':
        from .triposg_adapter import run
        data,preparation=run(raw,allow_estimate=req.get('allow_estimate',False),steps=req.get('steps',50),seed=req.get('seed',42),device=req.get('device','auto'),remove_background=req.get('remove_background',True),foreground_ratio=req.get('foreground_ratio',.85))
    elif op=='photo_mesh' and req.get('engine','triposr')=='triposr':data,preparation=photo_mesh(raw,req.get('allow_estimate',False),req.get('resolution',128),req.get('device','auto'),return_preparation=True,remove_background=req.get('remove_background',True),foreground_ratio=req.get('foreground_ratio',.85),density_threshold=req.get('density_threshold',25),geometry_only=req.get('geometry_only',True))
    else:raise ValueError('Unsupported generation operation')
    result={'glb':base64.b64encode(data).decode(),'source_sha256':sha(raw),'artifact_sha256':sha(data),'estimated':op=='photo_mesh','kind':op}
    if op=='photo_mesh':
        result['quality']=reconstruction_quality(data)
        result['input_preparation']=preparation
    return result
