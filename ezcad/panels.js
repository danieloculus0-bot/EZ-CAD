// Collapsible, resizable side panels: drag the inner edge of the model
// browser or properties panel, double-click it to collapse or restore.
// Ctrl+B toggles the browser, Ctrl+Shift+B the properties panel.
// Widths are an interface preference only (localStorage); no model data.
(()=>{
  const main=document.querySelector('.main');
  const left=main?.querySelector('aside.panel:not(.right)'), right=main?.querySelector('aside.panel.right');
  if(!main||!left||!right)return;
  const KEY='ezcad.panels.v1', MIN=150, COLLAPSED=0;
  const defaults={left:246,right:260,leftOpen:true,rightOpen:true};
  let state=defaults;
  try{state={...defaults,...JSON.parse(localStorage.getItem(KEY)||'{}')}}catch{}
  const css=document.createElement('style');
  css.textContent=`.main{grid-template-columns:var(--ez-left,246px) minmax(0,1fr) var(--ez-right,260px)!important;position:relative}
  .main>aside.panel.ez-collapsed{visibility:hidden;overflow:hidden;border:0}
  .ez-splitter{position:absolute;top:0;bottom:0;width:7px;margin-left:-3px;cursor:col-resize;z-index:30;background:transparent}
  .ez-splitter:hover,.ez-splitter.drag{background:linear-gradient(90deg,transparent 3px,#a8e05f 3px,#a8e05f 4px,transparent 4px)}
  .ez-panel-toggle{position:absolute;top:50%;z-index:31;width:14px;height:44px;margin-top:-22px;padding:0;border:1px solid #36434d;
    background:#1b2329;color:#a8e05f;font-size:10px;line-height:42px;border-radius:0 4px 4px 0;cursor:pointer;opacity:.75}
  .ez-panel-toggle.right{border-radius:4px 0 0 4px}.ez-panel-toggle:hover,.ez-panel-toggle:focus-visible{opacity:1}`;
  document.head.append(css);
  const leftSplit=Object.assign(document.createElement('div'),{className:'ez-splitter',title:'Drag to resize the model browser · double-click to collapse (Ctrl+B)'});
  const rightSplit=Object.assign(document.createElement('div'),{className:'ez-splitter',title:'Drag to resize properties · double-click to collapse (Ctrl+Shift+B)'});
  const leftBtn=Object.assign(document.createElement('button'),{className:'ez-panel-toggle',type:'button'});
  const rightBtn=Object.assign(document.createElement('button'),{className:'ez-panel-toggle right',type:'button'});
  leftSplit.setAttribute('role','separator');rightSplit.setAttribute('role','separator');
  main.append(leftSplit,rightSplit,leftBtn,rightBtn);
  const clamp=(w)=>Math.max(MIN,Math.min(Math.round(w),Math.max(MIN,main.clientWidth*.4)));
  function apply(save=true){
    const lw=state.leftOpen?clamp(state.left):COLLAPSED, rw=state.rightOpen?clamp(state.right):COLLAPSED;
    main.style.setProperty('--ez-left',lw+'px');main.style.setProperty('--ez-right',rw+'px');
    left.classList.toggle('ez-collapsed',!state.leftOpen);right.classList.toggle('ez-collapsed',!state.rightOpen);
    leftSplit.style.left=lw+'px';rightSplit.style.left=(main.clientWidth-rw)+'px';
    leftSplit.hidden=!state.leftOpen;rightSplit.hidden=!state.rightOpen;
    leftBtn.style.left=lw+'px';rightBtn.style.left=(main.clientWidth-rw-14)+'px';
    leftBtn.textContent=state.leftOpen?'◀':'▶';rightBtn.textContent=state.rightOpen?'▶':'◀';
    leftBtn.title=(state.leftOpen?'Hide':'Show')+' model browser (Ctrl+B)';rightBtn.title=(state.rightOpen?'Hide':'Show')+' properties (Ctrl+Shift+B)';
    leftBtn.setAttribute('aria-label',leftBtn.title);rightBtn.setAttribute('aria-label',rightBtn.title);
    leftBtn.setAttribute('aria-expanded',String(state.leftOpen));rightBtn.setAttribute('aria-expanded',String(state.rightOpen));
    if(save)try{localStorage.setItem(KEY,JSON.stringify(state))}catch{}
  }
  function toggle(side,open){state={...state,[side+'Open']:open??!state[side+'Open']};apply()}
  function drag(side,split){
    split.addEventListener('pointerdown',e=>{
      if(e.button!==0)return;e.preventDefault();split.setPointerCapture(e.pointerId);split.classList.add('drag');
      const box=main.getBoundingClientRect();
      const move=ev=>{state={...state,[side]:side==='left'?ev.clientX-box.left:box.right-ev.clientX};apply(false)};
      const up=()=>{split.classList.remove('drag');split.removeEventListener('pointermove',move);split.removeEventListener('pointerup',up);state={...state,[side]:clamp(state[side])};apply()};
      split.addEventListener('pointermove',move);split.addEventListener('pointerup',up);
    });
    split.addEventListener('dblclick',()=>toggle(side,false));
  }
  drag('left',leftSplit);drag('right',rightSplit);
  leftBtn.onclick=()=>toggle('left');rightBtn.onclick=()=>toggle('right');
  document.addEventListener('keydown',e=>{
    if(!(e.ctrlKey||e.metaKey)||e.altKey||e.key.toLowerCase()!=='b')return;
    const t=e.target;if(t&&(t.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)))return;
    e.preventDefault();toggle(e.shiftKey?'right':'left');
  });
  // A command that opens a form must never be hidden in a collapsed panel.
  const form=document.getElementById('form');
  if(form)new MutationObserver(()=>{if(!state.rightOpen&&typeof draft!=='undefined'&&draft)toggle('right',true)}).observe(form,{childList:true});
  new ResizeObserver(()=>apply(false)).observe(main);
  window.ezPanels={toggle,state:()=>({...state})};
  apply(false);
})();
