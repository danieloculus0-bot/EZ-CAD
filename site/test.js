require('./demo-engine.js');
const d={version:1,features:[{id:'s',type:'sketch',kind:'rectangle',w:80,h:50,plane:'XY'},{id:'e',type:'extrude',sketch:'s',distance:12}]};
const a=EZCADPreview.build(d);if(a.properties.volume!==48000)throw Error('Prism volume');
d.features.push({id:'b',type:'sketch',kind:'circle',r:10,x:0,y:0,plane:'XY'},{id:'c',type:'extrude',sketch:'b',distance:12,operation:'cut'});
const b=EZCADPreview.build(d);if(Math.abs(b.properties.volume-(48000-1200*Math.PI))>5)throw Error('Through-bore volume');
if(!EZCADPreview.stl(b).includes('endsolid'))throw Error('STL export');
const edges=new Map();for(const t of b.triangles)for(let i=0;i<3;i++){const k=[t[i],t[(i+1)%3]].sort((x,y)=>x-y).join(':');edges.set(k,(edges.get(k)||0)+1)}if([...edges.values()].some(n=>n!==2))throw Error('Nonmanifold mesh');
console.log('Browser prism, bore, manifold and STL checks passed');
