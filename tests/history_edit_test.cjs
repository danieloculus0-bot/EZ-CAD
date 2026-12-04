const fs=require('node:fs'); const vm=require('node:vm');
const html=fs.readFileSync('ezcad/index.html','utf8');
const code=html.split('<script id="history-edit-script">')[1].split('(function(){')[0];
const edit=vm.runInNewContext(code+'\nhistoryEdit');
function historyTests(edit) {
  const original={version:1,units:"in",parameters:{w:{feature:"s",field:"w",expression:"later"},later:{feature:"e",field:"distance",expression:"1 in"}},features:[{id:"s",type:"sketch"},{id:"s2",type:"sketch"},{id:"e",type:"extrude",sketch:"s"},{id:"h",type:"hole",suppressed:true},{id:"p",type:"linear_pattern",source:"e"}]};
  const snapshot=JSON.stringify(original);let count=0;
  function check(v){if(!v)throw Error("history assertion "+count);count++}
  function fails(fn,fragment){let message="";try{fn()}catch(e){message=e.message}check(message.includes(fragment))}
  const roll=edit(original,"rollback","e");check(roll.features.map(f=>!!f.suppressed).join(",")==="false,false,true,true,true");check(JSON.stringify(roll.parameters)===JSON.stringify(original.parameters));
  const move=edit(original,"move","e",-1);check(move.features[1].id==="e");fails(()=>edit(move,"move","e",-1),"earlier active");
  const repaired=edit(original,"repair","e",{field:"sketch",index:null,target:"s2"});check(repaired.features[2].sketch==="s2");fails(()=>edit(original,"repair","e",{field:"sketch",index:null,target:"h"}),"correct type");
  fails(()=>edit(original,"move","s",-1),"end of history");fails(()=>edit(original,"repair","p",{field:"source",index:null,target:"s"}),"correct type");
  const loft={features:[{id:"a",type:"sketch"},{id:"b",type:"sketch"},{id:"c",type:"sketch"},{id:"l",type:"loft",sections:["a","b"]}]};check(edit(loft,"repair","l",{field:"sections",index:1,target:"c"}).features[3].sections.join(",")==="a,c");
  fails(()=>edit({features:[{id:"m",type:"mesh_body"}]},"rollback","m"),"native solid");check(JSON.stringify(original)===snapshot);
  return count;
}
console.log(historyTests(edit)+' history assertions passed');

function extraTests(edit) {
  let count=0;const check=v=>{if(!v)throw Error("extra assertion "+count);count++};
  function fails(fn,msg){let e="";try{fn()}catch(x){e=x.message}check(e.includes(msg))}
  const doc={features:[{id:"s",type:"sketch"},{id:"e",type:"extrude",sketch:"s",sections:["unused"]},{id:"s2",type:"sketch"},{id:"c",type:"chamfer",sketch:"s2",sections:["ignored"]}]};
  const before=JSON.stringify(doc);
  check(edit(doc,"move","c",-1).features[2].id==="c");
  const inserted=edit(doc,"insert","c",{id:"new",type:"extrude",sketch:"s2",distance:2,sections:["not-a-real-dependency"]});
  check(inserted.features.map(f=>f.id).join(",")==="s,e,s2,new,c");
  check(inserted.features[3].distance===2);
  fails(()=>edit(doc,"insert","e",{id:"new",type:"extrude",sketch:"s2"}),"earlier active");
  fails(()=>edit(doc,"insert","c",{id:"s",type:"sketch"}),"new feature ID");
  fails(()=>edit(doc,"insert","c",{id:"new",type:"fillet"}),"profile-based");
  check(edit(doc,"insert","s",{id:"a",type:"sketch"}).features[0].id==="a");
  check(JSON.stringify(doc)===before);
  return count;
}
console.log(extraTests(edit)+' insertion and typed dependency assertions passed');

