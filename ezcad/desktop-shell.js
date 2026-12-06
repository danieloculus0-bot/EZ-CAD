/* Desktop shell: explicit document saves; per-tab state lives only in memory. */
(() => {
'use strict';
const style=document.createElement('style');
style.textContent=[
    '.ez-menu-bar{display:flex;gap:2px;align-items:center;position:relative;z-index:120}',
    '.ez-menu{position:relative}.ez-menu>button{background:transparent;border-color:transparent;padding:5px 9px}',
    '.ez-menu-pop{position:absolute;top:100%;left:0;min-width:230px;max-width:360px;padding:5px;background:#20272c;border:1px solid #46535a;border-radius:5px;box-shadow:0 10px 25px #0008;z-index:121}',
    '.ez-menu-pop[hidden]{display:none}.ez-menu-pop button{display:flex;justify-content:space-between;gap:12px;width:100%;text-align:left;background:transparent;border-color:transparent;padding:7px 9px}',
    '.ez-menu-pop button span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.ez-menu-pop kbd{font:11px Segoe UI,sans-serif;color:var(--muted);white-space:nowrap}',
    '.ez-menu-pop hr{border:0;border-top:1px solid var(--border);margin:4px 3px}',
    '.ez-quickbar{display:flex;align-items:center;gap:4px;flex:none;padding:4px 12px;border-bottom:1px solid var(--border);background:#171c20}',
    '.ez-quickbar button{height:29px;display:inline-flex;align-items:center;gap:5px;padding:4px 8px;background:transparent;border-color:transparent;white-space:nowrap}',
    '.ez-quickbar svg{width:16px;height:16px;stroke:currentColor;stroke-width:1.6;fill:none;stroke-linecap:round;stroke-linejoin:round;color:var(--accent)}',
    '.ez-tabbar{display:flex;gap:3px;align-items:center;flex:none;overflow-x:auto;padding:3px 10px 0;background:#111619;border-bottom:1px solid var(--border)}',
    '.ez-doc-tab{display:flex;align-items:center;min-width:115px;max-width:240px;background:#20272c;border:1px solid var(--border);border-bottom:0;border-radius:5px 5px 0 0}',
    '.ez-doc-tab[data-active=true]{background:#293729;border-color:#567145}',
    '.ez-doc-tab button{background:transparent;border:0;padding:7px;min-width:0;border-radius:0}.ez-doc-tab .ez-tab-name{flex:1;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}',
    '.ez-doc-tab[data-active=true] .ez-tab-name{color:var(--accent)}.ez-doc-tab .ez-tab-close{flex:none;color:var(--muted)}',
    '#ez_doc_dirty{color:#f3bf73;font-weight:700;white-space:nowrap}#ez_tab_new{background:transparent;border:0;padding:5px 10px}'
].join('\n');
document.head.append(style);
const header=document.querySelector('header'), bar=document.createElement('nav');
bar.className='ez-menu-bar';bar.setAttribute('aria-label','Application menu');
header.insertBefore(bar,header.querySelector('.spacer'));
const quick=document.createElement('nav');quick.className='ez-quickbar';quick.setAttribute('aria-label','Quick access toolbar');
const tabs=document.createElement('div');tabs.className='ez-tabbar';tabs.id='ez_document_tabs';tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','Open CAD documents');
header.after(quick,tabs);
const dirtyMark=document.createElement('span');dirtyMark.id='ez_doc_dirty';dirtyMark.hidden=true;dirtyMark.textContent='Modified';
$('docname').after(dirtyMark);
const icons={
 new:'M5 2h9l5 5v15H5z M14 2v6h5 M8 14h8 M12 10v8',
 open:'M2 7h8l2 2h10l-3 11H2z M2 7V4h8l3 3h7v2',
 save:'M4 3h14l3 3v15H3V3z M7 3v7h10V3 M7 21v-7h10v7',
 undo:'M9 5L3 11l6 6 M3 11h12a5 5 0 0 1 0 10',
 redo:'M15 5l6 6-6 6 M21 11H9a5 5 0 0 0 0 10',
 fit:'M3 9V3h6 M15 3h6v6 M21 15v6h-6 M9 21H3v-6'
};
function decorate(button,key,label,shortcut){
    button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+icons[key]+'"/></svg><span>'+label+'</span>';
    button.title=label+(shortcut?' ('+shortcut+')':'');button.setAttribute('aria-label',label);
}
for(const [id,label,key] of [['new','New','Ctrl+N'],['open','Open','Ctrl+O'],['save','Save','Ctrl+S']]){
    const b=$(id);decorate(b,id,label,key);quick.append(b);
}
for(const [id,label,key] of [['undo','Undo','Ctrl+Z'],['redo','Redo','Ctrl+Y'],['fit','Fit','']]){
    const b=document.createElement('button');b.id='qa_'+id;decorate(b,id,label,key);quick.append(b);
}
const spacer=document.createElement('div');spacer.className='spacer';quick.append(spacer);
const sessionNote=document.createElement('span');sessionNote.className='tag';sessionNote.textContent='EXPLICIT SAVE';quick.append(sessionNote);
const empty=()=>({version:1,units:'in',features:[]});
const fingerprint=m=>JSON.stringify(m);
const newDocumentId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
const validDocumentId=id=>typeof id==='string'&&/^[a-f0-9]{32}$/.test(id);
// Explicit native document kinds coexist with legacy, untyped .ezcad files.
const nativeKind=name=>/\.ezasm$/i.test(name)?'assembly':/\.ezpt$/i.test(name)?'part':null;
$('file').accept='.ezcad,.json,.EZpt,.EZasm';
$('component_file').accept='.ezcad,.json,.EZpt,.EZasm';
const documents=[{id:uid(),name:documentName,saved:fingerprint(model),model:null}];
let active=documents[0], pending=0, changing=false, menuOpen=null;
const recent=[]; // Only explicitly opened or saved documents, never autosaved drafts.
// Drawing sessions bind to this tab, not its filename or current selection.
window.ezDrawingSourceState=()=>({id:active.id,ready:!changing&&!pending&&!draft});
window.ezDrawingModelChoices=()=>documents.filter(doc=>{const m=doc===active?model:doc.model;return m?.features?.some(f=>!f.suppressed&&f.type!=='sketch')}).map(doc=>({id:doc.id,name:doc===active?documentName:doc.name}));
window.ezDrawingActivateModel=id=>{if(blocked())return false;const doc=documents.find(d=>d.id===id);if(!doc)return false;if(doc!==active){snapshot();install(doc)}return true};
function dirty(doc=active){
    return fingerprint(doc===active?model:doc.model)!==doc.saved;
}
function blocked(){
    if(changing||pending){status('Finish the current regeneration first',true);return true}
    if(draft){status('Apply or cancel the active CAD command first',true);return true}
    if(window.EZWorkspace?.active){status('Close the active workbench first',true);return true}
    return false;
}
function snapshot(){
    if(typeof closeMotion==='function')closeMotion();
    active.name=documentName;active.model=model;active.mesh=mesh;active.selected=selected;
    active.history=history;active.future=future;active.view=copy(view);
}
function install(doc){
    requestId++;
    if(typeof closeMotion==='function')closeMotion();
    selectionInput=null;imageAlignment=null;
    active=doc;
    // A fresh object identity invalidates any outstanding async panel receipts.
    model=copy(doc.model);mesh=doc.mesh;selected=doc.selected;
    history=doc.history;future=doc.future;view=copy(doc.view);
    documentName=doc.name;draft=null;points=[];cursor=null;drag=null;keyMode=null;mode='model';
    $('docname').textContent=documentName;
    renderTree();renderForm();showMesh(mesh);status('Geometry regenerated');refresh();
}
function switchTo(doc){
    if(doc===active||blocked())return;
    snapshot();install(doc);
    // Reconcile the live open definitions when returning to an assembly.
    if(model.document_kind==='assembly')refreshOpenSources();
}
function pristine(){
    return !dirty()&&!model.features.length&&documentName==='Untitled part'&&!history.length&&!future.length;
}
function remember(name,blob){
    const i=recent.findIndex(r=>r.name===name);if(i>=0)recent.splice(i,1);
    recent.unshift({name,blob});if(recent.length>8)recent.pop();
}
async function openTab(next,name,source=null){
    if(blocked())return false;
    if(!next||next.version!==1||!Array.isArray(next.features)||!['in','mm',undefined].includes(next.units)){
        status('Invalid native CAD document',true);return false;
    }
    const fileKind=nativeKind(name);
    if(fileKind&&next.document_kind&&fileKind!==next.document_kind){status('Filename does not match the native document type',true);return false}
    if(fileKind&&!next.document_kind)next={...next,document_kind:fileKind};
    if(next.document_kind&&!next.document_id)next={...next,document_id:newDocumentId()};
    const reuse=pristine();
    if(!reuse&&documents.length>=12){status('Close a document before opening another (12 tab limit)',true);return false}
    changing=true;refresh();
    try{
        // Validate and regenerate before replacing anything in the workspace.
        const old=active; snapshot();
        const ok=await commit(next,null,false,name);
        if(!ok)return false;
        history=[];future=[];documentName=name;$('docname').textContent=name;
        const doc={id:uid(),name,saved:fingerprint(model),model:null};
        if(reuse)documents.splice(documents.indexOf(old),1,doc);else documents.push(doc);
        active=doc;
        if(source)remember(name,source);
        return true;
    }finally{changing=false;refresh()}
}
function newTab(){return openTab(empty(),'Untitled part')}
function newNativeTab(kind){return openTab({...empty(),document_kind:kind,document_id:newDocumentId()},'Untitled '+kind)}
function openFile(){if(!blocked()){$('file').accept='.ezcad,.json,.EZpt,.EZasm,.EZdrw';$('file').click()}}
async function readFile(file,name=file.name){
    if(blocked())return;
    changing=true;status('Opening document…');refresh();
    let next;
    try{next=JSON.parse(await file.text())}catch(e){status(e.message,true);return}
    finally{changing=false;refresh()}
    if(next?.kind==='native-drawing'||/\.ezdrw$/i.test(name)){
        if(typeof window.ezOpenNativeDrawing!=='function'){status('Drawing editor unavailable',true);return;}
        await window.ezOpenNativeDrawing(next,name);return;
    }
    if(await openTab(next,name,file)&&model.document_kind==='assembly')await refreshOpenSources();
}
window.ezDrawingLocateSource=async matches=>{
    if(blocked())return 'blocked';
    const original=active,originalModel=model, tabs=documents.slice();
    const hits=[];
    for(const doc of tabs)if(await matches(doc===active?model:doc.model))hits.push(doc);
    if(active!==original||model!==originalModel||tabs.length!==documents.length||tabs.some((d,i)=>documents[i]!==d)||blocked())return 'blocked';
    if(hits.length!==1)return hits.length?'ambiguous':'missing';
    if(hits[0]!==active){snapshot();install(hits[0]);}
    return 'found';
};
window.ezDrawingOpenSource=async (next,name,file)=>{
    if(blocked())return false;
    return await openTab(next,name,file);
};
function closeTab(doc){
    if(blocked())return;
    if(dirty(doc)&&!confirm('Close '+(doc===active?documentName:doc.name)+' without saving its changes?'))return;
    if(window.ezDrawingBeforeSourceClose?.(doc.id)===false)return;
    if(doc!==active){documents.splice(documents.indexOf(doc),1);refresh();return}
    if(documents.length===1){
        // Keep the last tab intact if an empty document cannot be generated.
        changing=true;refresh();
        commit(empty(),null,false,'Untitled part').then(ok=>{
            if(ok){history=[];future=[];active.name=documentName;active.saved=fingerprint(model);active.model=null}
        }).finally(()=>{changing=false;refresh()});
        return;
    }
    const index=documents.indexOf(doc);documents.splice(index,1);
    install(documents[Math.min(index,documents.length-1)]);
}
function nativeName(name){
    const clean=String(name).trim().replace(/\.(ezcad|json|ezpt|ezasm)$/i,'');
    if(!clean||/[<>:"/\\|?*\x00-\x1f]/.test(clean)||clean.endsWith('.')||clean.length>180)throw Error('Enter a valid document filename');
    if (/^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)/i.test(clean)||clean.endsWith(' '))throw Error('Choose a Windows-compatible document filename');
    return clean+(model.document_kind==='assembly'?'.EZasm':model.document_kind==='part'?'.EZpt':'.ezcad');
}
function saveDocument(as=false){
    if(blocked())return false;
    try{
        let name=nativeName(documentName==='Untitled part'?'part':documentName==='Untitled assembly'?'assembly':documentName);
        if(as){
            const value=prompt('Save native CAD document as',name);
            if(value===null)return false;name=nativeName(value);
        }
        const blob=new Blob([JSON.stringify(model,null,2)],{type:'application/json'});
        download(blob,name);
        // Browser download has been explicitly requested, not a verified disk overwrite.
        documentName=name;active.name=name;active.saved=fingerprint(model);
        $('docname').textContent=name;remember(name,blob);
        status('Native document download requested');refresh();return true;
    }catch(e){status(e.message,true);return false}
}
const coreCommit=commit;
commit=async function(...args){
    pending++;refresh();
    try{return await coreCommit(...args)}
    finally{pending--;refresh()}
};
// Source identity survives renames and repeated placements. The embedded
// native definition is an explicitly labelled last-known cache for offline use.
function sourceTabs(id){
    if(!validDocumentId(id))return [];
    return documents.filter(d=>(d===active?model:d.model)?.document_id===id);
}
function currentSource(tab){return tab===active?model:tab.model}
function linkedOccurrences(doc=model){return doc.features.filter(f=>f.type==='component'&&f.source_link)}
function sourceIdentity(doc){return doc?.version===1&&Array.isArray(doc.features)&&validDocumentId(doc.document_id)&&['part','assembly'].includes(doc.document_kind)}
// Resolve every open definition through all cached levels, including closed
// intermediate assemblies. Work on a copy; never mutate source tabs.
function resolveSourceTree(doc,overrides=new Map(),useTabs=true){
    let count=0;
    function visit(input,ancestors,depth){
        if(depth>12)throw Error('Nested assembly depth exceeds 12');
        if(input.document_id&&ancestors.has(input.document_id))throw Error('Circular assembly reference');
        const chain=new Set(ancestors);if(input.document_id)chain.add(input.document_id);
        const next=copy(input);
        for(const f of next.features){
            if(f.type!=='component')continue;
            if(++count>500)throw Error('Expanded assembly exceeds 500 occurrences');
            if(!f.document||!Array.isArray(f.document.features))throw Error('Missing component definition');
            if(f.source_link){
                const id=f.source_link.document_id;
                const tabs=useTabs?sourceTabs(id):[];
                if(!overrides.has(id)&&tabs.length>1)throw Error('Close duplicate source tabs before refreshing '+f.source_link.filename);
                const t=tabs[0],replacement=overrides.get(id)||(t?{source:currentSource(t),name:t.name}:null);
                if(replacement){
                    if(!sourceIdentity(replacement.source)||replacement.source.document_id!==id||replacement.source.document_kind!==f.document.document_kind)throw Error('Wrong linked source document identity or type');
                    f.document=replacement.source;f.source_link={document_id:id,filename:replacement.name};
                }
            }
            f.document=visit(f.document,chain,depth+1);
        }
        return next;
    }
    return visit(doc,new Set(),0);
}
function occurrenceAt(doc,path){
    let f;
    for(const id of path){f=doc.features.find(x=>x.id===id&&x.type==='component');if(!f)return null;doc=f.document}
    return f;
}
async function refreshOpenSources(){
    if(blocked()||model.document_kind!=='assembly')return;
    try{
        const next=resolveSourceTree(model);
        if(fingerprint(next)!==fingerprint(model))await commit(next,selected);
    }catch(e){status(e.message,true)}
}
const relinkInput=document.createElement('input');
relinkInput.type='file';relinkInput.id='assembly_relink_file';relinkInput.accept='.EZpt,.EZasm,.ezcad,.json';relinkInput.hidden=true;document.body.append(relinkInput);
let relinkRequest=null;
function requestRelink(id){
    if(blocked())return;
    const path=Array.isArray(id)?id:[id];
    relinkRequest={base:model,path};relinkInput.click();
}
relinkInput.onchange=async()=>{
    const request=relinkRequest,file=relinkInput.files[0];relinkRequest=null;relinkInput.value='';
    if(!request||!file)return;
    try{
        const source=JSON.parse(await file.text());
        if(model!==request.base||blocked())return;
        const f=occurrenceAt(model,request.path);
        if(!f?.source_link||!sourceIdentity(source)||source.document_id!==f.source_link.document_id||source.document_kind!==f.document.document_kind)throw Error('Wrong source document identity; select the original linked document or its revised copy');
        const open=sourceTabs(source.document_id);
        if(open.length>1||open.length===1&&fingerprint(currentSource(open[0]))!==fingerprint(source))throw Error('Close the different open revision of this part before relinking');
        const next=resolveSourceTree(model,new Map([[source.document_id,{source,name:file.name}]]));
        if(fingerprint(next)!==fingerprint(model))await commit(next,request.path[0]);
        else status('Linked source matches cached definition');
    }catch(e){status(e.message,true)}
};
const originalInsert=$('component_file').onchange;
$('component_file').onchange=async()=>{
    if(model.document_kind!=='assembly')return originalInsert();
    const file=$('component_file').files[0],base=model;
    $('component_file').value='';
    if(!file||blocked())return;
    try{
        let source=JSON.parse(await file.text());
        if(model!==base||blocked())return;
        if(source.version!==1||!Array.isArray(source.features))throw Error('Select a native Part or Assembly');
        const linked=sourceIdentity(source);
        if((source.document_kind==='assembly'||source.features.some(f=>f.type==='component'))&&(!linked||source.document_kind!=='assembly'))throw Error('Nested assemblies require a saved native Assembly with persistent identity');
        let sourceName=file.name;
        if(linked){
            const tabs=sourceTabs(source.document_id);
            if(tabs.length>1)throw Error('Close duplicate source tabs before placing this part');
            if(tabs.length===1){source=currentSource(tabs[0]);sourceName=tabs[0].name;}
            const previous=model.features.find(f=>f.source_link?.document_id===source.document_id);
            if(previous&&fingerprint(previous.document)!==fingerprint(source))throw Error('Refresh the existing linked occurrences before placing a revised source');
        }
        if(!linked&&!confirm('This legacy part has no persistent identity. Insert an embedded copy instead?'))return;
        if(linked)source=resolveSourceTree(source);
        const existing=model.features.find(f=>f.source_link?.document_id===source.document_id&&linked);
        if(existing&&fingerprint(existing.document)!==fingerprint(source))throw Error('Refresh linked occurrences before placing this updated definition');
        // Validate proposed hierarchy before displaying an insertion draft.
        const trial=copy(model);trial.features.push({id:'pending-occurrence',type:'component',document:source,...(linked?{source_link:{document_id:source.document_id,filename:sourceName}}:{})});
        resolveSourceTree(trial,new Map(),false);
        const first=!model.features.some(f=>f.type==='component');
        const occurrence={id:uid(),type:'component',name:file.name,document:source,tx:0,ty:0,tz:0,rx:0,ry:0,rz:0,grounded:first};
        if(linked)occurrence.source_link={document_id:source.document_id,filename:sourceName};
        draft=occurrence;mode='model';renderForm();draw();
    }catch(e){status(e.message,true)}
};
async function toggleGround(id){
    if(blocked())return;
    const next=copy(model),f=next.features.find(x=>x.id===id);
    if(!f||f.type!=='component')return;
    if(f.parent||(f.joint?.kind||'fixed')!=='fixed'){status('Only root rigid components can be grounded',true);return}
    if(next.assembly_mates?.length||next.closed_loop||next.hardware_mates?.length||next.mechanical_relationships?.placements?.length){
        status('Edit the existing directed assembly constraints before changing grounding',true);return
    }
    f.grounded=!f.grounded;
    const simultaneous=next.mechanical_relationships?.simultaneous;
    if(simultaneous){
        simultaneous.grounded=next.features.filter(x=>x.type==='component'&&!x.suppressed&&x.grounded).map(x=>x.id);
        if(!simultaneous.grounded.length){status('Ground another component before releasing the last anchor of this constraint network',true);return}
    }
    await commit(next,id);
}
// Called by the existing model-browser context menu, retaining its mouse and
// keyboard behaviour. No second context menu or competing tree renderer.
function componentPatternPanel(seed,record=null){
    if(blocked())return;
    const base=model,host=$('form'),id=record?.id||uid();
    host.innerHTML='<section id="cp_panel"><h3>Component Pattern</h3><label>Type<select id="cp_kind"><option value="rectangular">Rectangular</option><option value="circular">Circular</option><option value="hole">Follow hole pattern</option></select></label><div id="cp_fields"></div><p id="cp_result" role="status"></p><div class="actions"><button id="cp_apply" class="primary">Apply pattern</button><button id="cp_cancel">Cancel</button></div></section>';
    const panel=$('cp_panel'),active=()=>model===base&&$('cp_panel')===panel;
    const report=t=>{if(active())$('cp_result').textContent=t};
    $('cp_kind').value=record?.kind||'rectangular';
    function fields(){
        const root=$('cp_fields');root.replaceChildren();
        function field(id,label,value,choices=null){
            const l=document.createElement('label');l.textContent=label;
            const el=document.createElement(choices?'select':'input');el.id=id;
            if(choices)for(const v of choices){const o=document.createElement('option');o.value=v;o.textContent=v;el.append(o)}
            else el.type='text';el.value=String(value);l.append(el);root.append(l);
        }
        const unit=lengthUnit();
        if($('cp_kind').value==='rectangular'){
            field('cp_plane','Pattern plane',record?.plane||'XY',['XY','XZ','YZ']);
            field('cp_nx','First direction count',record?.nx||2);field('cp_ny','Second direction count',record?.ny||1);
            field('cp_dx','First direction spacing ('+unit+')',displayLength(record?.dx??25.4));field('cp_dy','Second direction spacing ('+unit+')',displayLength(record?.dy??25.4));
        }else if($('cp_kind').value==='hole'){
            const drivers=base.features.filter(f=>f.id!==seed.id&&f.type==='component'&&!f.suppressed&&!f.pattern_owner&&!f.parent&&(f.document?.features||[]).some(p=>['linear_pattern','circular_pattern'].includes(p.type)&&!p.suppressed));
            field('cp_driver','Hole-pattern component',record?.driver||drivers[0]?.id||'',drivers.map(f=>f.id));
            const driver=$('cp_driver');
            for(const o of driver.options)o.textContent=drivers.find(f=>f.id===o.value)?.name||o.value;
            field('cp_feature','Native hole pattern','',[]);
            const feature=$('cp_feature');
            function choices(){feature.replaceChildren();const doc=drivers.find(f=>f.id===driver.value)?.document;
                for(const p of doc?.features||[]){if(p.suppressed||!['linear_pattern','circular_pattern'].includes(p.type)||!doc.features.some(h=>h.id===p.source&&h.type==='hole'&&!h.suppressed))continue;
                    const o=document.createElement('option');o.value=p.id;o.textContent=p.name||p.id;feature.append(o)}
                if([...feature.options].some(o=>o.value===record?.feature))feature.value=record.feature;
            }
            driver.onchange=choices;choices();
        }else{
            field('cp_axis','Origin axis',record?.axis||'Z',['X','Y','Z']);field('cp_count','Occurrence count',record?.count||4);
            field('cp_angle','Total angle (degrees)',record?.angle??360);
        }
    }
    $('cp_kind').onchange=fields;fields();
    $('cp_cancel').onclick=()=>renderForm();
    $('cp_apply').onclick=async()=>{
        if(!active()||blocked())return;
        const kind=$('cp_kind').value;
        const rec=kind==='rectangular'?{id,seed:seed.id,kind,plane:$('cp_plane').value,nx:Number($('cp_nx').value),ny:Number($('cp_ny').value),dx:parseLength($('cp_dx').value),dy:parseLength($('cp_dy').value)}:kind==='hole'?{id,seed:seed.id,kind,driver:$('cp_driver').value,feature:$('cp_feature').value}:{id,seed:seed.id,kind,axis:$('cp_axis').value,count:Number($('cp_count').value),angle:Number($('cp_angle').value),center_mm:[0,0,0]};
        if(Object.values(rec).some(x=>typeof x==='number'&&!Number.isFinite(x))){report('Enter valid pattern dimensions');return}
        const next=copy(base);next.component_patterns=(next.component_patterns||[]).filter(p=>p.id!==id);next.component_patterns.push(rec);
        $('cp_apply').disabled=true;
        try{if(!await commit(next,seed.id)&&active())report('Pattern regeneration failed; original assembly retained.')}
        finally{if(active())$('cp_apply').disabled=false}
    };
    if(record){
        const remove=document.createElement('button');remove.textContent='Remove pattern';remove.id='cp_remove';
        remove.onclick=async()=>{if(!active()||blocked())return;const next=copy(base);next.features=next.features.filter(f=>f.pattern_owner!==id);next.component_patterns=next.component_patterns.filter(p=>p.id!==id);if(!next.component_patterns.length)delete next.component_patterns;await commit(next,seed.id)};
        panel.append(remove);
    }
}
window.ezAssemblyOccurrenceCommands=(f,command)=>{
    if(f.type!=='component'||model.document_kind!=='assembly')return;
    const patterns=(model.component_patterns||[]).filter(p=>p.seed===f.id||p.id===f.pattern_owner);
    if(!f.pattern_owner)command('component_pattern','Pattern component…',()=>componentPatternPanel(f));
    for(const [i,p] of patterns.entries())command('edit_pattern_'+i,'Edit '+p.kind+' pattern…',()=>componentPatternPanel(model.features.find(x=>x.id===p.seed),p));
    if(!f.pattern_owner)command('grounded',f.grounded?'✓ Grounded':'Grounded',()=>toggleGround(f.id));
    if(f.source_link){command('open_definition','Open source definition',()=>openDefinition([f.id]));command('relink','Locate / refresh linked source…',()=>requestRelink(f.id));}
};
async function openDefinition(path){
    if(blocked())return;
    const f=occurrenceAt(model,path);
    if(!f?.source_link)return;
    const tabs=sourceTabs(f.source_link.document_id);
    if(tabs.length>1){status('Close duplicate source tabs before opening definition',true);return}
    if(tabs.length===1){switchTo(tabs[0]);return}
    // Opening a cached definition is explicit; no claim of disk resolution.
    if(await openTab(copy(f.document),f.source_link.filename)){
        if(model.document_kind==='assembly')await refreshOpenSources();
        status('Opened cached source definition; save explicitly to update a file');
    }
}
// Extend the shared model browser with disclosure rows, not a second tree.
const occurrenceDisclosure=new Map();
const treeStyle=document.createElement('style');
treeStyle.textContent='#tree .ez-occurrence-branch{margin-left:14px;border-left:1px solid #48545b;padding-left:5px}#tree .ez-occurrence-row{display:flex;align-items:center;gap:4px;min-width:0;padding:2px 0}#tree .ez-occurrence-label{flex:1;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:3px 4px;background:transparent;border:0}#tree .ez-occurrence-toggle{flex:none;padding:2px 5px;font-size:11px}#tree .ez-occurrence-row small{color:var(--muted);font-size:10px}';
document.head.append(treeStyle);
function disclosureKey(path){return JSON.stringify([model.document_id||active.id,...path])}
function isExpanded(path){return occurrenceDisclosure.get(disclosureKey(path))===true}
function toggleDisclosure(path){occurrenceDisclosure.set(disclosureKey(path),!isExpanded(path));renderTree()}
function disclosure(path,name){
    const button=document.createElement('button');button.type='button';button.className='ez-occurrence-toggle';
    button.textContent=isExpanded(path)?'▾':'▸';button.setAttribute('aria-expanded',String(isExpanded(path)));
    button.setAttribute('aria-label','Expand or collapse '+name);button.dataset.occurrencePath=JSON.stringify(path);
    button.onclick=e=>{e.stopPropagation();if(blocked())return;toggleDisclosure(path);
        [...$('tree').querySelectorAll('.ez-occurrence-toggle')].find(b=>b.dataset.occurrencePath===JSON.stringify(path))?.focus()};
    button.ondblclick=e=>e.stopPropagation();
    button.onkeydown=e=>{if(e.key===' '||e.key==='Enter')e.stopPropagation()};
    return button;
}
function occurrenceBranch(doc,parentPath){
    const branch=document.createElement('div');branch.className='ez-occurrence-branch';
    for(const f of doc.features.filter(x=>x.type==='component')){
        const path=[...parentPath,f.id],name=f.name||f.id,nested=f.document?.document_kind==='assembly';
        const row=document.createElement('div');row.className='ez-occurrence-row';row.dataset.occurrencePath=JSON.stringify(path);
        if(nested)row.append(disclosure(path,name));
        const label=document.createElement('button');label.type='button';label.className='ez-occurrence-label';
        label.textContent=(f.grounded?'⚓ ':'')+name;label.title=path.join(' / ')+' · '+(f.source_link?'Open source definition':'Embedded part');
        label.disabled=!f.source_link;label.onclick=()=>openDefinition(path);row.append(label);
        if(f.source_link){
            const locate=document.createElement('button');locate.type='button';locate.textContent='…';locate.className='ez-occurrence-toggle';
            locate.setAttribute('aria-label','Locate source for '+name);locate.onclick=()=>requestRelink(path);row.append(locate);
        }
        if(f.suppressed)row.style.opacity='.55';
        branch.append(row);
        if(nested&&isExpanded(path))branch.append(occurrenceBranch(f.document,path));
    }
    return branch;
}
const baseOccurrenceTree=renderTree;
renderTree=function(){
    baseOccurrenceTree();
    if(model.document_kind!=='assembly')return;
    const tree=$('tree'),rows=[...tree.children].filter(n=>n.classList.contains('node'));
    for(const [i,f] of model.features.entries()){
        if(f.type!=='component'||f.document?.document_kind!=='assembly')continue;
        const row=rows.find(n=>n.dataset.featureId===f.id)||rows[i];if(!row)continue;
        const path=[f.id];row.prepend(disclosure(path,f.name||f.id));
        if(isExpanded(path))row.after(occurrenceBranch(f.document,path));
    }
};
const baseOccurrenceEdit=edit;
edit=function(f){
    if(f?.pattern_owner){
        const p=(model.component_patterns||[]).find(x=>x.id===f.pattern_owner);
        if(p){componentPatternPanel(model.features.find(x=>x.id===p.seed),p);return}
    }
    return baseOccurrenceEdit(f)
};
const previousRenderForm=renderForm;
renderForm=function(){
    previousRenderForm();
    if(model.document_kind!=='assembly')return;
    if(draft?.type==='component'){
        const form=$('form');
        if(draft.source_link){
            const p=[...form.querySelectorAll('p')].find(p=>p.textContent.includes('Imported part history is embedded'));
            if(p)p.textContent='Linked native '+(draft.document.document_kind==='assembly'?'assembly':'part')+' · cached geometry retained for offline access.';
        }
        if(draft.grounded){
            for(const id of ['f_tx','f_ty','f_tz','f_rx','f_ry','f_rz','joint_parent','joint_kind','joint_axis','joint_pivot','joint_min','joint_max','joint_value']){
                const el=$(id);if(el)el.disabled=true;
            }
            const note=document.createElement('p');note.textContent='Grounded at its placement. Right-click the occurrence to toggle Grounded after insertion.';form.append(note);
        }
    }else if(!draft){
        const f=model.features.find(x=>x.id===selected&&x.type==='component');
        if(!f)return;
        const form=$('form'),p=document.createElement('p');
        p.textContent=f.grounded?'Grounded':'Not grounded';form.append(p);
        if(f.source_link){
            const tabs=sourceTabs(f.source_link.document_id),info=document.createElement('p');
            info.textContent=(tabs.length===1?'Source open':tabs.length>1?'Ambiguous source tabs; close duplicates':'Source not open · cached geometry')+' · '+f.source_link.filename;form.append(info);
            const button=document.createElement('button');button.id='assembly_relink';button.textContent='Locate / refresh linked source…';button.onclick=()=>requestRelink(f.id);form.append(button);
        }
    }
};
const coreUndo=undo,coreRedo=redo;
undo=async function(){if(blocked()||!history.length)return;await coreUndo();refresh()};
redo=async function(){if(blocked()||!future.length)return;await coreRedo();refresh()};
save=()=>saveDocument(false);
$('new').onclick=newTab;$('open').onclick=openFile;$('save').onclick=save;
$('file').onchange=()=>{const input=$('file'),file=input.files[0];input.value='';if(file)readFile(file)};
$('add_component').addEventListener('click',e=>{
    if(model.document_kind==='part'){e.preventDefault();e.stopImmediatePropagation();status('Create a New Assembly to place components',true)}
},true);
$('undo').onclick=undo;$('redo').onclick=redo;
$('qa_undo').onclick=undo;$('qa_redo').onclick=redo;$('qa_fit').onclick=()=>fit();
function command(id){return ()=>{if(!blocked())$(id)?.click()}}
function viewCommand(name){return ()=>document.querySelector('[data-view="'+name+'"]')?.click()}
function closeMenu(){if(!menuOpen)return;menuOpen.pop.hidden=true;menuOpen.button.setAttribute('aria-expanded','false');menuOpen=null}
function menu(label,items){
    const wrap=document.createElement('div');wrap.className='ez-menu';
    const button=document.createElement('button');button.textContent=label;button.id='ez_menu_'+label.toLowerCase();
    button.setAttribute('aria-haspopup','true');button.setAttribute('aria-expanded','false');
    const pop=document.createElement('div');pop.className='ez-menu-pop';pop.hidden=true;pop.setAttribute('role','menu');
    wrap.append(button,pop);bar.append(wrap);
    const entry={button,pop};
    function populate(){
        pop.replaceChildren();
        const workspace=window.EZWorkspace?.active;
        for(const item of (workspace?(workspace.menus[label]?.()||[]):items())){
            if(item===null){pop.append(document.createElement('hr'));continue}
            const [label,shortcut,action,disabled,id]=item,b=document.createElement('button');
            if(id)b.id=id;b.setAttribute('role','menuitem');b.disabled=!!disabled;
            const text=document.createElement('span');text.textContent=label;const key=document.createElement('kbd');key.textContent=shortcut||'';
            b.append(text,key);b.onclick=()=>{closeMenu();action()};pop.append(b);
        }
    }
    button.onclick=()=>{if(menuOpen===entry){closeMenu();return}closeMenu();populate();menuOpen=entry;pop.hidden=false;button.setAttribute('aria-expanded','true');pop.querySelector('button:not(:disabled)')?.focus()};
    pop.addEventListener('keydown',e=>{
        const enabled=[...pop.querySelectorAll('button:not(:disabled)')],i=enabled.indexOf(document.activeElement);
        if(e.key==='ArrowDown'||e.key==='ArrowUp'||e.key==='Home'||e.key==='End'){
            e.preventDefault();e.stopPropagation();const j=e.key==='Home'?0:e.key==='End'?enabled.length-1:(i+(e.key==='ArrowDown'?1:-1)+enabled.length)%enabled.length;
            enabled[j]?.focus();
        }
        if(e.key==='Escape'){e.preventDefault();e.stopPropagation();closeMenu();button.focus()}
    });
}
menu('File',()=>[
    ['New','Ctrl+N',newTab,false,'ez_file_new'],
    ['New Part','',()=>newNativeTab('part'),false,'ez_file_new_part'],
    ['New Assembly','',()=>newNativeTab('assembly'),false,'ez_file_new_assembly'],
    ['Open…','Ctrl+O',openFile,false,'ez_file_open'],
    ['Save','Ctrl+S',()=>saveDocument(),false,'ez_file_save'],['Save As…','Ctrl+Shift+S',()=>saveDocument(true),false,'ez_file_save_as'],
    ['Close Document','Ctrl+W',()=>closeTab(active),false,'ez_file_close'],null,
    ['Export…','',command('export')],['Drawing…','',command('drawing')],null,
    ...(recent.length?recent.map((r,i)=>['Recent: '+r.name,'',()=>readFile(r.blob,r.name),false,'ez_recent_'+i]):[['No recent files (this session)','',()=>{},true]])
]);
menu('Edit',()=>[
    ['Undo','Ctrl+Z',undo,!history.length||!!draft,'ez_edit_undo'],['Redo','Ctrl+Y',redo,!future.length||!!draft,'ez_edit_redo'],null,
    ['Edit Selected Feature','',command('edit'),!$('edit')],
    ['Delete Selected Feature','Del',()=>{if(blocked()||!$('delete'))return;if(window.ezDeleteSelected)window.ezDeleteSelected();else if(confirm('Delete the selected feature?'))$('delete').click()},!$('delete')]
]);
menu('View',()=>[
    ['Fit','',()=>fit()],['Isometric','',viewCommand('iso')],['Front','',viewCommand('front')],['Top','',viewCommand('top')],['Right','',viewCommand('right')],['Back','',viewCommand('back')]
]);
menu('Tools',()=>[
    ['Find Command','Ctrl+K',()=>$('cad_search')?.focus()],['Parameters','',command('wb_parameters')],['Start 2D Sketch','S',command('new_sketch')],
    ['EZ FAIR','',command('wb_fair')]
]);
menu('Help',()=>[
    ['Command Help','',()=>$('cad_help')?.click()],['Keyboard Shortcuts','',()=>alert('Ctrl+N: New\nCtrl+O: Open\nCtrl+S: Save\nCtrl+Shift+S: Save As\nCtrl+W: Close document\nCtrl+Z: Undo\nCtrl+Y or Ctrl+Shift+Z: Redo\nCtrl+K: Find command\nF2/F3/F4: Pan/Zoom/Orbit')],['About EZ-CAD','',()=>alert('EZ-CAD · Local parametric CAD\nOCCT / CadQuery\nNative .ezcad documents')]
]);
document.addEventListener('pointerdown',e=>{if(menuOpen&&!bar.contains(e.target))closeMenu()},true);
quick.addEventListener('click',e=>{
    const workspace=window.EZWorkspace?.active,b=e.target.closest('button');if(!workspace||!b)return;
    e.preventDefault();e.stopImmediatePropagation();const target=workspace.quick[b.id.replace(/^qa_/,'')];if(target&&!target.disabled)target.click();
},true);
window.ezWorkspaceChanged=()=>{closeMenu();refresh()};
window.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&menuOpen){e.preventDefault();e.stopImmediatePropagation();closeMenu();return}
    if(!(e.ctrlKey||e.metaKey)||e.altKey||e.repeat)return;
    const workspace=window.EZWorkspace?.active;
    if(workspace){const k=e.key.toLowerCase(),typing=e.target.matches?.('input,textarea,select,[contenteditable=true]');const target=workspace.shortcuts[k==='z'&&e.shiftKey?'y':k];if(target&&!(typing&&(k==='z'||k==='y'))){e.preventDefault();e.stopImmediatePropagation();if(!target.disabled)target.click()}return;}
    const k=e.key.toLowerCase(),typing=e.target.matches?.('input,textarea,select,[contenteditable=true]');
    const action=k==='n'?newTab:k==='o'?openFile:k==='s'?()=>saveDocument(e.shiftKey):k==='w'?()=>closeTab(active):k==='k'?()=>$('cad_search')?.focus():!typing&&!draft&&k==='z'?(e.shiftKey?redo:undo):!typing&&!draft&&k==='y'?redo:null;
    if(action){e.preventDefault();e.stopImmediatePropagation();closeMenu();action()}
},true);
function refresh(){
    const workspace=window.EZWorkspace?.active;
    $('docname').textContent=workspace?workspace.title:documentName;
    dirtyMark.hidden=workspace?!workspace.dirty:!dirty();const busy=changing||pending>0;
    $('qa_undo').disabled=busy||!history.length||!!draft;
    $('qa_redo').disabled=busy||!future.length||!!draft;
    $('new').disabled=busy;$('open').disabled=busy;$('save').disabled=busy;$('qa_fit').disabled=false;
    if(workspace)for(const id of ['new','open','save','qa_undo','qa_redo','qa_fit']){const target=workspace.quick[id.replace(/^qa_/,'')];$(id).disabled=!target||target.disabled;}
    tabs.replaceChildren();
    for(const doc of documents){
        const current=doc===active,name=current?documentName:doc.name,isDirty=dirty(doc);
        const wrap=document.createElement('div');wrap.className='ez-doc-tab';wrap.dataset.active=String(current&&!workspace);
        const tab=document.createElement('button');tab.className='ez-tab-name';tab.id='ez_tab_'+doc.id;
        tab.setAttribute('role','tab');tab.setAttribute('aria-selected',String(current&&!workspace));
        tab.title=name+(isDirty?' (unsaved changes)':'');tab.textContent=name+(isDirty?' *':'');tab.onclick=()=>switchTo(doc);tab.disabled=busy||!!workspace;
        const close=document.createElement('button');close.className='ez-tab-close';close.textContent='×';close.title='Close '+name;close.setAttribute('aria-label','Close '+name);close.onclick=()=>closeTab(doc);close.disabled=busy||!!workspace;
        wrap.append(tab,close);tabs.append(wrap);
    }
    if(workspace){const wrap=document.createElement('div');wrap.className='ez-doc-tab';wrap.dataset.active='true';const tab=document.createElement('button');tab.className='ez-tab-name';tab.setAttribute('role','tab');tab.setAttribute('aria-selected','true');tab.textContent=workspace.title+(workspace.dirty?' *':'');tab.title=workspace.title;tab.onclick=()=>workspace.root.focus();const close=document.createElement('button');close.className='ez-tab-close';close.textContent='×';close.setAttribute('aria-label','Close '+workspace.title);close.onclick=()=>workspace.close?.();wrap.append(tab,close);tabs.append(wrap);}
    const add=document.createElement('button');add.id='ez_tab_new';add.textContent='+';add.title='New document';add.setAttribute('aria-label','New document tab');add.disabled=busy||!!workspace;add.onclick=newTab;tabs.append(add);
}
new MutationObserver(refresh).observe($('form'),{childList:true});
window.addEventListener('beforeunload',e=>{
    if(draft||pending||documents.some(doc=>dirty(doc))){e.preventDefault();e.returnValue=''}
});
refresh();
})();
