/* Local browser-only mesh preview. Not an exact B-rep kernel. */
(()=>{
const tau=2*Math.PI,N=96,fail=m=>{throw Error(m)},num=x=>{const n=Number(x);if(!Number.isFinite(n)||Math.abs(n)>1e6)fail('Invalid dimension');return n},pos=x=>{const n=num(x);if(n<=0)fail('Dimension must be positive');return n};
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]),cross=(a,b)=>a[0]*b[1]-a[1]*b[0],sub=(a,b)=>[a[0]-b[0],a[1]-b[1]],area=p=>p.reduce((s,a,i)=>s+cross(a,p[(i+1)%p.length]),0)/2,perimeter=p=>p.reduce((s,a,i)=>s+dist(a,p[(i+1)%p.length]),0);
const ring=(x,y,r)=>Array.from({length:N},(_,i)=>[x+r*Math.cos(tau*i/N),y+r*Math.sin(tau*i/N)]);
function profile(s){
 let p,x=num(s.x??0),y=num(s.y??0),w,h;
 if(s.kind==='rectangle'){w=pos(s.w)/2;h=pos(s.h)/2;p=[[-w,-h],[w,-h],[w,h],[-w,h]]}
 else if(s.kind==='circle')return ring(x,y,pos(s.r));
 else if(s.kind==='ellipse'){w=pos(s.w)/2;h=pos(s.h)/2;p=Array.from({length:N},(_,i)=>[w*Math.cos(tau*i/N),h*Math.sin(tau*i/N)])}
 else if(s.kind==='slot'){w=pos(s.w)/2;h=pos(s.h)/2;if(w<=h)fail('Slot length must exceed width');p=Array.from({length:N},(_,i)=>{let t=tau*i/N;return [Math.sign(Math.cos(t))*(w-h)+h*Math.cos(t),h*Math.sin(t)]})}
 else if(s.kind==='polygon'){if(s.holes?.length||s.curve_loops?.some(Boolean))fail('Fitted profiles and nested loops require desktop EZ-CAD');p=s.points.map(v=>v.map(num));x=y=0}
 else fail('Profile requires desktop EZ-CAD');
 if(p.length<3||p.length>500)fail('Closed sketch requires 3–500 vertices');
 const t=num(s.rotation??0)*Math.PI/180;p=p.map(([a,b])=>[x+a*Math.cos(t)-b*Math.sin(t),y+a*Math.sin(t)+b*Math.cos(t)]);
 if(area(p)<0)p.reverse();if(area(p)<1e-8)fail('Invalid closed profile');
 for(let i=0;i<p.length;i++)for(let j=0;j<p.length;j++)if(cross(sub(p[(i+1)%p.length],p[i]),sub(p[j],p[i]))<-1e-7)fail('Browser preview supports convex outlines only');
 if(p.some((v,i)=>dist(v,p[(i+1)%p.length])<1e-8))fail('Duplicate vertices');return p;
}
function prism(p,s,d,hole){
 const z=num(s.offset??0),lo=Math.min(z,z+d),hi=Math.max(z,z+d),depth=hi-lo;
 if(depth<1e-8)fail('Extrusion distance cannot be zero');let q=null;
 if(hole){const x=num(hole.x??0),y=num(hole.y??0),r=pos(hole.r),center=[x,y];
  for(let i=0;i<p.length;i++){const a=p[i],b=p[(i+1)%p.length];if(cross(sub(b,a),sub(center,a))/dist(a,b)<=r+1e-7)fail('Through bore must lie inside the outer profile')}
  const angles=[...p.map(v=>(Math.atan2(v[1]-y,v[0]-x)+tau)%tau),...Array.from({length:N},(_,i)=>i*tau/N)].sort((a,b)=>a-b).filter((a,i,v)=>i===0||a-v[i-1]>1e-8);
  const boundary=p;
  p=angles.map(t=>{const u=[Math.cos(t),Math.sin(t)];let best=Infinity;for(let i=0;i<boundary.length;i++){const a=boundary[i],b=boundary[(i+1)%boundary.length],v=sub(b,a),den=cross(u,v);if(Math.abs(den)<1e-12)continue;const f=cross(sub(a,center),v)/den,g=cross(sub(a,center),u)/den;if(f>0&&g>=-1e-8&&g<=1+1e-8)best=Math.min(best,f)}if(!Number.isFinite(best))fail('Bore meshing failed');return [x+best*u[0],y+best*u[1]]});
  q=angles.map(t=>[x+r*Math.cos(t),y+r*Math.sin(t)]);
 }
 const n=p.length,vertices=[],triangles=[],edges=[];
 const world=([x,y],z)=>s.plane==='XZ'?[x,-z,y]:s.plane==='YZ'?[z,x,y]:[x,y,z];
 for(const loop of q?[p,q]:[p])for(const zz of [lo,hi])for(const v of loop)vertices.push(world(v,zz));
 function side(base,rev=false){for(let i=0;i<n;i++){let j=(i+1)%n;const t=[[base+i,base+j,base+n+j],[base+i,base+n+j,base+n+i]];triangles.push(...t.map(a=>rev?a.reverse():a))}for(const off of [base,base+n])edges.push([...Array.from({length:n},(_,i)=>vertices[off+i]),vertices[off]])}
 side(0);if(q){side(2*n,true);for(let i=0;i<n;i++){let j=(i+1)%n;triangles.push([n+i,n+j,3*n+j],[n+i,3*n+j,3*n+i],[i,2*n+j,j],[i,2*n+i,2*n+j])}}
 else for(let i=1;i<n-1;i++)triangles.push([0,i+1,i],[n,n+i,n+i+1]);
 const cap=area(p)-(q?area(q):0),ranges=[0,1,2].map(k=>[Math.min(...vertices.map(v=>v[k])),Math.max(...vertices.map(v=>v[k]))]);
 return {vertices,triangles,edges,edge_refs:[],face_meshes:[],properties:{volume:cap*depth,area:2*cap+(perimeter(p)+(q?perimeter(q):0))*depth,solids:1,bounds:ranges.map(([a,b])=>b-a),center:ranges.map(([a,b])=>(a+b)/2)}};
}
function build(model){if(model.version!==1||!Array.isArray(model.features)||model.features.length>200)fail('Invalid native document');const sketches=new Map();let base=null,hole=null;for(const f of model.features){if(f.suppressed)continue;if(f.type==='sketch'){profile(f);sketches.set(f.id,f);continue}if(f.type!=='extrude')fail('This feature requires desktop EZ-CAD');const s=sketches.get(f.sketch);if(!s)fail('Missing sketch');const d=num(f.distance);if(f.operation==='cut'){if(!base||hole||s.kind!=='circle'||(s.plane||'XY')!==(base.s.plane||'XY')||Math.abs(num(s.offset??0)-num(base.s.offset??0))>1e-7||Math.abs(d-base.d)>1e-7)fail('Browser preview supports one circular through cut with matching plane and depth');hole=s}else{if(base)fail('Multiple solid features require desktop EZ-CAD');base={s,d,p:profile(s)}}}return base?prism(base.p,base.s,base.d,hole):{vertices:[],triangles:[],edges:[],properties:null}}
function stl(m){if(!m.properties)fail('No solid to export');return 'solid ezcad\n'+m.triangles.map(t=>{const [a,b,c]=t.map(i=>m.vertices[i]);const u=b.map((v,i)=>v-a[i]),v=c.map((v,i)=>v-a[i]),n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]],l=Math.hypot(...n)||1;return 'facet normal '+n.map(x=>x/l).join(' ')+'\n outer loop\n'+[a,b,c].map(x=>'vertex '+x.join(' ')).join('\n')+'\n endloop\nendfacet'}).join('\n')+'\nendsolid ezcad\n'}
globalThis.EZCADPreview={build,stl};
if(typeof window!=='undefined'){const original=window.fetch.bind(window);window.fetch=async(input,init)=>{if(typeof input!=='string'||!input.startsWith('/api/'))return original(input,init);try{const d=JSON.parse(init.body);if(input==='/api/rebuild')return new Response(JSON.stringify(build(d.model)),{headers:{'Content-Type':'application/json'}});if(input==='/api/export'&&d.format==='STL')return new Response(stl(build(d.model)),{headers:{'Content-Type':'application/octet-stream'}});fail('Use desktop EZ-CAD for this operation')}catch(e){return new Response(JSON.stringify({error:e.message}),{status:400,headers:{'Content-Type':'application/json'}})}}}
})();
