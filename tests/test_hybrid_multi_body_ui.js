const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const js=fs.readFileSync(require('node:path').join(__dirname,'../ezcad/workshop.js'),'utf8');
const start=js.indexOf('function activeMeshBody()');
const end=js.indexOf('function importMeshPanel()',start);
assert.ok(start>=0&&end>start);
const a={id:'a',type:'mesh_body'}, b={id:'b',type:'mesh_body'}, messages=[];
const context={model:{features:[a,b]},selected:'b',draft:null,mode:'model',uid:()=> 'c',
    renderForm(){},draw(){},status(message,error){messages.push({message,error})}};
vm.createContext(context);vm.runInContext(js.slice(start,end),context);
(async()=>{
    assert.equal(context.activeMeshBody().id,'b');
    context.selected=null;
    assert.equal(context.activeMeshBody(),null);
    b.suppressed=true;
    assert.equal(context.activeMeshBody().id,'a');
    b.suppressed=false;
    await context.insertMeshData('AA==','stl','Third body');
    assert.equal(context.draft.id,'c');
    assert.equal(context.draft.mesh_operation,'separate');
    assert.equal(context.model.features.length,2);
    assert.equal(messages.some(m=>m.error),false);
    console.log('7 multi-body selection/insertion assertions passed');

 // Execute the real Save and Open handlers, not a parallel JSON helper.
 const html=fs.readFileSync(require('node:path').join(__dirname,'../ezcad/index.html'),'utf8');
 const save=html.match(/function save\(\)\{[^\n]*?\}async function output/);
 const open=html.match(/\$\('file'\)\.onchange=async\(\)=>\{[^\n]*?\};\$\('export'\)/);
 assert.ok(save&&open,'Native Save and Open handlers must exist');
 assert.ok(html.includes('<script src="/hybrid-region.js"></script>'));
 assert.ok(html.includes('function directEquations('));
 assert.ok(html.includes('function parsePath('));
 const fixture={version:1,units:'in',features:[
   {id:'m',type:'mesh_body',format:'stl',source:'AA==',mesh_operation:'intersection',native_target:'e1',mesh_edits:[{type:'translate_region',indices:[1,2,3],delta:[0,0,1]}]},
   {id:'s1',type:'sketch',w:8,h:8},{id:'e1',type:'extrude',sketch:'s1',distance:10},
   {id:'s2',type:'sketch',w:6,h:6},{id:'e2',type:'extrude',sketch:'s2',distance:4}]};
 let saved, filename, committed;
 const file={files:[],value:'picked'}, docname={};
 const c2={model:fixture,Blob,download(b,n){saved=b;filename=n},status(){},
    documentName:'Untitled',requestId:0,confirm:()=>true,$:id=>id==='file'?file:docname,
    async commit(next,id,record,replacementName){committed=next;assert.equal(record,false);docname.textContent=replacementName;return true}};
 vm.createContext(c2);
 vm.runInContext(save[0].replace('async function output',''),c2);
 vm.runInContext(open[0].replace(/;\$\('export'\)$/,''),c2);
 assert.equal(saved,undefined,'Loading handlers must not persist a document');
 c2.save();
 assert.equal(filename,'part.ezcad');
 const json=await saved.text();
 file.files=[{name:filename,text:async()=>json}];
 await file.onchange();
 assert.deepEqual(JSON.parse(JSON.stringify(committed)),fixture);
 assert.equal(docname.textContent,filename);
 assert.equal(file.value,'');
 committed.features[4].distance=7;
 assert.equal(committed.features[0].source,fixture.features[0].source);
 assert.equal(fixture.features[4].distance,4);
 console.log('Native Save/Open mixed-body handler and integration asset assertions passed');

})().catch(e=>{console.error(e);process.exitCode=1});
