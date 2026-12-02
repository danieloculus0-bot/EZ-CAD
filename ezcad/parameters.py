"""Dimension parameters. Values are canonical mm, degrees, or dimensionless."""
import ast
import copy
import math
import re

FIELDS={
    'sketch':{'x':'mm','y':'mm','w':'mm','h':'mm','r':'mm','offset':'mm','rotation':'deg'},
    'extrude':{'distance':'mm','distance2':'mm'},
    'revolve':{'angle':'deg'},
    'fillet':{'size':'mm'},'chamfer':{'size':'mm','size2':'mm','chamfer_angle':'deg'},
    'shell':{'size':'mm'},'hole':{'x':'mm','y':'mm','offset':'mm','diameter':'mm','depth':'mm','head_diameter':'mm','head_depth':'mm','major_diameter':'mm','pitch':'mm','included_angle':'deg'},
    'linear_pattern':{'spacing':'mm','count':'ul'},'circular_pattern':{'angle':'deg','count':'ul'},
    'component_pattern':{'spacing':'mm','spacing2':'mm','count':'ul','count2':'ul','angle':'deg'},
}
UNITS={'mm':(1,(1,0)),'cm':(10,(1,0)),'in':(25.4,(1,0)),'ft':(304.8,(1,0)),'deg':(1,(0,1)),'rad':(180/math.pi,(0,1)),'ul':(1,(0,0))}
NAME=re.compile(r'^[A-Za-z_][A-Za-z_0-9]{0,63}$')
LITERAL=re.compile(r'(?<![\w.])((?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(mm|cm|in|ft|deg|rad|ul)\b')

def dimension_kind(unit):
    if unit not in UNITS:raise ValueError('Unsupported parameter unit')
    return UNITS[unit][1]

def evaluate_expression(expression,unit,lookup):
    if not isinstance(expression,str) or len(expression)>256:raise ValueError('Invalid parameter equation')
    expression=expression.strip().lstrip('=').strip().replace('^','**')
    if not expression:raise ValueError('Empty parameter equation')
    # Explicit unit literals become a restricted internal call, never eval().
    expression=LITERAL.sub(lambda m:'Q('+m[1]+',"'+m[2]+'")',expression)
    tree=ast.parse(expression,mode='eval')
    if sum(1 for _ in ast.walk(tree))>100:raise ValueError('Equation too complex')
    target=dimension_kind(unit)
    def calc(n):
        if isinstance(n,ast.Constant) and type(n.value) in (int,float):return float(n.value),(0,0)
        if isinstance(n,ast.Name):
            if n.id=='pi':return math.pi,(0,0)
            return lookup(n.id)
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.UAdd,ast.USub)):
            v,d=calc(n.operand);return (-v if isinstance(n.op,ast.USub) else v),d
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='Q' and len(n.args)==2 and not n.keywords:
            v,d=calc(n.args[0]);u=n.args[1]
            if d!=(0,0) or not isinstance(u,ast.Constant) or u.value not in UNITS:raise ValueError('Invalid unit literal')
            scale,dim=UNITS[u.value];return v*scale,dim
        if isinstance(n,ast.BinOp):
            a,x=calc(n.left);b,y=calc(n.right)
            if isinstance(n.op,(ast.Add,ast.Sub)):
                # Interpret bare additive numbers in the parameter's declared unit.
                if x==(0,0) and y==target and target!=(0,0):a*=UNITS[unit][0];x=y
                if y==(0,0) and x==target and target!=(0,0):b*=UNITS[unit][0];y=x
                if x!=y:raise ValueError('Incompatible units in addition')
                return (a+b if isinstance(n.op,ast.Add) else a-b),x
            if isinstance(n.op,ast.Mult):return a*b,tuple(i+j for i,j in zip(x,y))
            if isinstance(n.op,ast.Div):return a/b,tuple(i-j for i,j in zip(x,y))
            if isinstance(n.op,ast.Pow):
                if y!=(0,0) or abs(b)>10 or (x!=(0,0) and b!=int(b)):raise ValueError('Invalid exponent')
                return a**b,tuple(i*b for i in x)
        raise ValueError('Unsupported equation syntax')
    v,d=calc(tree.body)
    if d==(0,0) and target!=(0,0):v*=UNITS[unit][0];d=target
    if d!=target or not isinstance(v,(int,float)) or not math.isfinite(v) or abs(v)>1e6:raise ValueError('Equation result has invalid units or magnitude')
    return float(v),target

def resolve_document(model):
    params=model.get('parameters',{})
    if not params:return model,{}
    if not isinstance(params,dict) or len(params)>1000:raise ValueError('Invalid parameter table')
    out=copy.deepcopy(model);values={};visiting=set();features={f['id']:f for f in out.get('features',[])}
    def get(name):
        if name in values:return values[name]
        if name in visiting:raise ValueError('Circular parameter dependency: '+name)
        if name not in params:raise ValueError('Unknown parameter: '+name)
        p=params[name];visiting.add(name)
        try:
            if not NAME.fullmatch(name) or name in ('pi','Q'):raise ValueError('Invalid parameter name')
            val=evaluate_expression(p['equation'],p['unit'],get)
            values[name]=val;return val
        finally:visiting.remove(name)
    targets=set()
    for name,p in params.items():
        v,d=get(name)
        if 'feature' not in p:continue
        f=features.get(p['feature']);key=p.get('field')
        if f is None:raise ValueError('Parameter target missing: '+name)
        expected=FIELDS.get(f['type'],{}).get(key)
        if expected is None or dimension_kind(expected)!=d:raise ValueError('Invalid parameter target or units: '+name)
        target=(p['feature'],key)
        if target in targets:raise ValueError('Multiple parameters drive the same dimension')
        targets.add(target)
        if key=='count' or key=='count2':
            if int(v)!=v:raise ValueError('Pattern count must be integer')
            v=int(v)
        f[key]=v
    return out,{k:v[0] for k,v in values.items()}
