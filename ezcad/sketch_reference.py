"""Associative sketch construction and projected references (mm, local plane coordinates)."""
import math
import cadquery as cq
from .modeling import reference,resolve
from .drafting import constrained_polygon

def point(p):
    if not isinstance(p,(list,tuple)) or len(p)!=2:raise ValueError('Expected sketch XY point')
    a=[float(v) for v in p]
    if any(not math.isfinite(v) or abs(v)>1e6 for v in a):raise ValueError('Invalid sketch point')
    return a

def plane(s):
    return cq.Workplane(s.get('plane','XY')).workplane(offset=float(s.get('offset',0))).plane

def entities(s):
    kind=s.get('kind')
    if kind=='rectangle':
        x,y,w,h=map(float,(s['x'],s['y'],s['w'],s['h']))
        p=[[x-w/2,y-h/2],[x+w/2,y-h/2],[x+w/2,y+h/2],[x-w/2,y+h/2]]
    elif kind=='polygon' and not s.get('curve_loops'):
        p=s['points']
    elif kind=='circle':
        x,y,r=map(float,(s['x'],s['y'],s['r']))
        return [{'kind':'circle','points':[[x+r*math.cos(i*math.tau/72),y+r*math.sin(i*math.tau/72)] for i in range(73)],'anchors':[[x,y],[x+r,y],[x,y+r],[x-r,y],[x,y-r]]}]
    else:return []
    return [{'kind':'line','points':[point(a),point(b)],'anchors':[point(a),point(b)]} for a,b in zip(p,p[1:]+p[:1])]

def project_points(points,source,target):
    return [[float(v.x),float(v.y)] for p in points for v in [target.toLocalCoords(source.toWorldCoords(tuple(p)))]]

def projected(ref,sketches,shape,target):
    if ref.get('source')=='sketch':
        s=sketches.get(ref.get('id'))
        if s is None:raise ValueError('Projected source sketch is missing or suppressed')
        es=entities(s);i=ref.get('entity')
        if s.get('kind')!=ref.get('profile_kind') or len(es)!=ref.get('entity_count') or type(i) is not int or not 0<=i<len(es):
            raise ValueError('Projected source sketch topology changed; reselect')
        e=es[i]
        return {**e,'points':project_points(e['points'],plane(s),target),'anchors':project_points(e['anchors'],plane(s),target)}
    if ref.get('source')=='solid':
        if shape is None:raise ValueError('Projected solid source is missing')
        edge=resolve(shape.Edges(),ref['edge_ref'])
        pts,_=edge.sample(2 if edge.geomType()=='LINE' else 72)
        xy=[[float(q.x),float(q.y)] for p in pts for q in [target.toLocalCoords(p)]]
        anchors=[xy[0],xy[-1]]
        if edge.geomType()=='CIRCLE':
            q=target.toLocalCoords(edge.arcCenter());anchors=[[q.x,q.y]]+anchors
        return {'kind':edge.geomType().lower(),'points':xy,'anchors':anchors}
    if ref.get('source')=='origin':return {'kind':'point','points':[[0,0]],'anchors':[[0,0]]}
    raise ValueError('Unsupported projection source')

def prepare(s,sketches,shape):
    """Re-resolve references against geometry that precedes the sketch."""
    s=dict(s)
    link=s.get('profile_source')
    if link:
        source=sketches.get(link.get('id'))
        if (source is None or source.get('kind')!=link.get('kind') or
            source.get('plane','XY')!=s.get('plane','XY') or
            source.get('kind') not in ('rectangle','circle','polygon','ellipse','slot')):
            raise ValueError('Projected profile source changed or is not parallel; reselect')
        if s.get('center_reference') or s.get('constraints'):
            raise ValueError('Detach projected profile before adding independent constraints')
        s['kind']=source['kind']
        for k in ('x','y','w','h','r','rotation','points','holes','curve_loops'):
            if k in source:s[k]=source[k]
            else:s.pop(k,None)
    construction=s.get('construction',[])
    refs=s.get('projected',[])
    if not isinstance(construction,list) or len(construction)>100 or not isinstance(refs,list) or len(refs)>100:
        raise ValueError('Maximum 100 construction lines and projected references')
    guides=[]
    for line in construction:
        a,b=point(line['a']),point(line['b'])
        if math.dist(a,b)<1e-7:raise ValueError('Construction line has zero length')
        guides.append({'kind':'line','points':[a,b],'anchors':[a,b]})
    projections=[projected(r,sketches,shape,plane(s)) for r in refs]
    def anchor(binding):
        group={'projected':projections,'construction':guides}.get(binding.get('source'))
        i,j=binding.get('ref'),binding.get('anchor')
        if group is None or type(i) is not int or type(j) is not int or not 0<=i<len(group) or not 0<=j<len(group[i]['anchors']):
            raise ValueError('Sketch anchor reference is missing')
        return point(group[i]['anchors'][j])
    if s.get('center_reference'):
        if s.get('kind') not in ('circle','rectangle','ellipse','slot'):raise ValueError('Center reference requires a centered profile')
        s['x'],s['y']=anchor(s['center_reference'])
    constraints=[]
    for c in s.get('constraints',[]):
        if c.get('type')=='reference_point':
            x,y=anchor(c)
            constraints.append({'type':'fixed','i':c['i'],'x':x,'y':y})
        else:constraints.append(c)
    if s.get('kind')=='polygon':
        s['points']=constrained_polygon(s['points'],constraints)
        s['constraints']=[] # resolved transient copy; original document retains links
    elif constraints:raise ValueError('Line constraints require a polygon profile')
    return s,{'construction':guides,'projected':projections}

def catalog(model,draft):
    from .kernel import rebuild
    from .parameters import resolve_document
    model,_=resolve_document(model)
    features=model.get('features',[])
    if any(f.get('type') in ('component','mesh_body','sheet_face') and not f.get('suppressed') for f in features):
        raise ValueError('Project Geometry currently supports native part sketches and B-rep edges')
    i=next((i for i,f in enumerate(features) if f['id']==draft['id']),len(features))
    sketches={}
    shape=rebuild({**model,'parameters':{},'features':features[:i]},sketch_results=sketches)
    target=plane(draft)
    refs=[{'source':'origin'}]
    for sid,s in sketches.items():
        es=entities(s)
        for j in range(len(es)):
            refs.append({'source':'sketch','id':sid,'profile_kind':s['kind'],'entity_count':len(es),'entity':j})
    if shape is not None:
        for e in shape.Edges()[:200]:
            refs.append({'source':'solid','edge_ref':reference(e)})
    if len(refs)>500:raise ValueError('Projection catalog exceeds 500 references')
    candidates=[]
    for ref in refs:
        try:
            entity=projected(ref,sketches,shape,target)
            if entity['kind']!='point' and max(math.dist(entity['points'][0],p) for p in entity['points'])<1e-7:continue
            candidates.append({'ref':ref,**entity})
        except ValueError:continue
    resolved,display=prepare(draft,sketches,shape)
    profiles=[{'id':sid,'kind':s['kind'],'name':s.get('name',sid)} for sid,s in sketches.items() if s.get('kind') in ('rectangle','circle','polygon','ellipse','slot') and s.get('plane','XY')==draft.get('plane','XY')]
    return {'candidates':candidates,'profiles':profiles,**display,'resolved':resolved}
