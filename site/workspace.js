/* Real EZ-CAD workspace, explicitly limited to browser mesh features. */
(()=>{
 const label=document.querySelector('header .tag');if(label)label.textContent='BROWSER PREVIEW · MESH ENGINE';
 const badge=document.querySelector('header .badge');if(badge)badge.textContent='WEB DEMO';
 const stats=document.querySelector('.stats .tag');if(stats)stats.textContent='GEOMETRY / MESH ESTIMATE';
 const footer=document.querySelector('footer');if(footer){footer.lastElementChild.textContent='Web preview';footer.querySelector('span:nth-last-child(2)').textContent='Local JS mesh engine'}
 const supported=new Set(['extrude']);
 const unsupported=[...document.querySelectorAll('[data-feature]')].filter(b=>!supported.has(b.dataset.feature)).concat([...document.querySelectorAll('[data-work]')],['#sm_face','#sm_flange','#sm_tab','#sm_slot','#sm_hole','#sm_cut','#sm_unfold','#sm_refold','#sm_flat','#mesh_import','#mesh_base','#mesh_combine','#gear_generator','#flat_export','#add_component','#drive_joint','#mechanism_tools','#pdf_to_cad','#auto_sketch','#multi_view','#image_to_mesh','#drawing','#sheet_export','#wb_fair','#wb_cam','#wb_parameters'].map(s=>document.querySelector(s)).filter(Boolean));
 for(const b of new Set(unsupported)){b.classList.add('desktop-only');b.setAttribute('aria-disabled','true');b.title='Available in full desktop EZ-CAD';b.addEventListener('click',e=>{e.stopImmediatePropagation();status('This command is available in full desktop EZ-CAD.',true)},true)}
 const css=document.createElement('style');css.textContent='.desktop-only{opacity:.42!important;cursor:not-allowed!important}';document.head.append(css);
 sample=function(){const a=uid(),b=uid();return commit({version:1,units:'in',features:[{id:a,type:'sketch',name:'Sketch 1 · Plate',kind:'rectangle',plane:'XY',offset:0,x:0,y:0,w:76.2,h:50.8},{id:uid(),type:'extrude',name:'Extrude 1',sketch:a,distance:12.7,operation:'join'},{id:b,type:'sketch',name:'Sketch 2 · Bore',kind:'circle',plane:'XY',offset:0,x:0,y:0,r:9.525},{id:uid(),type:'extrude',name:'Cut 1',sketch:b,distance:12.7,operation:'cut'}]},null)};
 renderForm();sample();
})();