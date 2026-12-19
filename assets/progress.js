// Shared by the two interactive pages. Store display state only, never form values or links.
function readingProgress(kind, trip, revision) {
  const key='travel-planner:progress:v1:'+kind+':'+trip;
  const nav=performance.getEntriesByType?.('navigation')[0]?.type;
  const explicit=new URLSearchParams(location.search);
  const deep=['note','variant','expense'].some(k=>explicit.has(k)) ||
    (location.hash && (!['back_forward','reload'].includes(nav) || location.hash==='#ledger'));
  let saved;
  if(!deep)try{
    const last=JSON.parse(localStorage.getItem(key));
    if(last && typeof last.section==='string' && last.revision===revision && Number.isFinite(last.y))saved=last;
  }catch{}

  const blocks=()=>document.querySelectorAll('#day-panel li[data-slot-id],#pane article[id],#export-panel');
  const blockId=el=>el.dataset.slotId||el.id;
  const details=()=>document.querySelectorAll('#cost-details,#pane details,#hotel-commute details');
  const detailId=el=>el.id||el.closest('article[id]')?.id||el.className;
  const toggles=()=>document.querySelectorAll('#food-trigger,.wx-open');
  function start(current){
    const state=current();
    const resume=saved && saved.section===state.section && saved.variant===state.variant;
    if(resume){
      try{history.scrollRestoration='manual';}catch{}
      if(Array.isArray(saved.open)){
        for(const el of details())if(saved.open.includes(detailId(el)))el.open=true;
        for(const el of toggles())if(saved.open.includes(el.getAttribute('aria-controls')) &&
          el.getAttribute('aria-expanded')==='false')el.click();
      }
      // Anchor to the nearest stop/card so a reflow above it doesn't shift the reader.
      const anchor=saved.anchor && Array.from(blocks()).find(el=>blockId(el)===saved.anchor);
      function restore(){
        const y=anchor && anchor.getClientRects().length && Number.isFinite(saved.offset)
          ? scrollY+anchor.getBoundingClientRect().top-saved.offset : saved.y;
        window.scrollTo({top:Math.max(0,y),behavior:'instant'});
      }
      let observer;
      function stop(){
        observer?.disconnect();
        for(const name of interactions)window.removeEventListener(name,stop,true);
      }
      const interactions=['pointerdown','touchstart','wheel','keydown','hashchange','pagehide'];
      for(const name of interactions)window.addEventListener(name,stop,{capture:true,passive:true});
      restore();
      if(typeof ResizeObserver==='function'){
        observer=new ResizeObserver(restore);
        observer.observe(document.body);
      }
      setTimeout(stop,1800);
    }

    let timer,dirty=false;
    function flush(){
      clearTimeout(timer);
      if(!dirty)return;
      dirty=false;
      const pos={...current(),revision,y:scrollY,open:[]};
      for(const el of details())if(el.open)pos.open.push(detailId(el));
      for(const el of toggles())if(el.getAttribute('aria-expanded')==='true')pos.open.push(el.getAttribute('aria-controls'));
      for(const el of blocks()){
        const rect=el.getBoundingClientRect();
        if(rect.height && rect.bottom>0 && rect.top<innerHeight){
          pos.anchor=blockId(el);pos.offset=rect.top;break;
        }
      }
      try{localStorage.setItem(key,JSON.stringify(pos));}catch{}
    }
    function schedule(){
      dirty=true;
      clearTimeout(timer);
      timer=setTimeout(flush,160);
    }
    window.addEventListener('scroll',schedule,{passive:true});
    window.addEventListener('hashchange',schedule);
    document.addEventListener('toggle',schedule,true);
    document.addEventListener('change',schedule,true);
    document.addEventListener('click',ev=>{
      schedule();
      if(ev.target.closest?.('a[href]:not([href^="#"])'))flush();
    },true);
    document.addEventListener('visibilitychange',()=>{if(document.hidden)flush();});
    window.addEventListener('pagehide',flush);
  }
  return {saved,start};
}
