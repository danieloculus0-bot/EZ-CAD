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
const documents=[{id:uid(),name:documentName,saved:fingerprint(model),model:null}];
let active=documents[0], pending=0, changing=false, menuOpen=null;
const recent=[]; // Only explicitly opened or saved documents, never autosaved drafts.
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
$('file').accept='.ezcad,.json,.ezpt,.ezasm,.step,.stp,.iges,.igs,.brep';
function openFile(){if(!blocked())$('file').click()}
async function readFile(file,name=file.name){
    if(blocked())return;
    changing=true;status('Opening document…');refresh();
    let next, imported=false;
    try{
        const ext=name.split('.').pop().toLowerCase();
        if(['step','stp','iges','igs','brep'].includes(ext)){
            if(!file.size||file.size>8000000)throw Error('CAD source must be 1 byte to 8 MB');
            const bytes=new Uint8Array(await file.arrayBuffer());
            let binary='';
            for(let i=0;i<bytes.length;i+=32768)binary+=String.fromCharCode(...bytes.subarray(i,i+32768));
            const response=await fetch('/api/interchange',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({format:ext,source:btoa(binary),mode:'auto'})});
            const data=await response.json();
            if(!response.ok)throw Error(data.error||'CAD import failed');
            next=data.model||{version:1,units:'in',features:[{...data.feature,id:uid(),name:'Imported '+ext.toUpperCase()+' solid'}]};
            name=name.replace(/\.[^.]+$/i,'')+(data.model?'.ezasm':'.ezpt');imported=true;
        }else{
            if(file.size>16000000)throw Error('Native document exceeds 16 MB');
            next=JSON.parse(await file.text());
            if(ext==='ezasm'&&!next.features?.some(f=>f.type==='component'))throw Error('EZasm must contain assembly components');
            if(ext==='ezpt'&&next.features?.some(f=>f.type==='component'))throw Error('EZpt must not contain assembly components');
        }
    }catch(e){status(e.message,true);return}
    finally{changing=false;refresh()}
    if(await openTab(next,name,imported?null:file)&&imported){
        active.saved=null;refresh();status('Imported exact CAD geometry; save as native document to retain it');
    }
}
function closeTab(doc){
    if(blocked())return;
    if(dirty(doc)&&!confirm('Close '+(doc===active?documentName:doc.name)+' without saving its changes?'))return;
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
    return clean+(model.features.some(f=>f.type==='component')?'.ezasm':'.ezpt');
}
function saveDocument(as=false){
    if(blocked())return false;
    try{
        const untitled=/^Untitled (part|assembly)$/.test(documentName);
        let name=untitled?nativeName(model.features.some(f=>f.type==='component')?'assembly':'part'):nativeName(documentName);
        // As in Inventor, the first save of an untitled document asks for a name.
        if(as||untitled){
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
const coreUndo=undo,coreRedo=redo;
undo=async function(){if(blocked()||!history.length)return;await coreUndo();refresh()};
redo=async function(){if(blocked()||!future.length)return;await coreRedo();refresh()};
save=()=>saveDocument(false);
$('new').onclick=newTab;$('open').onclick=openFile;$('save').onclick=save;
$('file').onchange=()=>{const input=$('file'),file=input.files[0];input.value='';if(file)readFile(file)};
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
    ['New','Ctrl+N',newTab,false,'ez_file_new'],['Open…','Ctrl+O',openFile,false,'ez_file_open'],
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
    ['Command Help','',()=>$('cad_help')?.click()],['Keyboard Shortcuts','',()=>alert('Ctrl+N: New\nCtrl+O: Open\nCtrl+S: Save\nCtrl+Shift+S: Save As\nCtrl+W: Close document\nCtrl+Z: Undo\nCtrl+Y or Ctrl+Shift+Z: Redo\nCtrl+K: Find command\nF2/F3/F4: Pan/Zoom/Orbit')],['About EZ-CAD','',()=>alert('EZ-CAD · Local parametric CAD\nOCCT / CadQuery\nNative .ezpt / .ezasm documents; legacy .ezcad supported')]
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
// Component editing: open an embedded part in its own tab, then push it back.
// The component keeps its ID, placement, joint and mates, so assembly
// relationships survive part-level design changes (Inventor open/edit/update).
async function openComponent(componentId){
    const owner=active,f=model.features.find(x=>x.id===componentId&&x.type==='component');
    if(!f){status('Select a component to open',true);return false}
    snapshot();
    const name=String(f.name||'Component').replace(/\.(ezcad|json|ezpt|ezasm)$/i,'')+'.ezpt';
    const ok=await openTab(copy(f.document),name);
    if(ok){active.link={owner:owner.id,component:componentId};renderForm();status('Editing component '+name+'. Use Update Assembly to apply changes to the assembly.');refresh()}
    return ok;
}
async function updateAssembly(){
    const link=active.link;if(!link){status('This document is not linked to an assembly component',true);return false}
    const owner=documents.find(d=>d.id===link.owner);if(!owner){status('The source assembly tab was closed',true);return false}
    const part=copy(model);
    if(part.features.some(f=>f.type==='component')){status('A component part cannot contain components',true);return false}
    snapshot();const source=active;install(owner);
    const next=copy(model),f=next.features.find(x=>x.id===link.component&&x.type==='component');
    if(!f){status('The linked component no longer exists in the assembly',true);install(source);return false}
    f.document=part;
    const ok=await commit(next,f.id);
    if(!ok){status('Assembly could not regenerate with the edited part; the previous assembly is kept. Check mates on changed faces.',true);snapshot();install(source);return false}
    source.saved=fingerprint(part);
    status('Assembly updated from edited component');refresh();return true;
}
window.EZComponents={open:openComponent,update:updateAssembly,linked:()=>!!active.link};
// Inventor-style quick access toolbar in the title bar: icon buttons with
// tooltips, so the viewport keeps the row the toolbar used to occupy.
{
    const menus=header.querySelector('.ez-menu-bar');
    if(menus){menus.after(quick);quick.classList.add('in-title')}
    const css=document.createElement('style');
    css.textContent='header .ez-quickbar.in-title{border:0;background:none;padding:0 0 0 10px;margin-left:6px;border-left:1px solid var(--border);gap:1px}'
        +'header .ez-quickbar.in-title button{height:28px;width:30px;justify-content:center;padding:0}'
        +'header .ez-quickbar.in-title button>span{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}'
        +'header .ez-quickbar.in-title>:not(button){display:none}'
        +'@media (max-width:1500px){header .tag,header .badge{display:none}}';
    document.head.append(css);
}
refresh();
})();
