/* Committed sketch visibility and non-mutating exact extrusion preview. */
(function(){
  let timer=null, epoch=0, preview=null;
  const previousDraw=draw, previousRender=renderForm;
  function activeExtrusion(){return mode==='model'&&draft?.type==='extrude'}
  function profileSelection(){return Array.from(document.querySelectorAll('[data-extrusion-region]:checked'),e=>e.value)}
  function schedule(){
    clearTimeout(timer);preview=null;const serial=++epoch;
    if(!activeExtrusion()){draw();return}
    const pending=$('extrusion_preview_note');if(pending)pending.textContent='Updating preview…';
    const f=draft,base=model,revision=requestId;
    timer=setTimeout(async()=>{
      if(draft!==f||model!==base||requestId!==revision||serial!==epoch)return;
      const note=$('extrusion_preview_note');
      try{
        formValues();
        const candidate=copy(f), next=copy(base);
        const source=base.features.find(x=>x.id===candidate.sketch&&!x.suppressed);
        if(!source)throw Error('Select a sketch');
        if(source.kind==='regions'){
          candidate.region_ids=profileSelection();
          if(!candidate.region_ids.length)throw Error('Select a closed region');
        }else delete candidate.region_ids;
        const idx=next.features.findIndex(x=>x.id===candidate.id);
        if(idx<0)next.features.push(candidate);else next.features[idx]=candidate;
        directEquations(next,candidate);
        const result=await build(next);
        if(draft!==f||model!==base||requestId!==revision||serial!==epoch)return;
        preview={f,base,revision,result};draw();if(note)note.textContent='Live geometry preview';
      }catch(e){if(draft===f&&model===base&&serial===epoch){preview=null;draw();if(note)note.textContent='Preview: '+e.message;console.error('Extrusion preview:',e)}}
    },250);
    draw();
  }
  function paths(groups,ids,color,width){
    if(!groups)return;
    for(const [id,edges] of Object.entries(groups)){
      if(ids&& !ids.includes(id))continue;
      for(const edge of edges){const p=edge.map(v=>project(v));for(let j=1;j<p.length;j++)line(p[j-1],p[j],color,width)}
    }
  }
  draw=function(){
    previousDraw();
    if(mode!=='model')return;
    const current=preview&&preview.f===draft&&preview.base===model&&preview.revision===requestId?preview.result:null;
    if(activeExtrusion()&&current?.triangles?.length){
      ctx.save();try{ctx.globalAlpha=.55;rasterSolid(current.vertices.map(v=>project(v)),current.triangles,basis(),current);
      for(const edge of current.edges||[]){const p=edge.map(v=>project(v));for(let j=1;j<p.length;j++)line(p[j-1],p[j],'#b9a3ff',1.5)}
      }finally{ctx.restore();}
    }
    const sketches=mesh.sketch_edges||{};
    const used=new Set(model.features.filter(f=>!f.suppressed&&f.type!=='sketch').flatMap(f=>[f.sketch,...(f.sections||[])]));
    for(const [id,groups] of Object.entries(sketches)){
      if(activeExtrusion()&&id===draft.sketch){
        paths(groups,null,'#88a9aa',1.2);
        const source=model.features.find(f=>f.id===id);
        paths(groups,source?.kind==='regions'?profileSelection():null,'#bcf36b',2.5);
      }else if(!used.has(id)||(!activeExtrusion()&&selected===id))paths(groups,null,'#bcf36b',1.7);
    }
  };
  renderForm=function(){
    previousRender();
    if(activeExtrusion()){
      const note=document.createElement('p');note.id='extrusion_preview_note';note.textContent='Preparing live preview…';
      $('form').append(note);
    }
    schedule();
  };
  const host=$('form');
  for(const event of ['input','change','click'])host.addEventListener(event,e=>{
    if(activeExtrusion()&&(event!=='click'||e.target.closest('svg')))schedule();
  });
  /* Native local HID reader, independent of browser input simulation. */
  function decode(id,data){
    if(id===1&&data.byteLength>=12)return {offset:0,values:Array.from({length:6},(_,i)=>data.getInt16(i*2,true))};
    if((id===1||id===2)&&data.byteLength>=6)return {offset:id===1?0:3,values:Array.from({length:3},(_,i)=>data.getInt16(i*2,true))};
    return null;
  }
  const defaults={version:2,sensitivity:0.6,deadzone:8,invert:[false,false,false,false,false,false]};
  let config=defaults;
  try{const saved=JSON.parse(localStorage.getItem('ezcad-spacemouse')||'null');if(saved&&saved.version===2&&Array.isArray(saved.invert)&&saved.invert.length===6)config={...defaults,...saved}}catch{}
  // HID +X right, +Y toward operator, +Z down; rotations about those axes.
  // Convert to screen-relative object motion, not camera fly-through.
  function mapHidToObject(raw){return [raw[0],raw[2],raw[1],raw[3],raw[5],raw[4]]}
  function applyMotion(raw,dt){
    const v=mapHidToObject(raw).map((x,i)=>(Math.abs(x)<config.deadzone?0:Math.max(-1,Math.min(1,x/350)))*(config.invert[i]?-1:1)*config.sensitivity);
    if(!v.some(Boolean))return;
    // 3Dconnexion raw axes: translate screen X/Y, dolly Z; rotate pitch/yaw/roll.
    view.px+=v[0]*8*dt;view.py+=v[1]*8*dt;
    view.zoom=Math.max(.02,Math.min(500,view.zoom*Math.exp(v[2]*.035*dt)));
    if(mode==='model'){
      orbitCamera(v[4]*.025*dt,v[3]*.025*dt,v[5]*.025*dt);
    }
    draw();
  }
  let connected=false,motionTimer=0,motionEpoch=0,last=0,raw=[0,0,0,0,0,0],filtered=[0,0,0,0,0,0],motionFrame=0,sampleAt=0;
  const control=document.createElement('button');control.id='ez_spacemouse';control.textContent='Connect SpaceMouse';
  const parent=document.querySelector('.viewcontrols');parent.append(control);control.style.gridColumn='span 2';
  const settings=document.createElement('details');settings.style.gridColumn='span 2';
  settings.innerHTML='<summary>SpaceMouse settings</summary><label>Sensitivity <input type="range" min="0.2" max="3" step="0.1" id="ez_sm_sens"></label><label>Deadzone <input type="number" min="0" max="150" id="ez_sm_dead"></label><div id="ez_sm_axes"></div><small id="ez_sm_readout">Raw HID: X Y Z | Rx Ry Rz</small>';
  parent.append(settings);
  const resetConfig=document.createElement('button');resetConfig.textContent='Restore standard controls';settings.append(resetConfig);
  resetConfig.onclick=()=>{config={...defaults,invert:[...defaults.invert]};persist();sens.value=config.sensitivity;dead.value=config.deadzone;settings.querySelectorAll('#ez_sm_axes input').forEach((el,i)=>el.checked=config.invert[i])};
  const persist=()=>localStorage.setItem('ezcad-spacemouse',JSON.stringify(config));
  const sens=settings.querySelector('#ez_sm_sens'),dead=settings.querySelector('#ez_sm_dead');
  sens.value=config.sensitivity;dead.value=config.deadzone;
  sens.oninput=()=>{config.sensitivity=Number(sens.value);persist()};
  dead.onchange=()=>{config.deadzone=Math.max(0,Math.min(150,Number(dead.value)||0));persist()};
  ['Horizontal pan','Vertical pan','Zoom','Tilt','Twist','Roll'].forEach((name,i)=>{
    const label=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.checked=config.invert[i];
    input.onchange=()=>{config.invert[i]=input.checked;persist()};
    label.append(input,'Invert '+name);settings.querySelector('#ez_sm_axes').append(label);
  });
  async function command(operation){
    const response=await fetch('/api/spacemouse',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operation})});
    if(!response.ok)throw Error('Local SpaceMouse service unavailable');
    return response.json();
  }
  function reset(){
    connected=false;motionEpoch++;clearTimeout(motionTimer);cancelAnimationFrame(motionFrame);raw.fill(0);filtered.fill(0);control.textContent='Connect SpaceMouse';
  }
  function animateMotion(now){
    if(!connected)return;
    const elapsed=Math.max(0,Math.min(40,now-last));last=now;
    const focused=!document.hidden&&document.hasFocus()&&!drag&&!['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName);
    if(!focused||now-sampleAt>125){filtered.fill(0)}
    else{
      const alpha=1-Math.exp(-elapsed/45);
      for(let i=0;i<6;i++){
        const target=Math.abs(raw[i])<config.deadzone?0:raw[i];
        filtered[i]+=(target-filtered[i])*alpha;
        if(target===0&&Math.abs(filtered[i])<config.deadzone)filtered[i]=0;
      }
      if(elapsed>0)applyMotion(filtered,elapsed/16.67);
    }
    motionFrame=requestAnimationFrame(animateMotion);
  }
  async function poll(serial){
    if(!connected||serial!==motionEpoch)return;
    try{
      const response=await fetch('/api/spacemouse',{cache:'no-store',signal:AbortSignal.timeout(1200)});
      if(!response.ok)throw Error('Local SpaceMouse service unavailable');
      const data=await response.json();if(!connected||serial!==motionEpoch)return;
      if(data.state==='error'||data.state==='disconnected'){reset();status('SpaceMouse: '+(data.message||data.state),true);return}
      raw=Array.isArray(data.axes)&&data.axes.length===6?data.axes.map(x=>Number.isFinite(x)?x:0):[0,0,0,0,0,0];
      sampleAt=performance.now();
      control.textContent=data.state==='connected'?'Disconnect '+data.name:'Connecting SpaceMouse…';
      if(settings.open)settings.querySelector('#ez_sm_readout').textContent=raw.join(' | ');
      motionTimer=setTimeout(()=>poll(serial),25);
    }catch(e){if(serial===motionEpoch){reset();status('SpaceMouse: '+e.message,true)}}
  }
  control.onclick=async()=>{
    control.disabled=true;
    try{
      if(connected){reset();await command('disconnect');return}
      await command('connect');connected=true;last=performance.now();sampleAt=0;poll(++motionEpoch);motionFrame=requestAnimationFrame(animateMotion);
    }catch(e){reset();status('SpaceMouse: '+e.message,true)}
    finally{control.disabled=false}
  };
  window.addEventListener('pagehide',()=>{if(connected){reset();fetch('/api/spacemouse',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"operation":"disconnect"}',keepalive:true}).catch(()=>{})}});
  window.ezcadDecodeSpaceMouseReport=decode;
  window.ezcadApplySpaceMouseMotion=applyMotion;
  window.ezcadMapHidToObject=mapHidToObject;
  renderForm();draw();
})();
