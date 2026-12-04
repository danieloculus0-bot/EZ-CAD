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
