const {test}=require('node:test')
const assert=require('node:assert/strict')
const crypto=require('node:crypto')
const {server,manifest,client,normalizeAlerts,chinaDate,qauth}=require('../scripts/weather.cjs')
const time=Date.parse('2026-01-01T10:00:00+08:00')
const data=manifest({hotel:{name:'redacted'},days:[{day:1,date:'2026-01-01',region:'样例',center:[112.451,34.682],pois:[{name:'redacted'}]}]})
const day=data.days[0]
const warning={metadata:{attributions:['国家预警信息发布中心'],zeroResult:true},alerts:[]}
const alert={senderName:'气象台',headline:'大雾预警',issuedTime:'2026-01-01T09:00:00+08:00',description:'出行留意能见度'}
test('only approximate dates and coordinates are shared, no itinerary or secrets',()=>{
  assert.deepEqual(day.weather_points,[{label:'样例',center:[112.45,34.68]}])
  assert.equal(day.weather_id,crypto.createHash('sha256').update('[1,"2026-01-01",[["样例","112.45","34.68",""]]]').digest('hex'))
  assert.ok(!JSON.stringify(data).includes('redacted'))
  assert.deepEqual(manifest(data),data)
  const clipped=manifest({days:[{...day,weather_points:[{label:'城'.repeat(59)+' 附近',center:[112.125,34.555]}]}]})
  assert.deepEqual(manifest(clipped),clipped)
  const changed=manifest({days:[{...day,weather_points:[{label:'样例',center:[112.46,34.68]}]}]}).days[0]
  assert.notEqual(changed.weather_id,day.weather_id)
  assert.throws(()=>manifest({days:[{...day,weather_points:[{center:[100,10],label:'test',adcode:'123&key=bad'}]}]}))
  assert.equal(chinaDate(Date.parse('2026-01-01T16:01:00Z')),'2026-01-02')
})
test('unavailable, empty, expired, cancelled, upcoming and active warnings are distinct',()=>{
  const unknown={alerts:null,alertsIncomplete:false}
  assert.deepEqual(normalizeAlerts(null,time),unknown)
  assert.deepEqual(normalizeAlerts({alerts:[]},time),unknown)
  assert.deepEqual(normalizeAlerts(warning,time),{alerts:[],alertsIncomplete:false})
  const normalize=entries=>normalizeAlerts({...warning,alerts:entries},time)
  assert.deepEqual(normalize([{...alert,expireTime:'2026-01-01T09:59:00+08:00'},{messageType:{code:'cancel'}}]),unknown)
  assert.deepEqual(normalize([{...alert,id:'old'},{...alert,messageType:{code:'cancel',supersedes:['old']}}]),unknown)
  assert.deepEqual(normalize([{...alert,headline:'气象台解除大雾黄色预警'}]),unknown)
  assert.deepEqual(normalize([null]),{alerts:null,alertsIncomplete:true})
  const effectiveTime='2026-01-01T11:00:00+08:00'
  const normalized=normalize([alert,null,{...alert,headline:'晚些生效',effectiveTime},{...alert,headline:'缺正文',description:null}])
  assert.equal(normalized.alertsIncomplete,true)
  assert.deepEqual(normalized.alerts.map(a=>[a.headline,a.status]),[['大雾预警','active'],['晚些生效','upcoming'],['缺正文','active']])
  assert.equal(normalized.alerts[1].effectiveTime,effectiveTime)
  assert.equal(normalizeAlerts({...warning,alerts:[{...alert,effectiveTime}]},Date.parse(effectiveTime)).alerts[0].status,'active')
})
test('cooling compares consecutive forecasts at one point, including month boundaries and sub-threshold decimals',async()=>{
  const clock=()=>Date.parse('2026-01-31T09:00+08:00')
  const row=(date,min,max)=>({forecastStartTime:date+'T00:00+08:00',daytime:{condition:{text:'晴'}},
    temperatureMin:{value:min},temperatureMax:{value:max}})
  const today=row('2026-01-31',-1,25)
  async function drop(tomorrow,date='2026-01-31'){
    const query=client(async mode=>mode==='daily'?{days:[tomorrow,today]}:null,()=>null,clock)
    return (await query({...day,date})).points[0].daily.drop
  }
  const next=row('2026-02-01',-4,17)
  assert.deepEqual(await drop(next),{date:'2026-02-01',kind:'最高温',degrees:8,from:25,to:17})
  assert.deepEqual(await drop(next,'2026-02-01'),await drop(next))
  assert.equal(await drop(row('2026-02-01',-8.99,17.01)),null)
  assert.equal(await drop(row('2026-02-02',-16,9)),null)
  assert.equal(await drop(row('2026-02-01',null,null)),null)
})
test('synthetic Ed25519 configuration signs and verifies a 15 minute JWT',()=>{
  const keys=crypto.generateKeyPairSync('ed25519')
  const pub=keys.publicKey.export({type:'spki',format:'pem'})
  const account={host:'sample.qweatherapi.com',sub:'sample-project',kid:'sample-credential',
    fingerprint:crypto.createHash('sha256').update(pub.trim()).digest('hex')}
  const files={
    'account.json':JSON.stringify(account),
    'ed25519-public.pem':pub,
    'ed25519-private.pem':keys.privateKey.export({type:'pkcs8',format:'pem'}),
  }
  const auth=()=>qauth(name=>files[name],()=>time)
  const {host,token}=auth()
  const [header,payload,signature]=token.split('.')
  const decode=value=>JSON.parse(Buffer.from(value,'base64url').toString())
  const seconds=time/1000
  assert.equal(host,account.host)
  assert.deepEqual(decode(header),{alg:'EdDSA',kid:account.kid})
  assert.deepEqual(decode(payload),{sub:account.sub,iat:seconds-30,exp:seconds+900})
  assert.ok(crypto.verify(null,Buffer.from(header+'.'+payload),keys.publicKey,Buffer.from(signature,'base64url')))
  files['account.json']=JSON.stringify({...account,fingerprint:'0'.repeat(64)})
  assert.throws(auth,/指纹/)
  files['account.json']=JSON.stringify({...account,host:'sample.qweatherapi.com.example.invalid'})
  assert.throws(auth,/Host/)
  files['account.json']=JSON.stringify(account)
  files['ed25519-private.pem']=crypto.generateKeyPairSync('ed25519').privateKey.export({type:'pkcs8',format:'pem'})
  assert.throws(auth,/公私钥/)
})
test('date range, parallel coalescing, reverse geocoding and partial failure',async()=>{
  let ms=time
  const calls=[]
  const query=client(async mode=>{
    calls.push(mode)
    if (mode==='alert') return warning
    throw Error('private')
  },async mode=>{
    calls.push(mode)
    if(mode==='area') return '410300'
    return {city:'测试',reporttime:'2026-01-01 09:50:00',casts:[
      {date:'2026-01-02',dayweather:'雷',daytemp:'1',nighttemp:'0'},
      {date:day.date,dayweather:'晴',daytemp:'1',nighttemp:'0'}]}
  },()=>ms)
  assert.equal((await query({...day,date:'2026-01-11'})).state,'later')
  assert.equal((await query({...day,date:'2025-12-31'})).state,'past')
  assert.equal(calls.length,0)
  const [r]=await Promise.all([query(day),query(day)])
  assert.equal(calls.length,8)
  assert.equal(r.points[0].amap.day,'晴')
  assert.ok(r.points[0].missing.includes('和风逐日'))
  assert.deepEqual(r.points[0].alerts,[])
  assert.ok(!JSON.stringify(r).includes('private'))
  ms+=301000
  await query(day)
  assert.equal(calls.filter(x=>x==='alert').length,2)
  assert.equal(calls.filter(x=>x==='all').length,1)
})
test('malformed provider fields and records leave the other sources and points usable',async()=>{
  const mixed=manifest({days:[{...day,weather_points:[
    {label:'第一点',center:[112,34],adcode:'410300'},
    {label:'第二点',center:[113,35],adcode:'410400'},
  ]}]}).days[0]
  const query=client((mode,point)=>{
    if (mode==='alert') return {...warning,alerts:[alert,null]}
    if (point.label==='第一点') return {days:{},hours:{},summary:{},validTime:[]}
    if (mode==='daily') return {days:[null,{forecastStartTime:123},{forecastStartTime:day.date},
      {forecastStartTime:day.date,daytime:{condition:{text:'晴'}},temperatureMin:{value:0},temperatureMax:{value:2}}]}
    if (mode==='hourly') return {hours:[null,{forecastTime:123},
      {forecastTime:day.date+'T12:00:00+08:00',condition:{text:'晴'}}]}
    return null
  },(mode,code)=>{
    if (code==='410400') return {casts:{},reporttime:123}
    if (mode==='all') return {city:'样例城市',reporttime:day.date+' 09:50:00',casts:[null,
      {date:day.date,dayweather:'晴',nightweather:'多云',daytemp:'2',nighttemp:'0'}]}
    return null
  },()=>time)
  const [first,second]=(await query(mixed)).points
  assert.equal(first.daily,null)
  assert.equal(first.amap.day,'晴')
  assert.equal(second.amap,null)
  assert.equal(second.daily.day,'晴')
  assert.equal(second.hourly.length,1)
  for (const point of [first,second]) {
    assert.equal(point.alerts.length,1)
    assert.equal(point.alertsIncomplete,true)
    assert.ok(point.missing.includes('官方预警不完整'))
  }
})
test('only allowed origin and exact manifest routes reach providers',async t=>{
  const origin='https://travel.example.org'
  let calls=0
  const api=server(data,origin,async d=>{calls++;return {day:d.day,weather_id:'ignored'}})
  await new Promise(resolve=>api.listen(0,'127.0.0.1',resolve))
  t.after(()=>api.close())
  const url='http://127.0.0.1:'+api.address().port+'/weather/1/'+day.date
  assert.equal((await fetch(url,{headers:{origin:'https://other.example.org'}})).status,403)
  assert.equal((await fetch(url+'?location=foo',{headers:{origin}})).status,404)
  assert.equal((await fetch(url,{method:'POST',headers:{origin}})).status,403)
  const res=await fetch(url,{headers:{origin}})
  assert.equal(res.headers.get('access-control-allow-origin'),origin)
  assert.deepEqual(await res.json(),{day:1,weather_id:day.weather_id})
  assert.equal(calls,1)
})
test('gzip decoding, no redirect or retry on auth failure or quota limits',async t=>{
  const https=require('node:https'), zlib=require('node:zlib')
  const {EventEmitter}=require('node:events')
  const {request}=require('../scripts/weather.cjs')
  const codes=[200,301,401,429]
  t.mock.method(https,'get',(_url,_options,respond)=>{
    const req=new EventEmitter()
    const statusCode=codes.shift()
    queueMicrotask(()=>{
      const res=Object.assign(new EventEmitter(),{statusCode,headers:{'content-encoding':'gzip'},resume(){}})
      respond(res)
      if (statusCode===200) {
        res.emit('data',zlib.gzipSync(Buffer.from('{"ok":true}')))
        res.emit('end')
      }
      req.emit('close')
    })
    return req
  })
  assert.deepEqual(await request('https://example.invalid/'),{ok:true})
  for (const n of [301,401,429]) await assert.rejects(request('https://example.invalid/'),new RegExp('HTTP '+n))
  assert.equal(https.get.mock.callCount(),4)
})

