const bookIcon='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="3" width="16" height="18" rx="3"/><path d="M8 8h8M8 12h8M8 16h5"/></svg>';
const noteApp=id=>'xhsdiscover://item/'+id;
function timeActions(p){
 const [x,y]=mapCoords(p)||[];
 const href=Number.isFinite(x)&&Number.isFinite(y)?'https://uri.amap.com/marker?position='+x+','+y+'&name='+encodeURIComponent(naviPlaceName(p)||p.name)+'&coordinate=gaode&callnative=1':'';
 const link=!p.site_only&&href?'<a href="'+esc(href)+'" target="_blank" rel="noopener noreferrer">'+(p.waypoints?.length?esc(p.idx+' · '+(p.nav_name||p.name)):'高德定位')+' ↗</a>':'';
 const extra=(p.waypoints||[]).map((v,j)=>{
  const xy=mapCoords(v);if(!xy)return '';
  const dest='https://uri.amap.com/marker?position='+xy.join(',')+'&name='+encodeURIComponent(v.name)+'&coordinate=gaode&callnative=1';
  return '<a href="'+esc(dest)+'" target="_blank" rel="noopener noreferrer">'+p.idx+'.'+(j+1)+' · '+esc(v.name)+' ↗</a>';
 }).join('');
 const r=p.reading;
 const likes=r?.likes!=null?'<span class="x-count">（'+esc(r.likes)+' 赞）</span>':'';
 const jump=r?'<a class="xhs-link" href="'+noteApp(r.note_id)+'" data-reading="'+p.idx+'" aria-haspopup="dialog" title="'+esc('小红书 · '+r.title)+'" aria-label="'+esc('小红书 · '+r.label+'，'+r.title)+'">'+bookIcon+'<span>'+esc(r.label)+'</span>'+likes+'<span aria-hidden="true">↗</span></a>':'';
 return link||jump||extra?'<div class="poi-actions">'+link+extra+jump+'</div>':'';
}
function setupNotes(){
 const dlg=document.getElementById('note-reader');
 if(!dlg)return;
 const head=dlg.querySelector('h2');
 const sub=dlg.querySelector('.note-meta'),copy=dlg.querySelector('[data-copy]'),message=dlg.querySelector('[role=status]');
 let from=null;
 function openCard(trigger) {
  const idx=Number(trigger.dataset.reading);
  const food=trigger.hasAttribute('data-food-note');
  const p=food?D.food_readings?.[Number(trigger.dataset.foodNote)]:D.days[currentDay-1]?.pois.find(p=>p.idx===idx);
  const r=p?.reading;
  if(!r||trigger.getAttribute('href')!==noteApp(r.note_id))return;
  from=trigger;
  dlg.querySelector('.note-place').textContent='小红书 · '+(food?p.city+'美食':p.name);
  head.textContent=r.title;
  sub.textContent=r.date.replaceAll('-','.')+' 发布'+(r.likes!=null?'　·　'+r.likes+' 赞（'+r.asof+' 记录）':'');
  dlg.querySelector('.note-reason').textContent=r.reason;
  dlg.querySelector('[data-app]').href=noteApp(r.note_id);
  const code=food?null:document.getElementById('qr-d'+currentDay+'-p'+idx+(typeof variantSuffix==='function'?variantSuffix(D.days[currentDay-1]):''));
  dlg.querySelector('.note-scan').hidden=!code;
  dlg.querySelector('.note-code').replaceChildren(...(code?[code.content.cloneNode(true)]:[]));
  message.textContent='若未唤起 App，可复制原题到小红书查找。';
  if(!dlg.open){if(typeof dlg.showModal==='function')dlg.showModal();else dlg.setAttribute('open','')}
  dlg.scrollTop=0;
 }
 for(const area of document.querySelectorAll('#day-panel,#food-panel'))area.addEventListener('click',ev=>{
  const trigger=ev.target.closest('a[data-reading],a[data-food-note]');
  if(!trigger)return;
  if(!/Android|iPhone|iPad|iPod/i.test(navigator.userAgent))ev.preventDefault();
  openCard(trigger);
 });
 function close(){
  if(dlg.open&&typeof dlg.close==='function')dlg.close();else dlg.removeAttribute('open');
  if(from?.isConnected)from.focus({preventScroll:true});
 }
 dlg.querySelector('[data-dismiss]').onclick=close;
 dlg.addEventListener('click',e=>{if(e.target===dlg){const b=dlg.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)close()}});
 window.addEventListener('hashchange',()=>{if(dlg.open)close()});
 copy.onclick=async()=>{
  try{await navigator.clipboard.writeText(head.textContent);message.textContent='原题已复制，可粘贴到小红书。'}
  catch(_){const sel=window.getSelection(),range=document.createRange();range.selectNodeContents(head);sel.removeAllRanges();sel.addRange(range);message.textContent='已选中原题，请长按或使用复制快捷键。'}
 };
 const u=new URL(location.href);
 if(u.searchParams.has('note')){
  const idx=Number(u.searchParams.get('note'));
  u.searchParams.delete('note');
  try{history.replaceState(history.state,'',u.href)}catch(_){}
  if(Number.isSafeInteger(idx)&&u.hash==='#day-'+currentDay){
   const trigger=document.querySelector('#day-panel [data-reading="'+idx+'"]');
   if(trigger){trigger.scrollIntoView({block:'center',behavior:'instant'});trigger.focus({preventScroll:true});openCard(trigger)}
  }
 }
}
