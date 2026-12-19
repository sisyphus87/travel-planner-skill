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
      const title=w.headline.replace(/^.*?气象台(?:\s*\d+年.*?分)?\s*(?:继续|变更|升级|更新)?发布\s*/,'')
        .replace(/预警信号$/, '预警').trim() || w.headline
      // Group bulletins only within this point. Keep different hazards and levels distinct.
      const previous=risks.find(r=>r.title===title)
      const note=when.trim().replace(/^至 /,'有效至 ')
      if(!previous)risks.push({title,note,issued:w.issuedTime})
      else if(previous.note!==note)previous.note=''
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
  const winds=[q?.wind,q?.nightWind,offset===0?p.now?.wind:null,...hours.map(h=>h.wind)]
    .flatMap(s=>String(s).match(/\d+/g)||[]).map(Number).filter(n=>n<=17)
  const wind=Math.max(...winds)
  const conditions=[...new Set(severe||[])]
  if(wind>=7)conditions.push('风力达 '+wind+' 级')
  const live=p.now||p.amapNow
  const high=Math.max(q?.max??p.amap?.daytime??-100,offset===0?live?.temp??-100:-100)
  if(high>=35)conditions.push('高温 '+high+'℃')
  const extra=conditions.filter(c=>!risks.some(r=>r.issued && r.title.includes(c)))
  if(extra.length)risks.push({title:extra.join('、')})
  return risks
}
function wxDetail(p,date,multiple) {
  const lines=[], n=p.now || p.amapNow
  if(n){
    const time=p.now?wxTime(n.at):n.at.slice(5,16)
    lines.push('实况 · '+time+'　'+n.text+' '+n.temp+'℃')
  }
  const dry=/^(?:预计)?(?:未来|接下来|短时)?(?:[一二两三四五六七八九十0-9.]+(?:个?小时|分钟)(?:内)?)?(?:暂无|无|没有|不会有)(?:明显)?(?:雨|降雨|降水)[。！.!]?$/
  if(p.rain && date===wxDate() && !dry.test(p.rain.text.replace(/\s/g,''))){
    lines.push(p.rain.text.replace(/^(\d{1,3})分钟后/,(_,minutes)=>
      '预计 '+wxTime(Date.parse(p.rain.at)+Number(minutes)*60000).slice(-5)+' '))
  }
  const hours=(p.hourly || []).filter(h=>Date.parse(h.time)>Date.now() && wxDate(Date.parse(h.time))===date)
  const detail=hours.length ? '<details><summary>逐小时预报</summary>'+
    hours.map(h=>'<p>'+esc(h.time.slice(11,16))+'　'+esc(h.text || '')+' '+esc(h.temp??'—')+'℃'+
      (h.rain!=null?'　降水 '+esc(h.rain)+'%':'')+(h.wind!=null?'　风力 '+esc(h.wind)+' 级':'')+'</p>').join('')+'</details>' : ''
  const forecast=multiple?wxOverview(p):''
  const content=(forecast?'<div class="wx-reading">'+forecast+'</div>':'')+
    lines.map(line=>'<p>'+esc(line)+'</p>').join('')+detail
  return content?'<div class="wx-place">'+(multiple?'<strong>'+esc(p.label)+'</strong>':'')+content+'</div>':''
}
function wxIcon(text){
  const wet=/雨|雪|雷|冰雹/.test(text)
  const rays='<path d="M16 2v3m0 22v3M2 16h3m22 0h3M6 6l2 2m16 16 2 2M6 26l2-2M24 8l2-2"/>'
  const sun='<g stroke="#ae6518"><circle cx="16" cy="16" r="7" fill="#ffd77d"/>'+rays+'</g>'
  const cloud='<path d="M9 23a6 6 0 1 1 .7-12A8 8 0 0 1 25 13a5 5 0 0 1 0 10Z" fill="var(--bg-elevated)"/>'
  const drops=/雷/.test(text)?'<path stroke="#b3630a" d="m17 17-4 6h6l-4 6"/>':/雪/.test(text)?
    '<path stroke="#35648c" d="M9 23v1m7 2v1m7-4v1"/>':'<path stroke="#35648c" d="m11 23-2 4m9-4-2 4m9-4-2 4"/>'
  const shape=wet?'<g transform="translate(0 -4)">'+cloud+'</g>'+drops:/雾|霾|沙/.test(text)?
    '<path d="M5 10h21M8 16h21M3 22h19"/>':text==='晴'?sun:/晴|多云/.test(text)?
    '<g transform="translate(2 -1) scale(.61)">'+sun+'</g>'+cloud:cloud
  return '<svg viewBox="0 0 32 32" width="34" height="34" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'+shape+'</svg>'
}
function wxOverview(p){
  const q=p.daily,a=p.amap,forecast=q||a
  if(!forecast?.day)return ''
  const {day,night}=forecast
  const condition=night && night!==day?day+'转'+night:day
  const temp=q?q.min+'～'+q.max+'℃':'昼 '+a.daytime+'° / 夜 '+a.nighttime+'°'
  const wind=q?.wind
  return '<span class="wx-icon">'+wxIcon(condition)+'</span><span class="wx-values">'+
    '<b>'+esc(condition)+'</b><span>'+esc(temp)+'</span>'+
    (Number(wind)>=4?'<span>风 '+esc(wind)+' 级</span>':'')+'</span>'
}
// Keep provider credits separate from the forecast, controls and warnings.
function wxCredits(points=[],official=false){
  const footer=document.getElementById('weather-credit')
  if(!footer)return
  const names=[]
  if(official || points.some(p=>p.daily || p.now || p.hourly?.length || p.rain))names.push('和风天气')
  if(points.some(p=>(!p.daily && p.amap) || (!p.now && p.amapNow)))names.push('高德地图')
  const credits=[...new Set(points.flatMap(p=>[
    ...(p.forecastAttribution || p.attribution || []),...(official?p.alertAttribution||[]:[])
  ]))].filter(c=>!names.includes(c))
  const name=names.join(' · ')
  footer.hidden=!name
  footer.innerHTML=name && credits.length?'<details><summary>'+esc(name)+' · 数据说明</summary>'+
    credits.map(c=>'<p>'+esc(c)+'</p>').join('')+'</details>':esc(name)
}
function mountWeather(d){
  wxRefresh=null
  wxCredits()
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
    '<button type="button" class="wx-refresh" aria-label="刷新天气" title="刷新天气">'+
    '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 5v6h-6M4 19v-6h6M5 8a8 8 0 0 1 14.5 2M19 16a8 8 0 0 1-14.5-2"/></svg></button>'+
    '</div>'+
    '<button class="wx-risk" type="button" hidden></button>'+
    '<div id="wx-more" hidden><select aria-label="天气地点"></select><div class="wx-body"></div></div>'+
    '<dialog class="wx-dialog" aria-labelledby="wx-title" aria-describedby="wx-reasons">'+
    '<div class="wx-where"></div><h3 id="wx-title">天气提醒</h3><div id="wx-reasons"></div>'+
    '<div class="wx-actions"><button type="button" data-wx-dismiss autofocus>知道了</button></div></dialog>'
  card.querySelector('.wx-static')?.remove()
  card.querySelector('.theme').after(box)
  const el=s=>box.querySelector(s)
  const more=el('#wx-more'),open=el('.wx-open'),button=el('.wx-refresh'),select=el('select')
  const risk=el('.wx-risk'),dialog=el('.wx-dialog'),body=el('.wx-body')
  const reading=el('.wx-reading'),label=el('.wx-label')
  places.forEach((p,i)=>select.add(new Option(p.label,String(i))))
  select.hidden=places.length<=1
  function setLabel(place,forecast=false){
    // The expanded selector already shows the place. Keep district-level fallback labels distinct.
    const repeated=!select.hidden && place===places[Number(select.value)]?.label
    label.innerHTML='<span'+(repeated?' class="wx-selected"':'')+'>'+esc(place)+' · </span>'+
      esc(wxDay(d.date))+(forecast?' 预报':'')
  }
  const firstReload=wxFirst && performance.getEntriesByType?.('navigation')[0]?.type==='reload'
  wxFirst=false
  let run=0,last=0,lastDay='',busy=false
  function expand(show){
    more.hidden=!show
    open.setAttribute('aria-expanded',String(show))
    if(!proxy && d.date>wxDate()){
      if(show)refresh('details')
      else if((Date.parse(d.date)-Date.parse(wxDate()))/86400000>=10){
        run++
        busy=false
        button.disabled=false
        button.hidden=true
        clear()
      }
    }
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
    wxCredits()
    risk.hidden=true
    risk.textContent=''
    close()
  }
  function offline(later){
    clear()
    if(later)body.textContent='离线中'
    else reading.textContent='离线中 · 暂无天气'
  }
  function showResults(data,point,offset,manual){
    const date=d.date, p=data.points[0], multi=data.points.length>1
    const title=point?.label || p?.label || d.region
    const value=p && wxOverview(p)
    if(value){
      const area=!p.daily && p.amap?.city
      setLabel(area||title,true)
      reading.innerHTML=value
    }
    else if(offset<10){
      setLabel(title)
      reading.textContent=data.notice||'暂无当日预报'
    }
    button.hidden=data.notice==='查看气象台预报'
    const detail=data.points.map((v,i)=>wxDetail(v,date,multi && i>0)).join('')
    body.innerHTML=detail || (offset>0 && !proxy && !more.hidden?'实况暂不可用':'')
    if(!value && data.notice && !detail && offset<10){
      const station=(d.weather_links||[]).find(v=>/^https:\/\/www\.nmc\.cn\/publish\/forecast\/[A-Z]{3}\/[a-z0-9_-]+\.html$/.test(v.url))
      const url=station?.url || 'https://www.nmc.cn/'
      body.innerHTML='<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">中央气象台'+esc(station?.label||'')+'预报 ↗</a>'
    }
    const warnings=data.points.flatMap(v=>wxRisks(v,date,offset).map(r=>({...r,place:v.label})))
    wxCredits(data.points,warnings.some(w=>w.issued))
    risk.hidden=!warnings.length
    if(!warnings.length){risk.textContent='';close();return}
    const titles=[...new Set(warnings.map(w=>w.title))]
    risk.textContent=titles.join('、')+' ›'
    el('.wx-where').textContent=(multi?d.region:title)+' · '+wxDay(date)
    el('#wx-reasons').innerHTML=warnings.map(w=>'<p><strong>'+esc((multi?w.place+' · ':'')+w.title)+'</strong>'+
      (w.note?'<span>'+esc(w.note)+'</span>':'')+'</p>').join('')
    const id=JSON.stringify([date,point?.center,warnings.map(w=>[w.place,w.title,w.issued])])
    // Keep a visible button after dismissal. Only explicit refresh repeats the same warning.
    if(manual || !wxNotified.has(id)){
      showRisk()
      if(dialog.open)wxNotified.add(id)
    }
  }
  async function refresh(reason='auto'){
    if(!box.isConnected || document.hidden)return
    const today=wxDate(),offset=(Date.parse(d.date)-Date.parse(today))/86400000
    const later=offset>=10
    const point=places[Number(select.value)]
    const force=reason==='button', initial=!lastDay
    if(reason==='auto' && lastDay===today && (busy || Date.now()-last<300000))return
    const version=++run, active=()=>version===run && box.isConnected
    const reset=lastDay!==today || reason==='change'
    lastDay=today;last=Date.now()
    if(reset || reason==='offline'){
      clear()
      setLabel(point?.label||d.region)
      reading.textContent='正在查预报…'
    }
    busy=false;button.disabled=false
    button.hidden=!(offset>=0) || (later && (proxy || more.hidden))
    open.disabled=offset<0 || (later && proxy)
    el('.wx-chevron').hidden=open.disabled
    if(open.disabled)expand(false)
    if(offset<0){reading.textContent='行程已结束';return}
    if(later){
      reading.textContent='尚未进入预报期'
      if(proxy || more.hidden)return
      if(!body.textContent)body.textContent='正在查实况…'
    }
    if(!navigator.onLine)return offline(later)
    busy=true;button.disabled=true
    try {
      const data=proxy?await wxProxy(d,today,force):
        await web.load(d,point,{force,includeCurrent:!more.hidden,active})
      if(!active())return
      if(wxDate()!==today || document.hidden){lastDay='';return}
      if(!navigator.onLine)return offline(later)
      showResults(data,point,offset,force || (initial && firstReload))
    } catch {
      if(active()){
        clear()
        if(later)body.textContent='实况暂不可用'
        else reading.textContent='天气暂不可用'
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
  wxRefresh=refresh
  refresh()
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)wxRefresh?.()})
window.addEventListener('online',()=>wxRefresh?.('online'))
window.addEventListener('offline',()=>wxRefresh?.('offline'))
if(D?.weather_endpoint || (typeof hostedWeather!=='undefined' && hostedWeather))
  setInterval(()=>wxRefresh?.(),30000)
