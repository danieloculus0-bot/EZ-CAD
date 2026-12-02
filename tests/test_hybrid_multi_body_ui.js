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
})().catch(e=>{console.error(e);process.exitCode=1});
