// Shared by the site credential and the optional private weather service.
const wxCache=new Map(), wxNotified=new Set()
let wxRefresh=null, wxFirst=true
const wxDate=(ms=Date.now())=>new Date(ms+28800000).toISOString().slice(0,10)
const wxDay=ymd=>ymd.slice(5).replace('-','/')
function wxTime(value){
  const t=typeof value==='number'?value:Date.parse(value)
  return Number.isFinite(t)?new Date(t+28800000).toISOString().slice(5,16).replace('T',' '):'时间待核'
}
async function wxFetch(url,options,timeout=12000){
  const ctl=new AbortController()
  const timer=setTimeout(()=>ctl.abort(),timeout)
  try {
    const r=await fetch(url,{...options,credentials:'omit',redirect:'error',cache:'no-store',signal:ctl.signal})
    return {ok:r.ok,status:r.status,data:r.ok?await r.json():null}
  } finally { clearTimeout(timer) }
}
async function wxProxy(d,today,force){
  const url=D.weather_endpoint+'/'+d.day+'/'+d.date
  let data=wxCache.get(url)
  if(force || data?.today!==today || Date.now()-Date.parse(data.checkedAt)>=295000){
    wxCache.delete(url)
    data=(await wxFetch(url,{referrerPolicy:'no-referrer'},35000)).data
  }
  const age=Date.now()-Date.parse(data?.checkedAt)
  if(!d.weather_id || data?.weather_id!==d.weather_id || data.day!==d.day || data.date!==d.date ||
    data.today!==today || data.state!=='available' || !(age>=-120000 && age<600000) ||
    !Array.isArray(data.points) || !data.points.length)throw Error()
  wxCache.set(url,data)
  return data
}
function wxRisks(p,date,offset){
  const risks=[], now=Date.now(), dayStart=Date.parse(date+'T00:00:00+08:00')
  const age=now-Date.parse(p.alertAt)
  if(offset<=1 && age>=-120000 && age<600000 && Array.isArray(p.alerts)){
    for(const w of p.alerts){
      const start=Date.parse(w.effectiveTime || w.issuedTime),end=Date.parse(w.expireTime)
      // A current bulletin without an end time cannot establish tomorrow's risk.
      if(!w.headline || !w.senderName || !Number.isFinite(start) || start>=dayStart+86400000 ||
        (w.expireTime ? !(end>Math.max(start,now,dayStart)) : offset>0 && start<dayStart) ||
        /解除|取消|撤销|演练|测试/.test(w.headline))continue
      const when=(start>now?wxTime(start)+' 生效':'')+(w.expireTime?' 至 '+wxTime(end):'')
      const title=w.headline.includes(w.senderName)?w.headline:w.senderName+' · '+w.headline
      // The collapsed button names the hazard. Keep the full issuer and bulletin in the dialog and details.
      const summary=w.headline.startsWith(w.senderName)
        ? w.headline.slice(w.senderName.length).replace(/^\s*(?:发布|继续发布)\s*/,''):w.headline
      risks.push({title,summary:summary||title,note:when.trim().replace(/^至 /,'有效至 '),issued:w.issuedTime})
    }
  }
  const q=p.daily, drop=q?.drop
  if(drop && drop.degrees>=8 && drop.date===(offset===0?wxDate(now+86400000):date)){
    risks.push({title:(offset===0?'明天':'当天')+drop.kind+'下降 '+drop.degrees+'℃',
      note:wxDay(drop.date)+' 较前一天从 '+drop.from+'℃ 降至 '+drop.to+'℃，带好保暖外套。'})
  }
  const hours=(p.hourly||[]).filter(h=>Date.parse(h.time)>now && wxDate(Date.parse(h.time))===date)
  const values=[offset===0 && (p.now?.text||p.amapNow?.text),q?.day||p.amap?.day,q?.night||p.amap?.night,
    offset===0 && p.rain?.text,...hours.map(h=>h.text)]
  const severe=values.filter(Boolean).join('，')
    .replace(/(?:没有|暂无|不会有|无|未见|未出现|不含)(?:明显|持续|强)?(?:暴风雪|大到暴雨|雷阵雨|雷暴|暴雨|大雨|暴雪|大雪|强降水|冰雹|冻雨|大风|雷电|浓雾|大雾|高温|寒潮)/g,'')
    .match(/特大暴雨|大暴雨|大到暴雨|暴雨|大雨|强降水|暴风雪|暴雪|大雪|冰雹|冻雨|雷暴|雷阵雨|雷电|台风|龙卷风|沙尘暴|强浓雾|浓雾|大雾|道路结冰|寒潮|大风/g)
  const winds=[q?.wind,q?.nightWind,p.now?.wind,...hours.map(h=>h.wind)]
    .flatMap(s=>String(s).match(/\d+/g)||[]).map(Number).filter(n=>n<=17)
  const wind=Math.max(...winds)
  const conditions=[...new Set(severe||[])]
  if(wind>=7)conditions.push('风力达 '+wind+' 级')
  if(q?.max>=35 || p.now?.temp>=35)conditions.push('高温 '+Math.max(q?.max??-100,p.now?.temp??-100)+'℃')
  if(conditions.length)risks.push({title:conditions.join('、'),note:'出发前核对路况和景区公告，必要时调整户外行程。'})
  return risks
}
function wxDetail(p, offset, multiple) {
  const q=p.daily, a=p.amap, n=p.now, m=p.amapNow;
  const lines=[];
  if (n) lines.push('和风实况 ' + n.text+' '+n.temp+'℃ · '+wxTime(n.at));
  const compare=[];
  if (m) compare.push('高德实况 '+(m.city || '所在区县')+' '+m.text+' '+m.temp+'℃ · '+m.at.slice(5,16));
  if (q) lines.push('和风预报 '+[q.day,q.night].filter(Boolean).join(' / ')+'　'+q.min+' 至 '+q.max+'℃'+(q.wind!=null?' · 风力 '+q.wind+' 级':'')+' · 查询于 '+wxTime(q.at));
  if (a) compare.push('高德 '+(a.city || '所在区县')+' 白天'+a.day+' '+a.daytime+'℃，夜间'+(a.night || '')+' '+a.nighttime+'℃ · '+a.reported.slice(5,16));
  if (p.rain) {
    const summary=p.rain.text.replace(/^(\d{1,3})分钟后/,(_,minutes)=>
      '预计 '+wxTime(Date.parse(p.rain.at)+Number(minutes)*60000).slice(-5)+' ');
    lines.push('短时预报 '+summary+' · '+wxTime(p.rain.at)+' 发布');
  }
  const note=(q && a && q.day!==a.day) || (n && m && n.text!==m.text) ?
    '<p class="wx-caution">点位与区县天气有差异，户外安排请结合预警和现场情况。</p>' : '';
  let alert='';
  if (offset<=1) {
    const when=' · '+wxTime(p.alertAt);
    const alertAge=Date.now()-Date.parse(p.alertAt);
    if (!Array.isArray(p.alerts) || !(alertAge>=-120000 && alertAge<600000)) {
      alert='<p class="wx-caution">当前预警未核实，请查看官方发布。</p>';
    } else if (!p.alerts.length) {
      alert='<p>本次未返回有效预警'+when+'，不代表没有风险。</p>';
    } else {
      alert=p.alerts.map(w=>{
        if (w.expireTime && Date.parse(w.expireTime)<=Date.now())
          return '<p class="wx-caution">上次预警已到期，请重新核对。</p>';
        const start=w.effectiveTime || w.issuedTime;
        const upcoming=Date.parse(start)>Date.now() ? '将于 '+wxTime(start)+' 生效 · ' : '';
        return '<details class="wx-alert"><summary>'+upcoming+esc(w.headline)+'</summary>'+
          '<p>'+esc(w.senderName)+' · 发布 '+wxTime(w.issuedTime)+
          (w.expireTime?' · 截至 '+wxTime(w.expireTime):'')+'</p>'+
          (w.description?'<p>'+esc(w.description)+'</p>':'')+
          (w.instruction?'<p>'+esc(w.instruction)+'</p>':'')+'</details>';
      }).join('')+'<small>当前预警查询'+when+(offset===1?'，不代表明天的预警状态。':'')+'</small>';
    }
    if (p.alertsIncomplete) alert+='<p class="wx-caution">预警信息不完整，请另查气象台发布。</p>';
  } else alert='<p>临行前一天再查逐小时天气和有效预警。</p>';
  const hours=(p.hourly || []).filter(h=>Date.parse(h.time)>Date.now());
  const detail=hours.length ? '<details><summary>逐小时预报 · '+hours.length+' 个时次</summary>'+
    hours.map(h=>'<p>'+esc(h.time.slice(11,16))+'　'+esc(h.text || '')+' '+esc(h.temp??'—')+'℃'+
      (h.rain!=null?'　降水 '+esc(h.rain)+'%':'')+(h.wind!=null?'　风力 '+esc(h.wind)+' 级':'')+'</p>').join('')+'</details>' : '';
  return '<div class="wx-place">'+(multiple?'<strong>'+esc(p.label)+'</strong>':'')+alert+
    lines.map(s=>'<p>'+esc(s)+'</p>').join('')+note+
    (compare.length?'<details'+(!q || (offset===0 && !n)?' open':'')+'><summary>高德区县对照</summary>'+
      compare.map(s=>'<p>'+esc(s)+'</p>').join('')+'</details>':'')+detail+'</div>';
}