test('only the planning CLI receives fixed failure codes and cached reasons',async()=>{
  const {planningClient}=require('../scripts/weather.cjs')
  let calls=0
  const q=async mode=>{
    calls++
    if(mode==='alert')return {}
    throw Error(({daily:'HTTP 401',hourly:'HTTP 403',now:'HTTP 429',rain:'天气请求超时'})[mode])
  }
  const a=async()=>{throw Error('网络异常')}
  const plan=planningClient(q,a,()=>time)
  const result=(await plan(day)).points[0]
  assert.deepEqual(result.failures,{daily:'unauthorized',hourly:'forbidden',now:'rate_limited',
    rain:'timeout',alert:'bad_response',area:'network'})
  assert.deepEqual((await plan(day)).points[0].failures,result.failures)
  assert.equal(calls,5)
  assert.equal((await plan({...day,date:'2027-01-01'})).points.length,0)
  assert.equal(calls,5)
  const publicResult=(await client(q,a,()=>time)(day)).points[0]
  assert.ok(!('failures' in publicResult))
  const privateError=planningClient(async()=>{throw Error('PRIVATE-TEXT')},
    async()=>{throw Error('配置不可用')},()=>time)
  const point=(await privateError(day)).points[0]
  assert.equal(point.failures.daily,'upstream')
  assert.equal(point.failures.area,'configuration')
  assert.ok(!JSON.stringify(point).includes('PRIVATE-TEXT'))
})

test('amap aliases use the same precedence as planning and reject unsafe config',()=>{
  const {amapKey}=require('../scripts/weather.cjs')
  const file=()=>'MCP_AMAP_API_KEY=file2\nAMAP_MCP_KEY=file1\n'
  assert.equal(amapKey(file,{AMAP_MCP_KEY:'env1',MCP_AMAP_API_KEY:'env2'}),'env1')
  assert.equal(amapKey(file,{MCP_AMAP_API_KEY:'env2'}),'env2')
  assert.equal(amapKey(file,{}),'file1')
  assert.equal(amapKey(()=>'MCP_AMAP_API_KEY=file2',{}),'file2')
  assert.throws(()=>amapKey(()=>{throw Error('sensitive')},{AMAP_MCP_KEY:'test'}),/配置不可用/)
})
