/* One local record per trip. No sync service, requests, credentials or analytics. */
window.TravelBook = (function (model) {
  'use strict';
  const key = 'travel-planner:book:v1:' + model.trip_id;
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
  const money = v => '¥' + (v/100).toLocaleString('zh-CN', {minimumFractionDigits:v%100 ? 2 : 0,maximumFractionDigits:2});
  const parseMoney = s => {
    const m = /^(\d{1,7})(?:\.(\d{1,2}))?$/.exec(String(s).trim());
    return m ? Number(m[1])*100 + Number((m[2] || '').padEnd(2,'0')) : NaN;
  };
  const today = () => new Date(Date.now()+28800000).toISOString().slice(0,10);
  const initial = () => ({format:'travel-book/1',trip_id:model.trip_id,revision:model.revision,
    records:{},done:{},packed:{},answers:{},checks:{},feedback:'',ledger:[],changed:''});
  const group = id => model.groups.find(g=>g.id===id);
  // Reserved private selection. It cannot collide with public option identifiers.
  const custom='__other__';
  const canAdd = g=>g && ['住宿','租车','交通','预约'].includes(g.category) && !model.branch_ids.includes(g.id);
  const validChoice = (g,id)=>g && (g.options.includes(id) || id===custom && canAdd(g));
  const object = o => !!o && typeof o==='object' && !Array.isArray(o);
  const str = (s,n=1000) => typeof s==='string' && s.length<=n;
  const categories = ['交通','住宿','餐饮','门票','租车','油费路桥','向导接驳','装备','购物','其他'];
  const assert = (ok,msg) => { if(!ok) throw Error(msg || '文件格式不完整，请重新导出'); };
  const sameKeys = (o,list) => object(o) && Object.keys(o).every(k=>list.includes(k));
  const verify = s => {
    assert(sameKeys(s,[...Object.keys(initial()),'retiredBookings','estimates']) && s.format==='travel-book/1','请使用“设备备份”文件');
    assert(s.trip_id===model.trip_id,'这是另一趟行程的备份');
    assert(s.revision===model.revision,'备份版本与网页不同，请先核对变更');
    if(s.retiredBookings!==undefined){
      assert(Array.isArray(s.retiredBookings) && s.retiredBookings.every(r=>
        sameKeys(r,['id','choice','note','revision','label']) && (r.label===undefined || str(r.label,180)) && str(r.id,64) && str(r.choice,64) &&
        str(r.note) && str(r.revision,64)),'旧预订记录格式不正确');
    }
    assert(str(s.feedback,3000) && str(s.changed,45) && str(s.revision,64));
    for (const [field,keys] of [['done',model.events],['packed',model.packing],['answers',model.questions]]) {
      assert(object(s[field]));
      for (const [id,value] of Object.entries(s[field])) {
        assert(keys.includes(id),'旧文件有变更项，请保留私人备份并核对新版');
        assert(field==='answers' ? str(value) : typeof value==='boolean');
      }
    }
    assert(object(s.records));
    if(s.checks===undefined)s.checks={};
    assert(object(s.checks) && Object.entries(s.checks).every(([k,v])=>/^[a-f0-9]{24}$/.test(k)&&typeof v==='boolean'));
    for (const [k,r] of Object.entries(s.records)) {
      const g=group(k);
      assert(g && sameKeys(r,['choice','status','note','label']) && (r.label===undefined || str(r.label,180)) && (r.choice==='' || validChoice(g,r.choice)),
        '旧文件有变更项，请保留私人备份并核对新版');
      assert(['pending','selected','booked','skip'].includes(r.status) && str(r.note));
      assert(!['selected','booked'].includes(r.status) || !!r.choice);
      assert(r.status!=='booked' || g.category!=='玩法');
      assert(!['pending','skip'].includes(r.status) || !r.choice);
      assert(!model.branch_ids.includes(k) || r.status!=='skip');
    }
    if(s.estimates!==undefined){
      assert(Array.isArray(s.estimates));
      const seen=new Set();
      for(const x of s.estimates){
        assert(sameKeys(x,['group','option','base','fee','count']) && validChoice(group(x.group),x.option) &&
          (x.base===null || Number.isSafeInteger(x.base) && x.base>=0) &&
          Number.isSafeInteger(x.fee) && x.fee>=0 && Number.isInteger(x.count) && x.count>=1 && x.count<=999 &&
          (x.base??0)+x.fee*x.count<=999999999,'预估金额格式不正确');
        const key=JSON.stringify([x.group,x.option]);
        assert(!seen.has(key),'重复的预估金额');seen.add(key);
      }
    }
    assert(Array.isArray(s.ledger) && s.ledger.length<=10000);
    const used=new Set();
    for(const a of s.ledger){
      assert(sameKeys(a,['id','date','title','category','payer','amount','group','option']) &&
        typeof a.id==='string' && /^[a-z0-9-]{5,64}$/i.test(a.id) && !used.has(a.id) &&
        str(a.date,10) && /^\d{4}-\d\d-\d\d$/.test(a.date) && Number.isFinite(Date.parse(a.date)) &&
        new Date(a.date).toISOString().slice(0,10)===a.date && str(a.title,90) && a.title.trim() &&
        categories.includes(a.category) && str(a.payer,24) &&
        Number.isSafeInteger(a.amount) && Math.abs(a.amount)>0 && Math.abs(a.amount)<=999999999 &&
        str(a.group,64) && str(a.option,64) && (!a.group || validChoice(group(a.group),a.option)),'账目格式不正确');
      used.add(a.id);
    }
    return s;
  };
  // Project an older record onto this itinerary. Never infer a replacement booking.
  function project(raw) {
    assert(object(raw) && raw.format==='travel-book/1' && raw.trip_id===model.trip_id &&
      str(raw.revision,64),'请选择同一行程的设备备份');
    const s=JSON.parse(JSON.stringify(raw)), changes=[];
    for(const [k,ids] of [['done',model.events],['packed',model.packing],['answers',model.questions]]){
      assert(object(s[k]));
      for(const id of Object.keys(s[k]))if(!ids.includes(id)){
        delete s[k][id];changes.push(id);
      }
    }
    assert(object(s.records) && Array.isArray(s.ledger));
    for(const [id,r] of Object.entries(s.records)){
      const g=group(id);
      assert(object(r));
      if(!g || r.choice && !validChoice(g,r.choice) ||
         r.status==='booked' && g.category==='玩法' || r.status==='skip' && model.branch_ids.includes(id)){
        changes.push(id+(r.status==='booked'?'（曾订，请核退改）':''));
        if(r.status==='booked'){
          if(s.retiredBookings===undefined)s.retiredBookings=[];
          assert(Array.isArray(s.retiredBookings));
          s.retiredBookings.push({id,choice:r.choice,note:r.note,revision:raw.revision,label:r.label});
        }
        delete s.records[id];
      }
    }
    if(Array.isArray(s.estimates)){
      s.estimates=s.estimates.filter(x=>{
        assert(object(x));
        if(validChoice(group(x.group),x.option))return true;
        changes.push('失效选项的预估价');return false;
      });
    }
    for(const a of s.ledger){
      assert(object(a));
      if(a.group && !validChoice(group(a.group),a.option)){
        changes.push(a.group+'（解除账目关联，保留实付）');
        a.group='';a.option='';
      }
    }
    s.revision=model.revision;
    return {incoming:verify(s),changes};
  }
  let state=initial(), version='', enabled=true, notice='', migrating=false, unreadable=false;
  const listeners=new Set();
  function read(){
    try {version=localStorage.getItem(key)||'';}
    catch {enabled=false;notice='浏览器限制保存，关闭前请下载设备备份。';return;}
    migrating=false;unreadable=false;notice='';state=initial();
    if(!version)return;
    try {
      const parsed=JSON.parse(version);
      // Project local identifiers even when a publisher reused a revision.
      // Do not rewrite storage on page load. Cached versions may still be open.
      const {incoming,changes}=project(parsed);
      state=incoming;
      migrating=parsed.revision!==model.revision || changes.length>0;
      if(migrating){
        notice='已沿用有效记录，旧选项失效时采用新版建议。';
      }
    } catch {
      unreadable=true;
      notice='旧记录无法读取，原件保留。可临时切换方案，或在账本或准备页底部按新版重新开始。';
    }
  }
  read();
  const record = id => Object.hasOwn(state.records,id) ? state.records[id] : {choice:'',status:'pending',note:''};
  const chosen = id => record(id).choice || group(id)?.preferred;
  const active = item => Object.entries(item.when || {}).every(([id,allowed])=>
    record(id).status!=='skip' && allowed.includes(chosen(id)) && active(group(id)));
  const summary = () => (notice || (state.changed ? '已保存在此浏览器 · '+new Date(state.changed).toLocaleString('zh-CN',{hour:'2-digit',minute:'2-digit'}) : '仅保存在此浏览器，换设备请导入备份'))+
    (state.retiredBookings?.length?' 有 '+state.retiredBookings.length+' 项旧预订，请在行前准备核对。':'');
  function notify(reason='change'){
    document.querySelectorAll('[data-save-message]').forEach(el=>el.textContent=summary());
    listeners.forEach(fn=>fn(reason));
  }
  function loadLatest(){
    if(!enabled)return;
    try{
      const raw=localStorage.getItem(key)||'';
      if(raw===version)return;
      read();
      notify('external');
    }catch{enabled=false;notice='无法同步其他标签页，请先导出备份。';notify('warning');}
  }
  function update(fn,reason='change',replace=''){
    if(enabled) {
      try{
        if((localStorage.getItem(key)||'')!==version){
          loadLatest();window.alert('另一页刚更新了这趟行程。已载入最新记录，请再次确认这项修改。');return false;
        }
      }catch{enabled=false;}
    }
    const copy=replace?initial():JSON.parse(JSON.stringify(state));
    fn(copy);
    copy.revision=model.revision;
    copy.changed=new Date().toISOString();
    try{verify(copy);}catch(e){window.alert(e.message);return false;}
    if(enabled && (!unreadable || replace)){
      try{
        const raw=JSON.stringify(copy);
        // Back up the exact original before the first write. Never touch another trip.
        if((replace||migrating) && version && version!==raw)
          localStorage.setItem(key+':before-'+(replace||'update'),version);
        localStorage.setItem(key,raw);version=raw;notice='';migrating=false;unreadable=false;
      }catch{
        if(replace){window.alert('浏览器无法保存，原记录保留，未执行替换。');return false;}
        enabled=false;
      }
    }
    state=copy;
    if(!enabled)notice='本次修改只在当前页面有效，离开前请下载设备备份。';
    notify(reason);
    return true;
  }
  function select(id,option){
    const prev=record(id);
    if(!validChoice(group(id),option))return false;
    if(prev.status==='booked' && prev.choice!==option){
      window.alert('已登记预订。请先在行前准备核对退改，再将状态改为已选。');return false;
    }
    if(prev.choice===option && ['selected','booked'].includes(prev.status))return true;
    if(prev.choice && prev.choice!==option && prev.note.trim() &&
       !confirm('已填备注会保留。换选项后请核对内容，继续切换？'))return false;
    return update(s=>{s.records[id]={choice:option,status:'selected',note:prev.note};},'choice');
  }
  function download(name,data,type='application/json'){
    const url=URL.createObjectURL(new Blob([data],{type:type+';charset=utf-8'}));
    const link=document.createElement('a');
    link.download=name;link.href=url;document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  function backup(){
    download('旅行设备备份-'+today()+'.json',JSON.stringify(state,null,2));
  }
  function restart(){
    const message=unreadable?'旧记录无法读取，将先在本机保留原件。':
      '保留账本、已订项目和待核旧预订。';
    if(!confirm('按新版重新开始？'+message+'将重置本次行程的未订选择及其备注、勾选和反馈。平台订单不变。'))return;
    update(s=>{
      s.ledger=state.ledger;
      s.records=Object.fromEntries(Object.entries(state.records).filter(([,r])=>r.status==='booked'));
      if(state.estimates)s.estimates=state.estimates.filter(x=>s.records[x.group]?.choice===x.option);
      if(state.retiredBookings)s.retiredBookings=state.retiredBookings;
    },'external','reset');
  }
  async function restore(file){
    if(!file)return;
    try{
      assert(file.size<=4*1024*1024,'文件超过 4 MiB，请核对文件');
      const raw=JSON.parse(await file.text());
      const older=object(raw)&&raw.revision!==model.revision;
      const {incoming,changes}=older?project(raw):{incoming:verify(raw),changes:[]};
      const summary=older?'旧版本，仅沿用相同编号的有效项目。请核对日期、订单和改线。'+
        (changes.length?'下列旧项目不再关联，已订项目另列待核。'+changes.slice(0,12).join('、')+(changes.length>12?'等。':'。'):'')+'\n':'';
      if(!confirm(summary+'导入 '+Object.keys(incoming.records).length+' 项选择和 '+incoming.ledger.length+' 笔账目？'+
        (state.changed||unreadable?'将替换当前记录，可另存上次导入前的副本。':'')))return;
      update(s=>Object.assign(s,incoming),'external','restore');
    }catch(e){window.alert(e instanceof SyntaxError?'文件无法读取，请核对 JSON':e.message);}
  }
  const buttons = '<button type="button" data-export>设备备份</button><button type="button" data-import>导入备份</button>'+
    '<button type="button" data-prior data-copy="restore" hidden>上次导入前的副本</button>'+
    '<button type="button" data-copy="update" hidden>更新前的副本</button>'+
    '<button type="button" data-copy="reset" hidden>重置前的副本</button>'+
    '<button type="button" data-original hidden>保存旧记录原件</button>'+
    '<button type="button" data-restart class="warning">按新版重新开始</button>'+
    '<input hidden type="file" accept="application/json,.json" data-restore>';
  function connect(root){
    const file=root.querySelector('[data-restore]');
    root.querySelector('[data-import]').onclick=()=>file.click();
    root.querySelector('[data-export]').onclick=backup;
    root.querySelector('[data-restart]').onclick=restart;
    const original=root.querySelector('[data-original]');
    original.onclick=()=>download('旅行旧记录-'+today()+'.json',version);
    const copies=root.querySelectorAll('[data-copy]');
    const snapshot=btn=>localStorage.getItem(key+':before-'+btn.dataset.copy);
    const refresh=()=>{
      original.hidden=!unreadable && !migrating;
      for(const btn of copies){
        try{btn.hidden=!snapshot(btn);}catch{btn.hidden=true;}
      }
    };
    refresh();listeners.add(refresh);
    for(const btn of copies)btn.onclick=()=>{
      try{
        const data=snapshot(btn);
        if(data)download('旅行设备备份-'+btn.textContent+'-'+today()+'.json',data);
      }catch{window.alert('此浏览器已限制访问旧记录。');}
    };
    file.onchange=async()=>{await restore(file.files[0]);file.value='';};
  }
  function offline(root,title,css){
    const doc=document.implementation.createHTMLDocument(title);
    doc.documentElement.lang='zh-CN';
    const meta=doc.createElement('meta');meta.setAttribute('charset','utf-8');doc.head.prepend(meta);
    const vp=doc.createElement('meta');vp.name='viewport';vp.content='width=device-width,initial-scale=1';doc.head.append(vp);
    const style=doc.createElement('style');style.textContent=css;doc.head.append(style);
    doc.body.className=root.classList.contains('prep-flat')?'tp-prep':'flat-guide';
    const policy=doc.createElement('meta');
    policy.httpEquiv='Content-Security-Policy';
    policy.content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'";
    doc.head.prepend(policy);
    doc.body.append(root);
    doc.querySelectorAll('script,link,iframe,form,input,button,a:not([href^="#"])').forEach(e=>e.remove());
    download(title+'-'+today()+'.html','<!doctype html>'+doc.documentElement.outerHTML,'text/html');
  }
  window.addEventListener('storage',ev=>{if(ev.key===key||ev.key===null)loadLatest();});
  window.addEventListener('pageshow',loadLatest);
  return {get state(){return state;},model,custom,canAdd,record,chosen,active,group,esc,money,parseMoney,categories,select,
    get temporary(){return !enabled||unreadable;},today,download,buttons,connect,offline,summary,update,on(fn){listeners.add(fn);}};
})(window.travelSchema);