function markerTests(position){
  let count=0;function check(v){if(!v)throw Error("marker assertion "+count);count++}
  function fails(fn,m){let error="";try{fn()}catch(e){error=e.message}check(error.includes(m))}
  const model={features:[{id:"a",type:"sketch"},{id:"b",type:"extrude"},{id:"c",type:"hole",suppressed:true}]};const original=JSON.stringify(model);
  check(position(model,"a")===0);check(position(model,"c")===2);check(JSON.stringify(model)===original);
  fails(()=>position(model,"missing"),"Unknown");fails(()=>position({features:[{id:"a"},{id:"a"}]},"a"),"ambiguous");fails(()=>position({features:[{id:"a",type:"mesh_body"}]},"a"),"native solid");
  return count;
}
const position=vm.runInNewContext(code+'\nmarkerPosition');
console.log(markerTests(position)+' marker assertions passed');

function curveTests(map, sample, select){
  let count=0;const check=v=>{if(!v)throw Error("region assertion "+count);count++};
  const circle={circle:[1,2,3]},arc={start:[-10,0],segments:[{arc:[[0,10],[10,0]]},{line:[-10,0]}]};
  check(map(circle,x=>x*25.4).circle[2]===3*25.4);
  const a=sample(arc);check(a.length>20);check(a.some(p=>p[1]>9.99));check(a.every(p=>p[1]>=-1e-7));check(a[0][0]===-10&&a.at(-1)[0]===-10);
  const c=sample(circle);check(c.length===96);check(c.every(p=>Math.abs(Math.hypot(p[0]-1,p[1]-2)-3)<1e-9));
  check(select([{id:"left"},{id:"right"}],["right"])[0]==="right");
  let err=false;try{select([{id:"left"}],["right"])}catch(e){err=true}check(err);
  return count;
}
const regionCode=html.split('<script id="closed-regions-script">')[1].split('(function(){')[0];
const curveFns=vm.runInNewContext(regionCode+'\n[mapRegionLoop,sampledRegionLoop,regionSelection]');
console.log(curveTests(...curveFns)+' region selection and curve preview assertions passed');

function gestureTests(arc,snap){
  let n=0;function check(v){if(!v)throw Error("gesture assertion "+n);n++}
  const x=arc([0,0],[10,10],[1,0]);check(Math.abs(x.radius-10)<1e-9);check(Math.abs(x.entity.arc[1][0]-Math.sqrt(50))<1e-9);check(Math.abs(x.tangent[0])<1e-9&&Math.abs(x.tangent[1]-1)<1e-9);
  const y=arc([0,0],[10,-10],[1,0]);check(y.entity.arc[1][1]<0&&y.tangent[1]<-.99);
  const z=arc([0,0],[-10,10],[1,0]);check(z.entity.arc[1][0]>0&&z.entity.arc[1][1]>10);
  let bad=false;try{arc([0,0],[10,0],[1,0])}catch(e){bad=true}check(bad);
  check(snap([9.9,10.1],[[[0,0],[10,10]]],.3,null,false).join(",")==="10,10");
  check(snap([5,.1],[],.3,[0,0],true).join(",")==="5,0");
  check(snap([5,.1],[],.3,[0,0],false).join(",")==="5,0.1");
  return n;
}
const gestureCode=html.split('<script id="multi-entity-script">')[1].split('(function(){')[0];
console.log(gestureTests(...vm.runInNewContext(gestureCode+'\n[tangentSegment,sketchSnap]'))+' tangent gesture assertions passed');

function modifyTests(modify,dimension,hits){
  let n=0;const check=x=>{if(!x)throw Error("modify assertion "+n);n++};
  const lines=[[[0,0],[10,0]],[[3,-2],[3,2]],[[7,-2],[7,2]]],original=JSON.stringify(lines);
  let a=modify(lines,0,[5,0],"trim");check(a.length===4);check(a[0][1][0]===3&&a[1][0][0]===7);
  a=modify(lines,0,[1,0],"trim");check(a[0][0][0]===3);check(JSON.stringify(lines)===original);
  const extended=modify([[[0,0],[5,0]],[[9,-1],[9,1]],[[8,-2],[8,2]]],0,[5,0],"extend");check(extended[0][1][0]===8);
  const circle=modify([[[0,0],[2,0]],{circle:[5,0,1]}],0,[2,0],"extend");check(circle[0][1][0]===4);
  const arc={arc:[[4,-1],[5,0],[4,1]]};check(hits([[0,0],[2,0]],[arc],-1)[0]===2.5);
  const chain=[[[0,0],[4,0]],[[4,0],[4,3]]],d=dimension(chain,0,"length",6);check(d[0][1][0]===6&&d[1][0][0]===6);
  check(dimension([{circle:[1,2,3]}],0,"radius",8)[0].circle[2]===8);
  let rejected=false;try{dimension([chain[0],{arc:[[4,0],[5,1],[4,2]]}],0,"length",6)}catch{rejected=true}check(rejected);
  rejected=false;try{modify(lines,0,[3,0],"trim")}catch{rejected=true}check(rejected);
  return n;
}
console.log(modifyTests(...vm.runInNewContext(gestureCode+'\n[modifySketchLine,exactSketchEntity,lineBoundaryHits]'))+' trim, extend and dimensional edit assertions passed');