function wxIcon(text,live){
  const wet=/雨|雪|雷|冰雹/.test(text)
  const rays='<path d="M16 2v3m0 22v3M2 16h3m22 0h3M6 6l2 2m16 16 2 2M6 26l2-2M24 8l2-2"/>'
  const hour=new Date(Date.now()+28800000).getUTCHours()
  const sun=live && (hour<6 || hour>=20)?
    '<path d="M20 4a12 12 0 1 0 8 17A11 11 0 0 1 20 4Z" fill="#fce1a3" stroke="#825f26"/>':'<g stroke="#ae6518"><circle cx="16" cy="16" r="7" fill="#ffd77d"/>'+rays+'</g>'
  const cloud='<path d="M9 23a6 6 0 1 1 .7-12A8 8 0 0 1 25 13a5 5 0 0 1 0 10Z" fill="var(--bg-elevated)"/>'
  const drops=/雷/.test(text)?'<path stroke="#b3630a" d="m17 17-4 6h6l-4 6"/>':/雪/.test(text)?
    '<path stroke="#35648c" d="M9 23v1m7 2v1m7-4v1"/>':'<path stroke="#35648c" d="m11 23-2 4m9-4-2 4m9-4-2 4"/>'
  const shape=wet?'<g transform="translate(0 -4)">'+cloud+'</g>'+drops:/雾|霾|沙/.test(text)?
    '<path d="M5 10h21M8 16h21M3 22h19"/>':text==='晴'?sun:/晴|多云/.test(text)?
    '<g transform="translate(2 -1) scale(.61)">'+sun+'</g>'+cloud:cloud
  return '<svg viewBox="0 0 32 32" width="34" height="34" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'+shape+'</svg>'
}
function wxOverview(p){
  const n=p.now||p.amapNow, q=p.daily, a=p.amap
  const condition=n?.text||q?.day||a?.day
  if(!condition)return ''
  const forecast=q?q.min+'～'+q.max+'℃':a?'昼 '+a.daytime+'° / 夜 '+a.nighttime+'°':''
  const wind=Number(n?.wind??q?.wind)
  return '<span class="wx-icon">'+wxIcon(condition,!!n)+'</span><span class="wx-values">'+
    '<b>'+esc(condition)+(n?' '+esc(n.temp)+'℃':'')+'</b>'+
    (forecast?'<span>'+esc(forecast)+'</span>':'')+(wind>=4?'<span>风 '+esc(wind)+' 级</span>':'')+'</span>'
}
function wxLinks(d){
  const stations=(d.weather_links||[]).filter(v=>typeof v.label==='string' &&
    /^https:\/\/www\.nmc\.cn\/publish\/forecast\/[A-Z]{3}\/[a-z0-9_-]+\.html$/.test(v.url))
  return (d.weather_hint?'<p>'+esc(d.weather_hint)+'</p>':'')+'<nav aria-label="中央气象台各地预报">'+
    stations.map(v=>'<a href="'+esc(v.url)+'" target="_blank" rel="noopener noreferrer">'+esc(v.label)+'天气 ↗</a>').join('')+
    '<a href="https://www.nmc.cn/publish/alarm.html" target="_blank" rel="noopener noreferrer">中央气象台预警 ↗</a></nav>'
}
const wxCredit='https://developer.qweather.com/attribution.html'
function wxSources(data){
  const sources=[]
  const hasQ=data.points.some(p=>p.daily||p.now||p.rain||p.alerts||p.hourly?.length)
  if(hasQ)sources.push('<a href="'+wxCredit+'" rel="noopener noreferrer" target="_blank">和风天气及数据来源 ↗</a>')
  if(data.points.some(p=>p.amap||p.amapNow))sources.push('高德地图')
  const attr=[...new Set(data.points.flatMap(p=>p.attribution||[]))].filter(x=>x!==wxCredit)
  sources.push(...attr.map(esc))
  return sources.length?'<small>'+sources.join(' · ')+'</small>':''
}
function mountWeather(d){
  wxRefresh=null
  const proxy=!!D.weather_endpoint
  const web=typeof hostedWeather==='object' && hostedWeather
  const places=web?web.locations(d):[]
  if(!proxy && !places.length)return
  const card=document.querySelector('#day-panel .day-card')
  const box=document.createElement('section')
  box.className=proxy?'wx':'wx wx-web'
  box.id='wx-live'
  box.setAttribute('aria-label','行程天气')
  box.innerHTML='<div class="wx-row"><button type="button" class="wx-open" aria-expanded="false" aria-controls="wx-more">'+
    '<span class="wx-label"></span><span class="wx-reading" role="status"></span><span class="wx-chevron" aria-hidden="true"><svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m3 6 5 5 5-5"/></svg></span></button>'+
    '<div class="wx-tools"><button type="button" class="wx-refresh" aria-label="刷新天气" title="刷新天气">'+
    '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 5v6h-6M4 19v-6h6M5 8a8 8 0 0 1 14.5 2M19 16a8 8 0 0 1-14.5-2"/></svg></button>'+
    '<a class="wx-by" href="'+wxCredit+'" target="_blank" rel="noopener noreferrer" hidden>和风天气</a></div></div>'+
    '<button class="wx-risk" type="button" hidden></button>'+
    '<small class="wx-attribution"></small>'+
    '<div id="wx-more" hidden><select aria-label="天气地点"></select><div class="wx-body"></div>'+wxLinks(d)+'</div>'+
    '<dialog class="wx-dialog" aria-labelledby="wx-title" aria-describedby="wx-reasons">'+
    '<div class="wx-where"></div><h3 id="wx-title">天气提醒</h3><div id="wx-reasons"></div>'+
    '<div class="wx-actions"><button type="button" data-wx-details>查看详情</button><button type="button" data-wx-dismiss autofocus>知道了</button></div></dialog>'
  card.querySelector('.wx-static')?.remove()
  card.querySelector('.theme').after(box)
  const el=s=>box.querySelector(s)
  const more=el('#wx-more'),open=el('.wx-open'),button=el('.wx-refresh'),select=el('select')
  const risk=el('.wx-risk'),dialog=el('.wx-dialog'),body=el('.wx-body')
  const reading=el('.wx-reading'),label=el('.wx-label')
  places.forEach((p,i)=>select.add(new Option(p.label,String(i))))
  select.hidden=places.length<=1
  const firstReload=wxFirst && performance.getEntriesByType?.('navigation')[0]?.type==='reload'
  wxFirst=false
  let run=0,last=0,lastDay='',busy=false,brief=false
  function expand(show){
    more.hidden=!show
    open.setAttribute('aria-expanded',String(show))
    if(show && brief)refresh('details')
  }
  function close(){
    if(dialog.open)dialog.close()
  }
  function showRisk(){
    if(!risk.hidden && !document.hidden && box.isConnected && !document.querySelector('dialog[open],#cost-sheet.open')){
      if(typeof dialog.showModal==='function')dialog.showModal()
      else expand(true)
    }
  }
  function clear(){
    body.textContent=''
    el('.wx-by').hidden=true
    el('.wx-attribution').textContent=''
    risk.hidden=true
    risk.textContent=''
    close()
  }
  function showResults(data,point,today,date,reference,offset,manual){
    const p=data.points[0]
    const fallback=!p?.now && !p?.daily && (p?.amapNow||p?.amap)
    const title=fallback?(fallback.city||'所在区县')+' · 高德':(point?.label||p?.label||d.region)
    label.textContent=title+' · '+(reference?'今日参考 '+wxDay(today):offset===0?'今天':wxDay(date)+' 预报')
    const value=p && wxOverview(p)
    if(value)reading.innerHTML=value
    else reading.textContent=data.notice||'暂无预报'
    button.hidden=data.notice==='查看气象台预报'
    const when=reference?wxDay(today)+' 当地天气，'+wxDay(d.date)+' 暂无预报':''
    const info=[when,value && data.notice,data.checkedAt?'更新于 '+wxTime(data.checkedAt).slice(-5):''].filter(Boolean)
    body.innerHTML='<small>'+esc(info.join(' · '))+'</small>'+
      data.points.map(v=>wxDetail(v,offset,data.points.length>1)).join('')+wxSources(data)
    const warnings=data.points.flatMap(v=>wxRisks(v,date,offset).map(r=>({...r,place:v.label})))
    const official=warnings.some(w=>w.issued)
    el('.wx-by').hidden=!(p?.daily || p?.now || official || warnings.length && p?.hourly?.length)
    const credits=data.points.flatMap(v=>[
      ...(v.forecastAttribution || v.attribution || []),...(official?v.alertAttribution||[]:[])
    ])
    el('.wx-attribution').textContent=[...new Set(credits)].filter(x=>x!==wxCredit).join(' · ')
    if(!warnings.length){risk.hidden=true;close();return}
    const first=warnings[0]
    risk.textContent=(reference&&!first.title.startsWith('明天')?'今日 · ':'')+(first.summary||first.title)+
      (warnings.length>1?' 等 '+warnings.length+' 项':'')+' ›'
    risk.hidden=false
    el('.wx-where').textContent=(data.points.length>1?d.region:title)+' · '+wxDay(date)+(reference?' 今日参考':'')
    el('#wx-reasons').innerHTML=warnings.map(w=>'<p><strong>'+esc((data.points.length>1?w.place+' · ':'')+w.title)+'</strong>'+
      (w.note?'<span>'+esc(w.note)+'</span>':'')+'</p>').join('')+
      (reference?'<small>仅供了解当地近况，'+esc(wxDay(d.date))+' 的预报尚未发布。</small>':'')+wxSources(data)
    const id=JSON.stringify([date,point?.center,warnings.map(w=>[w.place,w.title,w.issued])])
    // Keep a visible button after dismissal. Only explicit refresh repeats the same warning.
    if(manual || (!reference && !wxNotified.has(id))){
      showRisk()
      if(dialog.open)wxNotified.add(id)
    }
  }
  async function refresh(reason='auto'){
    if(!box.isConnected || document.hidden)return
    const today=wxDate(),offset=(Date.parse(d.date)-Date.parse(today))/86400000
    const reference=offset>=10, date=reference?today:d.date
    const point=places[Number(select.value)]
    const force=reason==='button', initial=!lastDay
    if(reason==='auto' && lastDay===today && (busy || Date.now()-last<300000))return
    const version=++run, active=()=>version===run && box.isConnected
    const reset=lastDay!==today || reason==='change'
    lastDay=today;last=Date.now()
    if(reset || reason==='offline'){
      clear()
      label.textContent=point?.label||d.region
      reading.textContent='正在查天气…'
    }
    busy=false;button.disabled=false
    button.hidden=!(offset>=0) || (reference && proxy)
    if(button.hidden){reading.textContent=offset<0?'行程已结束':'暂无行程预报';return}
    if(!navigator.onLine){
      clear();reading.textContent='离线中 · 暂无天气';return
    }
    busy=true;button.disabled=true
    brief=reference && more.hidden
    try {
      const data=proxy?await wxProxy(d,today,force):
        await web.load(d,date,point,{force,brief,active})
      if(!active())return
      if(wxDate()!==today || document.hidden){lastDay='';return}
      if(!navigator.onLine){clear();reading.textContent='离线中 · 暂无天气';return}
      showResults(data,point,today,date,reference,reference?0:offset,force || (initial && firstReload))
    } catch {
      if(active()){
        clear()
        reading.textContent='天气暂不可用'
        body.textContent='预警未核实，请查看气象台。'
      }
    } finally {
      if(active()){busy=false;button.disabled=false}
    }
  }
  open.onclick=()=>expand(more.hidden)
  button.onclick=()=>refresh('button')
  select.onchange=()=>refresh('change')
  risk.onclick=showRisk
  el('[data-wx-dismiss]').onclick=close
  el('[data-wx-details]').onclick=()=>{
    close();expand(true)
    open.focus({preventScroll:true})
    box.scrollIntoView({block:'center'})
  }
  wxRefresh=refresh
  refresh()
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)wxRefresh?.()})
window.addEventListener('online',()=>wxRefresh?.('online'))
window.addEventListener('offline',()=>wxRefresh?.('offline'))
if(D?.weather_endpoint || (typeof hostedWeather!=='undefined' && hostedWeather))
  setInterval(()=>wxRefresh?.(),30000)
