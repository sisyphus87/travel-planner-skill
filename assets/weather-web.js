// Only the top-level HTTPS roadbook may use a site's public, domain-restricted credential.
const hostedWeather=(()=>{
  if(location.protocol!=='https:' || window.top!==window.self)return null
  /* WEATHER_SHARED */
  const site=document.querySelector('meta[name="travel-weather-site"]')?.content
  const enabled=!!site && site===new URL('../',location.href).href && site.startsWith(location.origin+'/')
  let config=null, loading=null, paused=''
  async function setup(){
    if(!enabled || config || paused)return
    if(!loading)loading=wxFetch(site+'weather-site.json',{mode:'same-origin',referrerPolicy:'no-referrer'},7000)
      .then(r=>{
        if(!r.ok)return
        const c=r.data
        if(c?.site===site && typeof c.host==='string' && /^(?:[a-z0-9][a-z0-9-]{0,62}\.){1,4}qweatherapi\.com$/.test(c.host) &&
            typeof c.key==='string' && /^[A-Za-z0-9_-]{16,128}$/.test(c.key))config={host:c.host,key:c.key}
      }).catch(()=>{}).finally(()=>{loading=null})
    await loading
  }
  function timed(fn) {
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error()),6500)
      fn(value=>{clearTimeout(timer);resolve(value)})
    })
  }
  // Only the JS SDK's own key goes to AMap. Never forward the QWeather header.
  async function compare(mode,id) {
    await setupAmapSite()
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
  const query=weatherClient(async(mode,point)=>{
    if(!config || paused)return null
    const credential=config
    const res=await wxFetch('https://'+credential.host+qpath(mode,point),{
      headers:{'X-QW-Api-Key':credential.key},referrerPolicy:'strict-origin'
    })
    const value=res.data
    const code=res.ok?Number(value?.error?.status ?? value?.code):res.status
    if([401,403,429].includes(code) && credential===config){
      paused=code===429?'查询暂时受限':'天气暂不可用'
      return null
    }
    if(!value || value.error || (mode==='rain' && String(value.code)!=='200'))return null
    return value
  },compare)
  function locations(d) {
    const points=new Map()
    function add(label,xy,code,landmark=false) {
      if(!Array.isArray(xy)||!xy.every(Number.isFinite)||xy.length!==2||
          xy[0]<73||xy[0]>136||xy[1]<3||xy[1]>54)return
      const center=xy.map(n=>+n.toFixed(2)),id=center.join(',')
      // A day can span two provinces. Name the actual airport or landmark at the
      // forecast coordinate rather than the destination in the day's heading.
      if(landmark && label && xy.every((n,i)=>n===d.center?.[i]) &&
          (/机场/.test(label) || /与|→|至/.test(d.region))){
        points.set(id,{...points.get(id),label:String(label).replace(/(机场)T\d+航站楼.*$/,'$1')})
      }
      if(!points.has(id))points.set(id,{label:String(label||'当日区域'),center,
        adcode:/^\d{6}$/.test(String(code))?String(code):undefined})
    }
    // Use only public landmarks already shown on the page.
    add(d.region,d.center,d.adcode)
    for(const stop of d.pois||[]){
      const pt=poiCoords(stop)
      if(pt&&stop.cat!=='hotel'&&!stop.site_only)add(stop.nav_name||stop.name,[pt.lng,pt.lat],stop.adcode,!!stop.nav_name)
      for(const v of stop.waypoints||[])add(v.name,v.location,v.adcode,true)
    }
    return [...points.values()]
  }
  return {
    locations,
    async load(d,point,{force,includeCurrent,active}){
      if(force && paused){paused='';config=null}
      await setup()
      if(!active())return null
      if(!config && !amapSite && !window.AMAP_KEY && !window.AMap?.plugin)
        return {notice:enabled?'天气暂不可用':'查看气象台预报',points:[]}
      const data=await query({day:d.day,date:d.date,weather_points:[point]},{includeCurrent,force})
      return {...data,notice:paused}
    },
  }
})()