function inferenceTests(infer){
 let n=0;const check=v=>{if(!v)throw Error("inference assertion "+n);n++};
 const e=[[[0,0],[10,0]],{arc:[[10,0],[17.0710678119,2.9289321881],[20,10]]},[[20,10],[0,10]],[[0,10],[0,0]]];
 const a=infer(e,1,0);check(a.some(c=>c.type==="tangent"&&c.a===0&&c.b===1));check(!a.some(c=>c.type==="coincident"&&c.a===0&&c.b===1));
 check(a.some(c=>c.type==="horizontal"&&c.a===2));check(a.some(c=>c.type==="vertical"&&c.a===3));check(a.some(c=>c.type==="coincident"&&c.a===0&&c.b===3&&c.point_b==="end"));check(!a.some(c=>c.type==="fixed"));
 check(infer([[[0,0],[5,.001]]],0).length===0);
 const rect=[[[0,0],[5,0]],[[5,0],[5,3]],[[5,3],[0,3]],[[0,3],[0,0]]];const b=infer(rect,0);check(b.filter(c=>c.type==="horizontal").length===2);check(b.filter(c=>c.type==="vertical").length===2);check(b.filter(c=>c.type==="coincident").length===4);
 check(infer(e,1,null).some(c=>c.type==="coincident"&&c.a===0&&c.b===1));
 return n;
}
console.log(inferenceTests(vm.runInNewContext(gestureCode+'\ninferEntityRelations'))+' automatic constraint inference assertions passed');

function dimensionTests(label){let n=0;const check=v=>{if(!v)throw Error("label assertion "+n);n++};check(label({type:"length",value:25.4},25.4,"in")==="1 in");check(label({type:"radius",value:12.7},25.4,"in")==="R 0.5 in");check(label({type:"parallel"},1,"mm")==="∥");check(label({type:"tangent"},1,"mm")==="T");return n}
console.log(dimensionTests(vm.runInNewContext(gestureCode+'\ndimensionLabel'))+' dimension annotation assertions passed');

function placementTests(place){let n=0;const check=v=>{if(!v)throw Error("placement assertion "+n);n++};const a=place([30,30],35,16,200,100,[]);check(a.x===42);const b=place([30,30],35,16,200,100,[a]);check(b.y+16<a.y||b.x+35<a.x||b.x>a.x+35||b.y>a.y+16);const c=place([199,99],35,16,200,100,[]);check(c.x+35<=200&&c.y+16<=100);check(place([0,0],200,16,100,100,[])===null);return n}
console.log(placementTests(vm.runInNewContext(gestureCode+'\nplaceSketchLabel'))+' dimension placement assertions passed');

function sketchModifyTests(corner,mirror,offset){
 let n=0;const check=v=>{if(!v)throw Error("sketch modify assertion "+n);n++},eq=(a,b)=>Math.abs(a-b)<1e-8,lines=[[[0,0],[10,0]],[[10,0],[10,10]],[[10,10],[0,10]]],original=JSON.stringify(lines);
 const f=corner(lines,0,1,"fillet",2),arc=f[3].arc;check(eq(f[0][1][0],8)&&eq(f[1][0][1],2));check(eq(Math.hypot(arc[1][0]-8,arc[1][1]-2),2));check(eq(arc[0][1],0)&&eq(arc[2][0],10));check(JSON.stringify(lines)===original);
 const c=corner(lines,0,1,"chamfer",3);check(eq(c[3][0][0],7)&&eq(c[3][1][1],3));
 let bad=false;try{corner(lines,0,1,"fillet",11)}catch{bad=true}check(bad);bad=false;try{corner(lines,0,2,"chamfer",1)}catch{bad=true}check(bad);
 check(mirror({circle:[3,4,2]},[[0,0],[0,1]]).circle.join(",")==="-3,4,2");check(mirror({arc:[[0,0],[1,1],[2,0]]},[[0,0],[1,0]]).arc[1][1]===-1);
 check(offset([[0,0],[10,0]],2)[0][1]===2);check(offset({circle:[0,0,5]},2,-1).circle[2]===3);check(eq(offset({arc:[[5,0],[0,5],[-5,0]]},2).arc[1][1],7));bad=false;try{offset({circle:[0,0,5]},5,-1)}catch{bad=true}check(bad);return n;
}
console.log(sketchModifyTests(...vm.runInNewContext(gestureCode+'\n[cornerSketchEntities,reflectSketchEntity,offsetSketchEntity]'))+' sketch corner, mirror and offset assertions passed');

