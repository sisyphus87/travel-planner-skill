/* Editable preparation. Only the traveller explicitly exports a handoff or backup. */
(function (P,B) {
  'use strict';
  const {esc:e,money,record,chosen,active,today}=B;
  const root=document.getElementById('prep');
  const guide=location.protocol==='file:'?root.dataset.guide:'./';
  const byId=id=>document.getElementById(id);
  const group=id=>P.groups.find(g=>g.id===id);
  const other={id:B.custom,title:'另有安排',detail:'按实际订单填写下方备注。回传核对后更新路书，原报价不再计入试算。'};
  const option=g=>chosen(g.id)===B.custom?other:g.options.find(o=>o.id===chosen(g.id));
  const tag=id=>id===B.custom?'另有安排':id;
  const routeLabel=(g,id)=>tag(id)+(id && option(g)?.route?' '+option(g).title:'');
  const statuses={pending:'待选择',selected:'已选，未订',booked:'已预订',skip:'已略过'};
  const status=(g,r=record(g.id))=>g.category==='玩法' && r.status==='selected'?'已确定':statuses[r.status];
  const enabled=g=>active(g) && record(g.id).status!=='skip';
  const relevant=ev=>active(ev) && (!ev.group || enabled(group(ev.group)));
  const sort=(a,b)=>(a.date+(a.time||'00:00')).localeCompare(b.date+(b.time||'00:00'));
  const upcoming=()=>P.events.filter(relevant).sort(sort);
  const needs=ev=>!B.state.done[ev.id] && !(ev.type==='起售' && ev.group && record(ev.group).status==='booked');
  const conflict=g=>!active(g) && record(g.id).status==='booked';
  const retiredLabel=r=>'旧预订待核 · '+r.revision+' · '+(r.label?r.label+' · ':'')+r.id+' / '+tag(r.choice)+(r.note?'　'+r.note:'');
  const sections=['日历','交通','租车','住宿','预约','玩法','行李','反馈'].filter(c=>
    ['日历','反馈'].includes(c)|| c==='行李' && P.packing.length || P.groups.some(g=>g.category===c));
  const icons='<svg aria-hidden="true" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 8l8-3 9 3 7-3v20l-7 3-9-3-8 3zM12 5v20M21 8v20"/><path d="M6 20l7-5 4 2 8-7"/></svg>';
  const progress=readingProgress('prep',P.trip_id,P.revision);
  const initial=decodeHash()||progress.saved?.section;
  let view=sections.includes(initial)?initial:'日历',type='全部',pendingOnly=false,allRoutes=false;
  const filters=progress.saved?.filters;
  if(view==='日历' && filters){
    if(P.events.some(v=>v.type===filters.type))type=filters.type;
    pendingOnly=filters.pendingOnly===true;
    allRoutes=filters.allRoutes===true;
  }
  function decodeHash(){try{return decodeURIComponent(location.hash.slice(1));}catch{return '';}}
  const price=o=>o.low==null?'':money(o.low)+(o.high!=null && o.high!==o.low?'–'+money(o.high):'');
  const matches=(g,x)=>x.group===g.id && x.option===record(g.id).choice;
  const adjustment=g=>B.state.estimates?.find(x=>matches(g,x));
  function estimate(g,x=adjustment(g)){
    const o=option(g);
    if(!x)return o;
    const low=x.base??o.low,high=x.base??o.high??low,extra=x.fee*x.count;
    return low==null?{}:{low:low+extra,high:high+extra};
  }
  const payments=g=>B.state.ledger.filter(a=>matches(g,a));
  const net=rows=>rows.reduce((n,a)=>n+a.amount,0);
  const editable=rows=>!rows.length || rows.length===1 && rows[0].amount>0;
  function comparison(q,paid){
    if(q.low==null||paid==null)return '';
    const high=q.high??q.low;
    if(paid<q.low)return '比预估少 '+money(q.low-paid);
    if(paid>high)return '比预估多 '+money(paid-high);
    return high===q.low?'与预估一致':'在预估范围内';
  }
  function costEditor(g){
    const x=adjustment(g),q=estimate(g),o=option(g),rows=payments(g);
    const paid=rows.length?net(rows):null,delta=comparison(q,paid);
    const amount=(key,label,value,placeholder)=>'<label>'+label+'<input name="'+key+'" inputmode="decimal" autocomplete="off" value="'+
      (value==null?'':value/100)+'" placeholder="'+placeholder+'"></label>';
    return '<details class="pricing"><summary><span class="cost-saved">预估 <b>'+(price(q)||'待填写')+'</b>　实付 <b>'+
      (paid==null?'未记':money(paid))+'</b></span><span class="edit-cost">修改价格</span>'+
      (delta?'<small class="cost-saved">'+delta+'</small>':'')+
      '<span class="cost-source">'+e(tag(o.id))+' · 原报价 <b>'+(price(o)||'暂无')+'</b></span></summary>'+
      '<form data-price="'+e(g.id)+'"><div class="cost-fields">'+
      amount('base','基础总价（元）',x?.base,price(o)||'全组总价')+
      amount('fee','每人附加费（元）',x?.fee||null,'如机建燃油')+
      '<label>人数<input name="count" inputmode="numeric" value="'+(x?.fee?x.count:'')+'" placeholder="人数"></label></div>'+
      '<small>基础总价留空沿用原报价。直接填含费总价时，附加费留空。</small>'+
      (editable(rows)?amount('paid','实付总额（元，含全部费用）',paid,'未付款可留空'):
        '<p>已关联 '+rows.length+' 笔，净实付 '+money(paid)+'。分笔或退款请在账本逐笔修改。</p>')+
      '<output aria-live="polite">'+['预估 '+(price(q)||'待填写'),delta].filter(Boolean).join(' · ')+'</output>'+
      '<div class="actions"><button class="filled" type="submit">保存金额</button>'+
      '<button type="reset">取消</button></div><small>仅实付计入账本。保存不改变预订状态。</small></form></details>';
  }
  function readCost(form,g){
    const f=form.elements,rows=payments(g);
    const read=field=>field.value.trim()?B.parseMoney(field.value):null;
    const base=read(f.base),fee=read(f.fee)??0,count=fee?Number(f.count.value):1;
    if(!Number.isFinite(base??0)||!Number.isFinite(fee))return {error:'金额请填非负数，最多两位小数。'};
    if(fee&&!(/^[1-9]\d{0,2}$/.test(f.count.value)))return {error:'请填写附加费对应的人数（1–999）。'};
    const x={group:g.id,option:record(g.id).choice,base,fee,count},q=estimate(g,x);
    if(fee&&q.low==null)return {error:'请先填写基础总价。'};
    if(q.high>999999999)return {error:'预估总额超出可记范围。'};
    const paid=f.paid?read(f.paid):net(rows);
    if(f.paid && paid==null && rows.length)return {error:'清除已记实付请到账本删除该笔。'};
    if(f.paid && paid!=null && !(paid>0))return {error:'实付请填正数，最多两位小数。'};
    return {x,paid,rows,preview:['预估 '+(price(q)||'待填写'),comparison(q,paid)].filter(Boolean).join(' · ')};
  }
  root.addEventListener('submit',ev=>{
    const form=ev.target;
    if(!form.dataset.price)return;
    ev.preventDefault();
    const g=group(form.dataset.price),{x,rows,paid,error}=readCost(form,g);
    if(error){form.querySelector('output').value=error;return;}
    const title=g.title.slice(0,90),date=today();
    if(!rows.length && paid!=null && B.state.ledger.some(a=>a.date===date && a.title===title && a.amount===paid) &&
       !confirm('账本已有同日、同名、同金额的记录，仍要再记一笔？'))return;
    if(B.update(s=>{
      const all=(s.estimates||[]).filter(a=>!matches(g,a));
      if(x.base!=null||x.fee)all.push(x);
      if(all.length)s.estimates=all;else delete s.estimates;
      if(!editable(rows)||paid==null)return;
      if(rows.length)s.ledger.find(a=>a.id===rows[0].id).amount=paid;
      else s.ledger.push({id:Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,12),
        title,date,category:g.category==='预约'?'门票':g.category,payer:'',amount:paid,group:g.id,option:x.option});
    },'ledger'))byId('group-'+g.id).querySelector('.pricing summary').focus({preventScroll:true});
  });
  root.addEventListener('reset',ev=>{
    if(!ev.target.dataset.price)return;
    const output=ev.target.querySelector('output');
    output.textContent=output.defaultValue;
    ev.target.closest('details').open=false;
  });
  const sourceLabel=url=>{
    if(url.startsWith('https://uri.amap.com/'))return '高德定位';
    if(/^https:\/\/(?:www\.)?2bulu\.com\//.test(url))return '两步路轨迹';
    if(url.startsWith('https://www.imxingzhe.com/'))return '行者路书';
    if(url.startsWith('https://www.foooooot.com/'))return '六只脚轨迹';
    return '核对来源';
  };
  function destination(url){
    if(!url.startsWith('https://uri.amap.com/'))return url;
    const point=new URL(url);
    point.searchParams.set('callnative','1');
    return point.href;
  }
  const link=o=>o.url?'<a href="'+e(destination(o.url))+'" target="_blank" rel="noopener noreferrer">'+sourceLabel(o.url)+' ↗</a>':'';
  const condition=o=>Object.entries(o.when||{}).map(([g,ids])=>
    e(group(g).title)+' · '+ids.map(id=>e(group(g).options.find(o=>o.id===id).id)).join(' / ')).join('　');
  const dateText=d=>d.slice(5).replace('-','/');
  const notesHint=g=>g.category==='住宿'?'实际酒店、房型、入住离店日、总价、取消期限':
    g.category==='交通'?'实际班次、出行日、起降或发到时刻、行李额、退改':
    g.category==='租车'?'车型、取还地点与时间、接驳及驾驶人规则':
    g.category==='玩法'?'分组、强度、会合及想改的地方':'实际预约日期、时段、人数或未约到的处理';
  root.innerHTML='<div class="top"><span class="brand">'+icons+'行前准备</span><a class="action" target="_blank" rel="noopener noreferrer" href="'+e(guide)+'">打开路书 ↗</a></div>'+
    '<div class="mast"><div class="eyebrow">'+e(P.as_of)+' 核对　/　'+e(P.revision)+'</div><h1>'+e(P.title)+'</h1><p>'+e(P.intro)+'</p></div>'+
    '<div id="stats"></div><div class="light" id="cost-note"></div><details id="cost-details"><summary>查看试算明细</summary><div id="cost-items"></div></details><div class="help"><small data-save-message role="status"></small>'+
    '<button type="button" data-tab="反馈">整理反馈 ↗</button></div><div id="conflicts"></div>'+
    '<nav class="rail" aria-label="准备分类">'+sections.map(c=>'<button type="button" data-tab="'+c+'">'+c+'</button>').join('')+'</nav>'+
    '<div id="pane"></div><section class="foot"><div class="tools">'+B.buttons+
    '<button type="button" data-action="snapshot">保存离线副本</button></div>'+
    '<p class="quiet">更改只保存在此设备的当前浏览器。换设备前先下载备份，清理浏览器数据会清除本机记录。不要填写证件号、电话、订单号、取票码或支付信息。</p>'+
    '<p class="quiet">“反馈”用于导出选择和实际安排，手动交给规划助手。设备备份另含账本，仅供自己保管。</p></section>';
  B.connect(root);
  function stats(){
    const gs=P.groups.filter(enabled);
    let lo=0,hi=0,quotes=0,booked=0,planned=0,den=0;
    for(const g of gs){
      const o=estimate(g),r=record(g.id);
      if(g.category!=='玩法'){den++;if(r.status==='booked')booked++;}
      if(r.choice)planned++;
      if(o.low!=null){lo+=o.low;hi+=o.high??o.low;quotes++;}
    }
    const list=upcoming().filter(needs);
    const first=list.find(v=>v.date>=today()) || list[0];
    const past=list.filter(v=>v.date<today()).length;
    byId('stats').innerHTML='<div><small>有报价项合计 · 试算</small><b>'+(quotes?money(lo)+(lo!==hi?'–'+money(hi):''):'待核价')+
      '</b><small>'+quotes+' 项报价 · '+planned+'/'+gs.length+' 项已选</small>'+
      '<small class="paid-total">当前方案净实付 '+money(gs.reduce((n,g)=>n+net(payments(g)),0))+'</small></div>'+
      '<div><small>已预订 / 可预订项</small><b>'+booked+' / '+den+'</b><small>待办提醒 '+list.length+' 项'+(past?' · 已过期 '+past+' 项':'')+'</small></div>'+
      '<div class="next" role="button" tabindex="0" data-jump="'+e(first?.id||'')+'"><small>下一项提醒 ↗</small><b>'+
      (first?dateText(first.date)+' '+e(first.time||'当天'):'暂时没有待办')+'</b> <span>'+e(first?.title||'')+'</span></div>';
    byId('cost-items').innerHTML=['交通','住宿','租车','预约','玩法'].map(cat=>{
      const priced=gs.filter(g=>g.category===cat&&estimate(g).low!=null);
      if(!priced.length)return '';
      const a=priced.reduce((v,g)=>v+estimate(g).low,0),b=priced.reduce((v,g)=>v+(estimate(g).high??estimate(g).low),0);
      return '<div class="between"><b>'+cat+'</b><strong>'+money(a)+(a===b?'':'–'+money(b))+'</strong></div>'+
      priced.map(g=>'<div class="between"><button data-group="'+e(g.id)+'">'+e(g.title)+' · '+e(routeLabel(g,chosen(g.id)))+' ↗</button><span>'+
        price(estimate(g))+'</span></div>').join('');
    }).join('');
    byId('cost-details').hidden=!quotes;
    const custom=gs.filter(g=>chosen(g.id)===B.custom&&estimate(g).low==null).length;
    byId('cost-note').textContent='未选项按建议组合试算，已略过项不计。'+
      (custom?custom+' 项另订安排未计入试算。':'')+(P.cost_note?'原报价说明：'+P.cost_note:'实付另记。');
    root.querySelector('[data-save-message]').textContent=B.summary();
    byId('conflicts').innerHTML=P.groups.filter(conflict).map(g=>'<div class="notice">'+e(g.title)+
      ' 已登记预订，但当前方案不需要。请核对退改，原记录保留。 <button data-group="'+e(g.id)+'">查看</button></div>').join('')+
      (B.state.retiredBookings||[]).map((r,i)=>'<div class="notice">'+e(retiredLabel(r))+
        '<br>新版已移除此选项，请核对原订单。此记录仅供本人查看。 <button data-reviewed="'+i+'">已核对</button></div>').join('');
  }
  function card(g){
    const r=record(g.id),id=e(g.id);
    const timeline=P.events.filter(v=>v.group===g.id && relevant(v) && ['起售','预约'].includes(v.type)).sort(sort);
    const reminders=timeline.map(v=>'<button class="slot-link" data-jump="'+e(v.id)+'">'+dateText(v.date)+
      (v.time?' '+e(v.time):'')+' · '+e(v.type)+(v.lead_days!=null?' · 提前 '+v.lead_days+' 天':'')+
      '　'+e(v.title)+' ↗</button>').join('');
    const opts=g.options.map(o=>{
      const picked=r.choice===o.id && r.status!=='skip',hint=o.id===g.preferred;
      return '<div class="option'+(picked?' active':'')+'"><div class="between"><span class="tag">'+e(o.id)+(o.prep_only?' · 仅行前准备':hint?' · 建议':'')+
        '</span><span class="numbers">'+price(o)+'</span></div><h4>'+e(o.title)+'</h4><div>'+e(o.detail)+'</div>'+
        (o.source?'<small>'+e(o.source)+'</small>':'')+
        '<div class="actions"><button data-select="'+id+'" data-opt="'+e(o.id)+'" aria-pressed="'+picked+'">'+
        (picked?'已选择':'选这项')+'</button>'+link(o)+(o.lookup?'<button data-lookup="'+e(o.lookup)+'">复制店名</button>':'')+'</div></div>';
    }).join('');
    const states=['pending','selected',...(g.category==='玩法'?[]:['booked']),...(!B.model.branch_ids.includes(g.id)?['skip']:[])];
    const selector=states.map(s=>'<option value="'+s+'"'+(r.status===s?' selected':'')+
      (['selected','booked'].includes(s)&&!r.choice?' disabled':'')+'>'+e(status(g,{status:s}))+'</option>').join('');
    const previous=B.state.ledger.some(a=>a.group===g.id && a.option!==r.choice);
    return '<article class="section" id="group-'+id+'" data-card="'+id+'"><div class="between"><span class="eyebrow">'+e(g.use_date)+
      (g.end_date?' → '+e(g.end_date):'')+'</span><span class="tag">'+e(status(g))+'</span></div>'+
      '<h3>'+e(g.title)+'</h3><p>'+e(g.detail)+'</p>'+(condition(g)?'<small>适用方案　'+condition(g)+'</small>':'')+
      (conflict(g)?'<div class="notice">不再匹配当前路线，请先核对旧预订是否需取消。</div>':'')+
      reminders+'<div class="options">'+opts+'</div>'+
      (B.canAdd(g)?'<div class="more"><button data-other="'+id+'" aria-pressed="'+(r.choice===B.custom)+'">'+
        (r.choice===B.custom?'已选 · 另有安排':'选项之外另订')+'</button>'+(r.choice===B.custom?'<p class="light">'+other.detail+'</p>':'')+'</div>':'')+
      (g.category!=='玩法' && r.choice?costEditor(g):'')+
      '<div class="order"><label>'+  (g.category==='玩法'?'选择状态':'预订状态')+
      '<select data-status="'+id+'">'+selector+'</select></label><label>实际安排与备注<textarea data-note="'+id+
      '" maxlength="1000" rows="2" placeholder="'+e(notesHint(g))+'">'+e(r.note)+'</textarea></label></div>'+
      '<div class="between more"><small>'+(g.options.some(o=>o.prep_only && o.id===r.choice)?'仅行前准备。出发前请按此选择更新路书。':g.category==='玩法'?'与路书的同日方案联动。':r.choice?'分段购买时，全部订好再标已预订。':'先选择一项，再登记预订。')+
      '</small>'+(g.category!=='玩法' && r.choice?'<a href="'+e(guide)+'?expense='+encodeURIComponent(g.id)+
      '#ledger" target="_blank" rel="noopener noreferrer">账本 · 分笔与退款 ↗</a>':'')+'</div>'+
      (previous?'<small>其他选项的收支仍保留在路书账本中。</small>':'')+'</article>';
  }
  function calendar(){
    const events=allRoutes?[...P.events].sort(sort):upcoming(), list=events.filter(v=>(type==='全部'||type===v.type)&&(!pendingOnly||needs(v)));
    return '<div class="between subhead"><h2>复核日历</h2><button data-action="calendar">导出当前方案日历</button></div>'+
      '<p class="light">按北京时间排列。起售提醒与乘车日期分开，经验窗口先核对平台。未选时按建议组合显示。勾选只表示已处理提醒，导出仅含当前方案待办。</p>'+
      '<div class="filters"><select aria-label="提醒类别" id="event-filter">'+['全部',...new Set(events.map(x=>x.type))].map(t=>
      '<option'+(t===type?' selected':'')+'>'+e(t)+'</option>').join('')+
      '</select><label class="tick"><input type="checkbox" id="pending" '+(pendingOnly?'checked':'')+'>只看待办</label><label class="tick"><input type="checkbox" id="all-routes" '+(allRoutes?'checked':'')+'>含其他方案</label><small>'+list.length+' 项</small></div>'+
      (list.map(v=>'<article class="section cal-entry" id="event-'+e(v.id)+'"><div class="when"><b>'+dateText(v.date)+
        (v.time?' '+e(v.time):'')+'</b><span class="tag">'+e(v.type)+'</span>'+
        (v.use_date?'<small>'+dateText(v.use_date)+' 使用 · 提前 '+v.lead_days+' 天</small>':'')+
        '<label class="tick"><input type="checkbox" data-done="'+e(v.id)+'"'+(relevant(v)?'':' disabled')+(B.state.done[v.id]?' checked':'')+'>'+(relevant(v)?'已处理':'其他方案')+'</label></div>'+
        '<div><h3>'+e(v.title)+'</h3><p>'+e(v.detail)+'</p><small>'+e(v.source)+'　'+link(v)+'</small>'+
        (condition(v)?'<small>'+condition(v)+'</small>':'')+(v.group&&active(group(v.group))?'<button class="more" data-group="'+e(v.group)+'">'+
        e(group(v.group).title)+' · '+e(status(group(v.group)))+' ↗</button>':'')+'</div></article>').join('')||'<div class="section">当前筛选下没有待办。</div>');
  }
  function packing(){
    return '<div class="subhead"><h2>打包行李</h2><p class="light">按当前方案筛选，勾选表示已收进包里。</p></div>'+
      P.packing.filter(active).map(s=>'<article class="section"><span class="eyebrow">'+condition(s)+'</span><h3>'+e(s.title)+'</h3>'+
        s.items.map(i=>{const key=s.id+'/'+i.id;return '<label class="tick"><input type="checkbox" data-pack="'+e(key)+'"'+
          (B.state.packed[key]?' checked':'')+'>'+e(i.text)+'</label>';}).join('')+'</article>').join('');
  }
  function feedback(){
    return '<div class="between subhead"><h2>交给规划助手</h2><button data-action="to-end">去导出 ↓</button></div><section class="section"><h3>还有哪些需要决定</h3>'+
      '<p class="light">录入实际安排并确认选择。保留待选也可以先更新初版。已订的班次、房型和日期请按实际订单填写，隐去个人信息。</p>'+
      '<details class="more"><summary>展开选择和预订状态</summary><div id="review-list"></div></details></section>'+
      P.questions.filter(active).map(q=>'<article class="section">'+(q.required?'<span class="tag">定稿前确认</span>':'')+'<h3>'+e(q.title)+'</h3><p>'+e(q.detail)+'</p><label class="more">我的反馈'+
      '<textarea rows="3" data-answer="'+e(q.id)+'" maxlength="1000">'+e(B.state.answers[q.id])+'</textarea></label></article>').join('')+
      '<section id="export-panel" class="section"><label>补充要求或改订说明<textarea id="feedback" rows="4" maxlength="3000">'+e(B.state.feedback)+'</textarea></label>'+
      '<div class="tools more"><button class="filled" data-action="handoff">导出给助手的 JSON</button><button data-action="copy">复制文字摘要</button></div>'+
      '<p class="light more">手动把文件或摘要发给助手，核对后再生成终版。文件含所填备注，不含个人账本。当前网页不会发送内容或代下单。</p>'+
      '<div id="copy-status" role="status"></div><textarea hidden readonly id="copy-text" aria-label="可复制的反馈摘要"></textarea></section>';
  }
  function reviewList(){
    if(!byId('review-list'))return;
    byId('review-list').innerHTML=P.groups.filter(g=>active(g)||conflict(g)).map(g=>
      '<div class="between more"><span>'+e(g.title)+'　'+e(routeLabel(g,record(g.id).choice||''))+'</span><button data-group="'+e(g.id)+'">'+
      e(status(g))+' ↗</button></div>').join('');
  }
  function render(){
    stats();
    root.querySelectorAll('.rail button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tab===view)));
    const list=P.groups.filter(g=>g.category===view && (active(g)||conflict(g)));
    byId('pane').innerHTML=view==='日历'?calendar():view==='行李'?packing():view==='反馈'?feedback():
      '<div class="subhead"><h2>'+view+'选项</h2><p class="light">建议只供试算。实际订了别的选项，可在备注中写明变更。</p></div>'+
      (list.map(card).join('')||'<div class="section">此方案没有相关事项。</div>');
    reviewList();
  }
  function navigate(tab,target){
    view=tab;render();
    try{history.replaceState(null,'','#'+encodeURIComponent(tab));}catch{}
    const button=root.querySelector('.rail [data-tab="'+tab+'"]');
    if(button){const rail=button.parentElement;rail.scrollLeft=button.offsetLeft-rail.clientWidth/2+button.offsetWidth/2;}
    const el=target&&byId(target);
    (el||byId('pane')).scrollIntoView({block:'start'});
    window.scrollBy(0,-root.querySelector('.rail').offsetHeight-8);
  }
  function handoff(){
    const records=P.groups.map(g=>{
      const {choice,status,note}=record(g.id);
      return {id:g.id,choice,status,note,active:active(g),title:g.title,selected_title:choice?option(g).title:''};
    });
    return {format:'travel-feedback/1',trip_id:P.trip_id,revision:P.revision,exported:new Date().toISOString(),
      records,answers:P.questions.filter(active).map(q=>({id:q.id,title:q.title,text:B.state.answers[q.id]||''})),
      handled:upcoming().filter(v=>B.state.done[v.id]).map(v=>v.id),feedback:B.state.feedback};
  }
  function summary(){
    const data=handoff();
    return [P.title+' · '+P.revision+' · '+P.trip_id,...data.records.filter(x=>x.active||x.status==='booked').map(r=>
      (r.active?'':'【旧预订待核】')+r.title+' · '+status(group(r.id))+(r.choice?' · '+(r.choice===B.custom?'':r.choice+' ')+r.selected_title:'')+(r.note?'　'+r.note:'')),
      ...data.answers.map(q=>q.title+'　'+(q.text||'待答')),data.feedback].filter(Boolean).join('\n');
  }
  function calendarFile(){
    const escape=s=>s.replace(/\\/g,'\\\\').replace(/\r\n?|\n/g,'\\n').replace(/([;,])/g,'\\$1');
    function fold(s){
      const enc=new TextEncoder();let out='',n=0;
      for(const c of s){const size=enc.encode(c).length;if(n+size>74){out+='\r\n ';n=1;}out+=c;n+=size;}
      return out;
    }
    const stamp=d=>d.toISOString().replace(/[-:]/g,'').replace(/\.\d{3}/,'');
    const start=stamp(new Date());
    const rows=upcoming().filter(needs);
    if(!rows.length){window.alert('当前方案暂无待办');return;}
    const lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Travel Planner//Preparation//ZH','CALSCALE:GREGORIAN'];
    for(const v of rows){
      const d=new Date(v.date+'T'+(v.time||'09:00')+':00+08:00');
      lines.push('BEGIN:VEVENT','UID:'+P.trip_id+'-'+v.id+'@travel-planner','DTSTAMP:'+start,
        'DTSTART:'+stamp(d),'DTEND:'+stamp(new Date(d.getTime()+1800000)),
        'SUMMARY:'+escape('【'+v.type+'】'+v.title),
        'DESCRIPTION:'+escape((v.time?'':'09:00 为自查提醒。')+v.detail+' '+v.source+
          (v.use_date?' · 使用日 '+v.use_date:'')),
        'BEGIN:VALARM','TRIGGER:-PT10M','ACTION:DISPLAY','DESCRIPTION:'+escape(v.title),'END:VALARM','END:VEVENT');
    }
    lines.push('END:VCALENDAR');
    B.download('行前待办-'+today()+'.ics',lines.map(fold).join('\r\n')+'\r\n','text/calendar');
  }
  function snapshot(){
    const copy=byId('prep-static').content.firstElementChild.cloneNode(true);
    function add(el,txt){
      const p=document.createElement('p');p.className='marked';p.textContent=txt;el.append(p);
    }
    add(copy.querySelector('header'),'本机保存于 '+today()+' · 下列勾选及实际安排仅供本人使用');
    for(const r of B.state.retiredBookings||[])add(copy.querySelector('header'),retiredLabel(r));
    for(const el of copy.querySelectorAll('[data-prep]')){
      const g=group(el.dataset.prep), r=record(g.id);
      if(!active(g)&&!conflict(g)){el.remove();continue;}
      const row=Array.from(el.querySelectorAll('[data-option]')).find(x=>x.dataset.option===r.choice);
      if(row)row.classList.add('marked');
      add(el,(conflict(g)?'原预订待退改 · ':'')+status(g)+' '+routeLabel(g,r.choice)+'　'+r.note);
    }
    for(const el of copy.querySelectorAll('[data-event]')){
      const id=el.dataset.event;
      if(!upcoming().some(v=>v.id===id))el.remove();
      else if(B.state.done[id])add(el,'已处理');
    }
    for(const el of copy.querySelectorAll('[data-kit]')){
      if(!active(P.packing.find(s=>s.id===el.dataset.kit)))el.remove();
    }
    for(const el of copy.querySelectorAll('[data-pack]')){
      if(B.state.packed[el.dataset.pack])el.prepend('✓ ');
    }
    for(const el of copy.querySelectorAll('[data-question]')){
      const id=el.dataset.question;
      if(!active(P.questions.find(x=>x.id===id)))el.remove();
      else if(B.state.answers[id])add(el,B.state.answers[id]);
    }
    if(B.state.feedback)add(copy,B.state.feedback);
    B.offline(copy,'行前准备',document.querySelector('head style').textContent);
  }
  root.addEventListener('input',ev=>{
    const t=ev.target,d=t.dataset;
    if(t.form?.dataset.price){
      const result=readCost(t.form,group(t.form.dataset.price));
      t.form.querySelector('output').value=result.error||result.preview;
    }
    if(d.note)B.update(s=>{s.records[d.note]={...record(d.note),note:t.value};},'note');
    if(d.answer)B.update(s=>{s.answers[d.answer]=t.value;},'note');
    if(t.id==='feedback')B.update(s=>{s.feedback=t.value;},'note');
  });
  root.addEventListener('change',ev=>{
    const t=ev.target,d=t.dataset;
    if(d.status){
      const prev=record(d.status);
      if(prev.status==='booked' && !confirm('修改网页中的预订记录？平台订单不会随之更改。')){t.value=prev.status;return;}
      const g=group(d.status);
      const label=t.value==='booked'?[g.use_date,g.title,option(g).title].join(' · ').slice(0,180):undefined;
      if(!B.update(s=>{s.records[d.status]={...prev,label,status:t.value,choice:['pending','skip'].includes(t.value)?'':prev.choice};},'status'))render();
    }
    if(d.done)B.update(s=>{s.done[d.done]=t.checked;},'done');
    if(d.pack)B.update(s=>{s.packed[d.pack]=t.checked;},'pack');
    if(t.id==='event-filter'){type=t.value;render();}
    if(t.id==='pending'){pendingOnly=t.checked;render();}
    if(t.id==='all-routes'){allRoutes=t.checked;render();}
  });
  root.addEventListener('keydown',ev=>{
    if(ev.target.matches('[data-jump]')&&['Enter',' '].includes(ev.key)){ev.preventDefault();ev.target.click();}
  });
  root.addEventListener('click',async ev=>{
    const btn=ev.target.closest('button,[data-jump]');if(!btn)return;
    const d=btn.dataset;
    if(d.reviewed!=null && confirm('已核对原订单？仅移除此条待核提醒，不会修改平台订单和账本。')){
      B.update(s=>{
        s.retiredBookings.splice(Number(d.reviewed),1);
        if(!s.retiredBookings.length)delete s.retiredBookings;
      });
    }
    if(d.tab)navigate(d.tab);
    if(d.group)navigate(group(d.group).category,'group-'+d.group);
    if(d.jump!=null){pendingOnly=false;allRoutes=false;type='全部';navigate('日历','event-'+d.jump);}
    if(d.select)B.select(d.select,d.opt);
    if(d.other && B.select(d.other,B.custom)){
      const field=byId('group-'+d.other).querySelector('[data-note]');
      field.focus({preventScroll:true});field.scrollIntoView({block:'center'});
    }
    if(d.lookup){
      try{await navigator.clipboard.writeText(d.lookup);btn.textContent='店名已复制';}
      catch{window.prompt('复制完整店名后到订房平台查找',d.lookup);}
    }
    if(d.action==='to-end')byId('export-panel').scrollIntoView({block:'center'});
    if(d.action==='handoff')B.download('行前反馈-'+today()+'.json',JSON.stringify(handoff(),null,2));
    if(d.action==='copy'){
      const txt=summary();
      try{await navigator.clipboard.writeText(txt);byId('copy-status').textContent='已复制，发给助手前请核对。';}
      catch{const box=byId('copy-text');box.hidden=false;box.value=txt;box.select();byId('copy-status').textContent='请复制下方文字。';}
    }
    if(d.action==='calendar')calendarFile();
    if(d.action==='snapshot')snapshot();
  });
  B.on(reason=>{
    if(['note','pack'].includes(reason))return;
    if(reason==='done' && !pendingOnly)stats();else render();
  });
  render();
  const selected=root.querySelector('.rail [aria-pressed=true]');
  if(selected)selected.parentElement.scrollLeft=selected.offsetLeft-selected.parentElement.clientWidth/2+selected.offsetWidth/2;
  progress.start(()=>({section:view,filters:{type,pendingOnly,allRoutes}}));
})(window.prepData,window.TravelBook);
