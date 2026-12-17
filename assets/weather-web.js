// The caller embeds this module inside the itinerary closure. No credentials at build time.
const hostedWeather=(()=>{
  if(location.protocol!=='https:' || window.top!==window.self) return null
  /* WEATHER_SHARED */
  const slot='travel-weather:web:v1'
  const valid=conf=>typeof conf?.host==='string' && /^(?:[a-z0-9][a-z0-9-]{0,62}\.){1,4}qweatherapi\.com$/.test(conf.host) &&
    typeof conf.key==='string' && /^[A-Za-z0-9_-]{16,128}$/.test(conf.key)
  let config=null, query, generation=0, paused='', session=false
  try {
    const c=JSON.parse(sessionStorage.getItem(slot))
    if(valid(c)){config=c;session=true}
  } catch {}
  function timed(fn) {
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error()),6500)
      fn(value=>{clearTimeout(timer);resolve(value)})
    })
  }
  // Only the JS SDK's own key goes to AMap. Never forward the QWeather header.
  async function compare(mode,id) {
    const A=window.AMap?.plugin ? window.AMap : window.AMAP_KEY ?
      await loadAmapSdk().catch(()=>null) : null
    if(!A?.plugin) return null
    const name=mode==='area'?'Geocoder':'Weather'
    return timed(done=>A.plugin('AMap.'+name,()=>{
      try {
        const service=new A[name]()
        if(mode==='area'){
          service.getAddress(id.split(',').map(Number),(s,r)=>done(s==='complete'?r?.regeocode?.addressComponent?.adcode:null))
          return
        }
        service[mode==='base'?'getLive':'getForecast'](id,(err,r)=>{
          if(err || !r || (r.adcode && String(r.adcode)!==id))return done(null)
          const result={city:r.city,reporttime:r.reportTime,weather:r.weather,temperature:r.temperature}
          if(Array.isArray(r.forecasts))result.casts=r.forecasts.map(f=>({
            date:f.date,dayweather:f.dayWeather,nightweather:f.nightWeather,daytemp:f.dayTemp,nighttemp:f.nightTemp
          }))
          done(result)
        })
      } catch {done(null)}
    }))
  }
  function reset(c) {
    config=c; paused=''
    const version=++generation
    query=weatherClient(async(mode,point)=>{
      if(!c || paused || version!==generation) return null
      const res=await fetch('https://'+c.host+qpath(mode,point),{
        headers:{'X-QW-Api-Key':c.key},credentials:'omit',cache:'no-store',redirect:'error',
        referrerPolicy:'strict-origin',signal:AbortSignal.timeout(12000)
      })
      if(version!==generation)return null
      // Some products also report authentication/quota errors in an HTTP 200 body.
      const value=res.ok ? await res.json() : null
      if(version!==generation)return null
      const code=res.ok ? Number(value?.error?.status ?? value?.code) : res.status
      if([401,403,429].includes(code)){
        paused=code===429?'和风请求受限，请稍后再试。':'请核对和风凭据、产品权限和额度。'
        return null
      }
      if(!value)return null
      if(value.error || (mode==='rain' && String(value.code)!=='200'))return null
      return value
    },compare)
  }
  reset(config)
  function locations(d) {
    const points=new Map()
    function add(label,xy,code) {
      if(!Array.isArray(xy)||!xy.every(Number.isFinite)||xy.length!==2||
          xy[0]<73||xy[0]>136||xy[1]<3||xy[1]>54)return
      const center=xy.map(n=>+n.toFixed(2)),id=center.join(',')
      if(!points.has(id))points.set(id,{label:String(label||'当日区域'),center,
        adcode:/^\d{6}$/.test(String(code))?String(code):undefined})
    }
    // Use only public landmarks already shown on the page.
    add(d.region,d.center,d.adcode)
    for(const stop of d.pois||[]){
      const pt=poiCoords(stop)
      if(pt&&stop.cat!=='hotel'&&!stop.site_only)add(stop.nav_name||stop.name,[pt.lng,pt.lat],stop.adcode)
      for(const v of stop.waypoints||[])add(v.name,v.location,v.adcode)
    }
    return [...points.values()]
  }
  return function attach(d) {
    const target=document.querySelector('#day-panel .timeline')
    const places=locations(d)
    if(!target || !places.length)return null
    const box=document.createElement('section')
    box.className='wx wx-web'
    box.setAttribute('aria-label','行程天气')
    box.innerHTML='<div class="wx-top"><b>行程天气</b><span class="wx-stamp" role="status"></span><button type="button">刷新</button></div>'+
      '<select aria-label="天气地点"></select><div class="wx-body"></div>'+
      '<a href="https://www.nmc.cn/publish/alarm.html" target="_blank" rel="noopener noreferrer">中央气象台 · 预警查询 ↗</a>'+
      '<details class="wx-settings"><summary>和风天气设置</summary>'+
      '<small>仅在可信站点输入网站专用凭据。可在和风开发控制台查看 API Host 和凭据。仅查询所选地点的近似坐标。有高德地图时会另查区县天气。</small>'+
      '<label>API Host<input data-host autocomplete="off" spellcheck="false" placeholder="专属域名，例如 example.qweatherapi.com"></label>'+
      '<label>API Key<input data-key type="password" autocomplete="off" spellcheck="false" placeholder="粘贴网站专用 API Key"></label>'+
      '<label><input type="checkbox"> 在此标签页记住，同源页面可读取</label>'+
      '<button type="button" data-apply>应用</button><button type="button" data-clear>清除配置</button><small role="status"></small></details>'
    const old=target.parentElement.querySelector('.wx-static')
    if(old)old.replaceWith(box);else target.before(box)
    const el=s=>box.querySelector(s)
    const body=el('.wx-body'),stamp=el('.wx-stamp'),btn=el('.wx-top button'),select=el('select')
    const stations=(d.weather_links||[]).filter(v=>
      typeof v.label==='string' && /^https:\/\/www\.nmc\.cn\/publish\/forecast\/[A-Z]{3}\/[a-z0-9_-]+\.html$/.test(v.url));
    if(stations.length){
      const links=document.createElement('nav');
      links.className='wx-public';
      links.setAttribute('aria-label','中央气象台各地预报');
      for(const v of stations){
        const a=document.createElement('a');
        a.textContent=v.label+'天气 ↗';a.href=v.url;a.target='_blank';a.rel='noopener noreferrer';links.append(a);
      }
      body.after(links);
      if(d.weather_hint){
        const tip=document.createElement('small');tip.textContent=d.weather_hint;links.after(tip);
      }
    }
    const setup=el('.wx-settings'),host=el('[data-host]'),secret=el('[data-key]'),remember=el('[type=checkbox]'),message=el('small[role=status]')
    places.forEach((v,i)=>select.add(new Option(v.label,String(i))))
    select.hidden=places.length===1
    host.value=config?.host||''
    remember.checked=session
    let seq=0, last=0, lastDay=''
    async function refresh(force=false) {
      if(!box.isConnected||document.hidden)return
      const today=wxDate(), delta=(Date.parse(d.date)-Date.parse(today))/86400000
      if(!force && lastDay===today && Date.now()-last<300000)return
      const run=++seq
      lastDay=today;last=Date.now()
      body.textContent=''
      btn.hidden=false;btn.disabled=false
      const recent=delta>=10
      const lead=recent?'今日参考 · '+today.slice(5)+'，行程日尚无预报':'行程日 · '+d.date.slice(5)
      if(!Number.isFinite(delta)||delta<0){btn.hidden=true;stamp.textContent='仅看原计划';return}
      if(!config && !window.AMAP_KEY){
        btn.hidden=true;
        stamp.textContent=stations.length ? (recent?'行程日尚未进入预报期':'查看当前发布的预报')+
          ' · 中央气象台，点地名查看' : lead+' · 展开设置接入和风天气';return
      }
      if(!navigator.onLine){stamp.textContent='离线中 · 联网后再查天气和预警';return}
      if(force)reset(config)
      btn.disabled=true;stamp.textContent='正在核对…'
      const point=places[Number(select.value)]
      try {
        const data=await query({day:d.day,date:recent?today:d.date,weather_points:[point]})
        if(!box.isConnected||run!==seq)return
        if(wxDate()!==today){lastDay='';return}
        const item=data.points[0]
        if(!item)throw Error()
        const hasQ=!!(item.daily||item.now||item.rain||item.alerts||item.hourly.length)
        const sources=[]
        if(hasQ)sources.push('<a href="https://developer.qweather.com/attribution.html" rel="noopener noreferrer" target="_blank">和风天气及数据来源 ↗</a>')
        if(item.amap||item.amapNow)sources.push('高德地图')
        sources.push(...item.attribution.filter(x=>x!=='https://developer.qweather.com/attribution.html').map(esc))
        body.innerHTML=wxDetail(item,recent?0:delta)+'<small>'+sources.join(' · ')+'</small>'
        const note=paused?paused+'和风自动查询已暂停。':!config?'可在设置中接入和风天气。':!hasQ?'和风未返回有效数据，请核对配置或查看气象台。':''
        stamp.textContent=lead+' · '+wxTime(data.checkedAt).slice(-5)+' 核对'+(item.missing.length?' · 部分缺失':'')+(note?' · '+note:'')
      } catch {
        if(run===seq)stamp.textContent='天气未更新，预警状态未知。请查中央气象台。'
      } finally {if(run===seq)btn.disabled=false}
    }
    el('[data-apply]').onclick=()=>{
      const c={host:host.value.trim().toLowerCase(),key:secret.value.trim()}
      secret.value=''
      if(!valid(c)){message.textContent='请核对专属 API Host 和网站专用 API Key。';return}
      try {
        sessionStorage.removeItem(slot)
        if(remember.checked)sessionStorage.setItem(slot,JSON.stringify(c))
        session=remember.checked
      } catch {message.textContent='浏览器限制会话存储，请允许存储或使用普通浏览器。';if(remember.checked||session)return}
      message.textContent='';setup.open=false;reset(c);lastDay='';refresh()
    }
    el('[data-clear]').onclick=()=>{
      try {sessionStorage.removeItem(slot)} catch {if(session){message.textContent='未能清除会话，请关闭标签页。';return}}
      host.value=secret.value='';session=remember.checked=false
      reset(null);lastDay='';message.textContent='已清除和风配置。';refresh()
    }
    btn.onclick=()=>refresh(true)
    select.onchange=()=>{lastDay='';refresh()}
    refresh()
    // Reconnecting should bypass the display timer but must never reset a quota pause.
    return (online=false)=>{
      if(online)lastDay=''
      refresh()
    }
  }
})()