function mirrorGroupTests(mirror){
 let n=0;const check=v=>{if(!v)throw Error("mirror group assertion "+n);n++};
 const e=[[[2,0],[4,0]],{circle:[3,2,1]},{arc:[[2,0],[3,1],[4,0]]}],original=JSON.stringify(e);
 const g=mirror(e,[0,1,2],[[1,0],[1,5]]);
 check(g.length===3);check(g[0][0][0]===0&&g[0][1][0]===-2);check(g[1].circle.join(",")==="-1,2,1");check(g[2].arc[1][0]===-1);check(JSON.stringify(e)===original);
 let fail=false;try{mirror(e,[0,0],[[0,0],[1,0]])}catch{fail=true}check(fail);
 return n;
}
console.log(mirrorGroupTests(vm.runInNewContext(gestureCode+'\nmirrorSketchGroup'))+' group mirror assertions passed');

function patternTests(pattern){
 let n=0;const check=v=>{if(!v)throw Error("pattern assertion "+n);n++},e=[{circle:[1,0,0.2]},[[1,0],[2,0]],{arc:[[1,0],[2,1],[3,0]]}],original=JSON.stringify(e);
 const rect=pattern(e,[0,1,2],{type:"rectangular",nx:2,ny:2,dx:4,dy:5});
 check(rect.length===9);check(rect[0].circle.join(",")==="5,0,0.2");check(rect[4][0].join(",")==="1,5");check(rect[8].arc[2].join(",")==="7,5");
 const ring=pattern(e,[0],{type:"circular",count:4,center:[0,0],angle:360});
 check(ring.length===3);check(ring[0].circle.join(",")==="0,1,0.2");check(ring[1].circle.join(",")==="-1,0,0.2");check(ring[2].circle.join(",")==="0,-1,0.2");
 const part=pattern(e,[1],{type:"circular",count:3,center:[0,0],angle:90});
 check(part[1][1].join(",")==="0,2");check(JSON.stringify(e)===original);
 for(const opts of [{type:"rectangular",nx:2,ny:1,dx:0,dy:0},{type:"rectangular",nx:100,ny:2,dx:2,dy:2},{type:"circular",count:1,center:[0,0],angle:360}]){
 let failed=false;try{pattern(e,[0],opts)}catch{failed=true}check(failed);
 }return n;
}
console.log(patternTests(vm.runInNewContext(gestureCode+'\npatternSketchGroup'))+' sketch pattern assertions passed');

function splinePreviewTests(sample){let n=0;const check=v=>{if(!v)throw Error("spline assertion "+n);n++},p=[[0,0],[10,0],[10,10],[0,10]],s=sample(p,24);check(s.length===97);check(s[0]===s.at(-1));check(s.every(q=>q.every(v=>v>=0&&v<=10)));check(Math.abs(s[0][0]-25/3)<1e-9);check(sample(p.slice(0,3)).length===3);return n}
const splineCode=html.split('<script id="spline-profile-script">')[1].split('(function(){')[0];
console.log(splinePreviewTests(vm.runInNewContext(splineCode+'\nsamplePeriodicSpline'))+' periodic spline preview assertions passed');

