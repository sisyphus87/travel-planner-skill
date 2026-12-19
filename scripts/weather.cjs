#!/usr/bin/env node
// Node 20+; a read-only travel weather client and a loopback origin for HTTPS reverse proxies.
'use strict'
const fs = require('node:fs')
const path = require('node:path')
const crypto = require('node:crypto')
const http = require('node:http')
const https = require('node:https')
const zlib = require('node:zlib')
const HOME = path.join(require('node:os').homedir(), '.travel-planner')
const json = file => JSON.parse(fs.readFileSync(file, 'utf8'))
const validDate = s => /^\d{4}-\d\d-\d\d$/.test(s) && Number.isFinite(Date.parse(s)) &&
  new Date(s).toISOString().slice(0,10) === s
const sha256 = value => crypto.createHash('sha256').update(value).digest('hex')
function manifest(trip) {
  if (!Array.isArray(trip.days) || !trip.days.length || trip.days.length > 100) throw Error('请检查行程天数')
  return {days:trip.days.map((d,i) => {
    if (d.day !== i+1 || !validDate(d.date)) throw Error('请检查 day/date')
    const points = d.weather_points ?? [{label:d.region, center:d.center, adcode:d.adcode}]
    if (!Array.isArray(points) || !points.length || points.length>4) throw Error('每天选取 1–4 个代表点')
    const weather_points=points.map(p=>{
      const [x,y] = Array.isArray(p?.center) ? p.center : []
      if (![x,y].every(Number.isFinite) || p.center.length!==2 || x<73 || x>136 || y<3 || y>54 ||
          !hasText(p.label) || (p.adcode!=null && !/^\d{6}$/.test(p.adcode)))
        throw Error('天气点需要名称、经纬度和可选的六位高德区划码')
      return {label:Array.from(p.label.trim()).slice(0,60).join('').trimEnd(),center:[+x.toFixed(2),+y.toFixed(2)],
              ...(p.adcode ? {adcode:String(p.adcode)} : {})}
    })
    const weather_id=sha256(JSON.stringify([d.day,d.date,weather_points.map(p=>[
      p.label,p.center[0].toFixed(2),p.center[1].toFixed(2),p.adcode || '',
    ])]))
    return {day:d.day,date:d.date,weather_points,weather_id}
  })}
}
function privateRead(file) {
  if (fs.lstatSync(HOME).isSymbolicLink() || fs.lstatSync(path.dirname(file)).isSymbolicLink())
    throw Error('凭据路径异常')
  const st=fs.lstatSync(file)
  if (!st.isFile() || st.uid!==process.getuid() || (st.mode & 0o077)) throw Error('凭据权限异常')
  return fs.readFileSync(file,'utf8')
}
function qauth(read = name => privateRead(path.join(HOME,'qweather',name)), clock = Date.now) {
  const {host,iss,sub,kid,fingerprint}=JSON.parse(read('account.json'))
  if (!hasText(host) || !/^[a-z0-9-]+(?:\.[a-z0-9-]+)*\.qweatherapi\.com$/.test(host)) throw Error('和风 API Host 格式有误')
  if (!hasText(sub) || !hasText(kid) || (iss!==undefined && !hasText(iss))) throw Error('和风项目或凭据配置缺失')
  const pub=read('ed25519-public.pem')
  if (sha256(pub.trim())!==fingerprint) throw Error('和风公钥指纹不匹配')
  const publicKey=crypto.createPublicKey(pub)
  const privateKey=crypto.createPrivateKey(read('ed25519-private.pem'))
  if (publicKey.asymmetricKeyType!=='ed25519' || privateKey.asymmetricKeyType!=='ed25519') throw Error('和风签名须使用 Ed25519')
  const now=Math.floor(clock()/1000)
  const encode=o=>Buffer.from(JSON.stringify(o)).toString('base64url')
  const body=encode({alg:'EdDSA',kid})+'.'+encode({iss,sub,iat:now-30,exp:now+900})
  const sig=crypto.sign(null,Buffer.from(body),privateKey)
  if (!crypto.verify(null,Buffer.from(body),publicKey,sig)) throw Error('和风公私钥不匹配')
  return {host,token:body+'.'+sig.toString('base64url')}
}
// Keep credentials in memory. Reuse authenticated TLS connections per upstream;
// retry only a failed connection before TLS completes, never an HTTP response.
const agent=new https.Agent({keepAlive:true,maxSockets:2,maxFreeSockets:2,timeout:15000})
async function request(url,token) {
  for (let attempt=0;;attempt++) {
    try { return await transfer(url,token) }
    catch(e) {
      if (attempt || !e.preconnect) throw e
      await new Promise(resolve=>setTimeout(resolve,500))
    }
  }
}
function transfer(url,token) {
  return new Promise((resolve,reject)=>{
    let connected=false
    const headers=token?{Authorization:'Bearer '+token}:{}
    const req=https.get(url,{agent,headers},res=>{
      if (res.statusCode!==200) {
        res.resume()
        reject(Error('HTTP '+res.statusCode))
        return
      }
      let length=0
      const chunks=[]
      res.on('data',buf=>{
        length+=buf.length
        if(length>4*1024*1024) res.destroy(Error('响应过大'))
        else chunks.push(buf)
      })
      res.on('error',()=>reject(Error('响应中断')))
      res.on('end',()=>{
        try {
          let body=Buffer.concat(chunks)
          if (res.headers['content-encoding']==='gzip' || (body[0]===31 && body[1]===139))
            body=zlib.gunzipSync(body,{maxOutputLength:8*1024*1024})
          resolve(JSON.parse(body.toString('utf8')))
        }
        catch { reject(Error('响应异常')) }
      })
    })
    req.on('socket',socket=>{
      connected=req.reusedSocket || socket.authorized===true
      if (!connected) socket.once('secureConnect',()=>{connected=true})
    })
    const timeout=setTimeout(()=>req.destroy(Error('天气请求超时')),13500)
    req.on('close',()=>clearTimeout(timeout))
    req.on('error',e=>{
      clearTimeout(timeout)
      if (e.message==='天气请求超时' || e.code==='ETIMEDOUT') return reject(Error('天气请求超时'))
      reject(Object.assign(Error('网络异常'),{preconnect:!connected &&
        ['ECONNRESET','ETIMEDOUT','EAI_AGAIN','ECONNREFUSED'].includes(e.code)}))
    })
  })
}
async function qweather(mode,point) {
  let auth
  try { auth=qauth() } catch { throw Error('配置不可用') }
  const {host,token}=auth
  const d=await request('https://'+host+qpath(mode,point),token)
  if (!d || typeof d!=='object') throw Error('响应异常')
  if (d.error || (d.code!=null && String(d.code)!=='200')) {
    const code=String(d.error?.status ?? d.status ?? d.code)
    throw Error(['401','403','429'].includes(code)?'HTTP '+code:'和风不可用')
  }
  if (mode==='rain' && String(d.code)!=='200') throw Error('响应异常')
  return d
}
function amapKey(read=()=>privateRead(path.join(HOME,'config')),env=process.env) {
  let data=''
  try { data=read() } catch (e) { if (e.code!=='ENOENT') throw Error('配置不可用') }
  const cfg=Object.fromEntries(data.split(/\r?\n/).filter(s=>s.includes('=') && !s.startsWith('#'))
    .map(s=>[s.slice(0,s.indexOf('=')),s.slice(s.indexOf('=')+1)]))
  return [env.AMAP_MCP_KEY,env.MCP_AMAP_API_KEY,cfg.AMAP_MCP_KEY,cfg.MCP_AMAP_API_KEY]
    .find(hasText)?.trim()
}
async function amap(mode,id) {
  const key=amapKey()
  if (!key) throw Error('配置不可用')
  const route=mode==='area' ? 'geocode/regeo?location='+id+'&extensions=base' :
    'weather/weatherInfo?city='+id+'&extensions='+mode
  const d=await request('https://restapi.amap.com/v3/'+route+'&key='+encodeURIComponent(key))
  if (!d || typeof d!=='object' || !d.status) throw Error('响应异常')
  if (d.status!=='1') {
    const code=String(d.infocode)
    if (code==='10001') throw Error('HTTP 401')
    if (['10002','10005','10006','10007','10009','10012'].includes(code)) throw Error('HTTP 403')
    if (['10003','10004','10010','10014','10019','10020','10021'].includes(code)) throw Error('HTTP 429')
    throw Error('高德不可用')
  }
  if (mode==='area') {
    const code=d.regeocode?.addressComponent?.adcode
    if (!/^\d{6}$/.test(code)) throw Error('区划未知')
    return code
  }
  const record=(mode==='base'?d.lives:d.forecasts)?.[0]
  if (!record || String(record.adcode)!==String(id)) throw Error('区划不符')
  return record
}
// WEATHER_SHARED_START
const chinaDate = ms => new Date(ms + 8*3600000).toISOString().slice(0,10)
const hasText = value => typeof value === 'string' && value.trim().length > 0
const timestamp = value => typeof value === 'string' ? Date.parse(value) : NaN
function qpath(mode,point) {
  const [x,y]=point.center.map(n=>n.toFixed(2))
  const route={daily:'weather/v1/daily',hourly:'weather/v1/hourly',now:'weather/v1/current',
               alert:'weatheralert/v1/current'}[mode]
  return mode==='rain' ? '/v7/minutely/5m?location='+x+','+y+'&lang=zh' :
    '/'+route+'/'+y+'/'+x+'?localTime=true&lang=zh'+
    (mode==='daily'?'&days=10':mode==='hourly'?'&hours=48':'')
}
const minutes={alert:5,now:10,rain:10,hourly:30,daily:120,base:60,all:180,area:1440}
const temp = value => Number.isFinite(value?.value) ? Math.round(value.value) : null
const amapTemp = value => Number.isFinite(value) || (hasText(value) && Number.isFinite(Number(value)))
const amapTime = value => typeof value === 'string' ? value.replace(' ','T')+'+08:00' : ''
const windScale = value => Number.isFinite(value) || hasText(value) ? value : null
// Compare like with like in a single forecast run, never two stops or a day's low and high.
function dailyDrop(days,date,offset) {
  const end=Date.parse(date)+(offset===0?86400000:0)
  const pair=[end-86400000,end].map(ms=>new Date(ms).toISOString().slice(0,10))
  const [before,after]=pair.map(ymd=>days.find(r=>typeof r?.forecastStartTime==='string' &&
    r.forecastStartTime.slice(0,10)===ymd))
  if(!before || !after)return null
  const gaps=['temperatureMax','temperatureMin'].map(field=>{
    const a=before[field]?.value,b=after[field]?.value
    if(!Number.isFinite(a)||!Number.isFinite(b)||a-b<8)return null
    return {kind:field==='temperatureMax'?'最高温':'最低温',degrees:Math.round(a-b),from:Math.round(a),to:Math.round(b)}
  }).filter(Boolean)
  return gaps.length?{date:pair[1],...gaps.sort((a,b)=>b.degrees-a.degrees)[0]}:null
}
const attribution = data => Array.isArray(data?.metadata?.attributions) ? data.metadata.attributions.filter(hasText) : []
const validResponse = {
  daily:data=>Array.isArray(data?.days),
  hourly:data=>Array.isArray(data?.hours),
  now:data=>hasText(data?.condition?.text) && temp(data.temperature)!=null && Number.isFinite(timestamp(data.validTime)),
  rain:data=>hasText(data?.summary) && Number.isFinite(timestamp(data.updateTime)),
  alert:data=>Array.isArray(data?.alerts) && attribution(data).length>0,
  all:data=>Array.isArray(data?.casts) && Number.isFinite(timestamp(amapTime(data.reporttime))),
  base:data=>hasText(data?.weather) && amapTemp(data.temperature) && Number.isFinite(timestamp(amapTime(data.reporttime))),
  area:data=>typeof data==='string' && /^\d{6}$/.test(data),
}
function weatherClient(q,a,clock=Date.now,explain) {
  // Fixed manifest bounds cache growth. Collapse concurrent requests and cache errors briefly.
  const cache=new Map()
  function get(mode,key,call,force=false) {
    const k=mode+':'+key, now=clock()
    const entry=cache.get(k)
    if (!force && entry && now<entry.until && entry.date===chinaDate(now)) return entry.promise
    const next={until:now+minutes[mode]*60000,date:chinaDate(now)}
    next.promise=Promise.resolve().then(call).then(data=>{
      if (!validResponse[mode](data)) throw Error('天气响应缺少必要字段')
      return {data,at:new Date(now).toISOString()}
    })
      .catch(error=>{
        next.until=now+60000
        return {data:null,at:null,failure:explain?.(error)}
      })
    cache.set(k,next)
    return next.promise
  }
  async function lookup(p,date,offset,{includeCurrent=false,force=false}) {
    const wantNow=offset===0 || includeCurrent
    const id=p.center.join(',')
    const Q=mode=>get(mode,id,()=>q(mode,p),force)
    const area=p.adcode || (offset>3 && !wantNow) ? null : get('area',id,()=>a('area',id),force)
    const A=async mode=>{
      const code=p.adcode || (await area)?.data
      return code ? get(mode,code,()=>a(mode,code),force) : {}
    }
    const [daily,now,hours,rain,warning,forecast,live]=await Promise.all([
      offset<10?Q('daily'):{},wantNow?Q('now'):{},offset<=1?Q('hourly'):{},offset===0?Q('rain'):{},
      offset<=1?Q('alert'):{},offset<=3?A('all'):{},wantNow?A('base'):{}
    ])
    const day=daily.data?.days.find(r=>typeof r?.forecastStartTime==='string' && r.forecastStartTime.slice(0,10)===date &&
      hasText(r.daytime?.condition?.text) && temp(r.temperatureMin)!=null && temp(r.temperatureMax)!=null)
    const cast=forecast.data?.casts.find(r=>r?.date===date && hasText(r.dayweather) &&
      amapTemp(r.daytemp) && amapTemp(r.nighttemp))
    const current=now.data, local=live.data, ms=clock()
    const fresh=(time,max)=>{
      const age=ms-timestamp(time)
      return age>=-60000 && age<max*60000
    }
    const {alerts,alertsIncomplete}=normalizeAlerts(warning.data,ms)
    const hourly=(hours.data?.hours || []).filter(h=>timestamp(h?.forecastTime)>=ms && h.forecastTime.slice(0,10)===date)
      .map(h=>({time:h.forecastTime,text:hasText(h.condition?.text)?h.condition.text:null,temp:temp(h.temperature),
        rain:Number.isFinite(h.precipitation?.probability)?Math.round(h.precipitation.probability*100):null,
        wind:windScale(h.wind?.scale)}))
      .filter(h=>h.text!==null || h.temp!==null || h.rain!==null || h.wind!==null)
    const qday=day
      ? {day:day.daytime.condition.text,night:hasText(day.nighttime?.condition?.text)?day.nighttime.condition.text:null,min:temp(day.temperatureMin),
         max:temp(day.temperatureMax),wind:windScale(day.daytime.wind?.scale),
         nightWind:windScale(day.nighttime?.wind?.scale),drop:dailyDrop(daily.data.days,date,offset),at:daily.at} : null
    const ad=cast && fresh(amapTime(forecast.data.reporttime),24*60) ?
      {city:hasText(forecast.data.city)?forecast.data.city:null,day:cast.dayweather,night:hasText(cast.nightweather)?cast.nightweather:null,
       daytime:cast.daytemp,nighttime:cast.nighttemp,reported:forecast.data.reporttime} : null
    const result={label:p.label,daily:qday,amap:ad,
      now:current && fresh(current.validTime,120)
        ? {text:current.condition.text,temp:temp(current.temperature),wind:windScale(current.wind?.scale),at:current.validTime} : null,
      amapNow:local && fresh(amapTime(local.reporttime),180)
        ? {city:hasText(local.city)?local.city:null,text:local.weather,temp:local.temperature,at:local.reporttime} : null,
      hourly,
      rain:rain.data && fresh(rain.data.updateTime,30) ? {text:rain.data.summary,at:rain.data.updateTime} : null,
      alerts,alertsIncomplete,alertAt:warning.at || null,
      attribution:[...new Set([daily,now,hours,rain,warning].flatMap(r=>attribution(r.data)))],
      forecastAttribution:[...new Set([daily,now,hours,rain].flatMap(r=>attribution(r.data)))],
      alertAttribution:attribution(warning.data),
      sources:{daily:daily.at,amap:forecast.at,hourly:hours.at},
    }
    if (explain) {
      const responses={daily,now,hourly:hours,rain,alert:warning,all:forecast,base:live,area:await area}
      result.failures=Object.fromEntries(Object.entries(responses).filter(([,v])=>v?.failure)
        .map(([mode,v])=>[mode,v.failure]))
    }
    result.missing=[!qday&&'和风逐日',offset<=3&&!ad&&'高德预报',offset<=1&&alerts===null&&'官方预警',
        offset<=1&&alertsIncomplete&&'官方预警不完整',
        offset<=1&&!hourly.length&&'逐小时',offset===0&&!result.now&&'和风实况',offset===0&&!result.amapNow&&'高德实况',
        offset===0&&!result.rain&&'短时降水'].filter(Boolean)
    return result
  }
  return async (day,options={})=>{
    const today=chinaDate(clock())
    const offset=(Date.parse(day.date)-Date.parse(today))/86400000
    const state=offset<0?'past':offset>9?'later':'available'
    const lookupPoints=state==='available' || (state==='later' && options.includeCurrent)
    const points=lookupPoints?await Promise.all(day.weather_points.map(p=>lookup(p,day.date,offset,options))):[]
    return {day:day.day,date:day.date,weather_id:day.weather_id,today,state,points,checkedAt:new Date(clock()).toISOString()}
  }
}
function normalizeAlerts(w,ms) {
  const sources=attribution(w)
  if (!Array.isArray(w?.alerts) || !sources.length) return {alerts:null,alertsIncomplete:false}
  let alertsIncomplete=sources.length!==w.metadata.attributions.length
  if (!w.alerts.length) return {alerts:w.metadata.zeroResult===true&&!alertsIncomplete?[]:null,alertsIncomplete}
  const alerts=[]
  const superseded=new Set(w.alerts.flatMap(v=>Array.isArray(v?.messageType?.supersedes)
    ? v.messageType.supersedes.map(ref=>typeof ref==='string'?ref:ref?.id).filter(hasText):[]))
  for (const item of w.alerts) {
    const {senderName,issuedTime,expireTime,headline,description,instruction,effectiveTime,messageType}=item || {}
    const type=messageType?.code ?? messageType
    if (superseded.has(item?.id) || (typeof type==='string' && /^(cancel|test|exercise)$/i.test(type)) ||
        /(?:解除|取消|撤销).{0,20}预警|预警.{0,8}(?:解除|取消|撤销)|演练|测试预警/.test(headline)) continue
    const hasExpiry=expireTime!=null && expireTime!==''
    const start=timestamp(effectiveTime==null || effectiveTime==='' ? issuedTime : effectiveTime)
    const end=timestamp(expireTime)
    if (!hasText(senderName) || !hasText(headline) || !Number.isFinite(timestamp(issuedTime)) ||
        !Number.isFinite(start) || (hasExpiry && (!Number.isFinite(end) || end<=start))) {
      alertsIncomplete=true
      continue
    }
    if (end<=ms) continue
    if (!hasText(description) || (instruction!=null && typeof instruction!=='string')) alertsIncomplete=true
    alerts.push({senderName,issuedTime,expireTime:hasExpiry?expireTime:null,effectiveTime:hasText(effectiveTime)?effectiveTime:null,headline,
      description:hasText(description)?description:null,instruction:hasText(instruction)?instruction:null,
      status:start>ms?'upcoming':'active'})
  }
  return {alerts:alerts.length?alerts:null,alertsIncomplete}
}
// WEATHER_SHARED_END
function client(q=qweather,a=amap,clock=Date.now) {
  return weatherClient(q,a,clock)
}
// Only the local planning CLI receives these bounded codes. Never forward error bodies or URLs.
function failureCode(error) {
  const message=error?.message
  if (message==='HTTP 401') return 'unauthorized'
  if (message==='HTTP 403') return 'forbidden'
  if (message==='HTTP 429') return 'rate_limited'
  if (message==='配置不可用') return 'configuration'
  if (message==='天气请求超时' || error?.code==='ETIMEDOUT' || error?.name==='TimeoutError') return 'timeout'
  if (message==='网络异常' || message==='响应中断' || /^E(?:CONN|HOST|AI_|NET|NOTFOUND)/.test(error?.code)) return 'network'
  if (['响应异常','区划未知','区划不符','天气响应缺少必要字段'].includes(message) || error instanceof SyntaxError)
    return 'bad_response'
  return 'upstream'
}
function planningClient(q=qweather,a=amap,clock=Date.now) {
  return weatherClient(q,a,clock,failureCode)
}
function server(data,origin,query=client()) {
  if (!/^(https:\/\/[a-z0-9.-]+|http:\/\/127\.0\.0\.1:\d+)$/.test(origin) || new URL(origin).origin!==origin)
    throw Error('需要指定 Pages 的准确来源，不含路径')
  const routes=new Map(data.days.map(d=>['/weather/'+d.day+'/'+d.date,d]))
  return http.createServer(async(req,res)=>{
    res.setHeader('Cache-Control','no-store')
    res.setHeader('Vary','Origin')
    res.setHeader('X-Content-Type-Options','nosniff')
    if(req.method!=='GET' || req.headers.origin!==origin){res.writeHead(403).end();return}
    res.setHeader('Access-Control-Allow-Origin',origin)
    const day=routes.get(req.url)
    if (!day) {res.writeHead(404).end();return}
    try {
      const output=JSON.stringify({...await query(day),weather_id:day.weather_id})
      res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(output)
    } catch {res.writeHead(503).end()}
  })
}
async function main([cmd,file,arg]) {
  if (cmd==='status') {
    try { qauth() } catch { throw Error('和风本机配置或签名校验失败') }
    return console.log('和风本机验签通过，未联网')
  }
  if (!file || !['query','manifest','serve'].includes(cmd)) throw Error('用法：node scripts/weather.cjs query 行程.json [日序] | manifest 行程.json | serve 天气清单.json https://用户.github.io')
  const data=manifest(json(file))
  if (cmd==='manifest') return console.log(JSON.stringify(data,null,2))
  if (cmd==='serve') {
    const port=Number(process.env.PORT || 18765)
    server(data,arg).listen(port,'127.0.0.1',()=>console.error('天气服务已在本机端口 '+port+' 启动'))
    return
  }
  const query=planningClient(), days=data.days.filter(d=>!arg || String(d.day)===arg)
  if (!days.length) throw Error('日序不存在')
  const result=[]
  for(const d of days) result.push(await query(d))
  console.log(JSON.stringify(result,null,2))
  if (result.some(d=>d.points.some(p=>p.missing.length))) process.exitCode=2
}
module.exports={manifest,client,server,normalizeAlerts,chinaDate,request,qauth,planningClient,amapKey}
if (require.main===module) main(process.argv.slice(2)).catch(e=>{
  console.error(e instanceof SyntaxError?'行程或配置 JSON 格式有误':e.message);process.exitCode=1
})
