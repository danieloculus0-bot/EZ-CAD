"""Constraint solving for closed polylines and printable drawing sheets."""
import math
from xml.etree import ElementTree as ET
import numpy as np
from scipy.optimize import least_squares
from cadquery import exporters

def constrained_polygon(points, constraints):
    if not constraints: return points
    p=np.asarray(points,dtype=float); n=len(p)
    if n<3 or n>100 or len(constraints)>200 or p.shape!=(n,2) or not np.isfinite(p).all(): raise ValueError('Invalid constrained polygon')
    def index(i):
        if not isinstance(i,int) or not 0<=i<n: raise ValueError('Constraint index out of bounds')
        return i
    def residual(v):
        q=v.reshape(n,2); out=[]
        for c in constraints:
            t=c['type']; i=index(c['i']); a=q[i]; e=q[(i+1)%n]-a
            if t=='fixed': out.extend(a-np.asarray([float(c['x']),float(c['y'])]))
            elif t=='horizontal': out.append(e[1])
            elif t=='vertical': out.append(e[0])
            elif t=='length':
                d=float(c['value'])
                if not math.isfinite(d) or d<=0: raise ValueError('Length must be positive')
                out.append(np.linalg.norm(e)-d)
            elif t in ('parallel','perpendicular','equal'):
                j=index(c['j']); g=q[(j+1)%n]-q[j]
                if t=='equal': out.append(np.linalg.norm(e)-np.linalg.norm(g))
                else:
                    norm=max(1e-9,np.linalg.norm(e)*np.linalg.norm(g))
                    out.append((e[0]*g[1]-e[1]*g[0] if t=='parallel' else np.dot(e,g))/norm)
            else: raise ValueError('Unsupported constraint')
        return np.asarray(out)
    fit=least_squares(residual,p.ravel(),max_nfev=300,ftol=1e-12,xtol=1e-12,gtol=1e-12)
    if not fit.success or np.max(np.abs(residual(fit.x)),initial=0)>1e-6: raise ValueError('Conflicting or unsolved sketch constraints')
    q=fit.x.reshape(n,2)
    if min(np.linalg.norm(q[(i+1)%n]-q[i]) for i in range(n))<1e-6: raise ValueError('Constraint collapsed a segment')
    return q.tolist()

def drawing_sheet(shape):
    """A3 landscape SVG with overall bbox dimensions in mm."""
    ns='http://www.w3.org/2000/svg'; ET.register_namespace('',ns)
    root=ET.Element('{'+ns+'}svg',width='420mm',height='297mm',viewBox='0 0 420 297')
    def el(tag,**attrs): return ET.SubElement(root,'{'+ns+'}'+tag,{k.replace('_','-'):str(v) for k,v in attrs.items()})
    def text(x,y,s,size=4):
        e=el('text',x=x,y=y,font_size=size,font_family='Arial',fill='#17212a'); e.text=s
    el('rect',x=0,y=0,width=420,height=297,fill='white');el('rect',x=8,y=8,width=404,height=281,fill='none',stroke='#26323a',stroke_width=.5)
    bb=shape.BoundingBox(); dims=(bb.xlen,bb.ylen,bb.zlen)
    scale=min(125/max(dims[0],dims[1],1e-6),85/max(dims[1],dims[2],1e-6))
    for name,direction,x,y,w,h in [('TOP',(0,0,1),15,15,dims[0],dims[1]),('FRONT',(0,-1,0),15,140,dims[0],dims[2]),('RIGHT',(1,0,0),220,140,dims[1],dims[2]),('ISO',(1,-1,1),220,15,max(dims)*1.5,max(dims)*1.5)]:
        sc=scale if name!='ISO' else min(scale,120/max(w,h,1e-6))
        vw=max(w*sc,2)+8; vh=max(h*sc,2)+8
        svg=ET.fromstring(exporters.getSVG(shape,{'width':vw,'height':vh,'marginLeft':4,'marginTop':4,'showAxes':False,'showHidden':False,'projectionDir':direction,'strokeWidth':.3}))
        svg.set('x',str(x+5));svg.set('y',str(y+8));root.append(svg);text(x,y+5,name,4)
        if name!='ISO': text(x,y+vh+13,f'{w:.2f} × {h:.2f} mm overall',3.5)
    el('rect',x=215,y=251,width=197,height=38,fill='none',stroke='#26323a',stroke_width=.5)
    text(220,260,'EZ-CAD  |  PART DRAWING',6);text(220,269,'A3  |  mm  |  Reference projection',4)
    text(220,277,'Overall dimensions: '+ ' × '.join(f'{v:.2f}' for v in dims),4);text(220,284,'Regenerate after model edits  |  1 / 1',3.5)
    return ET.tostring(root,encoding='unicode')