function persistentPatternTests(expand){
  let n=0;const check=v=>{if(!v)throw Error("persistent pattern assertion "+n);n++};
  const e=[{circle:[1,0,.2]}],p=[{indices:[0],options:{type:"rectangular",nx:3,ny:1,dx:5,dy:0}}];
  const a=expand(e,p);check(a.length===3);check(a[2].circle[0]===11);
  const b=expand([{circle:[2,0,.5]}],p);check(b[2].circle.join(",")==="12,0,0.5");
  const q=JSON.parse(JSON.stringify(p));q[0].options.dx=7;check(expand(e,q)[2].circle[0]===15);check(expand(e,p)[2].circle[0]===11);
  q[0].indices=[1];let bad=false;try{expand(e,q)}catch{bad=true}check(bad);
  return n;
}
console.log(persistentPatternTests(vm.runInNewContext(gestureCode+'\nexpandSketchPatterns'))+' persistent pattern assertions passed');

function curveExtensionTests(map,sample){
 let n=0;const check=v=>{if(!v)throw Error("curve extension assertion "+n);n++};
 const e=map({ellipse:[1,2,3,4,90]},x=>x*25.4);
 check(e.ellipse[4]===90);check(e.ellipse[2]===3*25.4);
 const pts=sample({ellipse:[0,0,5,2,90]});
 check(Math.abs(pts[0][0])<1e-10&&Math.abs(pts[0][1]-5)<1e-10);
 const b=map({start:[0,0],segments:[{bezier:[[0,2],[4,2],[4,0]]},{line:[0,0]}]},x=>x);
 const q=sample(b);check(q[24][1]===1.5);check(q[24][0]===2);check(q.at(-1).join(",")==="0,0");
 return n;
}
console.log(curveExtensionTests(...vm.runInNewContext(regionCode+'\n[mapRegionLoop,sampledRegionLoop]'))+' mixed curve and ellipse assertions passed');

function mixedEditorTests(append,closed,handles,move){
 let n=0;const check=v=>{if(!v)throw Error("mixed editor assertion "+n);n++};
 const original={start:[0,0],segments:[]};
 const a=append(original,"bezier",[[0,2],[4,2],[4,0]]);
 check(original.segments.length===0);check(!closed(a));
 const b=append(a,"line",[[0,0]]);check(closed(b));check(handles(b).length===4);
 const c=move(b,handles(b)[0],[1,0]);check(closed(c));check(c.segments[1].line.join(",")==="1,0");check(b.start.join(",")==="0,0");
 const d=move(c,handles(c)[1],[0,3]);check(d.segments[0].bezier[0][1]===3);check(closed(d));
 let bad=false;try{append(original,"arc",[[1,0],[2,0]])}catch{bad=true}check(bad);
 bad=false;try{append(original,"bezier",[[0,0],[1,1],[2,0]])}catch{bad=true}check(bad);
 return n;
}
const mixedCode=html.split('<script id="mixed-curve-editor-script">')[1].split('(function(){')[0];
console.log(mixedEditorTests(...vm.runInNewContext(mixedCode+'\n[mixedAppend,mixedClosed,mixedHandles,moveMixedHandle]'))+' mixed curve editor assertions passed');

function integratedHistoryTests(edit,position){
  let n=0;const check=v=>{if(!v)throw Error("integrated history assertion "+n);n++};
  const reject=(fn,fragment)=>{let m="";try{fn()}catch(e){m=e.message}check(m.includes(fragment))};
  const doc={features:[{id:"p",type:"datum_point"},{id:"q",type:"datum_point"},{id:"a",type:"datum_axis",start_ref:"p",end_ref:"q"},{id:"d",type:"datum_plane",axis_ref:"a"},{id:"s",type:"sketch",datum_ref:"d"},{id:"e",type:"extrude",sketch:"s"},{id:"f",type:"sketch",face_source:"e"},{id:"b",type:"emboss",sketch:"f"}]};
  reject(()=>edit(doc,"move","a",-1),"earlier active");
  reject(()=>edit(doc,"move","d",-1),"earlier active");
  reject(()=>edit(doc,"move","f",-1),"earlier active");
  reject(()=>edit(doc,"move","b",-1),"earlier active");
  reject(()=>position({features:[{id:"s",type:"surface_patch"}]},"s"),"native solid");
  check(edit(doc,"repair","a",{field:"start_ref",index:null,target:"q"}).features[2].start_ref==="q");
  return n;
}
console.log(integratedHistoryTests(edit,position)+" integrated construction history assertions passed");
