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
  /* 3Dconnexion direct HID support. Chromium loopback is a secure context.
     Separate translation/rotation reports and combined 6-axis packets. */
  const axes=[0,0,0,0,0,0],stamp=[0,0];let device=null,last=performance.now(),raf=0;
  function decode(id,data){
    if(id===1&&data.byteLength>=12)return {offset:0,values:Array.from({length:6},(_,i)=>data.getInt16(i*2,true))};
    if((id===1||id===2)&&data.byteLength>=6)return {offset:id===1?0:3,values:Array.from({length:3},(_,i)=>data.getInt16(i*2,true))};
    return null;
  }
  function input(e){
    const report=decode(e.reportId,e.data);if(!report)return;
    report.values.forEach((v,i)=>{axes[report.offset+i]=v;stamp[Math.floor((report.offset+i)/3)]=performance.now()});
  }
  function update(t){
    if(!device)return;
    const dt=Math.min(50,t-last)/16.67;last=t;
    if(t-stamp[0]>150)axes.fill(0,0,3);if(t-stamp[1]>150)axes.fill(0,3,6);
    const v=axes.map(x=>Math.abs(x)<8?0:Math.max(-1,Math.min(1,x/350)));
    if(!document.hidden&&document.hasFocus()&&v.some(Boolean)){
      view.px+=v[0]*8*dt;view.py+=v[1]*8*dt;
      view.zoom=Math.max(.02,Math.min(500,view.zoom*Math.exp(-v[2]*.035*dt)));
      if(mode==='model'){view.pitch=Math.max(-Math.PI/2,Math.min(Math.PI/2,view.pitch-v[3]*.025*dt));view.yaw-=v[4]*.025*dt;view.roll=(view.roll||0)+v[5]*.025*dt}
      draw();
    }
    raf=requestAnimationFrame(update);
  }
  async function disconnect(){
    const old=device;device=null;cancelAnimationFrame(raf);axes.fill(0);
    if(old){old.removeEventListener('inputreport',input);if(old.opened)await old.close()}
    control.textContent='Connect SpaceMouse';
  }
  const control=document.createElement('button');control.id='ez_spacemouse';control.textContent='Connect SpaceMouse';
  control.title='Connect a six-axis 3Dconnexion controller';document.querySelector('.viewcontrols').append(control);control.style.gridColumn='span 2';
  control.onclick=async()=>{
    try{
      if(device){await disconnect();return}
      if(!navigator.hid)throw Error('Direct SpaceMouse HID requires a supported Chromium browser');
      const choices=await navigator.hid.requestDevice({filters:[{vendorId:0x256f,usagePage:1,usage:8},{vendorId:0x046d,usagePage:1,usage:8}]});
      if(!choices.length)return;
      const candidate=choices[0];await candidate.open();device=candidate;axes.fill(0);stamp.fill(0);
      device.addEventListener('inputreport',input);last=performance.now();raf=requestAnimationFrame(update);control.textContent='SpaceMouse connected';
      status('SpaceMouse direct HID connected');
    }catch(e){status('SpaceMouse: '+e.message,true)}
  };
  navigator.hid?.addEventListener('disconnect',e=>{if(e.device===device)disconnect().catch(()=>{})});
  window.addEventListener('blur',()=>axes.fill(0));
  window.addEventListener('pagehide',()=>{if(device)disconnect().catch(()=>{})});
  // Pure decoder exposed only for regression tests; does not access devices.
  window.ezcadDecodeSpaceMouseReport=decode;
  renderForm();draw();
})();
