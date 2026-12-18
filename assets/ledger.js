/* Injected inside the guide closure, before boot. */
function initBook(){
  const B=window.TravelBook;
  const {money,parseMoney,esc:e,categories,today}=B;
  const $=id=>document.getElementById(id);
  const modelDays=window.tripData.days;
  const dlg=$('book-ledger'), form=$('ledger-form'), fields=form.elements;
  const dd=$('ledger-day'), cats=$('ledger-category');
  let editing=null, undo=null, associated='', associatedOption='', dirty=false;
  const option=x=>'<option value="'+e(x)+'">'+e(x)+'</option>';
  const notice=txt=>{$('ledger-status').textContent=txt;};
  const label=id=>id===B.custom?'另有安排':id;
  const sum=rows=>rows.reduce((t,a)=>t+a.amount,0);
  const here=new URL(location.href);
  const hashDay=linkedDay();
  const deep=here.searchParams.has('note') && here.searchParams.get('variant');
  let preview=deep && modelDays[hashDay-1]?.choice_id?deep:null;
  const all=d=>[d,...(d.variants||[])];
  const previewOnly=d=>!!d.variants && !all(d).some(x=>x.variant_id===B.chosen(d.choice_id));
  function selectDays(){
    D.days=modelDays.map(d=>{
      if(!d.variants)return d;
      const id=preview && d.day===hashDay ? preview : B.chosen(d.choice_id);
      return all(d).find(x=>x.variant_id===id)||d;
    });
    document.querySelectorAll('#tabs .tab').forEach(t=>{
      t.querySelector('.tab-region').textContent=D.days[Number(t.dataset.day)-1].region;
    });
  }
  selectDays();
  $('book-edition').textContent=(D.edition==='initial'?'初版路书 · 选项待确认':'终版路书')+'　/　'+D.revision;
  const prepName=$('book-prep').dataset.local;
  if(location.protocol==='file:'&&prepName)$('book-prep').setAttribute('href',prepName);
  if(preview){here.searchParams.delete('variant');try{history.replaceState(null,'',here.href);}catch{}}
  function variants(n){
    const day=modelDays[n-1], d=D.days[n-1];
    const panel=$('variant-picker');
    panel.hidden=!day.variants;
    panel.innerHTML='';
    if(!day.variants)return;
    panel.classList.toggle('transport',B.group(day.choice_id).category==='交通');
    const r=B.record(day.choice_id);
    const labels=all(day).slice().sort((a,b)=>a.variant_id.localeCompare(b.variant_id,undefined,{numeric:true}));
    panel.innerHTML='<span class="eyebrow">当日方案</span><small>'+
      (previewOnly(day)?'已选方案仅在行前准备中 · 此处仅供预览，请先更新路书':preview&&n===hashDay?'扫码预览 · 未改动选择':B.temporary?'仅本页有效 · 可切换':r.status==='booked'?'已登记预订':r.choice?'已保存在此浏览器':'建议方案 · 可以切换')+
      '</small><div class="actions">'+labels.map(opt=>'<button type="button" data-variant="'+e(opt.variant_id)+
        '" aria-pressed="'+(opt.variant_id===d.variant_id)+'">'+e(opt.variant_id)+'　'+e(opt.variant_label)+'</button>').join('')+
      '</div><div class="choice-summary">'+e(d.variant_summary||'')+'</div>';
    panel.querySelectorAll('button').forEach(btn=>btn.onclick=()=>{
      preview=null;
      if(!B.select(day.choice_id,btn.dataset.variant))return;
      selectDays();showDay(n);
      panel.querySelector('button[aria-pressed=true]')?.focus({preventScroll:true});
    });
  }
  function totals(){
    const rows=B.state.ledger;
    $('book-total').textContent=money(sum(rows));
    const spend=sum(rows.filter(a=>a.amount>0));
    $('ledger-totals').innerHTML='全程净支出<b>'+money(sum(rows))+'</b><span>已付 '+money(spend)+'　退款 '+money(spend-sum(rows))+'　共 '+rows.length+' 笔</span>';
    document.querySelectorAll('[data-save-message]').forEach(el=>el.textContent=B.summary());
    const day=dd.value;
    dd.innerHTML='<option value="">全部日期</option>'+Array.from(new Set([...D.days.map(d=>d.date),...rows.map(a=>a.date)])).sort().map(option).join('');
    if([...dd.options].some(o=>o.value===day))dd.value=day;
    renderRows();
  }
  function renderRows(){
    const rows=B.state.ledger.filter(a=>(!dd.value||a.date===dd.value)&&(!cats.value||a.category===cats.value))
      .reverse().sort((a,b)=>b.date.localeCompare(a.date));
    const breakdown=categories.map(c=>[c,sum(rows.filter(a=>a.category===c))]).filter(p=>p[1])
      .map(([k,v])=>k+' '+money(v)).join('　');
    $('ledger-list').innerHTML='<div class="between"><b>'+rows.length+' 笔 · 净支出 '+money(sum(rows))+
      '</b></div><p class="quiet">'+(breakdown||'此处显示已登记的实付与退款。')+'</p>'+
      rows.map(a=>'<article class="expense-row"><div class="between"><b>'+e(a.title)+'</b><strong class="numbers">'+
        (a.amount<0?'退款 '+money(-a.amount):money(a.amount))+'</strong></div><small>'+e(a.date)+' · '+e(a.category)+
        (a.payer?' · '+e(a.payer):'')+(a.option?' · '+e(label(a.option)):'')+'</small><div class="actions">'+
        '<button data-edit="'+e(a.id)+'">编辑</button><button data-remove="'+e(a.id)+'" class="warning">删除</button></div></article>').join('');
  }
  function reset(row=null){
    editing=row?.id||null;dirty=false;
    associated=row?.group||'';associatedOption=row?.option||'';
    fields.amount.value=row?(Math.abs(row.amount)/100).toFixed(2):'';
    fields.kind.value=row?.amount<0?'refund':'pay';
    fields.date.value=row?.date||today();
    fields.title.value=row?.title||'';
    fields.payer.value=row?.payer||'';
    fields.category.value=row?.category||'餐饮';
    $('ledger-save').textContent=editing?'保存修改':'记一笔';
    $('ledger-clear').hidden=!editing;
    $('ledger-link').textContent=associated?'关联 '+B.group(associated).title+' · '+label(associatedOption):'';
  }
  function open(groupId){
    if(!dirty)reset();
    const g=B.group(groupId);
    if(g && B.record(g.id).choice){
      associated=g.id;associatedOption=B.chosen(g.id);
      fields.title.value=g.title.slice(0,90);
      fields.category.value=g.category==='预约'?'门票':categories.includes(g.category)?g.category:'其他';
      $('ledger-link').textContent='关联 '+g.title+' · '+label(associatedOption);
      const recorded=B.state.ledger.filter(x=>x.group===associated);
      if(recorded.length)notice('已关联 '+recorded.length+' 笔，共 '+money(sum(recorded))+'。请勿重复登记。');
    }
    if(!dlg.open)dlg.showModal();
    dlg.scrollTop=0;
  }
  fields.category.innerHTML=categories.map(option).join('');
  cats.innerHTML='<option value="">全部分类</option>'+fields.category.innerHTML;
  dd.onchange=cats.onchange=renderRows;
  $('book-open').onclick=()=>open('');
  $('ledger-close').onclick=()=>dlg.close();
  $('ledger-clear').onclick=()=>{reset();notice('');};
  form.oninput=()=>{dirty=true;};
  form.onsubmit=ev=>{
    ev.preventDefault();
    const cents=parseMoney(fields.amount.value), title=fields.title.value.trim();
    if(!Number.isSafeInteger(cents)||cents<=0){notice('请输入正数，金额最多保留两位小数。');fields.amount.focus();return;}
    if(!title){notice('请写明项目。');return;}
    const id=editing||Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,12);
    const row={id,date:fields.date.value,category:fields.category.value,payer:fields.payer.value.trim(),title,
      amount:fields.kind.value==='refund'?-cents:cents,group:associated,option:associatedOption};
    if(editing && !B.state.ledger.some(a=>a.id===id)){notice('这笔已在别处删除，请核对后重填。');return;}
    if(!editing && B.state.ledger.some(a=>a.date===row.date && a.title===title && a.amount===row.amount && a.payer===row.payer) &&
       !confirm('已有相同日期、用途、付款人和金额的记录，仍要再记一笔？'))return;
    if(B.update(s=>{if(editing)s.ledger=s.ledger.map(a=>a.id===id?row:a);else s.ledger.push(row);},'ledger')){
      notice((editing?'已更新':'已记入')+' · '+title+' '+money(row.amount));
      reset();dd.value='';cats.value='';renderRows();
    }
  };
  $('ledger-list').onclick=ev=>{
    const t=ev.target.closest('button');if(!t)return;
    const item=B.state.ledger.find(a=>a.id===(t.dataset.edit||t.dataset.remove));
    if(!item)return;
    if(t.dataset.edit){
      if(dirty&&!confirm('放弃当前未保存的输入？'))return;
      reset(item);form.scrollIntoView({block:'center'});fields.amount.focus();
    }else if(confirm('删除「'+item.title+'」'+money(item.amount)+'？')){
      if(B.update(s=>{s.ledger=s.ledger.filter(a=>a.id!==item.id);},'ledger')){
        undo=item;$('ledger-undo').hidden=false;notice('已删除 '+item.title);if(editing===item.id)reset();
      }
    }
  };
  $('ledger-undo').onclick=()=>{
    if(undo && B.update(s=>{s.ledger.push(undo);},'ledger')){
      undo=null;$('ledger-undo').hidden=true;notice('已恢复');
    }
  };
  $('ledger-tools').innerHTML='<button type="button" id="ledger-csv">导出全部 CSV</button>'+B.buttons;
  B.connect($('ledger-tools'));
  $('ledger-csv').onclick=()=>{
    const cell=v=>'"'+String(v).replace(/^[\s]*[=+\-@\t\r]/,s=>"'"+s).replace(/"/g,'""')+'"';
    const csv=B.state.ledger.map(a=>[a.date,a.title,a.category,a.payer,label(a.option)].map(cell).join(',')+','+(a.amount/100).toFixed(2));
    B.download('旅行账本-'+today()+'.csv','\ufeff日期,项目,类别,付款人,关联选项,净支出（元）\r\n'+csv.join('\r\n'),'text/csv');
  };
  $('book-snapshot').onclick=()=>{
    const copy=$('road-static').content.firstElementChild.cloneNode(true);
    const line=document.createElement('p');line.textContent='本机保存于 '+today()+' · 已标记当前方案，保留其他选项备查。';
    copy.querySelector('#overview').append(line);
    for(const card of copy.querySelectorAll('.day[data-variant]')){
      const model=modelDays[Number(card.dataset.day)-1];
      if(previewOnly(model) || (preview && model.day===hashDay)){
        card.querySelector('.chip').prepend('仅供预览 · 以行前准备为准　');
        continue;
      }
      const active=D.days[Number(card.dataset.day)-1];
      if(active.variant_id===card.dataset.variant){
        card.querySelector('.chip').prepend('当前方案　');card.style.border='2px solid var(--accent)';
      }
    }
    for(const card of copy.querySelectorAll('.day')){
      const tasks=[...document.querySelectorAll('#zx-checklist .zx-card')].find(x=>
        x.dataset.day===card.dataset.day && x.dataset.variant===(card.dataset.variant||''));
      if(tasks)card.querySelectorAll('.flat-tasks li').forEach((el,i)=>{
        if(tasks.querySelectorAll('input')[i]?.checked)el.prepend('✓ ');
      });
    }
    B.offline(copy,'旅行路书',$('guide-theme').textContent);
  };
  B.on(reason=>{
    totals();
    if(reason==='external'){
      preview=null;undo=null;$('ledger-undo').hidden=true;
      if(editing){reset();notice('另一页已更新账本，请重新选择要编辑的账目。');}
      selectDays();showDay(currentDay,true);
    }
  });
  totals();
  if(here.hash==='#ledger'){
    open(here.searchParams.get('expense'));here.searchParams.delete('expense');here.hash='';
    try{history.replaceState(null,'',here.href);}catch{}
  }
  return variants;
}
