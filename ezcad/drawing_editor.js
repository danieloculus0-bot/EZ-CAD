/* Drawing title-block editor. State is volatile; exports are explicit. */
(() => {
'use strict';
const NS='http://www.w3.org/2000/svg';
const clone=x=>JSON.parse(JSON.stringify(x));
const btn=(label,fn)=>{const e=document.createElement('button');e.type='button';e.textContent=label;e.onclick=fn;return e;};
const askNumber=(label,value)=>{const s=prompt(label,String(value));if(s===null)return null;const n=Number(s);if(!Number.isFinite(n)||n<.2)throw Error('Enter a dimension of at least 0.20 inches');return n;};
const validDocumentId=id=>typeof id==='string'&&/^[a-f0-9]{32}$/.test(id);
const newDrawingId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
const sessions=new Map();
let preferredDrawingTab='Place Views';
window.ezDrawingBeforeSourceClose=id=>sessions.get(id)?.dispose()??true;
function canonical(value){
  if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
  if(value!==null&&typeof value==='object')return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}';
  return JSON.stringify(value);
}
async function digest(value){
  if(!globalThis.crypto?.subtle)throw Error('Drawing source fingerprint requires the local secure CAD origin');
  const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(canonical(value)));
  return Array.from(new Uint8Array(bytes),v=>v.toString(16).padStart(2,'0')).join('');
}
function validateNative(t){
  const link=t?.source_link;
  if(t?.version!==1||t.kind!=='native-drawing'||!['A','B'].includes(t.sheet)||!t.title_block
      ||!validDocumentId(t.drawing_id)||!link||typeof link!=='object'||Array.isArray(link)
      ||!['document','snapshot'].includes(link.mode)||typeof link.filename!=='string'||!link.filename
      ||typeof t.source_sha256!=='string'||!/^[a-f0-9]{64}$/.test(t.source_sha256)
      ||(link.mode==='document'&&!validDocumentId(link.document_id))
      ||(link.mode==='snapshot'&&link.document_id!==null))throw Error('Invalid native drawing source link');
  return link;
}
function sourceMatches(link,sha,candidate){
  if(candidate?.version!==1||!Array.isArray(candidate.features))return false;
  return link.mode==='document'?candidate.document_id===link.document_id:digest(candidate).then(d=>d===sha);
}
window.ezOpenNativeDrawing=async(t,name)=>{
  try{
    const link=validateNative(t);
    const matches=candidate=>sourceMatches(link,t.source_sha256,candidate);
    const located=await window.ezDrawingLocateSource(matches);
    if(located==='found'){await openEditor(t);return;}
    if(located==='blocked')return;
    if(located==='ambiguous'){status('Multiple matching source tabs. Close duplicate revisions and reopen the drawing.',true);return;}
    // File selection remains explicit: never guess a path or scan local disks.
    const dialog=document.createElement('dialog');
    dialog.id='ez-drawing-source-locator';dialog.setAttribute('aria-label','Locate drawing source');
    dialog.style.cssText='background:#20282c;color:#eee;border:1px solid #617568;border-radius:6px;padding:20px;max-width:480px';
    const h=document.createElement('h3');h.textContent='Locate linked source';
    const info=document.createElement('p');info.textContent='Drawing: '+name+' · Expected source: '+link.filename;
    const message=document.createElement('p');message.setAttribute('role','status');message.textContent='Select the original part or assembly, or its revised copy.';
    const input=document.createElement('input');input.type='file';input.accept='.EZpt,.EZasm,.ezcad,.json';input.hidden=true;
    const choose=btn('Locate source file',()=>input.click()),cancel=btn('Cancel',()=>dialog.close());
    dialog.append(h,info,message,choose,cancel,input);document.body.append(dialog);
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    input.onchange=async()=>{
      const file=input.files[0];input.value='';if(!file)return;
      choose.disabled=cancel.disabled=true;
      try{
        const candidate=JSON.parse(await file.text());
        if(!await matches(candidate))throw Error('Wrong source document. Select the original linked source.');
        if(!dialog.open)return;
        const state=await window.ezDrawingLocateSource(matches);
        if(state==='ambiguous')throw Error('Multiple matching source tabs. Close duplicate revisions first.');
        if(state==='blocked')throw Error('Finish the current CAD operation before locating the source.');
        if(state==='missing'&&!await window.ezDrawingOpenSource(candidate,file.name,file))throw Error('Source model could not be opened.');
        if(!dialog.open)return;
        dialog.close();await openEditor(t);
      }catch(err){message.textContent=err.message;}
      finally{choose.disabled=cancel.disabled=false;}
    };
    dialog.showModal();
  }catch(err){status(err.message,true);}
};
async function openEditor(initial=null){
  if(document.getElementById('ez-drawing-editor')||window.EZWorkspace.active)return;
  const owner=window.ezDrawingSourceState?.();
  if(!owner?.ready){status('Finish or cancel the active CAD command first',true);return;}
  if(sessions.has(owner.id)){
    if(!initial){await sessions.get(owner.id).resume();return;}
    if(!sessions.get(owner.id).dispose())return;
  }
  let source=clone(model);
  const sourceTitle=String(documentName||'Drawing').replace(/\.(ezcad|ezpt|ezasm)$/i,'');
  let suspended=false,sourceStale=false,recoveryOnly=false,drawingId=newDrawingId(),referenceIssues=[],holeIssues=[];
  let scale=null, sheet='A', displayMode='visible', section=null, detail=null, breakView=null, block=null, ledger=null, last=null, request=0, closed=false, busy=false, dimensions=[], annotations=[], holeDimensions=[], holeLocations=[], pointDimensions=[], snapSession=null;

  const workspace=window.EZWorkspace.create('ez-drawing-editor',sourceTitle+' · Drawing','Drawing browser');
  workspace.root.classList.add('drawing-workspace');
  const overlay=workspace.root,bar=workspace.ribbon,note=workspace.note;
  const paper=document.createElement('div');paper.className='workspace-paper';paper.tabIndex=0;paper.setAttribute('aria-label','Drawing sheet viewport');
  workspace.center.append(paper);
  const commandPanel=document.createElement('div');commandPanel.className='workspace-command';
  const selectionInfo=document.createElement('p');selectionInfo.textContent='Select a view or annotation in the drawing browser.';
  const sheetProps=document.createElement('div');sheetProps.className='workspace-sheet-props';
  workspace.properties.style.cssText='overflow:auto;flex:1;min-height:0';
  workspace.properties.append(commandPanel,sheetProps,selectionInfo);
  let zoom=1,pan=null,selectedNode=null;
  const fitSheet=()=>{zoom=1;sizeSheet();paper.scrollLeft=0;paper.scrollTop=0};
  function sizeSheet(){
    const svg=paper.querySelector('svg');if(!svg)return;
    const box=svg.viewBox.baseVal;if(!box.width||!box.height)return;
    const width=Math.max(1,Math.min(paper.clientWidth-28,(paper.clientHeight-28)*box.width/box.height))*zoom;
    svg.style.width=width+'px';svg.style.height=width*box.height/box.width+'px';
  }
  function zoomAt(mult,x,y){
    const svg=paper.querySelector('svg');if(!svg)return;
    const old=svg.getBoundingClientRect(),fx=(x-old.left)/Math.max(1,old.width),fy=(y-old.top)/Math.max(1,old.height);
    zoom=Math.max(.5,Math.min(8,zoom*mult));sizeSheet();
    const next=svg.getBoundingClientRect();paper.scrollLeft+=next.left+fx*next.width-x;paper.scrollTop+=next.top+fy*next.height-y;
  }
  paper.addEventListener('wheel',e=>{if(e.shiftKey)return;e.preventDefault();zoomAt(e.deltaY<0?1.15:1/1.15,e.clientX,e.clientY)}, {passive:false});
  paper.addEventListener('pointerdown',e=>{if(e.button!==1)return;e.preventDefault();pan={x:e.clientX,y:e.clientY,left:paper.scrollLeft,top:paper.scrollTop};paper.setPointerCapture(e.pointerId)});
  paper.addEventListener('pointermove',e=>{if(pan){paper.scrollLeft=pan.left+pan.x-e.clientX;paper.scrollTop=pan.top+pan.y-e.clientY}});
  const endPan=()=>{pan=null};paper.addEventListener('pointerup',endPan);paper.addEventListener('pointercancel',endPan);paper.addEventListener('lostpointercapture',endPan);
  paper.addEventListener('auxclick',e=>{if(e.button===1)e.preventDefault()});
  const observer=new ResizeObserver(sizeSheet);observer.observe(paper);
  function renderBrowser(data){
    const tree=workspace.browser;tree.replaceChildren();
    const heading=text=>{const el=document.createElement('div');el.className='workspace-tree-heading';el.textContent=text;tree.append(el)};
    const root=document.createElement('div');root.className='root';root.textContent=sourceTitle;tree.append(root);
    heading('Sheets');
    function node(key,label,details,onEdit){
      const b=btn(label,()=>{selectedNode=key;for(const n of tree.querySelectorAll('.node'))n.classList.toggle('selected',n.dataset.drawingNode===key);selectionInfo.textContent=details});
      b.className='node';b.dataset.drawingNode=key;b.classList.toggle('selected',selectedNode===key);
      if(onEdit&&!recoveryOnly){b.ondblclick=onEdit;b.title='Double-click to edit'}
      tree.append(b);
    }
    node('sheet','Sheet 1 · ANSI '+sheet,'ANSI '+sheet+' · '+(sheet==='A'?'11 × 8.5 in':'17 × 11 in')+' · Scale '+(data.scale??scale??'Auto'));
    heading('Drawing views');
    if(!Object.keys(data.view_frames||{}).length){const hint=document.createElement('p');hint.className='drawing-tree-hint';hint.textContent='No views placed. Use Base to insert the first view.';tree.append(hint)}
    for(const name of Object.keys(data.view_frames||{})){
      const suffix=viewAlignment?(name===viewAlignment.base?' · Base':viewAlignment.breaks.includes(name)?' · Alignment broken':' · Projected'):'';
      node('view:'+name,name+suffix,'Drawing view: '+name+'. Drag its label to reposition; right-click for alignment commands.');
      const b=tree.lastElementChild;b.oncontextmenu=e=>viewMenu(e,name);
    }
    heading('Dimensions');
    for(const [rows,label,edit] of [[dimensions,'Dimension',d=>dimensionDialog(d.id)],[holeDimensions,'Hole callout',d=>editSnapTolerance(0,d.id)],[holeLocations,'Hole location',d=>editSnapTolerance(1,d.id)],[pointDimensions,'Point / angle',d=>editSnapTolerance(2,d.id)]]){
      rows.forEach((d,i)=>node(label+':'+d.id,label+' '+(i+1),label+' · '+(d.view||'Drawing sheet'),()=>edit(d)));
    }
    for(const issue of referenceIssues){
      const b=Array.from(tree.querySelectorAll('[data-drawing-node]')).find(n=>n.dataset.drawingNode==='Point / angle:'+issue.id);
      if(b){b.dataset.brokenReference='true';b.style.color='#ffd27a';b.style.borderLeft='3px solid #e09b12';b.title='Broken reference: '+referenceIssues.filter(i=>i.id===issue.id).map(i=>i.field).join(', ');b.ondblclick=()=>recoveryOnly?repairAllReferences():repairPointReferences(issue.id);}
    }
    for(const issue of holeIssues){
      const label=issue.kind==='callouts'?'Hole callout':'Hole location';
      const b=Array.from(tree.querySelectorAll('[data-drawing-node]')).find(n=>n.dataset.drawingNode===label+':'+issue.id);
      if(b){b.dataset.brokenHoleReference='true';b.style.color='#ffd27a';b.style.borderLeft='3px solid #e09b12';b.title='Broken hole reference: '+holeIssues.filter(i=>i.id===issue.id).map(i=>i.field).join(', ');b.ondblclick=()=>recoveryOnly?repairAllReferences():repairHoleReferences(issue.id);}
    }
    heading('Annotations');
    annotations.forEach((d,i)=>node('annotation:'+d.id,(d.kind||'Annotation').replaceAll('_',' ')+' '+(i+1),'Annotation · '+(d.kind||'Note'),()=>gdtDialog(d.kind,d.id)));
    heading('Drawing sketches');
    drawingSketch.forEach((d,i)=>node('sketch:'+d.id,(d.kind||'Construction').replaceAll('_',' ')+' '+(i+1),'Construction geometry · '+(d.view||'Drawing sheet')));
    if(selectedNode&&!Array.from(tree.querySelectorAll('.node')).some(n=>n.dataset.drawingNode===selectedNode)){selectedNode=null;selectionInfo.textContent='Select a view or annotation in the drawing browser.'}
  }
  const savedState=document.createElement('span');savedState.setAttribute('aria-live','polite');savedState.dataset.drawingSaveState='true';
  const sourceState=document.createElement('p');sourceState.dataset.drawingSourceState='true';sourceState.setAttribute('role','alert');sourceState.hidden=true;sourceState.style.cssText='color:#ffd27a;font-weight:bold';workspace.properties.prepend(sourceState);
  let cleanSnapshot=null,sourceDigest=null;
  let viewOffsets={},viewAlignment=initial||source.features.some(f=>f.type==='component'&&!f.suppressed)?null:{base:'FRONT',breaks:[],angle:'third',visible:[]},balloonPositions={},auxiliaryViews=[],drawingSketch=[];
  const undoHistory=[],redoHistory=[];
  let dragging=false;
  const undoBtn=btn('Undo drawing',()=>restoreHistory(undoHistory,redoHistory));
  const redoBtn=btn('Redo drawing',()=>restoreHistory(redoHistory,undoHistory));
  function syncHistory(){undoBtn.disabled=busy||dragging||!undoHistory.length;redoBtn.disabled=busy||dragging||!redoHistory.length;repairSource.disabled=busy||dragging||!pointDimensions.length;repairHoles.disabled=busy||dragging||!(holeDimensions.length||holeLocations.length);repairAux.disabled=busy||dragging||!auxiliaryViews.some(a=>a.kind==='inclined');repairAll.disabled=busy||dragging||!(drawingSketch.length||pointDimensions.length||holeDimensions.length||holeLocations.length||section?.source_reference||auxiliaryViews.some(a=>a.kind==='inclined'||a.kind==='section'&&a.spec.source_reference));select.disabled=scaleSelect.disabled=modeSelect.disabled=recoveryOnly;for(const b of [...dimensionTools,...annotationTools,baseViewBtn,projectedViewBtn,projectionBtn,flexibleBtn,isoViewBtn,sectionBtn,detailBtn,breakBtn,multiSection,multiDetail,inclinedView,removeSection,removeDetail,removeBreak,clearAux,resetViews,resetBalloons,toggle,template]){if(recoveryOnly)b.disabled=true;else if(b!==removeSection&&b!==removeDetail&&b!==removeBreak)b.disabled=false;}if(!recoveryOnly){removeSection.disabled=!section;removeDetail.disabled=!detail;removeBreak.disabled=!breakView;}if(window.EZWorkspace.active===workspace)workspace.changed();}
  function remember(stack,state){stack.push(state);while(stack.length>24)stack.shift();}
  function resetHistory(){undoHistory.length=redoHistory.length=0;syncHistory();}
  async function restoreHistory(from,to){
    if(busy||dragging||closed||!from.length)return;
    const previous=clone(setup()),target=from[from.length-1];
    const ok=await refresh(target.title_block,target.sheet,target.dimensions,target.item_ledger,target.annotations,target.scale,target.display_mode,target.section,target.detail,target.break_view,target.hole_dimensions,target.hole_locations,target.point_dimensions,false,target.view_offsets||{},target.balloon_positions||{},target.auxiliary_views||[],target.drawing_sketch||[],target.view_alignment??null);
    if(ok){from.pop();remember(to,previous);}
    syncHistory();
  }
  // Canonical key order makes the fingerprint independent of JSON property order.
  async function fingerprint(){
    if(sourceDigest===null)sourceDigest=await digest(source);
    return sourceDigest;
  }
  function setup(){return {version:1,kind:'drawing-setup',sheet,scale,display_mode:displayMode,section,detail,break_view:breakView,title_block:block,dimensions,hole_dimensions:holeDimensions,hole_locations:holeLocations,point_dimensions:pointDimensions,annotations,item_ledger:ledger,view_offsets:viewOffsets,view_alignment:viewAlignment,balloon_positions:balloonPositions,auxiliary_views:auxiliaryViews,drawing_sketch:drawingSketch};}
  function dirty(){return sourceStale||(cleanSnapshot!==null&&canonical(setup())!==cleanSnapshot);}
  function updateSourceState(){sourceState.hidden=!sourceStale;sourceState.textContent=sourceStale?(recoveryOnly?'RECOVERY SESSION: diagnostic geometry only. ':'SOURCE CHANGED: preview is stale. ')+(referenceIssues.length?new Set(referenceIssues.map(i=>i.id)).size+' dimension(s), '+referenceIssues.length+' broken point reference(s). ':'')+(holeIssues.length?new Set(holeIssues.map(i=>i.id)).size+' hole dimension(s), '+holeIssues.length+' hole reference issue(s). ':'')+'Repair references or edit the source and retry. Export and save are blocked.':'';save.disabled=sourceStale;nativeSave.disabled=sourceStale;for(const b of outputs)b.disabled=sourceStale;overlay.dataset.sourceStale=String(sourceStale);}
  function updateSavedState(){savedState.textContent=dirty()?'Unsaved drawing changes':'No unsaved drawing changes';workspace.dirty=dirty();if(window.EZWorkspace.active===workspace)workspace.changed();}
  function markClean(){cleanSnapshot=canonical(setup());updateSavedState();}
  const guardUnload=e=>{if(dirty()||busy){e.preventDefault();e.returnValue='';}};
  function canDiscard(){return !dirty()||confirm('Discard unsaved drawing changes?');}
  const select=document.createElement('select');for(const [key,label] of [['A','ANSI A (11 × 8.5 in)'],['B','ANSI B (17 × 11 in)']]){const o=document.createElement('option');o.value=key;o.textContent=label;select.append(o);}
  const scaleSelect=document.createElement('select');scaleSelect.setAttribute('aria-label','Drawing scale');
  for(const n of [null,10,5,2,1,.5,.25,.2,.1,.05,.02,.01,.005]){const o=document.createElement('option');o.value=n===null?'auto':String(n);o.textContent=n===null?'Auto scale':n>=1?'Scale '+n+':1':'Scale 1:'+(1/n);scaleSelect.append(o);}
  const modeSelect=document.createElement('select');modeSelect.setAttribute('aria-label','Drawing display mode');
  for(const [key,label] of [['visible','Visible edges'],['hidden','Hidden edges (dashed)'],['wireframe','Wireframe reference']]){const o=document.createElement('option');o.value=key;o.textContent=label;modeSelect.append(o);}
  const sectionBtn=btn('Section View',()=>beginAuxiliary('section'));
  function numericSection(){
    if(!last||busy)return;
    if(detail||breakView){note.textContent='Remove the detail or break view before adding a section';return;}
    const view=prompt('Section looking from FRONT (Y), RIGHT (X), or TOP (Z)',section?.view||'FRONT');
    if(view===null)return;
    const dir=view.trim().toUpperCase(),axis={FRONT:'Y',RIGHT:'X',TOP:'Z'}[dir];
    if(!axis){note.textContent='Choose FRONT, RIGHT, or TOP';return;}
    const offset=prompt('Cut plane world '+axis+' coordinate (inches)',String(section?.offset_in??0));
    if(offset===null)return;
    if(!offset.trim()||!Number.isFinite(Number(offset))){note.textContent='Enter a finite cutting-plane coordinate';return;}
    refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,{view:dir,offset_in:Number(offset)});
  }
  const removeSection=btn('Remove section',()=>{if(last&&!busy)refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,null);});removeSection.disabled=true;
  const detailBtn=btn('Detail View',()=>beginAuxiliary('detail'));
  function numericDetail(){
    if(!last||busy)return;
    if(section||breakView){note.textContent='Remove the section or break view before adding a detail';return;}
    const view=prompt('Detail parent: TOP (X,Y), FRONT (X,Z), RIGHT (Y,Z)',detail?.view||'TOP');
    if(view===null)return;
    const dir=view.trim().toUpperCase();
    if(!['TOP','FRONT','RIGHT'].includes(dir)){note.textContent='Choose TOP, FRONT, or RIGHT';return;}
    const c=prompt('Center in projected model inches, horizontal,vertical',detail?.center_in?.join(',')||'0,0');
    if(c===null)return;
    const raw=c.split(',').map(v=>v.trim());
    if(raw.length!==2||raw.some(v=>!v||!Number.isFinite(Number(v)))){note.textContent='Enter two finite projected coordinates';return;}
    const radius=prompt('Selection radius (model inches)',String(detail?.radius_in??.25));
    if(radius===null)return;
    const magnification=prompt('Detail scale (2 = 2:1)',String(detail?.scale??2));
    if(magnification===null)return;
    if([radius,magnification].some(v=>!v.trim()||!Number.isFinite(Number(v))||Number(v)<=0)){note.textContent='Enter positive finite radius and scale';return;}
    refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,null,{view:dir,center_in:raw.map(Number),radius_in:Number(radius),scale:Number(magnification)});
  }
  const removeDetail=btn('Remove detail',()=>{if(last&&!busy)refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,null,null);});removeDetail.disabled=true;
  const breakBtn=btn('Break view',()=>beginAuxiliary('break'));
  function numericBreak(){
    if(!last||busy)return;
    if(section||detail){note.textContent='Remove the section or detail before adding a break';return;}
    const view=prompt('Break parent: TOP (X), FRONT (X), RIGHT (Y)',breakView?.view||'FRONT');
    if(view===null)return;
    const dir=view.trim().toUpperCase();
    if(!['TOP','FRONT','RIGHT'].includes(dir)){note.textContent='Choose TOP, FRONT, or RIGHT';return;}
    const a=prompt('First break coordinate (model inches)',String(breakView?.start_in??-1));
    if(a===null)return;
    const b=prompt('Second break coordinate (model inches)',String(breakView?.end_in??1));
    if(b===null)return;
    const k=prompt('Broken view scale (1 = 1:1)',String(breakView?.scale??1));
    if(k===null)return;
    if([a,b,k].some(v=>!v.trim()||!Number.isFinite(Number(v)))||Number(a)>=Number(b)||Number(k)<=0){note.textContent='Enter increasing break coordinates and positive scale';return;}
    refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,null,null,{view:dir,start_in:Number(a),end_in:Number(b),scale:Number(k)});
  }
  const removeBreak=btn('Remove break',()=>{if(last&&!busy)refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,null,null,null);});removeBreak.disabled=true;
  const toggle=btn('Suppress title block',()=>change(b=>{b.visible=!b.visible;}));
  const logoInput=document.createElement('input');logoInput.type='file';logoInput.accept='image/png,image/jpeg';logoInput.hidden=true;
  const loadInput=document.createElement('input');loadInput.type='file';loadInput.accept='.EZdrw,.json,application/json';loadInput.hidden=true;
  const menu=document.createElement('div');menu.style.cssText='position:fixed;z-index:10001;display:none;background:#171c20;border:1px solid #506746;padding:5px;gap:5px;flex-direction:column';
  const closeMenu=()=>{menu.style.display='none';menu.replaceChildren();};
  function menuAt(e,actions){e.preventDefault();e.stopPropagation();closeMenu();for(const [name,fn] of actions)menu.append(btn(name,()=>{closeMenu();try{fn();}catch(err){note.textContent=err.message;}}));menu.style.display='flex';menu.style.left=Math.min(e.clientX,innerWidth-210)+'px';menu.style.top=Math.min(e.clientY,innerHeight-220)+'px';}
  function options(){return {sheet,scale:recoveryOnly?scale:scale??last.scale,view_offsets:clone(viewOffsets),view_alignment:clone(viewAlignment),balloon_positions:clone(balloonPositions),auxiliary_views:clone(auxiliaryViews),drawing_sketch:clone(drawingSketch),display_mode:displayMode,section,detail,break_view:breakView,title:sourceTitle,dimensions:clone(dimensions),hole_dimensions:clone(holeDimensions),hole_locations:clone(holeLocations),point_dimensions:clone(pointDimensions),annotations:clone(annotations),...(block?{title_block:block}:{}),...(ledger?{item_ledger:ledger}:{})};}
  async function call(fmt,opts,diagnose=null,holeDiagnostics=null){const r=await fetch('/api/drawing',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:source,format:fmt,drawing:opts,...(diagnose!==null?{diagnose_points:diagnose}:{}),...(holeDiagnostics!==null?{diagnose_hole_specs:holeDiagnostics}:{})})});if(!r.ok)throw Error((await r.json()).error||'Drawing failed');return r;}
  async function refresh(next=block,nextSheet=sheet,nextDimensions=dimensions,nextLedger=ledger,nextAnnotations=annotations,nextScale=scale,nextMode=displayMode,nextSection=section,nextDetail=detail,nextBreak=breakView,nextHoles=holeDimensions,nextLocations=holeLocations,nextPoints=pointDimensions,recordHistory=true,nextOffsets=viewOffsets,nextBalloons=balloonPositions,nextAuxiliary=auxiliaryViews,nextSketch=drawingSketch,nextAlignment=viewAlignment){
    cancelSnap();
    const previous=last?clone(setup()):null;
    const seq=++request;busy=true;syncHistory();note.textContent='Regenerating drawing…';
    try{
      const opts={sheet:nextSheet,scale:nextScale,view_offsets:clone(nextOffsets),view_alignment:clone(nextAlignment),balloon_positions:clone(nextBalloons),auxiliary_views:clone(nextAuxiliary),drawing_sketch:clone(nextSketch),display_mode:nextMode,section:nextSection,detail:nextDetail,break_view:nextBreak,title:sourceTitle,dimensions:clone(nextDimensions),hole_dimensions:clone(nextHoles),hole_locations:clone(nextLocations),point_dimensions:clone(nextPoints),annotations:clone(nextAnnotations),...(next?{title_block:next}:{}),...(nextLedger?{item_ledger:nextLedger}:{})};
      const data=await (await call('DRAWING_PREVIEW',opts)).json();
      if(closed||seq!==request)return false;
      const parsed=new DOMParser().parseFromString(data.svg,'image/svg+xml');
      if(parsed.querySelector('parsererror'))throw Error('Invalid SVG preview');
      const svg=document.importNode(parsed.documentElement,true);
      section=data.section??null;detail=data.detail??null;breakView=data.break_view??null;removeBreak.disabled=!breakView;breakBtn.textContent=breakView?'Edit break view':'Break view';removeDetail.disabled=!detail;detailBtn.textContent='Detail View';removeSection.disabled=!section;sectionBtn.textContent='Section View';displayMode=data.display_mode;modeSelect.value=displayMode;scale=nextScale;scaleSelect.value=scale===null?'auto':String(scale);block=data.title_block;sheet=data.sheet;ledger=data.item_ledger;dimensions=clone(nextDimensions);holeDimensions=clone(nextHoles);holeLocations=clone(nextLocations);pointDimensions=clone(nextPoints);viewOffsets=clone(data.view_offsets||{});viewAlignment=clone(data.view_alignment??null);balloonPositions=clone(data.balloon_positions||{});auxiliaryViews=clone(data.auxiliary_views||[]);drawingSketch=clone(data.drawing_sketch||[]);annotations=clone(data.annotations||nextAnnotations);last=data;
      select.value=sheet;toggle.textContent=block.visible?'Suppress title block':'Show title block';
      projectionBtn.title='Projection standard: '+(data.projection_angle==='first'?'First angle':'Third angle (ANSI default)')+'; click to change';
      referenceIssues=[];holeIssues=[];recoveryOnly=false;
      const stage=document.createElement('div');stage.className='workspace-stage';stage.append(svg);paper.replaceChildren(stage);sizeSheet();attach(svg);renderBrowser(data);
      if(recordHistory&&previous&&canonical(previous)!==canonical(setup())){remember(undoHistory,previous);redoHistory.length=0;}
      sourceStale=false;updateSourceState();
      if(cleanSnapshot===null)markClean();else updateSavedState();
      note.textContent=Object.keys(data.view_frames||{}).length?'Select or drag a view; Dimension (D) selects an edge or two points. Double-click a dimension to edit.':'Blank ANSI '+sheet+' sheet. Select Base, choose orientation and scale, then click the sheet.';
      return true;
    }catch(err){if(!closed&&seq===request){select.value=sheet;modeSelect.value=displayMode;scaleSelect.value=scale===null?'auto':String(scale);note.textContent=err.message;
      if(sourceStale&&last&&(pointDimensions.length||holeDimensions.length||holeLocations.length)&&!overlay.querySelector('[data-reference-repair]')){
        try{const diagnostic=await (await call('DRAWING_PREVIEW',{...options(),point_dimensions:[],hole_dimensions:[],hole_locations:[]},pointDimensions,{callouts:holeDimensions,locations:holeLocations})).json();
          if(!closed&&seq===request){referenceIssues=diagnostic.point_reference_issues||[];holeIssues=diagnostic.hole_reference_issues||[];updateSourceState();renderBrowser(last);}
        }catch(_){/* Preserve original regeneration error and stale export lock. */}
      }
    }return false;}finally{if(seq===request){busy=false;syncHistory();}}
  }
  function change(fn){if(!block||closed||busy)return;const next=clone(block);try{fn(next);refresh(next);}catch(err){note.textContent=err.message;}}
  function editCell(ri,ci){const c=block.rows[ri].cells[ci];const label=prompt('Field label',c.label);if(label===null)return;if(c.binding){change(b=>b.rows[ri].cells[ci].label=label);return;}const value=prompt('Field text',c.text);if(value!==null)change(b=>Object.assign(b.rows[ri].cells[ci],{label,text:value}));}
  function setColumn(b,ri,ci,width){const row=b.rows[ri],cells=row.cells,span=sheet==='A'?10.5:16.5;
    const total=cells.reduce((a,c)=>a+c.weight,0),sizes=cells.map(c=>span*c.weight/total);
    const neighbor=ci+1<cells.length?ci+1:ci-1;
    if(neighbor<0)throw Error('Add a column before resizing');
    const pair=sizes[ci]+sizes[neighbor];if(width<.2||pair-width<.2)throw Error('Both columns must remain at least 0.20 inches wide');
    sizes[ci]=width;sizes[neighbor]=pair-width;cells.forEach((c,i)=>c.weight=sizes[i]);}
  function resizeRow(b,ri,height){if(height<.2)throw Error('Minimum row height is 0.20 inches');b.rows[ri].height=height;}
  // Each dimension holds a stable model reference, never a cached nominal.
  // Snap overlays live only in the browser, outside all export payloads.
  function cancelSnap(){if(snapSession){snapSession.cleanup();snapSession=null;}}
  function changeAuxiliary(items){
    if(busy||closed||dragging||!last||section||detail||breakView)return;
    const dependent=pointDimensions.filter(d=>d.auxiliary_ref);
    for(const d of dependent){
      const old=auxiliaryViews.find(a=>'AUXILIARY '+a.label===d.view);
      const next=items.find(a=>'AUXILIARY '+a.label===d.view);
      if(!old||!next||canonical(old.spec)!==canonical(next.spec)||old.scale!==next.scale){
        note.textContent='Remove or reselect dependent auxiliary dimensions before replacing this view';return;
      }
    }
    const points=pointDimensions.map(d=>{
      if(!d.auxiliary_ref)return d;
      const old=auxiliaryViews.find(a=>'AUXILIARY '+a.label===d.view),next=items.find(a=>'AUXILIARY '+a.label===d.view);
      const frame=last.inclined_view_receipts.find(r=>'AUXILIARY '+r.label===d.view);
      return {...d,at:[d.at[0],d.at[1]+(next.slot-old.slot)*(frame.region[3]+.24)]};
    });
    refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,null,null,null,holeDimensions,holeLocations,points,true,viewOffsets,balloonPositions,items);
  }
  function addAuxiliary(kind,spec,k){
    const slot=[0,1].find(n=>!auxiliaryViews.some(a=>a.slot===n));
    const label=['A','B','C','D'].find(n=>!auxiliaryViews.some(a=>a.label===n));
    if(slot===undefined||!label){note.textContent='Both auxiliary view slots are occupied';return;}
    changeAuxiliary([...auxiliaryViews,{kind,spec,scale:k,slot,label}]);
  }
  function attachAuxiliaryMenus(svg){
    for(const item of auxiliaryViews){
      const label=[...svg.querySelectorAll('[data-auxiliary-label],[data-detail-scale]')].find(n=>n.dataset.auxiliaryLabel===item.label||n.textContent.startsWith('DETAIL '+item.label+' ('));
      if(!label)continue;
      label.style.cursor='pointer';
      label.oncontextmenu=e=>menuAt(e,[['Move to other auxiliary slot',()=>changeAuxiliary(auxiliaryViews.map(a=>({...a,slot:1-a.slot})))],['Remove auxiliary '+item.label,()=>changeAuxiliary(auxiliaryViews.filter(a=>a.label!==item.label))]]);
    }
  }
  function beginInclinedAuxiliary(){
    if(!last||busy||closed||dragging||sourceStale)return;
    if(section||detail||breakView||auxiliaryViews.length>=2||viewAlignment?.visible||Object.keys(viewOffsets).length){
      note.textContent='Use the standard layout with an available auxiliary slot before adding an inclined view';return;
    }
    if(displayMode==='wireframe'){note.textContent='Select visible or hidden edge display first';return;}
    cancelSnap();closeMenu();
    const svg=paper.querySelector('svg'),frames=last.view_frames;
    const controls=document.createElement('div');controls.dataset.inclinedControls='true';
    controls.style.cssText='display:flex;gap:8px;align-items:center;flex-wrap:wrap';
    const scaleInput=document.createElement('input');scaleInput.type='number';scaleInput.min='.001';scaleInput.step='any';scaleInput.value=String(Math.min(last.scale,.5));scaleInput.setAttribute('aria-label','Inclined view scale');scaleInput.style.width='75px';
    const reverse=document.createElement('input');reverse.type='checkbox';reverse.setAttribute('aria-label','Reverse auxiliary direction');
    const reverseLabel=document.createElement('label');reverseLabel.append(reverse,document.createTextNode(' Reverse direction'));
    controls.append('Auxiliary scale',scaleInput,reverseLabel,btn('Cancel auxiliary placement',()=>cancelSnap()));commandPanel.append(controls);
    const layer=document.createElementNS(NS,'g');layer.dataset.inclinedOverlay='true';layer.setAttribute('pointer-events','none');svg.append(layer);
    const cursor=svg.style.cursor;svg.style.cursor='crosshair';
    const candidates=(last.point_targets||[]).filter(t=>t.kind==='midpoint'&&Array.isArray(t.edge)&&frames[t.view]).map(t=>{
      const f=frames[t.view];
      return {view:t.view,edge:t.edge,points:t.edge.map(([x,y])=>[f.origin[0]+x*f.scale/25.4,f.origin[1]-y*f.scale/25.4])};
    });
    let selected=null;
    function redraw(){
      layer.replaceChildren();if(!selected)return;
      const [a,b]=selected.points,dx=b[0]-a[0],dy=b[1]-a[1],length=Math.hypot(dx,dy),sign=reverse.checked?-1:1;
      const ux=sign*dy/length,uy=-sign*dx/length,m=[(a[0]+b[0])/2,(a[1]+b[1])/2];
      const make=(tag,attrs)=>{const e=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);layer.append(e);};
      make('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:'#e09b12','stroke-width':'.03'});
      const tip=[m[0]+ux*.07,m[1]+uy*.07],tail=[m[0]+ux*.24,m[1]+uy*.24];
      make('line',{x1:tail[0],y1:tail[1],x2:tip[0],y2:tip[1],stroke:'#2185c5','stroke-width':'.025'});
      make('polygon',{points:[tip,[tip[0]+ux*.06-uy*.025,tip[1]+uy*.06+ux*.025],[tip[0]+ux*.06+uy*.025,tip[1]+uy*.06-ux*.025]].map(p=>p.join(',')).join(' '),fill:'#2185c5'});
    }
    function move(e){
      const matrix=svg.getScreenCTM();if(!matrix)return;
      const q=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse());
      const hits=candidates.map(c=>{const [a,b]=c.points,dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,((q.x-a[0])*dx+(q.y-a[1])*dy)/(dx*dx+dy*dy)));return {c,d:Math.hypot(q.x-a[0]-t*dx,q.y-a[1]-t*dy)};}).sort((a,b)=>a.d-b.d);
      selected=hits.length&&hits[0].d<=10/Math.max(.001,Math.hypot(matrix.a,matrix.b))?hits[0].c:null;
      if(selected&&hits.length>1&&Math.abs(hits[0].d-hits[1].d)<1e-7)selected=null;
      redraw();
    }
    const down=e=>e.stopImmediatePropagation();
    const click=e=>{
      if(e.button!==0)return;e.preventDefault();e.stopImmediatePropagation();move(e);
      if(!selected){note.textContent='Select an unambiguous straight projected edge';return;}
      const k=scaleInput.valueAsNumber;if(!Number.isFinite(k)||k<=0){note.textContent='Enter a positive auxiliary scale';return;}
      const spec={view:selected.view,edge:clone(selected.edge),reverse:reverse.checked};
      cancelSnap();addAuxiliary('inclined',spec,k);
    };
    const key=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();cancelSnap();}};
    reverse.onchange=redraw;svg.addEventListener('pointermove',move);svg.addEventListener('pointerdown',down,true);svg.addEventListener('click',click,true);document.addEventListener('keydown',key,true);
    snapSession={cleanup(){svg.removeEventListener('pointermove',move);svg.removeEventListener('pointerdown',down,true);svg.removeEventListener('click',click,true);document.removeEventListener('keydown',key,true);layer.remove();controls.remove();svg.style.cursor=cursor;}};
    note.textContent='Hover over an inclined straight edge, choose projection direction, then click.';
  }
  function beginAuxiliary(kind,multi=false){
    if(!last||busy||closed||dragging)return;
    if(multi&&(section||detail||breakView)){note.textContent='Remove the existing single auxiliary view first';return;}
    if(multi&&auxiliaryViews.length>=2){note.textContent='Both auxiliary view slots are occupied';return;}
    if(!multi&&auxiliaryViews.length){note.textContent='Remove the multiple auxiliary views first';return;}
    if((section&&kind!=='section')||(detail&&kind!=='detail')||(breakView&&kind!=='break')){
      note.textContent='Remove the existing auxiliary view first';return;
    }
    if(viewAlignment?.visible&&(!['section','detail'].includes(kind)||multi)){note.textContent='Break and multiple auxiliary views currently require Automatic Layout';return;}
    if(viewAlignment?.visible?.includes('ISO')&&['section','detail'].includes(kind)){note.textContent='Remove the isometric view before creating a section or detail';return;}
    if(Object.keys(viewOffsets).length&&!(['section','detail'].includes(kind)&&viewAlignment?.visible)){note.textContent='Reset view positions before adding an auxiliary view';return;}
    cancelSnap();closeMenu();
    const svg=paper.querySelector('svg'),frames=last.view_frames||{};
    const controls=document.createElement('div');controls.dataset.auxiliaryControls=kind;
    controls.style.cssText='display:flex;align-items:center;gap:7px;flex-wrap:wrap;padding:5px;border:1px solid #506746';
    const direction=document.createElement('select');direction.setAttribute('aria-label','Section direction');
    for(const v of ['FRONT','RIGHT','TOP']){const o=document.createElement('option');o.value=v;o.textContent=v;direction.append(o);}
    direction.value=section?.view||'FRONT';
    const magnification=document.createElement('input');magnification.type='number';magnification.min='.001';magnification.step='any';magnification.value=String(multi?1:kind==='detail'?(detail?.scale??2):(breakView?.scale??1));magnification.setAttribute('aria-label','Auxiliary view scale');magnification.style.width='80px';
    const snap=document.createElement('input');snap.type='checkbox';snap.checked=true;snap.setAttribute('aria-label','Snap section line to geometry');
    if(kind==='section'){const label=document.createElement('label');label.append(snap,document.createTextNode(' Snap to geometry'));controls.append('Section direction',direction,label);}
    // Separate from ordinary section snapping (#76): persistent links are
    // offered only when a uniquely identified native witness is selected.
    const linkCut=document.createElement('input');linkCut.type='checkbox';linkCut.checked=true;
    linkCut.setAttribute('aria-label','Link section to native geometry');
    if(kind==='section'){const label=document.createElement('label');label.append(linkCut,document.createTextNode(' Link to native geometry'));controls.append(label);}
    if(kind!=='section'||multi)controls.append('View scale',magnification);
    if(!multi&&!viewAlignment?.visible)controls.append(btn('Exact coordinates',()=>{cancelSnap();({section:numericSection,detail:numericDetail,break:numericBreak})[kind]();}));
    controls.append(btn('Cancel selection',()=>{cancelSnap();note.textContent='Auxiliary view selection cancelled';}));
    commandPanel.append(controls);
    const layer=document.createElementNS(NS,'g');layer.dataset.auxiliaryOverlay=kind;layer.setAttribute('pointer-events','none');svg.append(layer);
    const cursor=svg.style.cursor;svg.style.cursor='crosshair';
    let first=null,view=null,hover=null,pendingDetail=null;
    const cut={FRONT:['TOP',1],RIGHT:['TOP',0],TOP:['FRONT',1]};
    const point=e=>{const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());return [p.x,p.y];};
    const round=n=>Math.round(n*1e6)/1e6;
    const world=(v,p)=>{const f=frames[v];return [(p[0]-f.origin[0])/f.scale,(f.origin[1]-p[1])/f.scale].map(round);};
    const contains=(v,p)=>{if(!frames[v])return false;const [x,y,w,h]=frames[v].region;return x<=p[0]&&p[0]<=x+w&&y<=p[1]&&p[1]<=y+h;};
    const candidate=p=>kind==='section'?(contains(cut[direction.value][0],p)?cut[direction.value][0]:null):view?(contains(view,p)?view:null):Object.keys(frames).find(v=>contains(v,p));
    function sectionPoint(p){
      if(kind!=='section'||!snap.checked)return null;
      const parent=cut[direction.value][0],m=svg.getScreenCTM();if(!m||!contains(parent,p))return null;
      const ranked=(last.point_targets||[]).filter(t=>t.view===parent&&Array.isArray(t.point)&&!t.sketch).map(t=>({t,d:Math.hypot(t.point[0]-p[0],t.point[1]-p[1])})).sort((a,b)=>a.d-b.d);
      return ranked[0]?.d<=12/Math.max(.001,Math.hypot(m.a,m.b))?ranked[0].t:null;
    }
    function linkedWitness(p){
      if(kind!=='section'||!linkCut.checked)return null;
      const parent=cut[direction.value][0],m=svg.getScreenCTM();if(!m||!contains(parent,p))return null;
      const hits=(last.point_targets||[]).filter(t=>t.view===parent&&!t.sketch).map(t=>({t,d:Math.hypot(t.point[0]-p[0],t.point[1]-p[1])})).sort((a,b)=>a.d-b.d);
      if(!hits.length||hits[0].d>12/Math.max(.001,Math.hypot(m.a,m.b)))return null;
      const closest=hits.filter(h=>Math.hypot(h.t.point[0]-hits[0].t.point[0],h.t.point[1]-hits[0].t.point[1])<1e-7);
      const native=closest.filter(h=>h.t.native_edge||h.t.native_slot||h.t.feature_id);
      const distinct=new Map(native.map(h=>[canonical(pointReference(h.t)),h.t]));
      return distinct.size===1?[...distinct.values()][0]:null;
    }
    function make(tag,attrs){const el=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));layer.append(el);}
    function redraw(){
      layer.replaceChildren();
      if(!hover)return;
      if(pendingDetail){const r=pendingDetail.radius_in*pendingDetail.scale;make('circle',{cx:hover[0],cy:hover[1],r,stroke:'#2185c5','stroke-width':.02,fill:'none'});make('text',{x:hover[0]-r,y:hover[1]-r-.1,fill:'#2185c5','font-size':.12});layer.lastElementChild.textContent='DETAIL B';return;}
      const v=candidate(hover);if(!v)return;
      const f=frames[v],[x,y,w,h]=f.region;
      const stroke={stroke:'#2185c5','stroke-width':.016,fill:'none','stroke-dasharray':'.08 .04'};
      const line=(a,b)=>make('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],...stroke});
      if(kind==='detail'){
        if(first)make('circle',{cx:first[0],cy:first[1],r:Math.hypot(hover[0]-first[0],hover[1]-first[1]),...stroke});
        else{line([hover[0]-.06,hover[1]],[hover[0]+.06,hover[1]]);line([hover[0],hover[1]-.06],[hover[0],hover[1]+.06]);}
      }else{
        const axis=kind==='section'?cut[direction.value][1]:0;
        const guide=p=>axis===0?line([p[0],y],[p[0],y+h]):line([x,p[1]],[x+w,p[1]]);
        if(first)guide(first);const witness=linkedWitness(hover),target=witness||sectionPoint(hover);guide(target?.point||hover);
        if(target){const [sx,sy]=target.point;make('circle',{cx:sx,cy:sy,r:.055,stroke:'#e09b12','stroke-width':'.025',fill:'none',...(witness?{'data-linked-section-witness':'true'}:{})});make('path',{d:'M'+(sx-.08)+' '+sy+' H'+(sx+.08)+' M'+sx+' '+(sy-.08)+' V'+(sy+.08),stroke:'#e09b12','stroke-width':'.015',fill:'none'})}
      }
    }
    function move(e){hover=point(e);redraw();}
    function down(e){e.stopImmediatePropagation();}
    function click(e){
      e.preventDefault();e.stopImmediatePropagation();
      const p=point(e),v=candidate(p);
      if(pendingDetail){const spec={...pendingDetail,at:p};cancelSnap();refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,null,spec,null);return;}
      if(!v){note.textContent='Select within the highlighted parent drawing view';return;}
      if(kind==='section'){
        const witness=linkedWitness(p);
        const [parent,axis]=cut[direction.value],offset=world(parent,witness?.point||sectionPoint(p)?.point||p)[axis];
        const spec={view:direction.value,offset_in:offset,...(witness?{source_reference:pointReference(witness)}:{})},k=magnification.valueAsNumber;
        if(multi&&(!Number.isFinite(k)||k<=0)){note.textContent='Enter a positive section scale';return;}
        cancelSnap();if(multi)addAuxiliary('section',spec,k);else refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,spec,null,null);return;
      }
      if(!first){first=p;view=v;hover=p;redraw();note.textContent=kind==='detail'?'Click the detail circle radius':'Click the second break line';return;}
      const k=magnification.valueAsNumber;if(!Number.isFinite(k)||k<=0){note.textContent='Enter a positive auxiliary view scale';return;}
      const a=world(view,first),b=world(view,p);
      if(kind==='detail'){
        const radius=round(Math.hypot(p[0]-first[0],p[1]-first[1])/frames[view].scale);
        if(radius<=0){note.textContent='Choose a nonzero detail radius';return;}
        const spec={view,center_in:a,radius_in:radius,scale:k};
        if(viewAlignment?.visible&&!multi){pendingDetail=spec;note.textContent='Click sheet to place the detail view';redraw();return;}
        cancelSnap();if(multi)addAuxiliary('detail',spec,k);else refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,null,spec,null);
      }else{
        const [start,end]=[a[0],b[0]].sort((x,y)=>x-y);
        if(start===end){note.textContent='Select two distinct break lines';return;}
        cancelSnap();refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,null,null,{view,start_in:start,end_in:end,scale:k});
      }
    }
    const key=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();cancelSnap();note.textContent='Auxiliary view selection cancelled';}};
    direction.onchange=()=>{hover=null;redraw();note.textContent='Click cutting line in '+cut[direction.value][0]+' view';};
    svg.addEventListener('pointermove',move);svg.addEventListener('pointerdown',down,true);svg.addEventListener('click',click,true);document.addEventListener('keydown',key,true);
    snapSession={cleanup(){svg.removeEventListener('pointermove',move);svg.removeEventListener('pointerdown',down,true);svg.removeEventListener('click',click,true);document.removeEventListener('keydown',key,true);layer.remove();controls.remove();svg.style.cursor=cursor;}};
    note.textContent=kind==='section'?'Click cutting line in '+cut[direction.value][0]+' view':kind==='detail'?'Click detail circle center in a base view':'Click first break line in a base view';
  }
  function toleranceInput(old,angular=false,requirement=''){
    const prefix=requirement?requirement+': ':'';
    const precision=prompt(prefix+'Decimal places (0 to 6)',String(old?.precision??(angular?2:3)));
    if(precision===null)return null;
    if(!/^[0-6]$/.test(precision))throw Error('Invalid precision');
    const raw=prompt(prefix+'Plus, minus tolerances in '+(angular?'degrees':'inches')+' (blank for reference only)',old&&('plus' in old||'minus' in old)?[old.plus??0,old.minus??0].join(','):'');
    if(raw===null)return null;
    const out={precision:Number(precision)};
    if(raw.trim()){const a=raw.split(',').map(v=>v.trim());if(a.length!==2||a.some(v=>!v||!Number.isFinite(Number(v))||Number(v)<0))throw Error('Enter two nonnegative tolerances');[out.plus,out.minus]=a.map(Number);}
    return out;
  }
  // Edit inspection requirements without changing geometric references or placement.
  function editSnapTolerance(group,id){
    if(busy||!last||closed||overlay.querySelector('[data-tolerance-editor]'))return;
    cancelSnap();closeMenu();
    const lists=[holeDimensions,holeLocations,pointDimensions],existing=lists[group].find(d=>d.id===id);
    if(!existing)return;
    const angular=existing.direction==='angular',unit=angular?'deg':'in';
    const modal=document.createElement('div');modal.dataset.toleranceEditor='true';
    modal.style.cssText='position:absolute;inset:0;z-index:10002;background:#101417bb;display:grid;place-items:center';
    const form=document.createElement('form');form.style.cssText='width:min(400px,95%);background:#171c20;border:1px solid #506746;border-radius:6px;padding:18px;display:grid;gap:10px';
    const title=document.createElement('h3');title.textContent='Edit dimension tolerance';form.append(title);
    const measured=last.dimensions.find(d=>d.id===id);
    const summary=document.createElement('div');summary.textContent=measured?.label||'Geometry reference retained';form.append(summary);
    // Explicit names keep select option text out of the accessible field label.
    function field(label,el){const row=document.createElement('label');row.style.cssText='display:grid;gap:4px';el.setAttribute('aria-label',label);row.append(document.createTextNode(label),el);form.append(row);return el;}
    function select(name,items,value){const el=document.createElement('select');el.name=name;for(const [v,t] of items){const o=document.createElement('option');o.value=v;o.textContent=t;el.append(o);}el.value=value;return el;}
    const explicit='plus' in existing||'minus' in existing;
    const stacked=group===2&&!angular;
    const modes=[['reference','Reference only'],['symmetric','Symmetric ±'],['bilateral','Asymmetric + / −']];
    if(stacked)modes.push(['stacked','Stacked + / −']);
    const mode=field('Tolerance',select('tolerance',modes,stacked&&existing.notation==='stacked'?'stacked':!explicit?'reference':(existing.plus??0)===(existing.minus??0)?'symmetric':'bilateral'));
    const precision=field('Decimal places',select('precision',Array.from({length:7},(_,i)=>[String(i),String(i)]),String(existing.precision??(angular?2:3))));
    function numeric(name,value){const el=document.createElement('input');el.type='number';el.name=name;el.min='0';el.step='any';el.value=String(value);return el;}
    const plus=field('Plus tolerance ('+unit+')',numeric('plus',existing.plus??0));
    const minus=field('Minus tolerance ('+unit+')',numeric('minus',existing.minus??0));
    function sync(){plus.parentElement.style.display=mode.value==='reference'?'none':'grid';minus.parentElement.style.display=['bilateral','stacked'].includes(mode.value)?'grid':'none';}
    mode.onchange=sync;sync();
    const error=document.createElement('div');error.setAttribute('role','alert');form.append(error);
    const actions=document.createElement('div');actions.style.cssText='display:flex;gap:8px';
    const apply=document.createElement('button');apply.type='submit';apply.className='primary';apply.textContent='Apply tolerance';
    actions.append(apply,btn('Cancel',()=>modal.remove()));form.append(actions);modal.append(form);overlay.append(modal);
    modal.addEventListener('keydown',e=>{if(e.key==='Escape'){e.stopPropagation();modal.remove();}});
    form.onsubmit=e=>{
      e.preventDefault();if(busy)return;
      const d={...existing,precision:Number(precision.value)};delete d.plus;delete d.minus;
      if(stacked){delete d.notation;if(mode.value==='stacked')d.notation='stacked';}
      if(mode.value!=='reference'){
        d.plus=plus.valueAsNumber;d.minus=mode.value==='symmetric'?d.plus:minus.valueAsNumber;
        if(!Number.isFinite(d.plus)||!Number.isFinite(d.minus)||Math.min(d.plus,d.minus)<0){error.textContent='Enter nonnegative finite tolerances.';return;}
      }
      const next=lists.map((items,i)=>i===group?items.map(old=>old.id===id?d:old):items);
      modal.remove();refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,...next);
    };
    mode.focus();
  }
  function beginSnap(kind,id=null){
    if(!last||busy||closed)return;
    cancelSnap();closeMenu();
    const manufacturing=kind==='manufacturing',diameter=kind==='diameter'||kind==='radius'||manufacturing,old=(diameter?holeDimensions:holeLocations).find(d=>d.id===id);
    const svg=paper.querySelector('svg');
    const refs=(last.snap_targets||[]).filter(r=>diameter?(!manufacturing||r.role==='bore'&&r.manufacturing)&&!holeDimensions.some(d=>d.id!==id&&(d.members||[d.feature_id]).includes(r.feature_id)&&((d.role||'bore')===r.role||r.role==='head'&&d.manufacturing||manufacturing&&r.manufacturing?.kind==='counterbore'&&(d.role||'bore')==='head')):r.role==='bore');
    if(!refs.length){note.textContent='No eligible visible hole references. Choose a hidden-line or visible-edge drawing.';return;}
    const layer=document.createElementNS(NS,'g');layer.dataset.snapOverlay='true';svg.append(layer);
    const cursor=svg.style.cursor;svg.style.cursor='crosshair';
    let phase='first',first=null,target=null,edge=null,axis=null,placement=null;
    const key=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();cancelSnap();note.textContent='Dimension command cancelled';}};
    const make=(tag,attrs)=>{const node=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))node.setAttribute(k,String(v));layer.append(node);return node;};
    const marker=(r,active=false)=>{
      const [x,y]=r.center;
      make('circle',{cx:x,cy:y,r:r.radius,stroke:active?'#e09b12':'#2185c5','stroke-width':active?.025:.012,fill:'none','pointer-events':'none'});
      make('path',{d:'M'+(x-.055)+' '+y+' H'+(x+.055)+' M'+x+' '+(y-.055)+' V'+(y+.055),stroke:active?'#e09b12':'#2185c5','stroke-width':.012,fill:'none','pointer-events':'none'});
    };
    const point=e=>{const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());return [p.x,p.y];};
    const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
    const segmentDistance=(p,a,b)=>{const d=[b[0]-a[0],b[1]-a[1]],l=d[0]*d[0]+d[1]*d[1];const t=l?Math.max(0,Math.min(1,((p[0]-a[0])*d[0]+(p[1]-a[1])*d[1])/l)):0;return dist(p,[a[0]+t*d[0],a[1]+t*d[1]]);};
    const tolerance=()=>{const m=svg.getScreenCTM();return 12/Math.max(.001,Math.hypot(m.a,m.b));};
    function candidate(p){
      const candidates=phase==='second'?refs.filter(r=>r.view===first.view&&r.feature_id!==first.feature_id):refs;
      const scored=candidates.map(r=>({r,d:diameter?Math.abs(dist(p,r.center)-r.radius):Math.min(dist(p,r.center),Math.abs(dist(p,r.center)-r.radius))})).sort((a,b)=>a.d-b.d);
      return scored[0]?.d<=tolerance()?scored[0].r:null;
    }
    function edgeCandidate(p){
      const scored=first.datum_edges.map(e=>({e,d:segmentDistance(p,...e.points)})).sort((a,b)=>a.d-b.d);
      return scored[0]?.d<=tolerance()?scored[0].e:null;
    }
    function redraw(p){
      layer.replaceChildren();
      if(phase==='first'||phase==='second'){const c=p?candidate(p):null;for(const r of refs)if(phase==='first'||r.view===first.view)marker(r,r===c||r===first);}
      else if(phase==='edge'){
        marker(first,true);const c=p?edgeCandidate(p):null;
        for(const e of first.datum_edges)make('polyline',{points:e.points.map(v=>v.join(',')).join(' '),stroke:e===c?'#e09b12':'#2185c5','stroke-width':e===c?.025:.014,fill:'none','pointer-events':'none'});
      }else{
        marker(first,true);if(target)marker(target,true);
        if(p){
          if(diameter)make('line',{x1:first.center[0],y1:first.center[1],x2:p[0],y2:p[1],stroke:'#2185c5','stroke-width':.01,'stroke-dasharray':'.04 .02','pointer-events':'none'});
          else{
            const i=first.axes.indexOf(axis),j=1-i;
            const a=target?target.center:edge.points[0],b=first.center;
            const u=[...a],v=[...b];u[j]=v[j]=p[j];
            make('polyline',{points:[a,u,v,b].map(v=>v.join(',')).join(' '),stroke:'#2185c5','stroke-width':.01,fill:'none','pointer-events':'none'});
          }
        }
      }
    }
    const move=e=>redraw(point(e));
    function click(e){
      if(e.button!==0)return;e.preventDefault();e.stopImmediatePropagation();
      const p=point(e);
      if(phase==='first'){
        first=candidate(p);if(!first)return;
        if(diameter){phase='place';note.textContent='Click to place '+kind+' label';}
        else if(kind==='spacing'){phase='second';note.textContent='Snap to the second hole center';}
        else{phase='edge';note.textContent='Snap to a highlighted datum edge';}
      }else if(phase==='second'){
        target=candidate(p);if(!target)return;
        const choice=prompt('Spacing axis ('+first.axes.join('/')+')',old?.axis||first.axes[0]);
        if(choice===null){cancelSnap();return;}
        axis=choice.trim().toUpperCase();if(!first.axes.includes(axis)){note.textContent='Select a valid spacing axis';target=null;return;}
        phase='place';note.textContent='Click to place dimension line';
      }else if(phase==='edge'){
        edge=edgeCandidate(p);if(!edge)return;axis=edge.axis;phase='place';note.textContent='Click to place dimension line';
      }else{
        placement=p;cancelSnap();
        try{
          const tol=toleranceInput(old);if(!tol){note.textContent='Dimension cancelled';return;}
          const d={id:id||(globalThis.crypto?.randomUUID?.()||'snap-'+Date.now()),feature_id:first.feature_id,role:first.role,...tol};
          if(diameter){
            d.at=placement;if(kind==='radius')d.measure='radius';
            if(manufacturing){
              d.manufacturing={};
              for(const [k,label] of [['depth_in','Bore depth'],['head_diameter_in','Head diameter'],['head_depth_in','Counterbore depth'],['included_angle_deg','Countersink included angle']]){
                if(!(k in first.manufacturing))continue;
                const angular=k==='included_angle_deg',value=first.manufacturing[k];
                const limits=toleranceInput(old?.manufacturing?.[k],angular,label+' ('+value.toFixed(angular?2:4)+(angular?' deg':' in')+')');
                if(!limits){note.textContent='Manufacturing callout cancelled';return;}d.manufacturing[k]=limits;
              }
            }
            refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,[...holeDimensions.filter(v=>v.id!==id),d]);}
          else{d.kind=kind;d.axis=axis;d.line_in=placement[1-first.axes.indexOf(axis)];if(target){d.target_id=target.feature_id;d.target_role=target.role;}else d.datum=edge.datum;
            refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,holeDimensions,[...holeLocations.filter(v=>v.id!==id),d]);}
        }catch(err){note.textContent=err.message;}
        return;
      }
      redraw(p);
    }
    svg.addEventListener('pointermove',move);
    svg.addEventListener('click',click,true);
    document.addEventListener('keydown',key,true);
    snapSession={cleanup(){svg.removeEventListener('pointermove',move);svg.removeEventListener('click',click,true);document.removeEventListener('keydown',key,true);layer.remove();svg.style.cursor=cursor;}};
    note.textContent=diameter?'Snap to a circular rim. Esc cancels.':'Snap to the first hole center or rim. Esc cancels.';
    redraw();
  }
  function changeDrawingSketch(next){
    if(!last||busy||closed||dragging)return;
    refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,holeDimensions,holeLocations,pointDimensions,true,viewOffsets,balloonPositions,auxiliaryViews,next);
  }
  function beginDrawingSketch(kind){
    if(recoveryOnly)return;
    if(!last||busy||closed||dragging)return;
    if(displayMode==='wireframe'){note.textContent='Choose visible or hidden edges before drawing sketching';return;}
    cancelSnap();closeMenu();
    const svg=paper.querySelector('svg'),frames=last.view_frames||{};
    const controls=document.createElement('div');controls.dataset.drawingSketchControls=kind;
    controls.style.cssText='display:flex;gap:8px;align-items:center';
    const mode=document.createElement('select');mode.setAttribute('aria-label','Drawing sketch point mode');
    for(const [value,label] of [['edge','Snap to native edge or arc'],['free','Free point (manual reference)']]){
      const o=document.createElement('option');o.value=value;o.textContent=label;mode.append(o);
    }
    if(['virtual_sharp','centerline','bolt_circle'].includes(kind)){mode.value='edge';mode.disabled=true;}
    controls.append('Drawing sketch',mode,btn('Cancel sketch',()=>{cancelSnap();note.textContent='Drawing sketch cancelled';}));commandPanel.append(controls);
    const layer=document.createElementNS(NS,'g');layer.dataset.drawingSketchOverlay='true';layer.setAttribute('pointer-events','none');svg.append(layer);
    const cursor=svg.style.cursor;svg.style.cursor='crosshair';
    let first=null,second=null;
    const pos=e=>{const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());return [p.x,p.y];};
    function candidate(p){
      const view=first?.view||Object.keys(frames).find(v=>{const [x,y,w,h]=frames[v].region;return p[0]>=x&&p[0]<=x+w&&p[1]>=y&&p[1]<=y+h;});
      if(!view)return null;
      const f=frames[view],[x,y,w,h]=f.region;
      if(p[0]<x||p[0]>x+w||p[1]<y||p[1]>y+h)return null;
      const world=q=>[(q[0]-f.origin[0])/f.scale,(f.origin[1]-q[1])/f.scale];
      const paper=q=>[f.origin[0]+q[0]*f.scale/25.4,f.origin[1]-q[1]*f.scale/25.4];
      if(mode.value==='free')return {view,point:p,ref:{point_in:world(p).map(n=>Math.round(n*1e6)/1e6)}};
      const hits=[],seen=new Set();
      for(const target of last.point_targets||[]){
        if(target.view!==view||target.sketch)continue;
        if(target.arc){
          if(['virtual_sharp','centerline'].includes(kind))continue;
          const ref=pointReference(target);
          if(kind==='bolt_circle'&&(target.t!=='circle_center'||[first,second].some(s=>s&&canonical(s.ref)===canonical(ref))))continue;
          hits.push({view,point:target.point,ref,arc:target.arc});
        }else if(target.edge){
          if(kind==='bolt_circle')continue;
          const key=JSON.stringify(target.edge);if(seen.has(key)||['virtual_sharp','centerline'].includes(kind)&&first&&key===JSON.stringify(first.edge))continue;seen.add(key);
          const [a,b]=target.edge.map(paper),dx=b[0]-a[0],dy=b[1]-a[1],l=dx*dx+dy*dy;
          if(l<=1e-12)continue;
          const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/l));
          hits.push({view,point:[a[0]+t*dx,a[1]+t*dy],edge:target.edge,ref:target.native_edge?{native_edge:target.native_edge,t}:{edge:target.edge,t}});
        }
      }
      hits.sort((a,b)=>Math.hypot(a.point[0]-p[0],a.point[1]-p[1])-Math.hypot(b.point[0]-p[0],b.point[1]-p[1]));
      const best=hits[0],limit=12/Math.max(.001,Math.hypot(svg.getScreenCTM().a,svg.getScreenCTM().b));
      return best&&Math.hypot(best.point[0]-p[0],best.point[1]-p[1])<=limit?best:null;
    }
    function virtualPoint(a,b){
      if(!a?.edge||!b?.edge)return null;
      const f=frames[a.view],paper=p=>[f.origin[0]+p[0]*f.scale/25.4,f.origin[1]-p[1]*f.scale/25.4];
      const [p,q]=a.edge.map(paper),[r,s]=b.edge.map(paper);
      const u=[q[0]-p[0],q[1]-p[1]],v=[s[0]-r[0],s[1]-r[1]],cross=(a,b)=>a[0]*b[1]-a[1]*b[0];
      const det=cross(u,v);
      if(Math.abs(det)<=1e-6*Math.hypot(...u)*Math.hypot(...v))return null;
      const t=cross([r[0]-p[0],r[1]-p[1]],v)/det,hit=[p[0]+t*u[0],p[1]+t*u[1]];
      const [x,y,w,h]=f.region;
      return hit[0]>=x+.04&&hit[0]<=x+w-.04&&hit[1]>=y+.04&&hit[1]<=y+h-.04?hit:null;
    }
    function draw(hit){
      layer.replaceChildren();if(!hit)return;
      const make=(tag,attrs)=>{const n=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));layer.append(n);};
      const [x,y]=hit.point;
      const stroke={stroke:mode.value==='free'?'#e09b12':'#2185c5','stroke-width':.018,fill:'none'};
      make('circle',{cx:x,cy:y,r:.045,...stroke});
      if(first&&kind==='virtual_sharp'){
        const p=virtualPoint(first,hit);
        if(p){
          for(const e of [first,hit])make('line',{x1:e.point[0],y1:e.point[1],x2:p[0],y2:p[1],...stroke,'stroke-dasharray':'.08 .04'});
          make('path',{d:'M'+(p[0]-.05)+' '+p[1]+' h.10 M'+p[0]+' '+(p[1]-.05)+' v.10',...stroke});
        }
      }else if(first&&kind==='construction_circle')make('circle',{cx:first.point[0],cy:first.point[1],r:Math.hypot(x-first.point[0],y-first.point[1]),...stroke,'stroke-dasharray':'.08 .04'});
      else if(first)make('line',{x1:first.point[0],y1:first.point[1],x2:x,y2:y,...stroke});
    }
    const move=e=>draw(candidate(pos(e))),down=e=>e.stopImmediatePropagation();
    const click=e=>{
      if(e.button!==0)return;e.preventDefault();e.stopImmediatePropagation();
      const hit=candidate(pos(e));if(!hit){note.textContent='Choose a native edge or switch to free point mode';return;}
      if(kind!=='point'&&!first){first=hit;note.textContent=kind==='construction_circle'?'Select point on construction circle radius':kind==='bolt_circle'?'Select second circle center':kind==='centerline'?'Select parallel straight edge':kind==='virtual_sharp'?'Select second straight edge for virtual sharp':'Select construction line endpoint';draw(hit);return;}
      if(kind==='bolt_circle'&&!second){second=hit;note.textContent='Select third noncollinear circle center';draw(hit);return;}
      if(kind==='virtual_sharp'&&!virtualPoint(first,hit)){note.textContent='Choose nonparallel edges whose intersection fits the view';return;}
      if(first&&Math.hypot(first.point[0]-hit.point[0],first.point[1]-hit.point[1])<1e-7)return;
      const entity={id:globalThis.crypto?.randomUUID?.()||'sketch-'+Date.now(),view:hit.view,kind,refs:second?[first.ref,second.ref,hit.ref]:first?[first.ref,hit.ref]:[hit.ref]};
      cancelSnap();changeDrawingSketch([...drawingSketch,entity]);
    };
    const key=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();cancelSnap();note.textContent='Drawing sketch cancelled';}};
    svg.addEventListener('pointermove',move);svg.addEventListener('pointerdown',down,true);svg.addEventListener('click',click,true);document.addEventListener('keydown',key,true);
    snapSession={cleanup(){svg.removeEventListener('pointermove',move);svg.removeEventListener('pointerdown',down,true);svg.removeEventListener('click',click,true);document.removeEventListener('keydown',key,true);layer.remove();controls.remove();svg.style.cursor=cursor;}};
    note.textContent='Select '+(kind==='bolt_circle'?'first native circle center':kind==='centerline'?'first of two parallel edges':kind==='virtual_sharp'?'first straight edge for virtual sharp':kind==='line'?'first construction endpoint':kind==='construction_circle'?'construction circle center':'drawing sketch point')+'. Esc cancels.';
  }
  let showConstruction=true;
  function toggleConstruction(){cancelSnap();showConstruction=!showConstruction;constructionButton.textContent=showConstruction?'Hide construction':'Show construction';const svg=paper.querySelector('svg');if(svg)for(const g of svg.querySelectorAll('[data-drawing-sketch]'))g.style.display=showConstruction?'':'none';note.textContent='Construction visibility is preview-only; explicit exports retain construction geometry.';}
  const constructionButton=btn('Hide construction',toggleConstruction);
  function attachDrawingSketch(svg){
    for(const g of svg.querySelectorAll('[data-drawing-sketch]')){
      const id=g.dataset.drawingSketch;
      g.style.display=showConstruction?'':'none';g.style.cursor='pointer';
      g.oncontextmenu=e=>menuAt(e,[...(['bolt_circle','construction_circle'].includes(g.dataset.sketchKind)?[['Dimension circle diameter',()=>pointDialog(null,'circle_diameter',id)]]:[]),['Delete drawing sketch entity',()=>{
        if(pointDimensions.some(d=>[d.first,d.second,d.vertex].some(ref=>ref?.sketch===id))){note.textContent='Remove dependent dimensions before deleting this sketch entity';return;}
        changeDrawingSketch(drawingSketch.filter(s=>s.id!==id));
      }]]);
    }
  }
  function pointReference(r){
    return r.sketch?{sketch:r.sketch,t:r.t}:r.feature_id?{feature_id:r.feature_id,role:r.role,t:r.t}:
      r.native_edge?{native_edge:r.native_edge,t:r.t}:r.native_slot?{native_slot:r.native_slot,t:r.t}:
      r.arc?{arc:r.arc,t:r.t}:{edge:r.edge,t:r.t};
  }
  function repairAllReferences(tx=null){
    if(busy||closed||dragging||!last||overlay.querySelector('[data-reference-repair]'))return;
    tx=tx||{calls:clone(holeDimensions),locations:clone(holeLocations),points:clone(pointDimensions),
      auxiliary:clone(auxiliaryViews),section:clone(section),sketch:clone(drawingSketch),pendingParents:{},changes:0};
    const dialog=document.createElement('dialog');dialog.dataset.referenceRepair='true';
    dialog.setAttribute('aria-label','Repair drawing references');
    dialog.style.cssText='width:min(90vw,640px);background:#20282c;color:#eee;border:1px solid #617568;border-radius:6px;padding:16px';
    const title=document.createElement('h3');title.textContent='Repair drawing references';
    const help=document.createElement('p');help.textContent='Stage all repairs, then validate the entire drawing once. If multiple auxiliary parents are stale, replace them before repairing dimension witnesses. Cancel discards every staged change.';
    const state=document.createElement('p');state.setAttribute('role','status');
    state.textContent=tx.changes+' repair operation(s) staged. '+Object.keys(tx.pendingParents).length+' auxiliary source(s) need dependent witness review.';
    const enter=fn=>{dialog.close();dialog.remove();fn();};
    const aux=btn('Stage auxiliary source repair',()=>enter(()=>repairAuxiliarySource(tx)));
    const cuts=btn('Stage section reference repair',()=>enter(()=>repairSectionReferences(tx)));
    const construction=btn('Stage construction reference repair',()=>enter(()=>repairConstructionReferences(tx)));
    const holes=btn('Stage hole reference repair',()=>enter(()=>repairHoleReferences(null,tx)));
    const points=btn('Stage point reference repair',()=>enter(()=>repairPointReferences(null,null,tx)));
    const apply=btn('Validate and apply all repairs',async()=>{
      if(busy||!tx.changes||Object.keys(tx.pendingParents).length)return;
      for(const b of [aux,cuts,construction,holes,points,apply,cancel])b.disabled=true;
      const ok=await refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,tx.section,detail,breakView,
        tx.calls,tx.locations,tx.points,!sourceStale,viewOffsets,balloonPositions,tx.auxiliary,tx.sketch);
      if(ok){dialog.close();note.textContent='All drawing repairs applied; review and save.';}
      else{state.textContent='Full validation failed: '+note.textContent+'. Staged edits retained; repair remaining references.';sync();}
    });
    const cancel=btn('Discard all staged repairs',()=>dialog.close());
    function sync(){
      aux.disabled=!tx.auxiliary.some(a=>a.kind==='inclined');
      cuts.disabled=!(tx.section?.source_reference||tx.auxiliary.some(a=>a.kind==='section'&&a.spec.source_reference));
      construction.disabled=!tx.sketch.some(s=>s.refs.some(r=>!r.point_in));
      holes.disabled=!(tx.calls.length||tx.locations.length);
      points.disabled=!tx.points.some(d=>d.direction!=='circle_diameter');
      apply.disabled=!tx.changes||Object.keys(tx.pendingParents).length>0;cancel.disabled=false;
    }
    dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    const controls=document.createElement('div');controls.style.cssText='display:flex;gap:8px;flex-wrap:wrap';
    controls.append(aux,cuts,construction,holes,points,apply,cancel);dialog.append(title,help,state,controls);overlay.append(dialog);sync();dialog.showModal();
  }
  async function repairConstructionReferences(tx){
    if(busy||closed||dragging||!last||overlay.querySelector('[data-reference-repair]'))return;
    const staged=clone(tx.sketch),eligible=staged.filter(s=>s.refs.some(r=>!r.point_in));
    if(!eligible.length){repairAllReferences(tx);return;}
    busy=true;syncHistory();let data;
    try{
      // Omit dependent views/dimensions so that stale construction witnesses
      // cannot block the source selection preview. No authored rows are removed.
      data=await (await call('DRAWING_PREVIEW',{...options(),section:null,detail:null,break_view:null,auxiliary_views:[],dimensions:[],annotations:[],drawing_sketch:[],point_dimensions:[],hole_dimensions:[],hole_locations:[]})).json();
    }catch(err){busy=false;syncHistory();note.textContent='Cannot prepare construction repair: '+err.message;repairAllReferences(tx);return;}
    busy=false;syncHistory();if(closed)return;
    const parsed=new DOMParser().parseFromString(data.svg,'image/svg+xml');
    if(parsed.querySelector('parsererror')){note.textContent='Invalid construction repair projection';repairAllReferences(tx);return;}
    const dialog=document.createElement('dialog');dialog.dataset.referenceRepair='true';dialog.setAttribute('aria-label','Repair construction references');
    dialog.style.cssText='width:min(95vw,1100px);max-height:95vh;background:#20282c;color:#eee;border:1px solid #617568;border-radius:6px;padding:12px;overflow:auto';
    const title=document.createElement('h3');title.textContent='Repair construction references';
    const select=document.createElement('select');select.setAttribute('aria-label','Construction entity to repair');
    eligible.forEach(s=>{const o=document.createElement('option');o.value=s.id;o.textContent=s.kind.replaceAll('_',' ')+' · '+s.view+' · '+s.id;select.append(o);});
    const field=document.createElement('select');field.setAttribute('aria-label','Construction reference to replace');
    const msg=document.createElement('p');msg.setAttribute('role','status');
    const svg=document.importNode(parsed.documentElement,true);svg.dataset.constructionRepairProjection='true';
    svg.style.cssText='display:block;width:100%;height:auto;background:white;cursor:crosshair';
    const layer=document.createElementNS(NS,'g');layer.setAttribute('pointer-events','none');svg.append(layer);
    const active=()=>eligible.find(s=>s.id===select.value);
    const changed=new Set();
    const key=()=>JSON.stringify([active().id,Number(field.value)]);
    function targets(){
      const s=active();
      return (data.point_targets||[]).filter(t=>t.view===s.view&&!t.sketch&&
        (['virtual_sharp','centerline'].includes(s.kind)?t.edge&&t.kind==='midpoint':
          s.kind==='bolt_circle'?t.kind==='circle_center':true));
    }
    function redraw(){
      layer.replaceChildren();
      for(const t of targets()){
        const el=document.createElementNS(NS,'circle');
        const chosen=canonical(pointReference(t))===canonical(active().refs[Number(field.value)]);
        for(const [k,v] of Object.entries({cx:t.point[0],cy:t.point[1],r:.035,fill:chosen?'#e09b12':'#d7ebff',stroke:'#147fbc','stroke-width':'.012'}))el.setAttribute(k,v);
        layer.append(el);
      }
      for(const o of field.options)o.textContent=(changed.has(JSON.stringify([active().id,Number(o.value)]))?'STAGED · ':'')+'Witness '+(Number(o.value)+1);
      stage.disabled=!changed.size;msg.textContent=changed.size+' replacement(s) staged. Select geometry in '+active().view+'.';
    }
    function fields(){
      field.replaceChildren();active().refs.forEach((r,i)=>{
        if(r.point_in)return;
        const o=document.createElement('option');o.value=String(i);field.append(o);
      });redraw();
    }
    svg.addEventListener('click',e=>{
      if(e.button!==0)return;
      const m=svg.getScreenCTM();if(!m)return;
      const q=new DOMPoint(e.clientX,e.clientY).matrixTransform(m.inverse());
      const hits=targets().map(t=>({t,d:Math.hypot(t.point[0]-q.x,t.point[1]-q.y)})).sort((a,b)=>a.d-b.d);
      if(!hits.length||hits[0].d>12/Math.max(.001,Math.hypot(m.a,m.b))){msg.textContent='Select a highlighted native witness.';return;}
      const coincident=hits.filter(h=>Math.hypot(h.t.point[0]-hits[0].t.point[0],h.t.point[1]-hits[0].t.point[1])<1e-7);
      const distinct=new Map(coincident.map(h=>[canonical(pointReference(h.t)),h.t]));
      const persistent=[...distinct.values()].filter(t=>t.native_edge||t.native_slot||t.feature_id);
      const choice=distinct.size===1?[...distinct.values()][0]:persistent.length===1?persistent[0]:null;
      if(!choice){msg.textContent='Ambiguous witness. Choose a different point or edge midpoint.';return;}
      active().refs[Number(field.value)]=pointReference(choice);changed.add(key());redraw();
    });
    const back=()=>{dialog.close();dialog.remove();repairAllReferences(tx);};
    const stage=btn('Stage repaired construction references',()=>{if(!changed.size)return;tx.sketch=staged;tx.changes++;back();});
    const cancel=btn('Return without staging',back);
    select.onchange=fields;field.onchange=redraw;
    dialog.addEventListener('cancel',e=>{e.preventDefault();back();});
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    dialog.append(title,select,field,stage,cancel,msg,svg);overlay.append(dialog);fields();dialog.showModal();
  }
  async function repairSectionReferences(tx){
    if(busy||closed||dragging||!last||overlay.querySelector('[data-reference-repair]'))return;
    const choices=[...(tx.section?.source_reference?[{label:'A-A',spec:tx.section,index:-1}]:[]),
      ...tx.auxiliary.flatMap((a,index)=>a.kind==='section'&&a.spec.source_reference?[{label:a.label+'-'+a.label,spec:a.spec,index}]:[])];
    if(!choices.length){repairAllReferences(tx);return;}
    busy=true;syncHistory();let data;
    try{
      data=await (await call('DRAWING_PREVIEW',{...options(),section:null,detail:null,break_view:null,auxiliary_views:[],dimensions:[],annotations:[],drawing_sketch:[],point_dimensions:[],hole_dimensions:[],hole_locations:[]})).json();
    }catch(err){busy=false;syncHistory();note.textContent='Cannot prepare section repair: '+err.message;repairAllReferences(tx);return;}
    busy=false;syncHistory();if(closed)return;
    const parsed=new DOMParser().parseFromString(data.svg,'image/svg+xml');
    if(parsed.querySelector('parsererror')){note.textContent='Invalid repair projection';repairAllReferences(tx);return;}
    const dialog=document.createElement('dialog');dialog.dataset.referenceRepair='true';dialog.setAttribute('aria-label','Repair section references');
    dialog.style.cssText='width:min(95vw,1100px);max-height:95vh;background:#20282c;color:#eee;border:1px solid #617568;border-radius:6px;padding:12px;overflow:auto';
    const title=document.createElement('h3');title.textContent='Repair section references';
    const select=document.createElement('select');select.setAttribute('aria-label','Section to repair');
    choices.forEach((c,i)=>{const o=document.createElement('option');o.value=String(i);o.textContent=c.label+' ('+c.spec.view+')';select.append(o);});
    const message=document.createElement('p');message.setAttribute('role','status');
    const svg=document.importNode(parsed.documentElement,true);svg.dataset.sectionRepairProjection='true';
    svg.style.cssText='display:block;width:100%;height:auto;background:white;cursor:crosshair';
    const layer=document.createElementNS(NS,'g');layer.setAttribute('pointer-events','none');svg.append(layer);
    const parent={FRONT:'TOP',RIGHT:'TOP',TOP:'FRONT'};
    const active=()=>choices[Number(select.value)];
    const targets=()=>data.point_targets.filter(t=>t.view===parent[active().spec.view]&&(t.native_edge||t.native_slot||t.feature_id));
    let chosen=null;
    function redraw(){
      layer.replaceChildren();
      for(const t of targets()){
        const el=document.createElementNS(NS,'circle');el.setAttribute('cx',t.point[0]);el.setAttribute('cy',t.point[1]);el.setAttribute('r','.035');el.setAttribute('fill',chosen===t?'#e09b12':'#d7ebff');el.setAttribute('stroke','#147fbc');el.setAttribute('stroke-width','.012');layer.append(el);
      }
      stage.disabled=!chosen;
      message.textContent=chosen?'Replacement selected. Stage it to return to the repair transaction.':'Select a persistent native point in the '+parent[active().spec.view]+' view.';
    }
    svg.addEventListener('click',e=>{
      if(e.button!==0)return;
      const m=svg.getScreenCTM();if(!m)return;
      const q=new DOMPoint(e.clientX,e.clientY).matrixTransform(m.inverse());
      const hits=targets().map(t=>({t,d:Math.hypot(t.point[0]-q.x,t.point[1]-q.y)})).sort((a,b)=>a.d-b.d);
      chosen=null;
      if(hits.length&&hits[0].d<=12/Math.max(.001,Math.hypot(m.a,m.b))){
        const closest=hits.filter(h=>Math.hypot(h.t.point[0]-hits[0].t.point[0],h.t.point[1]-hits[0].t.point[1])<1e-7);
        const distinct=new Map(closest.map(h=>[canonical(pointReference(h.t)),h.t]));
        if(distinct.size===1)chosen=[...distinct.values()][0];
      }
      redraw();if(!chosen)message.textContent='Select an unambiguous native witness.';
    });
    const back=()=>{dialog.close();dialog.remove();repairAllReferences(tx);};
    const stage=btn('Stage repaired section reference',()=>{
      if(!chosen)return;
      const c=active(),f=data.view_frames[chosen.view],axis=c.spec.view==='RIGHT'?0:1;
      const offset=(axis===0?chosen.point[0]-f.origin[0]:f.origin[1]-chosen.point[1])/f.scale;
      const spec={...c.spec,source_reference:pointReference(chosen),offset_in:offset};
      if(c.index===-1)tx.section=spec;else tx.auxiliary[c.index]={...tx.auxiliary[c.index],spec};
      tx.changes++;back();
    });
    const cancel=btn('Return without staging',back);
    select.onchange=()=>{chosen=null;redraw();};
    dialog.addEventListener('cancel',e=>{e.preventDefault();back();});
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    dialog.append(title,select,stage,cancel,message,svg);overlay.append(dialog);redraw();dialog.showModal();
  }
  async function repairHoleReferences(preferredId=null,tx=null){
    if(busy||closed||dragging||!last||!((tx?.calls||holeDimensions).length||(tx?.locations||holeLocations).length)||overlay.querySelector('[data-reference-repair]'))return;
    cancelSnap();closeMenu();busy=true;syncHistory();
    let data;
    try{
      data=await (await call('DRAWING_PREVIEW',{...options(),...(tx?{section:tx.section,drawing_sketch:tx.sketch}:{}),auxiliary_views:tx?.auxiliary||auxiliaryViews,point_dimensions:[],hole_dimensions:[],hole_locations:[]},tx?.points||pointDimensions,{callouts:tx?.calls||holeDimensions,locations:tx?.locations||holeLocations})).json();
      if(closed)return;
    }catch(err){note.textContent='Cannot prepare hole repair: '+err.message;busy=false;syncHistory();if(tx)repairAllReferences(tx);return;}
    finally{busy=false;syncHistory();}
    const parsed=new DOMParser().parseFromString(data.svg,'image/svg+xml');
    if(parsed.querySelector('parsererror')){note.textContent='Invalid repair projection';return;}
    holeIssues=data.hole_reference_issues||[];referenceIssues=data.point_reference_issues||[];updateSourceState();renderBrowser(last);
    const calls=clone(tx?.calls||holeDimensions),locations=clone(tx?.locations||holeLocations);
    const entries=[...calls.map(d=>({d,kind:'callouts'})),...locations.map(d=>({d,kind:'locations'}))];
    const dialog=document.createElement('dialog');dialog.dataset.referenceRepair='true';dialog.setAttribute('aria-label','Repair hole references');
    dialog.style.cssText='width:min(95vw,1100px);max-height:95vh;background:#20282c;color:#eee;border:1px solid #617568;border-radius:6px;padding:12px;overflow:auto';
    const title=document.createElement('h3');title.textContent='Repair hole references';
    const help=document.createElement('p');help.textContent='Choose the callout or location, then its broken reference. Click a highlighted rim or datum edge on the current drawing. Tolerances and characteristic IDs are retained.';
    const controls=document.createElement('div');controls.style.cssText='display:flex;gap:8px;flex-wrap:wrap';
    const dim=document.createElement('select');dim.setAttribute('aria-label','Hole dimension to repair');
    const field=document.createElement('select');field.setAttribute('aria-label','Hole reference to replace');
    const message=document.createElement('p');message.setAttribute('role','status');
    const issues=document.createElement('ul');issues.dataset.holeRepairIssues='true';
    const svg=document.importNode(parsed.documentElement,true);svg.style.cssText='display:block;width:100%;height:auto;background:white;cursor:crosshair';
    svg.dataset.holeRepairProjection='true';svg.setAttribute('aria-label','Current hole geometry');
    const layer=document.createElementNS(NS,'g');svg.append(layer);
    const changed=new Set(),targets=data.snap_targets||[];
    const key=(id,f)=>JSON.stringify([id,f]);
    const active=()=>entries.find(e=>e.d.id===dim.value);
    const isBroken=(id,f)=>holeIssues.some(i=>i.id===id&&i.field===f)&&!changed.has(key(id,f));
    const label=f=>f.startsWith('members:')?'Group member '+(Number(f.split(':')[1])+1):f==='feature_id'?'Primary hole / leader':f==='target_id'?'Spacing target':'Datum edge';
    const rim=(fid,role='bore')=>targets.find(t=>t.feature_id===fid&&t.role===role);
    function fields(){
      const {d,kind}=active();field.replaceChildren();
      const names=kind==='callouts'&&d.members?d.members.map((_,i)=>'members:'+i):
        kind==='locations'?['feature_id',d.kind==='spacing'?'target_id':'datum']:['feature_id'];
      for(const f of names){const o=document.createElement('option');o.value=f;o.textContent=(isBroken(d.id,f)||f==='members:0'&&isBroken(d.id,'feature_id')?'BROKEN · ':'')+label(f);field.append(o);}
      const next=names.find(f=>isBroken(d.id,f)||f==='members:0'&&isBroken(d.id,'feature_id'));if(next)field.value=next;
      redraw();
    }
    for(const {d,kind} of entries){const o=document.createElement('option');o.value=d.id;o.textContent=(holeIssues.some(i=>i.id===d.id)?'BROKEN · ':'')+(kind==='callouts'?'Callout':'Location')+' · '+d.id;dim.append(o);}
    dim.value=entries.some(e=>e.d.id===preferredId)?preferredId:(entries.find(e=>holeIssues.some(i=>i.id===e.d.id))||entries[0]).d.id;
    function candidates(){
      const {d,kind}=active(),f=field.value,primary=rim(d.feature_id,d.role||'bore');
      if(f==='datum')return (primary?.datum_edges||[]).filter(e=>e.axis===d.axis).map(e=>({edge:e}));
      return targets.filter(t=>{
        if(f.startsWith('members:')){
          const n=Number(f.split(':')[1]);
          if(t.role!=='bore'||d.members.some((id,i)=>i!==n&&id===t.feature_id))return false;
          if(n>0&&primary&&(t.view!==primary.view||Math.abs(t.diameter_in-primary.diameter_in)>1e-5/25.4))return false;
        }else if(f==='target_id'){
          if(t.feature_id===d.feature_id||primary&&t.view!==primary.view||t.role!==(d.target_role||'bore'))return false;
        }else if(t.role!==(d.role||'bore'))return false;
        if(kind==='locations'&&!t.axes.includes(d.axis))return false;
        if(kind==='callouts'&&d.manufacturing){
          const names=['depth_in','head_diameter_in','head_depth_in','included_angle_deg'].filter(k=>k in (t.manufacturing||{}));
          if(!t.manufacturing||canonical(names.sort())!==canonical(Object.keys(d.manufacturing).sort()))return false;
        }
        return true;
      }).map(t=>({rim:t}));
    }
    function redraw(){
      layer.replaceChildren();
      for(const c of candidates()){
        const el=document.createElementNS(NS,c.edge?'line':'circle');
        const attrs=c.edge?{x1:c.edge.points[0][0],y1:c.edge.points[0][1],x2:c.edge.points[1][0],y2:c.edge.points[1][1]}:{cx:c.rim.center[0],cy:c.rim.center[1],r:c.rim.radius};
        for(const [k,v] of Object.entries({...attrs,stroke:'#147fbc','stroke-width':'.025',fill:'none','pointer-events':'none'}))el.setAttribute(k,v);layer.append(el);
      }
      issues.replaceChildren();
      for(const i of holeIssues){const li=document.createElement('li');li.dataset.holeIssueId=i.id;li.textContent=(changed.has(key(i.id,i.field))?'STAGED · ':'BROKEN · ')+i.id+' / '+i.field+': '+i.message;issues.append(li);}
      apply.disabled=!changed.size;message.textContent=changed.size+' reference(s) staged. Click highlighted geometry.';
    }
    function click(e){
      if(busy||e.button!==0)return;
      const m=svg.getScreenCTM();if(!m)return;
      const q=new DOMPoint(e.clientX,e.clientY).matrixTransform(m.inverse());
      const dist=p=>Math.hypot(p[0]-q.x,p[1]-q.y);
      function edgeDistance(edge){const [a,b]=edge.points,dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,((q.x-a[0])*dx+(q.y-a[1])*dy)/(dx*dx+dy*dy||1)));return dist([a[0]+dx*t,a[1]+dy*t]);}
      const hits=candidates().map(c=>({c,d:c.edge?edgeDistance(c.edge):Math.min(dist(c.rim.center),Math.abs(dist(c.rim.center)-c.rim.radius))})).sort((a,b)=>a.d-b.d);
      if(!hits.length||hits[0].d>12/Math.max(.001,Math.hypot(m.a,m.b))){message.textContent='Click an eligible rim or datum edge.';return;}
      if(hits.length>1&&Math.abs(hits[0].d-hits[1].d)<1e-7){message.textContent='Ambiguous overlapping geometry; choose a different visible rim point.';return;}
      const {d}=active(),f=field.value,c=hits[0].c;
      if(f==='datum')d.datum=c.edge.datum;
      else if(f.startsWith('members:')){const i=Number(f.split(':')[1]);d.members[i]=c.rim.feature_id;if(i===0){d.feature_id=c.rim.feature_id;changed.add(key(d.id,'feature_id'));}}
      else d[f]=c.rim.feature_id;
      changed.add(key(d.id,f));fields();
    }
    const apply=btn(tx?'Stage repaired hole references':'Apply repaired hole references',async()=>{
      if(busy||!changed.size)return;
      if(tx){tx.calls=calls;tx.locations=locations;tx.changes++;dialog.close();dialog.remove();repairAllReferences(tx);return;}
      apply.disabled=cancel.disabled=dim.disabled=field.disabled=true;
      const ok=await refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,calls,locations,pointDimensions,!sourceStale);
      if(ok){dialog.close();note.textContent='Hole references repaired; review and save.';}
      else{message.textContent='Repair not accepted: '+note.textContent;apply.disabled=cancel.disabled=dim.disabled=field.disabled=false;}
    });
    const cancel=btn(tx?'Return without staging':'Cancel hole repair',()=>{dialog.close();if(tx){dialog.remove();repairAllReferences(tx);}});
    dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    controls.append(dim,field,apply,cancel);dialog.append(title,help,controls,message,issues,svg);overlay.append(dialog);
    dim.onchange=fields;field.onchange=redraw;svg.addEventListener('click',click);
    fields();dialog.showModal();
  }
  async function repairAuxiliarySource(tx=null){
    if(busy||closed||dragging||!last||overlay.querySelector('[data-reference-repair]'))return;
    const inclined=(tx?.auxiliary||auxiliaryViews).filter(a=>a.kind==='inclined');
    if(!inclined.length)return;
    cancelSnap();closeMenu();busy=true;syncHistory();
    let data;
    try{
      // A stale auxiliary cannot itself be rendered. Use only the fresh
      // orthographic projection to select a replacement parent edge.
      data=await (await call('DRAWING_PREVIEW',{...options(),auxiliary_views:[],point_dimensions:[],hole_dimensions:[],hole_locations:[],drawing_sketch:[],dimensions:[]})).json();
      if(closed)return;
    }catch(err){note.textContent='Cannot prepare auxiliary source repair: '+err.message;busy=false;syncHistory();if(tx)repairAllReferences(tx);return;}
    finally{busy=false;syncHistory();}
    const parsed=new DOMParser().parseFromString(data.svg,'image/svg+xml');
    if(parsed.querySelector('parsererror')){note.textContent='Invalid repair projection';return;}
    const dialog=document.createElement('dialog');dialog.dataset.referenceRepair='true';dialog.setAttribute('aria-label','Repair auxiliary source');
    dialog.style.cssText='width:min(95vw,1100px);max-height:95vh;background:#20282c;color:#eee;border:1px solid #617568;border-radius:6px;padding:12px;overflow:auto';
    const heading=document.createElement('h3');heading.textContent='Repair auxiliary source';
    const help=document.createElement('p');help.textContent='Choose an auxiliary view, then select its replacement straight parent edge. Dependent dimensions must be explicitly reselected.';
    const select=document.createElement('select');select.setAttribute('aria-label','Auxiliary view to repair');
    for(const a of inclined){const o=document.createElement('option');o.value=a.label;o.textContent='AUXILIARY '+a.label;select.append(o);}
    const message=document.createElement('p');message.setAttribute('role','status');
    const svg=document.importNode(parsed.documentElement,true);svg.dataset.auxiliaryRepairProjection='true';
    svg.style.cssText='display:block;width:100%;height:auto;background:white;cursor:crosshair';
    const layer=document.createElementNS(NS,'g');layer.setAttribute('pointer-events','none');svg.append(layer);
    const candidates=(data.point_targets||[]).filter(t=>t.kind==='midpoint'&&Array.isArray(t.edge)&&data.view_frames[t.view]).map(t=>{
      const f=data.view_frames[t.view];return {view:t.view,edge:t.edge,points:t.edge.map(([x,y])=>[f.origin[0]+x*f.scale/25.4,f.origin[1]-y*f.scale/25.4])};
    });
    let selected=null;
    function redraw(){
      layer.replaceChildren();apply.disabled=!selected||busy;
      if(!selected)return;
      const [a,b]=selected.points,e=document.createElementNS(NS,'line');
      for(const [k,v] of Object.entries({x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:'#e09b12','stroke-width':'.035'}))e.setAttribute(k,v);
      layer.append(e);
    }
    svg.addEventListener('click',e=>{
      if(busy||e.button!==0)return;
      const m=svg.getScreenCTM();if(!m)return;
      const q=new DOMPoint(e.clientX,e.clientY).matrixTransform(m.inverse());
      const hits=candidates.map(c=>{const [a,b]=c.points,dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,((q.x-a[0])*dx+(q.y-a[1])*dy)/(dx*dx+dy*dy)));return {c,d:Math.hypot(q.x-a[0]-t*dx,q.y-a[1]-t*dy)};}).sort((a,b)=>a.d-b.d);
      selected=hits.length&&hits[0].d<=10/Math.max(.001,Math.hypot(m.a,m.b))&&!(hits.length>1&&Math.abs(hits[0].d-hits[1].d)<1e-7)?hits[0].c:null;
      message.textContent=selected?'Selected '+selected.view+' edge. Continue to validate.':'Select an unambiguous visible straight edge.';
      redraw();
    });
    const apply=btn(tx?'Stage auxiliary parent':'Continue auxiliary repair',async()=>{
      if(!selected||busy)return;
      const old=inclined.find(a=>a.label===select.value),view='AUXILIARY '+old.label;
      const spec={view:selected.view,edge:clone(selected.edge),reverse:old.spec.reverse};
      const next=(tx?.auxiliary||auxiliaryViews).map(a=>a.label===old.label?{...a,spec}:a);
      const dependent=(tx?.points||pointDimensions).filter(d=>d.view===view);
      if(tx){tx.auxiliary=next;if(dependent.length)tx.pendingParents[view]=spec;tx.changes++;dialog.close();dialog.remove();repairAllReferences(tx);return;}
      if(!dependent.length){
        apply.disabled=cancel.disabled=select.disabled=true;
        const ok=await refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,holeDimensions,holeLocations,pointDimensions,!sourceStale,viewOffsets,balloonPositions,next);
        if(ok){dialog.close();note.textContent='Auxiliary source repaired; review and save.';}
        else{message.textContent=note.textContent;apply.disabled=cancel.disabled=select.disabled=false;}
        return;
      }
      busy=true;syncHistory();apply.disabled=cancel.disabled=select.disabled=true;
      let preview;
      try{
        preview=await (await call('DRAWING_PREVIEW',{...options(),auxiliary_views:next,point_dimensions:[]},pointDimensions)).json();
        if(closed)return;
      }catch(err){message.textContent=err.message;apply.disabled=cancel.disabled=select.disabled=false;return;}
      finally{busy=false;syncHistory();}
      dialog.close();dialog.remove();
      await repairPointReferences(dependent[0].id,{preview,next,view,spec});
    });
    const cancel=btn(tx?'Return without staging':'Cancel auxiliary repair',()=>{dialog.close();if(tx){dialog.remove();repairAllReferences(tx);}});
    apply.disabled=true;
    select.onchange=()=>{selected=null;redraw();};
    dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    const controls=document.createElement('div');controls.style.cssText='display:flex;gap:8px;align-items:center';controls.append(select,apply,cancel);
    dialog.append(heading,help,controls,message,svg);overlay.append(dialog);dialog.showModal();
  }
  async function repairPointReferences(preferredId=null,auxRepair=null,tx=null){
    if(busy||closed||dragging||!last||!pointDimensions.length||overlay.querySelector('[data-reference-repair]'))return;
    const eligible=(tx?.points||pointDimensions).filter(d=>d.direction!=='circle_diameter');
    if(!eligible.length){note.textContent='No supported point or angular dimensions to repair';return;}
    cancelSnap();closeMenu();busy=true;syncHistory();
    let data;
    try{
      // Omit only projected point dimensions. Never replace the real drawing
      // with this incomplete preview or allow it into manufacturing exports.
      data=auxRepair?auxRepair.preview:await (await call('DRAWING_PREVIEW',{...options(),...(tx?{section:tx.section,auxiliary_views:tx.auxiliary,drawing_sketch:tx.sketch,hole_dimensions:[],hole_locations:[]}:{}),point_dimensions:[]},tx?.points||pointDimensions)).json();
      if(closed)return;
    }catch(err){note.textContent='Cannot prepare repair geometry: '+err.message;busy=false;syncHistory();if(tx)repairAllReferences(tx);return;}
    finally{busy=false;syncHistory();}
    const parsed=new DOMParser().parseFromString(data.svg,'image/svg+xml');
    if(parsed.querySelector('parsererror')){note.textContent='Invalid repair projection';return;}
    referenceIssues=data.point_reference_issues||[];updateSourceState();renderBrowser(last);
    const staged=clone(tx?.points||pointDimensions),changedFields=new Set(),required=new Set();
    const parents=tx?tx.pendingParents:auxRepair?{[auxRepair.view]:auxRepair.spec}:{};
    for(const d of staged.filter(d=>Object.hasOwn(parents,d.view))){
      d.auxiliary_ref=clone(parents[d.view]);
      for(const field of (d.direction==='angular'?['vertex','first','second']:['first','second'])){
        required.add(JSON.stringify([d.id,field]));
        if(!referenceIssues.some(i=>i.id===d.id&&i.field===field))referenceIssues.push({id:d.id,field,message:'Reselect witness after changing auxiliary source'});
      }
    }
    const dialog=document.createElement('dialog');dialog.dataset.referenceRepair='true';
    dialog.setAttribute('aria-label','Repair dimension references');
    dialog.style.cssText='width:min(95vw,1100px);max-height:95vh;background:#20282c;color:#eee;border:1px solid #617568;border-radius:6px;padding:12px;overflow:auto';
    const heading=document.createElement('h3');heading.textContent='Repair dimension references';
    const info=document.createElement('p');info.textContent='Select a dimension and the reference to replace, then click its new point on the current geometry. Other settings are retained.';
    const controls=document.createElement('div');controls.style.cssText='display:flex;gap:8px;flex-wrap:wrap;align-items:center';
    const dim=document.createElement('select');dim.setAttribute('aria-label','Dimension to repair');
    for(const d of eligible){const o=document.createElement('option');o.value=d.id;const count=referenceIssues.filter(i=>i.id===d.id).length;o.textContent=(count?'BROKEN ('+count+') · ':'')+d.view+' · '+d.direction+' · '+d.id;dim.append(o);}
    dim.value=eligible.some(d=>d.id===preferredId)?preferredId:(eligible.find(d=>referenceIssues.some(i=>i.id===d.id))||eligible[0]).id;
    const field=document.createElement('select');field.setAttribute('aria-label','Reference to replace');
    const message=document.createElement('p');message.setAttribute('role','status');
    const svg=document.importNode(parsed.documentElement,true);svg.style.cssText='display:block;width:100%;height:auto;background:white;cursor:crosshair';
    svg.dataset.repairProjection='true';svg.setAttribute('aria-label','Current source geometry for reference repair');
    const layer=document.createElementNS(NS,'g');layer.dataset.repairSnapOverlay='true';svg.append(layer);
    const pending=new Set();
    const issueFor=(id,key)=>referenceIssues.find(i=>i.id===id&&i.field===key);
    const fieldKey=(id,key)=>JSON.stringify([id,key]);
    const unresolved=(id,key)=>issueFor(id,key)&&!changedFields.has(fieldKey(id,key));
    const diagnostics=document.createElement('ul');diagnostics.dataset.repairIssues='true';diagnostics.style.cssText='margin:4px 0;padding-left:22px;color:#ffd27a';
    const active=()=>staged.find(d=>d.id===dim.value);
    const keys=d=>d.direction==='angular'?['vertex','first','second']:['first','second'];
    function targets(){return (data.point_targets||[]).filter(r=>r.view===active().view);}
    function drawTargets(){
      layer.replaceChildren();
      const current=active(),ref=current[field.value];
      for(const r of targets()){
        const marker=document.createElementNS(NS,'circle');
        marker.setAttribute('cx',r.point[0]);marker.setAttribute('cy',r.point[1]);marker.setAttribute('r','.035');
        marker.setAttribute('stroke','#147fbc');marker.setAttribute('stroke-width','.012');
        marker.setAttribute('fill',canonical(pointReference(r))===canonical(ref)?'#e09b12':'#e6f5ff');
        marker.setAttribute('pointer-events','none');layer.append(marker);
      }
      apply.disabled=!pending.size||[...required].some(k=>!changedFields.has(k));
      diagnostics.replaceChildren();
      for(const issue of referenceIssues){const li=document.createElement('li');li.dataset.issueField=issue.field;li.dataset.issueId=issue.id;const stagedField=changedFields.has(fieldKey(issue.id,issue.field));li.textContent=(stagedField?'STAGED · ':'BROKEN · ')+issue.id+' / '+issue.field+': '+issue.message;li.style.color=stagedField?'#a7cfa3':'#ffd27a';diagnostics.append(li);}
      for(const o of field.options){const key=o.value;o.textContent=(unresolved(current.id,key)?'BROKEN · ':changedFields.has(fieldKey(current.id,key))?'STAGED · ':'')+(key==='vertex'?'Angle vertex':key==='first'?'First witness point':'Second witness point');}
      message.textContent=pending.size+' dimension(s) staged. Select a replacement point in '+current.view+'.';
    }
    function fields(){
      field.replaceChildren();
      for(const k of keys(active())){const o=document.createElement('option');o.value=k;o.textContent=k==='vertex'?'Angle vertex':k==='first'?'First witness point':'Second witness point';field.append(o);}
      const firstBroken=keys(active()).find(k=>unresolved(active().id,k));if(firstBroken)field.value=firstBroken;
      drawTargets();
    }
    function selectPoint(e){
      if(e.button!==0||busy)return;
      const matrix=svg.getScreenCTM();if(!matrix)return;
      const q=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse());
      const hits=targets().map(r=>({r,d:Math.hypot(r.point[0]-q.x,r.point[1]-q.y)})).sort((a,b)=>a.d-b.d);
      const radius=12/Math.max(.001,Math.hypot(matrix.a,matrix.b));
      if(!hits.length||hits[0].d>radius){message.textContent='Select a visible snap marker.';return;}
      // Coincident endpoints are common at corners. Prefer a persistent
      // reference, then retain the existing deterministic projection order.
      const coincident=hits.filter(h=>Math.hypot(h.r.point[0]-hits[0].r.point[0],h.r.point[1]-hits[0].r.point[1])<1e-7);
      const r=(coincident.find(h=>h.r.native_edge||h.r.native_slot||h.r.feature_id)||hits[0]).r;
      const d=active();d[field.value]=pointReference(r);pending.add(d.id);changedFields.add(fieldKey(d.id,field.value));const next=keys(d).find(k=>unresolved(d.id,k));if(next)field.value=next;drawTargets();
    }
    const apply=btn(tx?'Stage repaired point references':'Apply repaired references',async()=>{
      if(busy||!pending.size||[...required].some(k=>!changedFields.has(k)))return;
      if(tx){tx.points=staged;tx.pendingParents={};tx.changes++;dialog.close();dialog.remove();repairAllReferences(tx);return;}
      apply.disabled=cancel.disabled=dim.disabled=field.disabled=true;
      const ok=await refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,
        holeDimensions,holeLocations,staged,!sourceStale,viewOffsets,balloonPositions,auxRepair?.next||auxiliaryViews);
      if(ok){dialog.close();note.textContent='Drawing references repaired; review and save.';}
      else{message.textContent='Repair not accepted: '+note.textContent+'. Repair remaining references and retry.';apply.disabled=cancel.disabled=dim.disabled=field.disabled=false;}
    });
    const cancel=btn(tx?'Return without staging':'Cancel repair',()=>{dialog.close();if(tx){dialog.remove();repairAllReferences(tx);}});
    dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    controls.append(dim,field,apply,cancel);dialog.append(heading,info,controls,message,diagnostics,svg);overlay.append(dialog);
    dim.onchange=fields;field.onchange=drawTargets;svg.addEventListener('click',selectPoint);
    fields();dialog.showModal();
  }
  function pointDialog(id=null,requestedDirection=null,circleId=null){
    if(!last||busy||closed)return;
    cancelSnap();closeMenu();
    const old=pointDimensions.find(d=>d.id===id);
    const automatic=requestedDirection==='auto';
    const choice=requestedDirection||(old?.direction==='circle_diameter'?'circle_diameter':old?.direction==='angular'?'angular':prompt('Dimension direction: horizontal, vertical, aligned',old?.direction||'aligned'));
    if(choice===null)return;
    let direction=automatic?'aligned':choice.trim().toLowerCase();
    if(!['horizontal','vertical','aligned','angular','circle_diameter'].includes(direction)){note.textContent='Invalid dimension direction';return;}
    const svg=paper.querySelector('svg'),diameter=direction==='circle_diameter';
    const refs=(last.point_targets||[]).filter(r=>!diameter||(r.sketch&&(!circleId||r.sketch===circleId)&&['bolt_circle','construction_circle'].includes(drawingSketch.find(s=>s.id===r.sketch)?.kind)&&[1,2,3,4].includes(r.t)));
    if(!refs.length){note.textContent='No eligible visible edge or semicircle snaps';return;}
    const layer=document.createElementNS(NS,'g');layer.dataset.snapOverlay='true';svg.append(layer);
    const cursor=svg.style.cursor;svg.style.cursor='crosshair';
    let first=null,second=null,vertex=null;
    const angular=direction==='angular';
    const point=e=>{const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());return [p.x,p.y];};
    const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
    const make=(tag,attrs)=>{const el=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));layer.append(el);return el;};
    function candidate(p){
      const tolerance=12/Math.max(.001,Math.hypot(svg.getScreenCTM().a,svg.getScreenCTM().b));
      const selected=[vertex,first,second].filter(Boolean);
      const opposite={1:2,2:1,3:4,4:3};
      const scored=refs.filter(r=>selected.every(s=>r.view===s.view&&dist(r.point,s.point)>1e-7)&&(!diameter||!first||r.sketch===first.sketch&&r.t===opposite[first.t])).map(r=>({r,d:dist(r.point,p)})).sort((a,b)=>a.d-b.d);
      return scored[0]?.d<=tolerance?scored[0].r:null;
    }
    const edgesByKey=new Map();if(automatic)for(const r of refs){if(!r.edge)continue;const k=r.view+':'+canonical(r.edge);let pair=edgesByKey.get(k);if(!pair){pair=[];edgesByKey.set(k,pair)}if(r.kind==='endpoint')pair.push(r)}
    function edgePair(p){
      if(!automatic||first)return null;
      const m=svg.getScreenCTM(),tol=9/Math.max(.001,Math.hypot(m.a,m.b));
      let best=null;
      for(const ends of edgesByKey.values()){
        if(ends.length!==2)continue;
        const a=ends[0].point,b=ends[1].point,dx=b[0]-a[0],dy=b[1]-a[1],l=dx*dx+dy*dy;
        if(l<1e-12)continue;
        const t=((p[0]-a[0])*dx+(p[1]-a[1])*dy)/l;
        if(t<.13||t>.87)continue;
        const d=dist(p,[a[0]+t*dx,a[1]+t*dy]);
        if(d<=tol&&(!best||d<best.d))best={ends,d};
      }
      return best?.ends||null;
    }
    function chooseDirection(p){if(!automatic||!first||!second)return;
      const a=first.point,b=second.point,dx=Math.abs(b[0]-a[0]),dy=Math.abs(b[1]-a[1]);
      if(dx<1e-8)direction='vertical';else if(dy<1e-8)direction='horizontal';else {
        const outsideX=p[0]<Math.min(a[0],b[0])||p[0]>Math.max(a[0],b[0]);
        const outsideY=p[1]<Math.min(a[1],b[1])||p[1]>Math.max(a[1],b[1]);
        direction=outsideY&&!outsideX?'horizontal':outsideX&&!outsideY?'vertical':'aligned';
      }
    }
    function redraw(p){
      layer.replaceChildren();
      if(p)chooseDirection(p);
      const pair=p?edgePair(p):null;
      if(pair)make('line',{x1:pair[0].point[0],y1:pair[0].point[1],x2:pair[1].point[0],y2:pair[1].point[1],stroke:'#147fbc','stroke-width':'.035','pointer-events':'none'});
      const hover=p&&!second?candidate(p):null;
      for(const r of refs){
        if((vertex||first)&&r.view!==(vertex||first).view)continue;
        const active=r===hover||r===vertex||r===first||r===second;
        const [x,y]=r.point,style={stroke:active?'#e09b12':'#2185c5','stroke-width':active?.025:.012,fill:'none','pointer-events':'none'};
        if(r.kind==='midpoint')make('path',{...style,d:'M'+x+' '+(y-.045)+' L'+(x+.045)+' '+(y+.035)+' L'+(x-.045)+' '+(y+.035)+' Z'});
        else if(r.kind==='sketch_point')make('circle',{...style,cx:x,cy:y,r:.028,fill:active?'#e09b12':'#2185c5'});
        else if(r.kind==='arc_center'||r.kind==='circle_center')make('circle',{...style,cx:x,cy:y,r:.043});
        else if(r.kind==='arc_apex'||r.kind.startsWith('tangent_'))make('path',{...style,d:'M'+x+' '+(y-.05)+' L'+(x+.05)+' '+y+' L'+x+' '+(y+.05)+' L'+(x-.05)+' '+y+' Z'});
        else make('rect',{...style,x:x-.033,y:y-.033,width:.066,height:.066});
      }
      if(p&&angular&&vertex&&first){
        const v=vertex.point, a=first.point, b=second?.point||p;
        const start=Math.atan2(a[1]-v[1],a[0]-v[0]), end=Math.atan2(b[1]-v[1],b[0]-v[0]);
        const delta=Math.atan2(Math.sin(end-start),Math.cos(end-start));
        const radius=second?dist(v,p):Math.min(dist(v,a),dist(v,b),.35);
        if(radius>0){
          const pts=Array.from({length:33},(_,i)=>[v[0]+radius*Math.cos(start+delta*i/32),v[1]+radius*Math.sin(start+delta*i/32)]);
          make('polyline',{points:[pts[0],v,pts[32]].map(q=>q.join(',')).join(' '),stroke:'#2185c5','stroke-width':.01,fill:'none','pointer-events':'none'});
          make('polyline',{points:pts.map(q=>q.join(',')).join(' '),stroke:'#2185c5','stroke-width':.015,fill:'none','pointer-events':'none'});
          const label=make('text',{x:v[0]+(radius+.075)*Math.cos(start+delta/2),y:v[1]+(radius+.075)*Math.sin(start+delta/2),'font-size':.12,'text-anchor':'middle',fill:'#2185c5','pointer-events':'none'});
          label.textContent=(Math.abs(delta)*180/Math.PI).toFixed(2)+'°';
        }
      }else if(p&&first&&second){
        const a=first.point,b=second.point,dx=b[0]-a[0],dy=b[1]-a[1],l=Math.hypot(dx,dy);
        const [ux,uy]=direction==='horizontal'?[1,0]:direction==='vertical'?[0,1]:[dx/l,dy/l];
        const nx=-uy,ny=ux,k=p[0]*nx+p[1]*ny;
        const q=v=>{const d=k-v[0]*nx-v[1]*ny;return [v[0]+d*nx,v[1]+d*ny];};
        make('polyline',{points:[a,q(a),q(b),b].map(v=>v.join(',')).join(' '),stroke:'#2185c5','stroke-width':.01,fill:'none','pointer-events':'none'});
      }
    }
    function click(e){
      if(e.button!==0)return;e.preventDefault();e.stopImmediatePropagation();
      const p=point(e);
      if(angular&&!vertex){vertex=candidate(p);if(!vertex)return;note.textContent='Snap to a point on the first ray';}
      else if(!first){const pair=edgePair(p);if(pair){[first,second]=pair;chooseDirection(p);note.textContent='Click to place dimension';}else{first=candidate(p);if(!first)return;note.textContent=angular?'Snap to a point on the second ray':'Select second point or endpoint';}}
      else if(!second){second=candidate(p);if(!second)return;note.textContent=angular?'Click to place the angular dimension arc':'Click to place point dimension';}
      else{
        cancelSnap();
        try{chooseDirection(p);const tol=automatic?{precision:3}:toleranceInput(old,angular);if(!tol){note.textContent='Dimension cancelled';return;}
          const ref=pointReference;
          const d={id:id||(globalThis.crypto?.randomUUID?.()||'point-'+Date.now()),view:first.view,first:ref(first),second:ref(second),direction,at:p,...(first.auxiliary_ref?{auxiliary_ref:clone(first.auxiliary_ref)}:{}),...(angular?{vertex:ref(vertex)}:{}),...tol};
          refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,holeDimensions,holeLocations,[...pointDimensions.filter(v=>v.id!==id),d]).then(ok=>{if(ok&&automatic&&!closed&&!suspended&&window.EZWorkspace.active===workspace)pointDialog(null,'auto')});
        }catch(err){note.textContent=err.message;}return;
      }
      redraw(p);
    }
    const move=e=>redraw(point(e)),key=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();cancelSnap();note.textContent='Dimension command cancelled';}};
    const done=e=>{e.preventDefault();e.stopImmediatePropagation();menuAt(e,[['Done',()=>{cancelSnap();note.textContent='Dimension command finished'}],['Cancel',()=>cancelSnap()]])};
    svg.addEventListener('pointermove',move);svg.addEventListener('click',click,true);if(automatic)svg.addEventListener('contextmenu',done,true);document.addEventListener('keydown',key,true);
    snapSession={cleanup(){svg.removeEventListener('pointermove',move);svg.removeEventListener('click',click,true);svg.removeEventListener('contextmenu',done,true);document.removeEventListener('keydown',key,true);layer.remove();svg.style.cursor=cursor;}};
    note.textContent=automatic?'Select an edge or two points, then click to place the dimension. Esc ends command.':diameter?'Select opposite points on the same construction or bolt circle. Esc cancels.':angular?'Snap to the angle vertex. Esc cancels.':'Snap: endpoint □, midpoint △, arc center ○, arc apex ◇. Esc cancels.';redraw();
  }
  function beginHoleGroup(id=null){
    if(!last||busy||closed||dragging)return;
    cancelSnap();closeMenu();
    const old=holeDimensions.find(d=>d.id===id),svg=paper.querySelector('svg');
    const refs=(last.snap_targets||[]).filter(r=>r.role==='bore'&&!holeDimensions.some(d=>d.id!==id&&(d.role||'bore')==='bore'&&(d.members||[d.feature_id]).includes(r.feature_id)));
    if(refs.length<2){note.textContent='At least two eligible native bore rims are required';return;}
    const selected=[];
    const controls=document.createElement('div');controls.dataset.holeGroupControls='true';controls.style.cssText='display:flex;gap:8px;align-items:center;flex-wrap:wrap';
    const count=document.createElement('span'),done=btn('Place group callout',()=>{if(selected.length>=2){placing=true;done.disabled=true;note.textContent='Click to place the grouped diameter label';}});
    controls.append(count,done,btn('Cancel group',()=>{cancelSnap();note.textContent='Hole group cancelled';}));commandPanel.append(controls);
    const layer=document.createElementNS(NS,'g');layer.dataset.holeGroupOverlay='true';layer.setAttribute('pointer-events','none');svg.append(layer);
    let placing=false;const cursor=svg.style.cursor;svg.style.cursor='crosshair';
    const point=e=>{const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());return [p.x,p.y];};
    const eligible=r=>!selected.length||r.view===selected[0].view&&Math.abs(r.diameter_in-selected[0].diameter_in)<=2e-5/25.4;
    const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
    function candidate(p){
      const hits=refs.filter(eligible).map(r=>({r,d:Math.min(distance(p,r.center),Math.abs(distance(p,r.center)-r.radius))})).sort((a,b)=>a.d-b.d);
      return hits[0]?.d<=12/Math.max(.001,Math.hypot(svg.getScreenCTM().a,svg.getScreenCTM().b))?hits[0].r:null;
    }
    function make(tag,attrs){const n=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));layer.append(n);}
    function redraw(p=null){
      layer.replaceChildren();const hover=p&&!placing?candidate(p):null;
      for(const r of refs.filter(eligible)){const active=selected.includes(r)||r===hover;make('circle',{cx:r.center[0],cy:r.center[1],r:r.radius,stroke:active?'#e09b12':'#2185c5','stroke-width':active?.025:.012,fill:'none'});}
      if(placing&&p){const a=selected[0].center;make('line',{x1:a[0],y1:a[1],x2:p[0],y2:p[1],stroke:'#2185c5','stroke-width':.012,'stroke-dasharray':'.04 .02'});}
      count.textContent=selected.length+' holes selected';done.disabled=placing||selected.length<2;
    }
    const click=e=>{
      if(e.button!==0)return;e.preventDefault();e.stopImmediatePropagation();
      const p=point(e);
      if(!placing){const r=candidate(p);if(!r)return;const i=selected.indexOf(r);if(i>=0)selected.splice(i,1);else if(selected.length<40)selected.push(r);redraw(p);return;}
      const first=selected[0],members=selected.map(r=>r.feature_id);
      cancelSnap();
      try{const tol=toleranceInput(old);if(!tol)return;
        const d={id:id||(globalThis.crypto?.randomUUID?.()||'group-'+Date.now()),feature_id:first.feature_id,role:'bore',members,at:p,...tol};
        refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,[...holeDimensions.filter(d=>d.id!==id),d]);
      }catch(err){note.textContent=err.message;}
    };
    const move=e=>redraw(point(e)),down=e=>e.stopImmediatePropagation(),key=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();cancelSnap();note.textContent='Hole group cancelled';}};
    svg.addEventListener('pointermove',move);svg.addEventListener('pointerdown',down,true);svg.addEventListener('click',click,true);if(kind==='projected')svg.addEventListener('contextmenu',finish,true);document.addEventListener('keydown',key,true);
    snapSession={cleanup(){svg.removeEventListener('pointermove',move);svg.removeEventListener('pointerdown',down,true);svg.removeEventListener('click',click,true);svg.removeEventListener('contextmenu',finish,true);document.removeEventListener('keydown',key,true);controls.remove();layer.remove();svg.style.cursor=cursor;}};
    if(old?.members)for(const fid of old.members){const r=refs.find(r=>r.feature_id===fid);if(r&&eligible(r))selected.push(r);}
    redraw();note.textContent='Select equal-diameter holes in one view, then Place group callout. First selected hole anchors the leader.';
  }
  function holeDialog(id=null){const old=holeDimensions.find(d=>d.id===id);if(old?.members)beginHoleGroup(id);else beginSnap(old?.manufacturing?'manufacturing':old?.measure||'diameter',id);}
  function locationDialog(id=null){
    const old=holeLocations.find(d=>d.id===id);
    const choice=prompt('Dimension type: baseline, ordinate, or spacing',old?.kind||'baseline');
    if(choice===null)return;
    const kind=choice.trim().toLowerCase();
    if(!['baseline','ordinate','spacing'].includes(kind)){note.textContent='Invalid location type';return;}
    beginSnap(kind,id);
  }
  function dimensionDialog(id=null){
    if(busy||!last||closed||overlay.querySelector('[data-dimension-editor]'))return;
    const existing=dimensions.find(d=>d.id===id);
    if(id&&!existing)return;
    const modal=document.createElement('div');modal.dataset.dimensionEditor='true';
    modal.style.cssText='position:absolute;inset:0;z-index:10002;background:#101417bb;display:grid;place-items:center';
    const form=document.createElement('form');form.style.cssText='width:min(420px,95%);background:#171c20;border:1px solid #506746;border-radius:6px;padding:18px;display:grid;gap:10px';
    const title=document.createElement('h3');title.textContent=existing?'Edit envelope dimension':'Add envelope dimension';form.append(title);
    const input=(label,control)=>{const row=document.createElement('label');row.style.cssText='display:grid;gap:4px';row.append(document.createTextNode(label),control);form.append(row);return control;};
    const choose=(name,items,value)=>{const e=document.createElement('select');e.name=name;for(const [v,t] of items){const o=document.createElement('option');o.value=v;o.textContent=t;e.append(o);}e.value=value;return e;};
    const used=new Set(dimensions.filter(d=>d.id!==id).map(d=>d.axis));
    const axes=['X','Y','Z'].filter(a=>!used.has(a));
    if(!axes.length){note.textContent='One envelope dimension per axis is supported; edit an existing dimension.';return;}
    const axis=input('Model axis',choose('axis',axes.map(a=>[a,a]),existing?.axis||axes[0]));
    const components=source.features.filter(f=>f.type==='component'&&!f.suppressed);
    const component=input('Geometry reference',choose('component',[['',components.length?'Entire assembly':'Entire part'],...components.map(f=>[f.id,f.name||f.id])],existing?.component_id||''));
    const precision=input('Decimal places',choose('precision',Array.from({length:7},(_,i)=>[String(i),String(i)]),String(existing?.precision??3)));
    const mode=input('Tolerance',choose('tolerance',[['reference','Reference only'],['symmetric','Symmetric ±'],['bilateral','Asymmetric inline + / −'],['stacked','Stacked + / −'],['limits','Upper / lower limits'],['basic','Basic dimension (boxed)']],existing?.notation&&existing.notation!=='inline'?existing.notation:existing&&('plus' in existing||'minus' in existing)?((existing.plus??0)===(existing.minus??0)?'symmetric':'bilateral'):'reference'));
    const numeric=(name,value)=>{const e=document.createElement('input');e.name=name;e.type='number';e.min='0';e.step='any';e.value=String(value);return e;};
    const plus=input('Plus tolerance (in)',numeric('plus',existing?.plus??0));
    const minus=input('Minus tolerance (in)',numeric('minus',existing?.minus??0));
    const sync=()=>{plus.parentElement.style.display=['reference','basic'].includes(mode.value)?'none':'grid';minus.parentElement.style.display=['bilateral','stacked','limits'].includes(mode.value)?'grid':'none';};
    mode.onchange=sync;sync();
    const error=document.createElement('div');error.setAttribute('role','alert');form.append(error);
    const actions=document.createElement('div');actions.style.cssText='display:flex;gap:8px';
    const submit=document.createElement('button');submit.type='submit';submit.textContent='Apply dimension';submit.className='primary';
    actions.append(submit,btn('Cancel',()=>modal.remove()));form.append(actions);modal.append(form);overlay.append(modal);
    modal.addEventListener('keydown',e=>{if(e.key==='Escape'){e.stopPropagation();modal.remove();}});
    form.onsubmit=e=>{e.preventDefault();if(busy)return;
      const d={id:id||(globalThis.crypto?.randomUUID?.()||'dimension-'+Date.now()),axis:axis.value,component_id:component.value||null,precision:Number(precision.value)};
      if(['stacked','limits','basic'].includes(mode.value))d.notation=mode.value;
      if(!['reference','basic'].includes(mode.value)){
        d.plus=plus.valueAsNumber;d.minus=mode.value==='symmetric'?d.plus:minus.valueAsNumber;
        if(!Number.isFinite(d.plus)||!Number.isFinite(d.minus)||Math.min(d.plus,d.minus)<0){error.textContent='Enter nonnegative tolerances in inches.';return;}
      }
      const next=existing?dimensions.map(old=>old.id===id?d:old):[...dimensions,d];
      modal.remove();refresh(block,sheet,next);
    };
    axis.focus();
  }
  function gdtDialog(kind,id=null){
    if(busy||!last||closed||overlay.querySelector('[data-gdt-editor]'))return;
    const existing=annotations.find(a=>a.id===id);
    if(id&&!existing)return;
    const modal=document.createElement('div');modal.dataset.gdtEditor='true';
    modal.style.cssText='position:absolute;inset:0;z-index:10002;background:#101417bb;display:grid;place-items:center';
    const form=document.createElement('form');form.style.cssText='width:min(480px,95%);max-height:95%;overflow:auto;background:#171c20;border:1px solid #506746;border-radius:6px;padding:18px;display:grid;gap:7px';
    const manufacturing=['note','general_tolerance','surface_finish'].includes(kind);
    const title=document.createElement('h3');title.textContent=({datum:'Datum identifier',frame:'Feature control frame',note:'Manufacturing note',general_tolerance:'General tolerances',surface_finish:'Surface finish'})[kind];form.append(title);
    function field(label,el){const row=document.createElement('label');row.style.cssText='display:grid;gap:3px';row.append(document.createTextNode(label),el);form.append(row);return el;}
    function val(name,value,type='text'){const el=document.createElement('input');el.name=name;el.type=type;el.value=String(value);if(type==='number'){el.step='any';el.min='0';}return el;}
    function choose(name,items,value){const el=document.createElement('select');el.name=name;for(const [v,t] of items){const opt=document.createElement('option');opt.value=v;opt.textContent=t;el.append(opt);}el.value=value;return el;}
    const symbols=['straightness','flatness','circularity','cylindricity','profile_line','profile_surface','parallelism','perpendicularity','angularity','position','circular_runout','total_runout'];
    const mods=[['','None'],['M','M'],['L','L']];
    let letter,characteristic,tolerance,precision,diameter,modifier,refs=[],noteText,ra,process;
    if(kind==='note'||kind==='general_tolerance'){
      const area=document.createElement('textarea');area.name='note_text';area.rows=5;area.maxLength=600;area.value=existing?.text||'';area.placeholder=kind==='general_tolerance'?'.XX ±0.01 in\n.XXX ±0.005 in\nAngles ±0.5 deg':'Enter manufacturing requirements';
      noteText=field('Note text',area);
      const hint=document.createElement('div');hint.textContent=kind==='general_tolerance'?'State units and applicability. Review manually in FAIR; this note does not automatically assign dimension limits.':'Up to eight lines; no automatic inspection characteristic inference.';form.append(hint);
    }else if(kind==='surface_finish'){
      ra=field('Ra (microinch)',val('ra_uin',existing?.ra_uin??63,'number'));
      process=field('Material removal',choose('process',[['unspecified','Unspecified'],['removal_required','Required'],['removal_prohibited','Prohibited']],existing?.process||'unspecified'));
    }else if(kind==='datum'){letter=field('Datum letter',val('letter',existing?.letter||'A'));}
    else{
      characteristic=field('Geometric characteristic',choose('characteristic',symbols.map(c=>[c,c.replaceAll('_',' ')]),existing?.characteristic||'position'));
      tolerance=field('Tolerance (in)',val('tolerance',existing?.tolerance??.01,'number'));
      precision=field('Decimal places',choose('precision',Array.from({length:7},(_,i)=>[String(i),String(i)]),String(existing?.precision??3)));
      diameter=field('Cylindrical zone',choose('diameter',[['no','No'],['yes','Diameter']],existing?.diameter?'yes':'no'));
      modifier=field('Material condition',choose('modifier',[['','RFS / none'],['M','MMC'],['L','LMC']],existing?.modifier||''));
      for(let i=0;i<3;i++){
        const row=document.createElement('div');row.style.cssText='display:grid;grid-template-columns:1fr 1fr;gap:7px';form.append(row);
        const label=document.createElement('label');label.textContent=['Primary datum','Secondary datum','Tertiary datum'][i];
        const input=val('datum'+i,existing?.datums?.[i]?.letter||'');input.maxLength=2;label.append(input);
        const m=choose('datum_modifier'+i,mods,existing?.datums?.[i]?.modifier||'');
        row.append(label,m);refs.push([input,m]);
      }
      const sync=()=>{const pos=characteristic.value==='position';diameter.disabled=!pos;modifier.disabled=!pos;};
      characteristic.onchange=sync;sync();
    }
    const at=existing?.at||(manufacturing?[.5,5.9]:[.5,.35]);
    const x=field('Frame X (sheet in)',val('x',at[0],'number'));
    const y=field('Frame Y (sheet in)',val('y',at[1],'number'));
    const lead=field('Leader endpoint, X,Y (sheet in; optional)',val('leader',existing?.leader?.join(',')||''));
    if(kind==='general_tolerance'){lead.disabled=true;lead.parentElement.style.display='none';}
    const err=document.createElement('div');err.setAttribute('role','alert');form.append(err);
    const actions=document.createElement('div');actions.style.cssText='display:flex;gap:8px';
    const submit=document.createElement('button');submit.type='submit';submit.className='primary';submit.textContent='Apply annotation';
    actions.append(submit,btn('Cancel',()=>modal.remove()));form.append(actions);modal.append(form);overlay.append(modal);
    modal.addEventListener('keydown',e=>{if(e.key==='Escape'){e.stopPropagation();modal.remove();}});
    form.onsubmit=e=>{e.preventDefault();if(busy)return;
      const a={id:id||(globalThis.crypto?.randomUUID?.()||'gdt-'+Date.now()),kind,at:[x.valueAsNumber,y.valueAsNumber]};
      if(!a.at.every(Number.isFinite)){err.textContent='Enter sheet coordinates.';return;}
      if(lead.value.trim()){const points=lead.value.split(',').map(v=>v.trim());if(points.length!==2||points.some(v=>!v||!Number.isFinite(Number(v)))){err.textContent='Leader requires X,Y.';return;}a.leader=points.map(Number);}
      if(kind==='note'||kind==='general_tolerance')a.text=noteText.value;
      else if(kind==='surface_finish'){a.ra_uin=ra.valueAsNumber;a.process=process.value;if(!Number.isFinite(a.ra_uin)||a.ra_uin<=0){err.textContent='Enter a positive Ra value in microinches.';return;}}
      else if(kind==='datum')a.letter=letter.value.trim().toUpperCase();
      else{
        const pos=characteristic.value==='position';
        Object.assign(a,{characteristic:characteristic.value,tolerance:tolerance.valueAsNumber,precision:Number(precision.value),diameter:pos&&diameter.value==='yes',modifier:pos?modifier.value:'',datums:[]});
        if(!Number.isFinite(a.tolerance)){err.textContent='Enter a tolerance.';return;}
        let gap=false;
        for(const [d,m] of refs){const letter=d.value.trim().toUpperCase();if(!letter){if(m.value){err.textContent='Datum modifier requires a datum.';return;}gap=true;continue;}if(gap){err.textContent='Fill datum references in order.';return;}a.datums.push({letter,modifier:m.value});}
      }
      const next=existing?annotations.map(v=>v.id===id?a:v):[...annotations,a];
      modal.remove();refresh(block,sheet,dimensions,ledger,next);
    };
  }
  // Drag only dimension text. Backend regeneration keeps witness points fixed.
  // The temporary translated label is never included in the exported SVG.
  function attachDimensionDrag(svg,g,group,id){
    const label=g.querySelector('[data-diameter-label],[data-location-label]');
    if(!label)return;
    label.style.cursor='move';
    label.onpointerdown=e=>{
      if(e.button!==0||busy||closed||snapSession||dragging)return;
      const lists=[holeDimensions,holeLocations,pointDimensions],d=lists[group].find(x=>x.id===id);
      if(!d)return;
      const pos=ev=>{const p=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(svg.getScreenCTM().inverse());return [p.x,p.y];};
      const start=pos(e),original=label.getAttribute('transform'),pointer=e.pointerId;
      const anchor=[Number(label.getAttribute('x')),Number(label.getAttribute('y'))];
      let moved=false;
      dragging=true;syncHistory();
      label.setPointerCapture(pointer);
      const cleanup=()=>{
        label.onpointermove=label.onpointerup=label.onpointercancel=label.onlostpointercapture=null;
        if(original===null)label.removeAttribute('transform');else label.setAttribute('transform',original);
        if(label.hasPointerCapture(pointer))label.releasePointerCapture(pointer);
        dragging=false;syncHistory();
      };
      label.onpointermove=ev=>{
        const p=pos(ev),dx=p[0]-start[0],dy=p[1]-start[1];
        if(Math.hypot(dx,dy)<.025&&!moved)return;
        moved=true;
        label.setAttribute('transform','translate('+dx+' '+dy+')'+(original?' '+original:''));
      };
      label.onpointercancel=label.onlostpointercapture=cleanup;
      label.onpointerup=ev=>{
        const p=pos(ev),dx=p[0]-start[0],dy=p[1]-start[1];
        cleanup();if(!moved||Math.hypot(dx,dy)<.025||busy||closed)return;
        const next={...d};
        if(group===1){
          const axes={TOP:['X','Y'],FRONT:['X','Z'],RIGHT:['Y','Z']}[g.dataset.view];
          if(!axes||!axes.includes(d.axis))return;
          next.line_in=d.line_in+(axes[0]===d.axis?dy:dx);
        }else if(d.direction==='angular'){
          const ray=g.querySelector('line');
          const v=[Number(ray.getAttribute('x1')),Number(ray.getAttribute('y1'))];
          const radius=Math.hypot(anchor[0]+dx-v[0],anchor[1]+dy-v[1])-.075;
          const old=Math.hypot(d.at[0]-v[0],d.at[1]-v[1]);
          if(radius<=0||old<=0){note.textContent='Move the angle label away from the vertex';return;}
          next.at=v.map((n,i)=>n+(d.at[i]-n)*radius/old);
        }else next.at=[d.at[0]+dx,d.at[1]+dy];
        const changed=lists.map((items,i)=>i===group?items.map(old=>old.id===id?next:old):items);
        refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,...changed);
      };
    };
  }
  // Keep placement changes transactional. Only paper coordinates move; IDs,
  // witness references, measured values, and the assembly item ledger do not.
  async function moveViews(nextOffsets,nextAlignment=viewAlignment){
    if(busy||closed||!last||dragging)return;
    if(section||detail||breakView){note.textContent='Remove the auxiliary view before repositioning base views';return;}
    const delta=view=>{const a=viewOffsets[view]||[0,0],b=nextOffsets[view]||[0,0];return [b[0]-a[0],b[1]-a[1]];};
    const dimView=id=>last.dimensions.find(d=>d.id===id)?.view;
    const translate=(d,view)=>{const [dx,dy]=delta(view);return {...d,at:[d.at[0]+dx,d.at[1]+dy]};};
    const holes=holeDimensions.map(d=>translate(d,dimView(d.id)));
    const points=pointDimensions.map(d=>translate(d,d.view));
    const locations=holeLocations.map(d=>{
      const view=dimView(d.id),axes={TOP:['X','Y'],FRONT:['X','Z'],RIGHT:['Y','Z']}[view];
      const [dx,dy]=delta(view);
      return axes?{...d,line_in:d.line_in+(d.axis===axes[0]?dy:dx)}:d;
    });
    return refresh(block,sheet,dimensions,ledger,annotations,nextAlignment?.visible?(scale??last.scale):scale,displayMode,section,detail,breakView,holes,locations,points,true,nextOffsets,balloonPositions,auxiliaryViews,drawingSketch,nextAlignment);
  }
  const orthographic=['FRONT','TOP','RIGHT'];
  function linkParents(layout){
    return [{link:'TOP',axis:0,parent:layout.base==='TOP'?'TOP':'FRONT',child:layout.base==='TOP'?'FRONT':'TOP'},
            {link:'RIGHT',axis:1,parent:layout.base==='RIGHT'?'RIGHT':'FRONT',child:layout.base==='RIGHT'?'FRONT':'RIGHT'}].filter(l=>!layout.breaks.includes(l.link)&&(!layout.visible||layout.visible.includes(l.parent)&&layout.visible.includes(l.child)));
  }
  function alignedOffsets(next,layout){
    const out=clone(next),frames=last.placement_frames||last.view_frames;
    const offset=v=>out[v]||(out[v]=[0,0]);
    const zero=(v,i)=>frames[v].origin[i]-(viewOffsets[v]||[0,0])[i];
    if(layout)for(const {axis,parent,child} of linkParents(layout)){
      offset(child)[axis]=zero(parent,axis)+offset(parent)[axis]-zero(child,axis);
    }
    for(const v of Object.keys(out)){
      out[v]=out[v].map(n=>Math.round(n*1e6)/1e6);
      if(!out[v].some(Boolean))delete out[v];
    }
    return out;
  }
  function movedView(view,dx,dy,layout=viewAlignment){
    const next=clone(viewOffsets),old=next[view]||[0,0],delta=[dx,dy];
    if(layout)for(const link of linkParents(layout))if(link.child===view)delta[link.axis]=0;
    next[view]=old.map((n,i)=>n+delta[i]);
    return alignedOffsets(next,layout);
  }
  function viewMenu(e,view){
    if(busy||closed||sourceStale||!last.view_frames[view])return;
    const layout=viewAlignment||{base:'FRONT',breaks:[]};
    const actions=orthographic.includes(view)?[['Set as base view',()=>moveViews(alignedOffsets(viewOffsets,{...layout,base:view}),{...layout,base:view})]]:[];
    if(layout.visible&&view!==layout.base)actions.push(['Remove drawing view',()=>{
      const next={...layout,visible:layout.visible.filter(v=>v!==view)};
      moveViews(viewOffsets,next);
    }]);
    if(!actions.length)return;
    for(const link of ['TOP','RIGHT']){
      if((view!=='FRONT'&&view!==link)||(layout.visible&&(!layout.visible.includes('FRONT')||!layout.visible.includes(link))))continue;
      const broken=layout.breaks.includes(link);
      actions.push([broken?'Restore '+link+' / FRONT alignment':'Break '+link+' / FRONT alignment',()=>{
        const next={...layout,breaks:broken?layout.breaks.filter(v=>v!==link):[...layout.breaks,link]};
        moveViews(alignedOffsets(viewOffsets,next),next);
      }]);
    }
    menuAt(e,actions);
  }
  function enableFlexibleLayout(){
    if(busy||closed||sourceStale||!last||viewAlignment?.visible)return;
    if(section||detail||breakView||auxiliaryViews.length||source.features.some(f=>f.type==='component'&&!f.suppressed)){
      note.textContent='Flexible layout currently supports part drawings without auxiliary views';return;
    }
    const next={...(viewAlignment||{base:'FRONT',breaks:[]}),visible:['TOP','FRONT','RIGHT','ISO']};
    moveViews(alignedOffsets(viewOffsets,next),next);
  }
  function changeProjectionAngle(){
    if(busy||closed||sourceStale||!last||dragging)return;
    // Paper-space witness labels and manual annotations cannot be translated
    // safely when the entire orthographic arrangement is rearranged.
    if(pointDimensions.length||holeDimensions.length||holeLocations.length||annotations.length||drawingSketch.length||Object.keys(balloonPositions).length||section||detail||breakView||auxiliaryViews.length||viewAlignment?.visible?.length||Object.keys(viewOffsets).length){
      note.textContent='Choose projection angle before placing drawing annotations, auxiliary views or custom view positions';return;
    }
    const angle=last.projection_angle==='first'?'third':'first';
    const layout={base:viewAlignment?.base||'FRONT',breaks:[],angle,...(viewAlignment?.visible?{visible:clone(viewAlignment.visible)}:{})};
    refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,holeDimensions,holeLocations,pointDimensions,true,{},balloonPositions,auxiliaryViews,drawingSketch,layout);
  }
  function beginViewPlacement(kind,preferred=null){
    if(busy||closed||dragging||sourceStale||!last)return;
    if(kind!=='base'&&viewAlignment?.visible?.length===0){note.textContent='Place a Base view first';return;}
    if(section||detail||breakView){note.textContent='Remove the auxiliary view before placing orthographic views';return;}
    cancelSnap();closeMenu();
    const svg=paper.querySelector('svg'),frames=last.placement_frames||last.view_frames;
    const controls=document.createElement('div');controls.dataset.viewPlacementControls=kind;
    controls.style.cssText='display:flex;gap:8px;flex-wrap:wrap;align-items:center';
    const orientation=document.createElement('select');orientation.setAttribute('aria-label',kind==='base'?'Base orientation':'Projection parent');
    for(const view of (kind==='iso'?['ISO']:orthographic.filter(v=>kind!=='projected'||!viewAlignment?.visible||viewAlignment.visible.includes(v)))){const o=document.createElement('option');o.value=view;o.textContent=view;orientation.append(o);}
    orientation.value=kind==='iso'?'ISO':preferred||viewAlignment?.base||'FRONT';
    if(!orientation.value)orientation.selectedIndex=0;
    const field=(label,control)=>{const row=document.createElement('label');row.className='field';const caption=document.createElement('span');caption.textContent=label;row.append(caption,control);controls.append(row);return control};
    if(kind==='base'){
      const heading=document.createElement('strong');heading.textContent='Drawing View';controls.append(heading);
      const modelChoice=document.createElement('select');modelChoice.setAttribute('aria-label','Source model');
      const choices=window.ezDrawingModelChoices?.()||[];
      if(!choices.some(m=>m.id===owner.id))choices.unshift({id:owner.id,name:sourceTitle});
      for(const m of choices){const option=document.createElement('option');option.value=m.id;option.textContent=m.name;modelChoice.append(option)}
      modelChoice.value=owner.id;const blank=!Object.keys(last.view_frames||{}).length;modelChoice.disabled=!blank;field('Model',modelChoice);
      async function switchModel(action){
        if(!blank||busy||closed)return;
        if(!dispose())return;
        if(await action())await openEditor();
        else await openEditor();
      }
      modelChoice.onchange=()=>{const id=modelChoice.value;if(id!==owner.id)switchModel(()=>window.ezDrawingActivateModel(id))};
      const file=document.createElement('input');file.type='file';file.accept='.EZpt,.EZasm,.ezcad,.json';file.hidden=true;
      const browse=btn('Browse Model…',()=>file.click());browse.disabled=!blank;controls.append(browse,file);
      file.onchange=async()=>{const chosen=file.files[0];if(!chosen)return;try{const next=JSON.parse(await chosen.text());if(next?.version!==1||!Array.isArray(next.features)||!next.features.some(f=>!f.suppressed&&f.type!=='sketch'))throw Error('Choose a native part or assembly containing model geometry');await switchModel(()=>window.ezDrawingOpenSource(next,chosen.name,chosen))}catch(err){note.textContent=err.message}};
    }
    field(kind==='projected'?'Parent view':'Orientation',orientation);
    if(kind==='base'){
      const k=scaleSelect.cloneNode(true),style=modeSelect.cloneNode(true);k.value=scale===null?'auto':String(scale);style.value=displayMode;
      k.setAttribute('aria-label','Base view scale');style.setAttribute('aria-label','Base view style');
      field('Scale',k);field('Style',style);
      const change=async()=>{const selected=orientation.value;const ok=await refresh(block,sheet,dimensions,ledger,annotations,k.value==='auto'?null:Number(k.value),style.value);if(ok&&!closed&&!suspended)beginViewPlacement('base',selected)};
      k.onchange=change;style.onchange=change;
    }
    controls.append(btn('Done',()=>{cancelSnap();note.textContent='View placement finished';}));
    controls.style.display='grid';controls.style.gridTemplateColumns='minmax(0,1fr)';commandPanel.append(controls);
    const layer=document.createElementNS(NS,'g');layer.dataset.viewPlacementPreview=kind;layer.setAttribute('pointer-events','none');svg.append(layer);
    const cursor=svg.style.cursor;svg.style.cursor='crosshair';
    const pos=e=>{const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());return [p.x,p.y];};
    function target(p){
      const parent=orientation.value;
      let layout=kind==='base'?{...viewAlignment,base:parent,breaks:[]}:(viewAlignment||{base:parent,breaks:[]});
      let view=parent;
      if(kind==='projected'){
        if(!frames[parent])return null;
        const c=frames[parent].center,sign=layout.angle==='first'?-1:1,dx=(p[0]-c[0])*sign,dy=(p[1]-c[1])*sign;
        if(parent==='FRONT')view=Math.abs(dx)>Math.abs(dy)?(dx>0?'RIGHT':null):(dy<0?'TOP':null);
        else if(parent==='TOP')view=dy>0?'FRONT':null;
        else view=dx<0?'FRONT':null;
        if(!view)return null;
      }
      if(!frames[view])return null;
      if(layout.visible&&!layout.visible.includes(view))layout={...layout,visible:[...layout.visible,view]};
      const c=frames[view].center;
      const offsets=movedView(view,p[0]-c[0],p[1]-c[1],layout);
      let fits;
      if(layout.visible){
        const b=last.placement_bounds,boxes=[];
        fits=layout.visible.every(v=>{const f=frames[v],o=offsets[v]||[0,0],old=viewOffsets[v]||[0,0],x=f.center[0]+o[0]-old[0],y=f.center[1]+o[1]-old[1],hw=(f.max_in[0]-f.min_in[0])*f.scale/2,hh=(f.max_in[1]-f.min_in[1])*f.scale/2;
          const q=[x-hw-.12,y-hh-.22,x+hw+.12,y+hh+.20];
          if(q[0]<b[0]||q[1]<b[1]||q[2]>b[2]||q[3]>b[3]||boxes.some(r=>q[0]<r[2]&&q[2]>r[0]&&q[1]<r[3]&&q[3]>r[1]))return false;
          boxes.push(q);return true;});
      }else fits=orthographic.every(v=>{
        const f=frames[v],o=offsets[v]||[0,0],w=(f.max_in[0]-f.min_in[0])*f.scale,h=(f.max_in[1]-f.min_in[1])*f.scale;
        return Math.abs(o[0])+w/2<=f.region[2]/2-.2+1e-8&&Math.abs(o[1])+h/2<=f.region[3]/2-.35+1e-8;
      });
      return {view,layout,offsets,fits};
    }
    function redraw(p){
      layer.replaceChildren();const t=target(p);
      if(!t){note.textContent=last.projection_angle==='first'?'First-angle: TOP below FRONT, RIGHT to its left.':'Third-angle: TOP above FRONT, RIGHT to its right.';return null;}
      for(const view of (t.layout.visible||orthographic)){
        const old=viewOffsets[view]||[0,0],next=t.offsets[view]||[0,0],dx=next[0]-old[0],dy=next[1]-old[1];
        if(view!==t.view&&Math.hypot(dx,dy)<1e-8)continue;
        const group=document.createElementNS(NS,'g');group.setAttribute('transform','translate('+dx+' '+dy+')');
        if(last.placement_paths?.[view]){
          for(const points of last.placement_paths[view]){const edge=document.createElementNS(NS,'polyline');edge.setAttribute('points',points.map(p=>p.join(',')).join(' '));edge.setAttribute('fill','none');edge.setAttribute('stroke',t.fits?'#147fbc':'#c43333');edge.setAttribute('stroke-width','.025');group.append(edge);}
        }else for(const edge of svg.querySelectorAll('polyline[data-view="'+view+'"]')){
          const copy=edge.cloneNode(true);copy.setAttribute('stroke',t.fits?'#147fbc':'#c43333');copy.setAttribute('stroke-width','.025');group.append(copy);
        }
        layer.append(group);
      }
      note.textContent=t.fits?'Click to place '+t.view+' at current drawing scale. Esc cancels.':'View overlaps another view or exceeds the usable drawing area; reposition or reduce scale.';
      return t;
    }
    const move=e=>redraw(pos(e)),down=e=>e.stopImmediatePropagation(),finish=e=>{e.preventDefault();e.stopImmediatePropagation();menuAt(e,[['Create',()=>{cancelSnap();note.textContent='Projected views created'}],['Done',()=>cancelSnap()]])},click=e=>{
      if(e.button!==0)return;e.preventDefault();e.stopImmediatePropagation();
      const t=redraw(pos(e));if(!t?.fits)return;
      cancelSnap();moveViews(t.offsets,t.layout).then(ok=>{if(ok&&kind==='projected'&&!closed&&!suspended)beginViewPlacement('projected',orientation.value)});
    },key=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();cancelSnap();note.textContent='View placement cancelled';}};
    orientation.onchange=()=>{layer.replaceChildren();note.textContent='Move cursor to preview selected orientation.';};
    svg.addEventListener('pointermove',move);svg.addEventListener('pointerdown',down,true);svg.addEventListener('click',click,true);document.addEventListener('keydown',key,true);
    snapSession={cleanup(){svg.removeEventListener('pointermove',move);svg.removeEventListener('pointerdown',down,true);svg.removeEventListener('click',click,true);document.removeEventListener('keydown',key,true);controls.remove();layer.remove();svg.style.cursor=cursor;}};
    note.textContent='Select orientation, then move cursor to preview and click to place.';
  }
  function attachViewHandles(svg){
    for(const [view,frame] of Object.entries(last.view_frames||{})){if(!orthographic.includes(view)&&view!=='ISO')continue;const hit=document.createElementNS(NS,'rect');const w=(frame.max_in[0]-frame.min_in[0])*frame.scale,h=(frame.max_in[1]-frame.min_in[1])*frame.scale;hit.setAttribute('x',frame.center[0]-w/2-.08);hit.setAttribute('y',frame.center[1]-h/2-.08);hit.setAttribute('width',w+.16);hit.setAttribute('height',h+.16);hit.setAttribute('class','drawing-view-hit');hit.dataset.viewHit=view;svg.append(hit)}
    for(const label of svg.querySelectorAll('[data-view-handle],[data-view-hit]')){
      const view=label.dataset.viewHandle||label.dataset.viewHit;
      if(section||detail||breakView)continue;
      label.style.cursor='move';
      label.oncontextmenu=e=>viewMenu(e,view);
      label.setAttribute('aria-label','Move '+view+' drawing view');
      label.onpointerdown=e=>{
        if(e.button!==0||busy||closed||snapSession||dragging)return;
        selectedNode='view:'+view;renderBrowser(last);selectionInfo.textContent='Selected '+view+' view. Drag to reposition; right-click for view commands.';
        const pointer=e.pointerId;
        const pos=ev=>{const p=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(svg.getScreenCTM().inverse());return [p.x,p.y];};
        const start=pos(e);
        const ghosts=[...svg.querySelectorAll('[data-view]')].filter(n=>!n.parentElement?.closest('[data-view]')&&(viewAlignment&&orthographic.includes(view)?orthographic.includes(n.getAttribute('data-view')):n.getAttribute('data-view')===view));
        const original=ghosts.map(n=>n.getAttribute('transform'));
        dragging=true;syncHistory();label.setPointerCapture(pointer);
        const cleanup=()=>{
          label.onpointermove=label.onpointerup=label.onpointercancel=label.onlostpointercapture=null;
          ghosts.forEach((n,i)=>{if(original[i]===null)n.removeAttribute('transform');else n.setAttribute('transform',original[i]);});
          if(label.hasPointerCapture(pointer))label.releasePointerCapture(pointer);
          dragging=false;syncHistory();
        };
        label.onpointermove=ev=>{const q=pos(ev),next=movedView(view,q[0]-start[0],q[1]-start[1]);ghosts.forEach((n,i)=>{const v=n.getAttribute('data-view'),a=viewOffsets[v]||[0,0],b=next[v]||[0,0];n.setAttribute('transform','translate('+(b[0]-a[0])+' '+(b[1]-a[1])+')'+(original[i]?' '+original[i]:''));});};
        label.onpointercancel=label.onlostpointercapture=cleanup;
        label.onpointerup=ev=>{
          const q=pos(ev),dx=q[0]-start[0],dy=q[1]-start[1];cleanup();
          if(Math.hypot(dx,dy)<.025)return;
          moveViews(movedView(view,dx,dy));
        };
      };
    }
  }
  function moveBalloon(fid,point){
    if(busy||closed||dragging||!last)return;
    const next={...balloonPositions};
    if(fid===null){for(const id of Object.keys(next))delete next[id];}
    else if(point===null)delete next[fid];
    else next[fid]=point.map(n=>Math.round(n*1e6)/1e6);
    refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,holeDimensions,holeLocations,pointDimensions,true,viewOffsets,next);
  }
  function attachBalloonHandles(svg){
    for(const circle of svg.querySelectorAll('[data-bom-balloon]')){
      const fid=circle.dataset.bomBalloon;
      const label=[...svg.querySelectorAll('[data-bom-label]')].find(n=>n.dataset.bomLabel===fid);
      const leader=[...svg.querySelectorAll('[data-bom-leader]')].find(n=>n.dataset.bomLeader===fid);
      if(!label||!leader)continue;
      for(const handle of [circle,label]){
        handle.style.cursor='move';
        handle.setAttribute('aria-label','Move BOM balloon '+label.textContent+' ('+fid+')');
        handle.oncontextmenu=e=>menuAt(e,[['Reset balloon position',()=>moveBalloon(fid,null)]]);
        handle.onpointerdown=e=>{
          if(e.button!==0||busy||closed||snapSession||dragging)return;
          const pointer=e.pointerId,point=ev=>{const p=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(svg.getScreenCTM().inverse());return [p.x,p.y];};
          const start=point(e),center=['cx','cy'].map(k=>Number(circle.getAttribute(k)));
          const anchor=['x1','y1'].map(k=>Number(leader.getAttribute(k)));
          const original=['x2','y2'].map(k=>leader.getAttribute(k));
          const ghosts=[circle,label];
          dragging=true;syncHistory();handle.setPointerCapture(pointer);
          const cleanup=()=>{
            handle.onpointermove=handle.onpointerup=handle.onpointercancel=handle.onlostpointercapture=null;
            ghosts.forEach(n=>n.removeAttribute('transform'));
            leader.setAttribute('x2',original[0]);leader.setAttribute('y2',original[1]);
            if(handle.hasPointerCapture(pointer))handle.releasePointerCapture(pointer);
            dragging=false;syncHistory();
          };
          const target=ev=>{const p=point(ev);return [center[0]+p[0]-start[0],center[1]+p[1]-start[1]];};
          handle.onpointermove=ev=>{
            const q=target(ev),dx=q[0]-center[0],dy=q[1]-center[1];
            ghosts.forEach(n=>n.setAttribute('transform','translate('+dx+' '+dy+')'));
            const d=Math.hypot(anchor[0]-q[0],anchor[1]-q[1]);
            if(d>.14){leader.setAttribute('x2',q[0]+.14*(anchor[0]-q[0])/d);leader.setAttribute('y2',q[1]+.14*(anchor[1]-q[1])/d);}
          };
          handle.onpointercancel=handle.onlostpointercapture=cleanup;
          handle.onpointerup=ev=>{const q=target(ev);cleanup();if(Math.hypot(q[0]-center[0],q[1]-center[1])>=.025)moveBalloon(fid,q);};
        };
      }
    }
  }
  function attach(svg){
    attachViewHandles(svg);
    attachBalloonHandles(svg);
    attachAuxiliaryMenus(svg);
    attachDrawingSketch(svg);
    for(const g of svg.querySelectorAll('[data-gdt]')){
      const id=g.getAttribute('data-gdt'),kind=g.getAttribute('data-kind');
      g.style.cursor='move';g.setAttribute('tabindex','0');g.setAttribute('role','button');g.setAttribute('aria-label','Edit '+kind+' annotation');
      g.ondblclick=()=>gdtDialog(kind,id);
      g.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();gdtDialog(kind,id);}};
      g.oncontextmenu=e=>menuAt(e,[['Edit annotation',()=>gdtDialog(kind,id)],['Delete annotation',()=>{if(!busy)refresh(block,sheet,dimensions,ledger,annotations.filter(a=>a.id!==id));}]]);
      g.onpointerdown=e=>{
        if(e.button!==0||busy)return;
        const point=ev=>new DOMPoint(ev.clientX,ev.clientY).matrixTransform(svg.getScreenCTM().inverse());
        const start=point(e);g.setPointerCapture(e.pointerId);
        const cleanup=()=>{g.removeAttribute('transform');g.onpointermove=null;g.onpointerup=null;g.onpointercancel=null;};
        g.onpointermove=m=>{const p=point(m);g.setAttribute('transform','translate('+(p.x-start.x)+' '+(p.y-start.y)+')');};
        g.onpointerup=u=>{const p=point(u),dx=p.x-start.x,dy=p.y-start.y;cleanup();if(Math.hypot(dx,dy)<.035)return;
          const next=annotations.map(a=>a.id===id?{...a,at:[a.at[0]+dx,a.at[1]+dy]}:a);refresh(block,sheet,dimensions,ledger,next);};
        g.onpointercancel=cleanup;
      };
    }
    for(const g of svg.querySelectorAll('[data-hole-dimension]')){
      const id=g.getAttribute('data-hole-dimension');attachDimensionDrag(svg,g,0,id);g.style.cursor='pointer';g.setAttribute('tabindex','0');g.setAttribute('role','button');g.setAttribute('aria-label','Edit hole diameter');g.ondblclick=()=>editSnapTolerance(0,id);g.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();editSnapTolerance(0,id);}};g.oncontextmenu=e=>menuAt(e,[['Edit tolerance',()=>editSnapTolerance(0,id)],['Reselect / reposition',()=>holeDialog(id)],['Delete hole diameter',()=>{if(!busy)refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,holeDimensions.filter(d=>d.id!==id));}]]);
    }
    for(const g of svg.querySelectorAll('[data-hole-location]')){
      const id=g.getAttribute('data-hole-location');attachDimensionDrag(svg,g,1,id);g.style.cursor='pointer';g.setAttribute('tabindex','0');g.setAttribute('role','button');g.setAttribute('aria-label','Edit hole location');g.ondblclick=()=>editSnapTolerance(1,id);g.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();editSnapTolerance(1,id);}};g.oncontextmenu=e=>menuAt(e,[['Edit tolerance',()=>editSnapTolerance(1,id)],['Reselect / reposition',()=>locationDialog(id)],['Delete hole location',()=>{if(!busy)refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,holeDimensions,holeLocations.filter(d=>d.id!==id));}]]);
    }
    for(const g of svg.querySelectorAll('[data-point-dimension],[data-angle-dimension]')){
      const id=g.getAttribute('data-point-dimension')||g.getAttribute('data-angle-dimension'),label=g.hasAttribute('data-angle-dimension')?'angular dimension':'point dimension';attachDimensionDrag(svg,g,2,id);g.style.cursor='pointer';g.setAttribute('tabindex','0');g.setAttribute('role','button');g.setAttribute('aria-label','Edit '+label);g.ondblclick=()=>editSnapTolerance(2,id);g.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();editSnapTolerance(2,id);}};g.oncontextmenu=e=>menuAt(e,[['Edit tolerance',()=>editSnapTolerance(2,id)],['Reselect / reposition',()=>pointDialog(id)],['Delete '+label,()=>{if(!busy)refresh(block,sheet,dimensions,ledger,annotations,scale,displayMode,section,detail,breakView,holeDimensions,holeLocations,pointDimensions.filter(d=>d.id!==id));}]]);
    }
    for(const g of svg.querySelectorAll('[data-dimension]:not([data-hole-dimension]):not([data-hole-location]):not([data-point-dimension]):not([data-angle-dimension])')){
      const id=g.getAttribute('data-dimension');g.style.cursor='pointer';g.setAttribute('tabindex','0');
      g.setAttribute('role','button');g.setAttribute('aria-label','Edit drawing dimension');
      g.ondblclick=()=>dimensionDialog(id);
      g.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();dimensionDialog(id);}};
      g.oncontextmenu=e=>menuAt(e,[['Edit dimension',()=>dimensionDialog(id)],['Delete dimension',()=>{if(!busy)refresh(block,sheet,dimensions.filter(d=>d.id!==id));}]]);
    }
    const cells=[...svg.querySelectorAll('[data-title-block] > rect[data-row]')];
    const hit=(x,y,w,h,dir,fn)=>{const e=document.createElementNS(NS,'rect');for(const [k,v] of Object.entries({x,y,width:w,height:h,fill:'transparent'}))e.setAttribute(k,v);e.style.cursor=dir==='x'?'col-resize':'row-resize';svg.append(e);
      e.onpointerdown=ev=>{if(ev.button!==0)return;ev.preventDefault();e.setPointerCapture(ev.pointerId);
        const point=event=>new DOMPoint(event.clientX,event.clientY).matrixTransform(svg.getScreenCTM().inverse());
        const start=point(ev);const guide=document.createElementNS(NS,'line');guide.setAttribute('stroke','#426b15');guide.setAttribute('stroke-width','.025');svg.append(guide);
        const drawGuide=p=>{const d=dir==='x'?p.x:p.y;for(const [k,v] of Object.entries(dir==='x'?{x1:d,x2:d,y1:y,y2:y+h}:{x1:x,x2:x+w,y1:d,y2:d}))guide.setAttribute(k,v);};drawGuide(start);
        e.onpointermove=m=>drawGuide(point(m));
        e.onpointerup=u=>{const p=point(u);cleanup();fn(dir==='x'?p.x-start.x:p.y-start.y);};
        const cleanup=()=>{guide.remove();e.onpointermove=null;e.onpointerup=null;e.onpointercancel=null;};
        e.onpointercancel=cleanup;
      };};
    for(const rect of cells){
      const ri=Number(rect.dataset.row),ci=Number(rect.dataset.col),c=block.rows[ri].cells[ci];
      const [x,y,w,h]=['x','y','width','height'].map(k=>Number(rect.getAttribute(k)));
      const viewport=svg.querySelector('[data-cell="'+ri+':'+ci+'"]');
      const actions=[['Edit text',()=>editCell(ri,ci)],['Column width…',()=>{const n=askNumber('Column width (in)',w.toFixed(3));if(n!==null)change(b=>setColumn(b,ri,ci,n));}],['Row height…',()=>{const n=askNumber('Row height (in)',h.toFixed(3));if(n!==null)change(b=>resizeRow(b,ri,n));}],['Add column',()=>change(b=>{const row=b.rows[ri];const old=row.cells[ci];old.weight/=2;row.cells.splice(ci+1,0,{kind:'text',label:'',text:'',weight:old.weight});})],['Add row',()=>change(b=>b.rows.splice(ri+1,0,{height:.24,cells:[{kind:'text',label:'',text:'',weight:1}]}))]];
      if(c.kind==='logo')actions.unshift(['Change logo',()=>logoInput.click()],['Restore EZ-CAD logo',()=>change(b=>{b.logo=null;b.rows[ri].cells[ci].text='EZ-CAD';})]);
      for(const target of [rect,viewport])if(target){target.style.cursor='pointer';target.oncontextmenu=e=>menuAt(e,actions);target.ondblclick=()=>c.kind==='logo'?logoInput.click():editCell(ri,ci);}
      if(ci+1<block.rows[ri].cells.length)hit(x+w-.035,y,.07,h,'x',delta=>change(b=>setColumn(b,ri,ci,w+delta)));
      if(ci===0)hit(.25,y-.025,sheet==='A'?10.5:16.5,.05,'y',delta=>change(b=>resizeRow(b,ri,h-delta)));
    }
  }
  scaleSelect.onchange=()=>{if(busy){scaleSelect.value=scale===null?'auto':String(scale);return;}refresh(block,sheet,dimensions,ledger,annotations,scaleSelect.value==='auto'?null:Number(scaleSelect.value));};
  modeSelect.onchange=()=>{if(busy){modeSelect.value=displayMode;return;}refresh(block,sheet,dimensions,ledger,annotations,scale,modeSelect.value);};
  select.onchange=()=>{if(busy){select.value=sheet;return;}refresh(block,select.value);};
  logoInput.onchange=async()=>{const f=logoInput.files[0];logoInput.value='';if(!f)return;if(f.size>1_000_000){note.textContent='Logo exceeds 1 MB';return;}const reader=new FileReader();reader.onload=()=>change(b=>b.logo=reader.result);reader.onerror=()=>note.textContent='Logo read failed';reader.readAsDataURL(f);};
  loadInput.onchange=async()=>{
    const f=loadInput.files[0];loadInput.value='';
    if(!f||busy||closed)return;
    try{
      if(f.size>1_500_000)throw Error('Drawing setup too large');
      await applySetup(JSON.parse(await f.text()));
    }catch(err){if(!closed)note.textContent=err.message;}
  };
  async function recoverNativeSetup(t,error){
    // The caller has already checked the persistent document identity and
    // confirmed that the source fingerprint changed. Retain the exact authored
    // setup, never infer dimensions from a diagnostic preview.
    busy=true;recoveryOnly=true;sourceStale=true;drawingId=t.drawing_id;
    sheet=t.sheet;scale=t.scale??null;displayMode=t.display_mode??'wireframe';
    block=clone(t.title_block);ledger=clone(t.item_ledger);
    dimensions=clone(t.dimensions);annotations=clone(t.annotations||[]);
    holeDimensions=clone(t.hole_dimensions||[]);holeLocations=clone(t.hole_locations||[]);
    pointDimensions=clone(t.point_dimensions||[]);drawingSketch=clone(t.drawing_sketch||[]);
    section=clone(t.section??null);detail=clone(t.detail??null);breakView=clone(t.break_view??null);
    auxiliaryViews=clone(t.auxiliary_views||[]);viewOffsets=clone(t.view_offsets||{});
    viewAlignment=clone(t.view_alignment??null);balloonPositions=clone(t.balloon_positions||{});
    cleanSnapshot='';resetHistory();referenceIssues=[];holeIssues=[];
    // Keep the repair commands available even if no partial view fits.
    last={scale,view_frames:{},dimensions:[],point_targets:[],snap_targets:[]};
    select.value=sheet;scaleSelect.value=scale===null?'auto':String(scale);modeSelect.value=displayMode;
    updateSourceState();updateSavedState();renderBrowser(last);
    const stage=document.createElement('div');stage.className='workspace-stage';
    const banner=document.createElement('p');banner.dataset.recoveryPreview='true';
    banner.setAttribute('role','alert');banner.style.cssText='color:#ffd27a;padding:12px;text-align:center';
    banner.textContent='DIAGNOSTIC PREVIEW ONLY: saved drawing requirements retained; not manufacturing output.';
    stage.append(banner);paper.replaceChildren(stage);
    const seq=++request;
    const diagnostic={...options(),dimensions:[],annotations:[],point_dimensions:[],hole_dimensions:[],hole_locations:[],drawing_sketch:[]};
    try{
      let data;
      try{
        data=await (await call('DRAWING_PREVIEW',diagnostic,pointDimensions,{callouts:holeDimensions,locations:holeLocations})).json();
      }catch(_){
        // A stale section/auxiliary/placement may prevent even the reduced
        // preview. Use a plain orthographic view solely as visual context.
        data=await (await call('DRAWING_PREVIEW',{...diagnostic,scale:null,section:null,detail:null,break_view:null,auxiliary_views:[],view_offsets:{},view_alignment:null,balloon_positions:{}},pointDimensions,{callouts:holeDimensions,locations:holeLocations})).json();
      }
      if(closed||seq!==request)return false;
      const parsed=new DOMParser().parseFromString(data.svg,'image/svg+xml');
      if(parsed.querySelector('parsererror'))throw Error('Invalid recovery SVG');
      const svg=document.importNode(parsed.documentElement,true);
      // The preview is intentionally not attached to normal drawing-edit
      // handlers, and is never passed to a file exporter.
      svg.setAttribute('aria-label','Diagnostic source geometry only');
      last=data;stage.append(svg);sizeSheet();
      referenceIssues=data.point_reference_issues||[];holeIssues=data.hole_reference_issues||[];
      renderBrowser(data);updateSourceState();
    }catch(_){
      if(closed||seq!==request)return false;
      banner.textContent='Recovery session: no diagnostic geometry available. Edit the linked source or repair references and retry.';
    }
    note.textContent='Native drawing opened for recovery: '+error+'. Use Repair all drawing references or edit the linked source.';
    return true;
  }
  async function applySetup(t,allowRecovery=false){
    if(busy||closed)return false;
    busy=true;
    try{
      if(t.version!==1||!['A','B'].includes(t.sheet)||!t.title_block)throw Error('Invalid drawing setup or title block template');
      if(t.kind==='drawing-setup'||t.kind==='native-drawing'){
        const native=t.kind==='native-drawing';
        if(!Array.isArray(t.dimensions)||!t.item_ledger||typeof t.item_ledger!=='object'||Array.isArray(t.item_ledger))throw Error('Invalid drawing setup');
        for(const name of ['annotations','hole_dimensions','hole_locations','point_dimensions','drawing_sketch','auxiliary_views']){
          if(t[name]!==undefined&&!Array.isArray(t[name]))throw Error('Invalid '+name);
        }
        if(t.scale!=null&&(!Number.isFinite(t.scale)||t.scale<=0||![10,5,2,1,.5,.25,.2,.1,.05,.02,.01,.005].includes(t.scale)))throw Error('Invalid drawing scale');
        if(t.display_mode!==undefined&&!['visible','hidden','wireframe'].includes(t.display_mode))throw Error('Invalid drawing display mode');
        if(t.source_sha256!==undefined&&(typeof t.source_sha256!=='string'||!/^[a-f0-9]{64}$/.test(t.source_sha256)))throw Error('Invalid drawing source fingerprint');
        const matches=t.source_sha256===await fingerprint();
        if(native){
          const link=validateNative(t);
          if(link.mode==='document'&&source.document_id!==link.document_id)
            throw Error('Wrong source document. Open the original linked part or assembly: '+link.filename);
          if(link.mode==='snapshot'&&!matches)
            throw Error('Legacy source has no persistent identity. Open its exact saved model or use a legacy drawing setup to explicitly rebind.');
        }else if(!matches&&!confirm(t.source_sha256?'This setup belongs to a different model snapshot. Apply it to the current model and revalidate all references?':'This legacy setup has no source fingerprint. Apply it to the current model and revalidate all references?')){
          note.textContent='Drawing setup load cancelled';return;
        }
        if(!canDiscard()){note.textContent='Drawing setup load cancelled';return;}
        const ok=await refresh(t.title_block,t.sheet,t.dimensions,t.item_ledger,t.annotations||[],t.scale??null,t.display_mode??'wireframe',t.section??null,t.detail??null,t.break_view??null,t.hole_dimensions??[],t.hole_locations??[],t.point_dimensions??[],true,t.view_offsets??{},t.balloon_positions??{},t.auxiliary_views??[],t.drawing_sketch??[],t.view_alignment??null);
        if(!ok&&allowRecovery&&native&&!matches&&t.source_link.mode==='document'&&!closed){
          const error=note.textContent;
          return await recoverNativeSetup(t,error);
        }
        if(ok){drawingId=native?t.drawing_id:newDrawingId();resetHistory();}
        if(ok&&matches){markClean();note.textContent=native?'Native drawing reopened; source and references verified.':'Drawing setup reopened and model references validated.';}
        else if(ok){cleanSnapshot='';updateSavedState();note.textContent=native?'Linked source revised. Drawing regenerated; review and save.':'Setup applied to current model. Review all dimensions and explicitly save a new setup.';}
        return ok;
      }else{
        // A title block template is a drawing edit, not a saved drawing setup.
        if(recoveryOnly)throw Error('Repair the recovered drawing before applying a title block template');
        return await refresh(t.title_block,t.sheet);
      }
    }catch(err){if(!closed)note.textContent=err.message;return false;}
    finally{busy=false;syncHistory();}
  }
  function saveTemplate(){if(!last||busy||sourceStale)return;download(new Blob([JSON.stringify({version:1,sheet,title_block:block},null,2)],{type:'application/json'}),'drawing-title-block.json');}
  async function saveSetup(native=false){
    if(sourceStale){note.textContent='Regenerate the revised source before saving';return;}
    if(!last||busy||closed)return;
    busy=true;
    try{
      const state=clone(setup());
      const source_sha256=await fingerprint();
      if(closed)return;
      if(native){
        const identity=validDocumentId(source.document_id)?source.document_id:null;
        const source_link={mode:identity?'document':'snapshot',document_id:identity,filename:String(documentName||sourceTitle)};
        const doc={...state,kind:'native-drawing',drawing_id:drawingId,source_sha256,source_link};
        const filename=sourceTitle.replace(/[<>:"/\\|?*\x00-\x1f]/g,'_').slice(0,160)||'drawing';
        download(new Blob([JSON.stringify(doc,null,2)],{type:'application/json'}),filename+'.EZdrw');
        note.textContent=identity?'Native drawing download requested. Linked by source document identity.':'Native drawing download requested. Legacy source is linked to this exact snapshot only.';
      }else{
        download(new Blob([JSON.stringify({...state,source_sha256},null,2)],{type:'application/json'}),'drawing-setup.json');
        note.textContent='Drawing setup download requested. Keep it with the source model.';
      }
      cleanSnapshot=canonical(state);updateSavedState();
    }catch(err){note.textContent=err.message;}
    finally{busy=false;syncHistory();}
  }
  async function exportFile(fmt){
    if(sourceStale){note.textContent='Regenerate the revised source before exporting';return;}
    if(!last||busy||closed)return;
    cancelSnap();const opts=options(),filename=fmt==='FAIR_NATIVE_ZIP'?'drawing-FAI.zip':fmt==='INSPECTION_CSV'?'drawing-inspection.csv':fmt==='BOM_CSV'?'drawing-bom.csv':'drawing-ansi-'+opts.sheet.toLowerCase()+'.'+fmt.split('_').pop().toLowerCase();
    busy=true;note.textContent='Exporting '+filename+'…';
    try{const r=await call(fmt,opts),blob=await r.blob();if(!closed){download(blob,filename);note.textContent='Exported '+filename;}}
    catch(err){if(!closed)note.textContent=err.message;}
    finally{busy=false;syncHistory();}
  }
  function dispose(){
    if(busy){note.textContent='Drawing operation in progress';return false;}
    if(!canDiscard())return false;
    cancelSnap();closed=true;request++;sessions.delete(owner.id);
    window.removeEventListener('beforeunload',guardUnload);observer.disconnect();workspace.unmount();
    return true;
  }
  const close=()=>dispose();
  function suspend(){
    if(busy||dragging||closed||overlay.querySelector('[data-reference-repair]'))return;
    cancelSnap();closeMenu();
    overlay.querySelector('[data-tolerance-editor]')?.remove();
    suspended=true;workspace.unmount();
    status('Drawing kept open. Edit this source model, then select Drawing sheet editor to resume.');
  }
  async function resume(){
    if(closed||!suspended||window.ezDrawingSourceState?.().id!==owner.id)return;
    if(!workspace.mount())return;
    suspended=false;sizeSheet();
    if(canonical(model)!==canonical(source)){
      source=clone(model);sourceDigest=null;sourceStale=true;cleanSnapshot='';
      // Old drawing history was approved against another geometry snapshot.
      resetHistory();updateSourceState();updateSavedState();
    }
    if(sourceStale){
      const ok=await refresh();
      if(ok)note.textContent='Source model revised. Drawing regenerated; review and save.';
    }else note.textContent='Drawing resumed; source model unchanged.';
  }
  select.setAttribute('aria-label','Drawing sheet size');
  for(const [label,control] of [['Sheet size',select],['View scale',scaleSelect],['Display style',modeSelect]]){
    const field=document.createElement('label');field.className='field';const caption=document.createElement('span');caption.textContent=label;field.append(caption,control);sheetProps.append(field);
  }
  const baseViewBtn=btn('Base View',()=>beginViewPlacement('base')),projectedViewBtn=btn('Projected View',()=>beginViewPlacement('projected'));
  const smartDimension=btn('Dimension',()=>pointDialog(null,'auto'));
  const autoLayout=btn('Automatic Layout',()=>{if(busy||closed||!last)return;if(dimensions.length||pointDimensions.length||holeDimensions.length||holeLocations.length||annotations.length||drawingSketch.length||section||detail||breakView||auxiliaryViews.length){note.textContent='Automatic Layout is available before annotating the sheet';return}moveViews({},null)});
  const projectionBtn=btn('Projection Standard',changeProjectionAngle);
  const flexibleBtn=btn('Flexible sheet layout',enableFlexibleLayout),isoViewBtn=btn('Isometric View',()=>{if(viewAlignment?.visible)beginViewPlacement('iso');else note.textContent='Enable flexible sheet layout first';});
  const resetViews=btn('Reset view positions',()=>moveViews(alignedOffsets({},viewAlignment))),resetBalloons=btn('Reset BOM balloons',()=>moveBalloon(null,null));
  const multiSection=btn('Add section (multi)',()=>beginAuxiliary('section',true)),multiDetail=btn('Add detail (multi)',()=>beginAuxiliary('detail',true)),inclinedView=btn('Auxiliary View',beginInclinedAuxiliary),clearAux=btn('Clear auxiliary views',()=>changeAuxiliary([]));
  const dimensionTools=[smartDimension,btn('Add dimension',()=>dimensionDialog()),btn('Point dimension',()=>pointDialog()),btn('Angular dimension',()=>pointDialog(null,'angular')),btn('Hole diameter',()=>holeDialog()),btn('Grouped hole callout',()=>beginHoleGroup()),btn('Manufacturing hole callout',()=>beginSnap('manufacturing')),btn('Hole radius',()=>beginSnap('radius')),btn('Hole location / spacing',()=>locationDialog())];
  const annotationTools=[btn('GD&T frame',()=>gdtDialog('frame')),btn('Datum',()=>gdtDialog('datum')),btn('Manufacturing note',()=>gdtDialog('note')),btn('General tolerances',()=>gdtDialog('general_tolerance')),btn('Surface finish',()=>gdtDialog('surface_finish'))];
  const template=btn('Save template',saveTemplate),save=btn('Save drawing setup',()=>saveSetup()),nativeSave=btn('Save native drawing',()=>saveSetup(true)),load=btn('Load template / setup',()=>loadInput.click()),closeButton=btn('Close',close);
  const editSource=btn('Edit source model',suspend),retrySource=btn('Regenerate drawing',()=>{if(!busy&&!closed)refresh();}),repairSource=btn('Repair dimension references',()=>repairPointReferences()),repairHoles=btn('Repair hole references',()=>repairHoleReferences()),repairAux=btn('Repair auxiliary source',()=>repairAuxiliarySource()),repairAll=btn('Repair all drawing references',()=>repairAllReferences());
  const outputs=[btn('Export SVG',()=>exportFile('ANSI_'+sheet+'_SVG')),btn('Export PDF',()=>exportFile('ANSI_'+sheet+'_PDF')),btn('Export DXF',()=>exportFile('ANSI_'+sheet+'_DXF')),btn('Export BOM CSV',()=>exportFile('BOM_CSV')),btn('Export inspection CSV',()=>exportFile('INSPECTION_CSV')),btn('Export native FAI',()=>exportFile('FAIR_NATIVE_ZIP'))];
  const fitButton=btn('Fit sheet',fitSheet),zoomIn=btn('Zoom in',()=>{const r=paper.getBoundingClientRect();zoomAt(1.25,r.x+r.width/2,r.y+r.height/2)}),zoomOut=btn('Zoom out',()=>{const r=paper.getBoundingClientRect();zoomAt(.8,r.x+r.width/2,r.y+r.height/2)});
  // Actual tabbed drawing ribbon, retaining every existing command handler.
  const art={
    base:'M3 3h18v18H3z M7 8h10v8H7z',
    projected:'M2 13h8v8H2z M14 13h8v8h-8z M2 2h8v7H2z M6 9v4M10 17h4',
    iso:'M12 2 22 7v10l-10 5-10-5V7z M2 7l10 5 10-5 M12 12v10',
    section:'M3 4h18v16H3z M12 2v20 M8 5h4M8 19h4 M14 8l5 5m-5 0 5 5m-5-15 5 5',
    detail:'M3 3h12v12H3z M8 9a4 4 0 1 0 8 0 4 4 0 1 0-8 0 M15 13l7 8 M17 17h5v5',
    auxiliary:'M2 20 8 3 21 7 15 23z M10 11l7-5 M13 5l4 1-1 4',
    break:'M3 5h18v14H3z M9 5l3 4-3 3 3 4-3 3 M15 5l3 4-3 3 3 4-3 3',
    dimension:'M3 3v19 M21 3v19 M3 15h18 M7 12l-4 3 4 3 M17 12l4 3-4 3 M9 9h6',
    pointdim:'M4 5h1v1H4z M20 19h1v1h-1z M5 6l15 13 M3 12l4-2-1 4 M17 14l4-1-1 4',
    center:'M12 2v20 M2 12h20 M12 8a4 4 0 1 0 0 8 4 4 0 1 0 0-8',
    datum:'M3 17h18 M12 17l-3 4h6z M12 14v-4 M7 2h10v8H7z M10 8l2-4 2 4',
    frame:'M1 7h22v10H1z M8 7v10 M16 7v10 M4 9v6 M2 12h4 M10 10h4 M10 14h4 M19 10v4',
    note:'M4 3h16v18H4z M7 7h10 M7 11h10 M7 15h7',
    tolerance:'M12 3v10 M7 8h10 M7 17h10 M7 21h10',
    finish:'M3 9l5 10 7-16 M8 19h13 M15 7h6',
    projection:'M2 6h10l3 12H2z M19 7a5 5 0 1 0 0 10 5 5 0 1 0 0-10',
    sheet:'M3 2h18v20H3z M5 4h14v16H5z M11 15h8v5h-8z',
    balloon:'M5 3a5 5 0 1 0 10 0 5 5 0 1 0-10 0 M10 8l10 12 M20 20l-4-1',
    save:'M4 3h14l3 3v15H3V3z M7 3v6h10V3 M7 21v-7h10v7',
    export:'M3 3h12v18H3z M12 12h10 M18 8l4 4-4 4',
    repair:'M3 19l10-10 M12 2l3 5 6-2-2 7-6 1 M3 19l2 2 3-3',
    table:'M3 3h18v18H3z M3 9h18 M3 15h18 M10 3v18',
    layout:'M2 2h20v20H2z M5 5h6v6H5z M5 14h6v5H5z M14 14h5v5h-5z',
    diameter:'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18 M3 21 21 3',
    hole:'M3 3h18v18H3z M12 7a5 5 0 1 0 0 10 5 5 0 1 0 0-10 M2 12h20',
    angular:'M3 21h19 M3 21 17 4 M10 21a7 7 0 0 0-3-5',
    radius:'M3 21a18 18 0 0 1 18-18 M3 21 15 9 M11 9h4v4'
  };
  const setArt=(b,key)=>{if(!art[key])return;const svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="none" stroke="black" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" d="'+art[key]+'"/></svg>';b.style.setProperty('--workspace-icon','url("data:image/svg+xml,'+encodeURIComponent(svg)+'")')};
  const tabGroups=[];
  function addGroup(tab,name,buttons,glyphs,keys=[],existing=null){
    const group=workspace.group(name,buttons,glyphs,existing);
    workspace.nav.lastElementChild.remove();
    group.dataset.drawingTab=tab;tabGroups.push(group);
    buttons.forEach((b,i)=>{setArt(b,keys[i]);if(!b.title)b.title=b.textContent;});
    return group;
  }
  addGroup('Place Views','Create',[baseViewBtn,projectedViewBtn,inclinedView,sectionBtn,detailBtn,isoViewBtn],['◫','◫','◫','◫','◉','◫'],['base','projected','auxiliary','section','detail','iso']);
  addGroup('Place Views','Modify',[breakBtn],['≋'],['break']);
  addGroup('Manage','View management',[multiSection,multiDetail,removeSection,removeDetail,removeBreak,clearAux,resetViews],['◫','◉','×','×','×','×','↺'],['section','detail']);
  addGroup('Manage','Layout',[autoLayout,projectionBtn,flexibleBtn],['▤','◫','▤'],['layout','projection','sheet']);
  addGroup('Annotate','Dimension',dimensionTools,['↔','↔','↔','∠','⌀','◎','⌴','R','⊕'],['dimension','dimension','pointdim','angular','diameter','hole','hole','radius','pointdim']);
  addGroup('Annotate','Symbols',annotationTools,['⌖','▣','≡','±','⌯'],['frame','datum','note','tolerance','finish']);
  const sketchToolbar=document.createElement('div');sketchToolbar.dataset.drawingSketchToolbar='true';sketchToolbar.setAttribute('role','toolbar');sketchToolbar.setAttribute('aria-label','Drawing sketch');
  addGroup('Sketch','Sketch',[btn('Sketch point',()=>beginDrawingSketch('point')),btn('Construction line',()=>beginDrawingSketch('line')),btn('Virtual sharp',()=>beginDrawingSketch('virtual_sharp')),btn('Centerline',()=>beginDrawingSketch('centerline')),btn('Bolt circle',()=>beginDrawingSketch('bolt_circle')),btn('Construction circle',()=>beginDrawingSketch('construction_circle')),btn('Circle diameter',()=>pointDialog(null,'circle_diameter')),constructionButton],['·','╱','∠','┄','◎','◌','⌀','◉'],['','','','center','','','diameter'],sketchToolbar);
  addGroup('Manage','Sheet',[toggle,resetBalloons,editSource,retrySource],['▤','↺','▱','↺'],['sheet','balloon']);
  addGroup('Manage','References',[repairSource,repairHoles,repairAux,repairAll],['⌖','⌖','⌖','⌖'],['repair','repair','repair','repair']);
  addGroup('View','View',[fitButton,zoomIn,zoomOut,undoBtn,redoBtn],['⛶','⊕','⊖','↶','↷']);
  addGroup('File','Document',[nativeSave,save,load,template,closeButton],['▣','▣','▱','▤','×'],['save','save','','sheet']);
  addGroup('File','Export',outputs,['⇩','⇩','⇩','⇩','⇩','⇩'],['export','export','export','table','table','balloon']);
  // Keep overflow tools reachable without a second ribbon row.
  let activeTab=preferredDrawingTab;
  const tabButtons=new Map();
  function chooseTab(tab){activeTab=preferredDrawingTab=tab;for(const [name,b] of tabButtons)b.setAttribute('aria-selected',String(name===tab));for(const g of tabGroups)g.hidden=tab!=='All Tools'&&g.dataset.drawingTab!==tab;bar.scrollLeft=0}
  for(const tab of ['Place Views','Annotate','Sketch','Manage','View','File','All Tools']){const b=btn(tab,()=>chooseTab(tab));b.dataset.drawingTabButton=tab;b.setAttribute('aria-selected','false');tabButtons.set(tab,b);workspace.nav.append(b)}
  chooseTab(activeTab);
  const sheetCSS=document.createElement('style');sheetCSS.textContent=`
  .drawing-workspace>.main{grid-template-columns:minmax(150px,14%) minmax(0,1fr) minmax(185px,17%)}
  .drawing-workspace .workspace-paper{background:#38434b}
  .drawing-workspace .workspace-stage{padding:12px}
  .drawing-workspace .cad-ribbon .tool{min-width:58px;max-width:128px;white-space:normal;height:43px}
  .drawing-workspace .cad-ribbon .group[hidden]{display:none!important}
  .drawing-workspace .cad-ribbon .group{flex:none}
  .drawing-workspace .drawing-tree-hint{padding:0 8px;color:var(--muted);font-size:12px}
  .drawing-workspace .workspace-command:empty{display:none}
  .drawing-workspace .workspace-command:not(:empty){background:#26312c;border:1px solid #506746;padding:8px;border-radius:5px}
  .drawing-workspace .workspace-paper svg .drawing-view-hit{fill:none;stroke:transparent;stroke-width:.08;pointer-events:stroke;cursor:move}
  .drawing-workspace .workspace-paper svg .drawing-view-hit:hover{stroke:#147fbc;stroke-dasharray:.06 .035}
  `;overlay.append(sheetCSS);
  const item=(b,key='')=>[b.textContent,key,()=>b.click(),b.disabled];
  workspace.menus={
    File:()=>[item(load,'Ctrl+O'),item(nativeSave,'Ctrl+S'),item(save),item(template),null,...outputs.map(b=>item(b)),null,item(closeButton,'Ctrl+W')],
    Edit:()=>[item(undoBtn,'Ctrl+Z'),item(redoBtn,'Ctrl+Y')],
    View:()=>[item(fitButton),item(zoomIn),item(zoomOut),item(resetViews),item(toggle),item(editSource),item(retrySource),item(repairSource),item(repairHoles),item(repairAux),item(repairAll)],
    Tools:()=>[...dimensionTools,...annotationTools].map(b=>item(b)),
    Help:()=>[['Drawing controls','',()=>alert('Wheel: zoom. Middle mouse: pan. Double-click a dimension or browser annotation to edit. Save drawing setup explicitly.')]]
  };
  workspace.quick={open:load,save:nativeSave,undo:undoBtn,redo:redoBtn,fit:fitButton};
  workspace.shortcuts={o:load,s:nativeSave,w:closeButton,z:undoBtn,y:redoBtn};
  workspace.close=close;
  workspace.footer.append(savedState);
  overlay.append(logoInput,loadInput,menu);overlay.addEventListener('click',e=>{if(!menu.contains(e.target))closeMenu();});
  overlay.addEventListener('keydown',e=>{e.stopPropagation();if(e.key.toLowerCase()==='d'&&!e.ctrlKey&&!e.altKey&&!e.metaKey&&!e.target.closest('input,textarea,select,[contenteditable=true],form')){e.preventDefault();chooseTab('Annotate');smartDimension.click();return;}if(e.key==='Escape'){if(overlay.querySelector('[data-reference-repair]'))return;if(menu.style.display!=='none')closeMenu();else if(snapSession)cancelSnap();else {selectedNode=null;renderBrowser(last||{});note.textContent='Ready'}return;}if((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.target.closest('input,textarea,select,[contenteditable=true],form')&&!snapSession){const key=e.key.toLowerCase();if(key==='z'||key==='y'){e.preventDefault();if(key==='y'||e.shiftKey)restoreHistory(redoHistory,undoHistory);else restoreHistory(undoHistory,redoHistory);}}});
  if(!workspace.mount()){observer.disconnect();return;}sessions.set(owner.id,{resume,dispose});window.addEventListener('beforeunload',guardUnload);syncHistory();
  if(initial){if(!await applySetup(initial,true)){const error=note.textContent;dispose();status('Drawing not opened: '+error,true);}}
  else await refresh();
}
const nav=document.querySelector('.cad-nav')||document.querySelector('header');
if(nav){const entry=btn('Drawing sheet editor',()=>openEditor());entry.title='Create or resume a native engineering drawing';nav.append(entry)}
const drawingButton=document.getElementById('drawing');if(drawingButton){drawingButton.onclick=()=>openEditor();drawingButton.title='Create or resume a native drawing';drawingButton.setAttribute('aria-label','New Drawing');const title=drawingButton.querySelector('.cad-title');if(title)title.textContent='New Drawing'}
})();
