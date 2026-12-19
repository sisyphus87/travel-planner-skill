const {test,before,after}=require('node:test')
const assert=require('node:assert/strict')
const {resolve}=require('node:path')
const {execFileSync}=require('node:child_process')
const {existsSync}=require('node:fs')
const root=resolve(__dirname,'..')
const runtime=resolve(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node')
const {chromium}=require(require.resolve('playwright',{paths:[root,runtime]}))
const site='https://guide.example.test/routes/',url=site+'trip/'
const key='TEST_ONLY_NOT_A_CREDENTIAL',host='unit.test.qweatherapi.com'
const stamp='2026-09-18T09:00:00+08:00'
const warning={headline:'大雾黄色预警',senderName:'气象台',issuedTime:stamp,description:'注意能见度',instruction:'谨慎驾驶'}
let browser,html,proxy
function render(endpoint=false){
  return execFileSync('python3',['-B','-c',[
    'from pathlib import Path','import sys,json','sys.path.insert(0,"scripts")',
    'from build_guide import render','from publish_pages import check_pair',
    'trip=json.loads(Path("examples/chengdu-2026-09-18.json").read_text())',
    'trip["days"][0]["center"]=[104.07,30.65]',
    endpoint?'trip["weather_endpoint"]="https://wx.example.test/weather"':'',
    '_,web,flat=render(trip)','check_pair(web,flat)',
    'assert "X-QW-Api-Key" not in flat and "weather-site.json" not in flat','print(web)'
  ].join('\n')],{cwd:root,encoding:'utf8',maxBuffer:12000000})
}
before(async()=>{
  const chrome='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
  browser=await chromium.launch(existsSync(chrome)?{executablePath:chrome}:{})
  html=render().replace('<!-- WEATHER_SITE -->','<meta name="travel-weather-site" content="'+site+'">')
  proxy=render(true)
})
after(()=>browser?.close())
const daily=(date,low,high,day='晴',wind=2)=>({forecastStartTime:date+'T00:00+08:00',
  daytime:{condition:{text:day},wind:{scale:wind}},temperatureMin:{value:low},temperatureMax:{value:high}})
async function fixture(t,init={}){
  const p=await browser.newPage({viewport:{width:390,height:844},reducedMotion:'reduce'})
  p.setDefaultTimeout(12000)
  const errors=[]
  p.on('pageerror',e=>errors.push(e.message))
  t.after(async()=>{await p.close();assert.deepEqual(errors,[])})
  const f={calls:[],settings:0,config:{site,host,key},page:html,status:200,
    stamp,alerts:[],current:'晴',rain:'短时无雨',hours:[{forecastTime:'2026-09-18T11:00:00+08:00',
      condition:{text:'多云'},temperature:{value:22}}],
    days:[daily('2026-09-18',16,25),daily('2026-09-19',17,24),daily('2026-09-20',16,24)],...init}
  // Preserve the real Navigation Timing entry so the test can distinguish page reloads.
  await p.addInitScript(ms=>{window.testNow=ms;Date.now=()=>window.testNow},Date.parse(f.stamp))
  await p.route('**/*',async r=>{
    const req=r.request(), u=new URL(req.url()), h=req.headers()
    if(req.isNavigationRequest()&&u.hostname==='guide.example.test')return r.fulfill({contentType:'text/html',body:f.page})
    if(u.href===site+'weather-site.json'){
      f.settings++
      return r.fulfill({json:f.config})
    }
    const respond=json=>r.fulfill({status:f.status,json,headers:{'access-control-allow-origin':'*'}})
    if(u.hostname==='wx.example.test')return respond(f.service)
    if(u.hostname!==host)return r.abort()
    f.calls.push({valid:h['x-qw-api-key']===key&&!req.url().includes(key)&&!h.authorization,route:u.pathname})
    if(f.gate && u.pathname.includes(f.gate.point)){f.gate.started();await f.gate.promise}
    let json
    if(u.pathname.includes('/daily/'))json={days:f.days}
    if(u.pathname.includes('/hourly/'))json={hours:f.hours}
    if(u.pathname.includes('/weatheralert/'))json={metadata:{attributions:['气象台'],zeroResult:true},alerts:f.alerts}
    if(u.pathname.includes('/minutely/'))json={code:'200',summary:f.rain,updateTime:f.stamp}
    if(u.pathname.includes('/weather/v1/current/'))json={validTime:f.stamp,temperature:{value:f.temp??21},wind:{scale:f.wind??2},condition:{text:f.current}}
    return respond(f.error?{code:String(f.error)}:json)
  })
  const wx=p.locator('#wx-live'), refresh=wx.locator('.wx-refresh')
  const ready=async()=>wx.locator('.wx-refresh:not(:disabled)').waitFor({state:'attached'})
  const update=async()=>{await refresh.click();await ready()}
  const dialog=wx.locator('dialog[open]')
  const day=async n=>{await p.locator('.tab[data-day="'+n+'"]').click();await ready()}
  const request=f.gate?new Promise(resolve=>{f.gate.started=resolve}):null
  await p.goto(f.url||url)
  if(request)await request
  if(!f.skip)await ready()
  return {p,wx,f,ready,refresh,update,dialog,day}
}
test('fresh Pages session needs no form or storage, compact on mobile, details and point cache',async t=>{
  const {p,wx,f,ready}=await fixture(t)
  assert.equal(f.settings,1)
  assert.equal(f.calls.length,5)
  assert.ok(f.calls.every(v=>v.valid))
  assert.equal(await wx.locator('input,.wx-settings').count(),0)
  assert.ok(!(await p.content()).includes(key))
  assert.equal(await p.evaluate(()=>[localStorage,sessionStorage].some(s=>JSON.stringify(s).includes('TEST_ONLY'))),false)
  assert.match(await wx.innerText(),/09\/18 预报/)
  assert.doesNotMatch(await wx.innerText(),/21℃|实况|和风|预警|数据来源/)
  assert.match(await wx.innerText(),/16～25℃/)
  assert.doesNotMatch(await wx.innerText(),/天气设置|API|部分缺失|预警查询/)
  assert.equal(await wx.locator('.wx-by,.wx-attribution,a').count(),0)
  for(const width of [320,390,1280]){
    await p.setViewportSize({width,height:850})
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
    assert.ok((await wx.boundingBox()).height<112)
    if(process.env.WEATHER_QA_DIR)await wx.screenshot({path:resolve(process.env.WEATHER_QA_DIR,width+'.png')})
  }
  await wx.locator('.wx-open').click()
  assert.match(await wx.innerText(),/实况.*晴 21℃/)
  assert.match(await wx.innerText(),/逐小时预报/)
  assert.doesNotMatch(await wx.innerText(),/短时无雨|中央气象台|数据来源|未核实|预警|和风|更新于/)
  assert.equal((await wx.innerText()).split('16～25℃').length,2)
  await p.context().setOffline(true)
  await wx.getByText(/离线中/).waitFor()
  await wx.locator('select').selectOption('1')
  assert.equal(f.calls.length,5)
  await p.context().setOffline(false)
  await wx.getByText(/实况/).waitFor()
  assert.equal(f.calls.length,10)
  await wx.locator('select').selectOption('0')
  await ready()
  assert.equal(f.calls.length,10)
})
test('alerts and comparable temperatures pop on refresh, cancel/expired/negated conditions do not',async t=>{
  const {p,f,wx,dialog,update,day}=await fixture(t,{alerts:[warning]})
  await dialog.waitFor()
  assert.match(await dialog.innerText(),/大雾黄色预警/)
  await dialog.getByText('知道了').click()
  await wx.locator('.wx-open').click()
  assert.equal(await wx.locator('.wx-alert').count(),0)
  assert.doesNotMatch(await wx.innerText(),/谨慎驾驶|气象台/)
  await day(2)
  assert.equal(await dialog.count(),0)
  await day(1)
  assert.equal(await dialog.count(),0)
  assert.ok(await wx.locator('.wx-risk').isVisible())
  await update()
  await dialog.waitFor()
  await p.keyboard.press('Escape')
  f.alerts=[{...warning,messageType:{code:'cancel'}},{...warning,expireTime:'2026-09-18T08:55+08:00'},
    {...warning,headline:'气象台解除大雾黄色预警'}]
  f.rain='短时无雨，30分钟后有大雨'
  await update()
  assert.match(await dialog.innerText(),/大雨/)
  await dialog.getByText('知道了').click()
  await wx.locator('.wx-open').click()
  assert.match(await wx.innerText(),/30分钟后有大雨/)
  f.rain='暂无大雨，未见冰雹'
  f.days=[daily('2026-09-18',5,25),daily('2026-09-19',0,17.1)]
  await update()
  assert.equal(await dialog.count(),0)
  f.days[1]=daily('2026-09-19',-4,17)
  f.hours[0].condition.text='暴雨'
  await update()
  assert.match(await dialog.innerText(),/明天最低温下降 9℃/)
  assert.match(await dialog.innerText(),/暴雨/)
  await dialog.getByText('知道了').click()
  await day(2)
  // The previously viewed second stop has its own cached forecast. Refresh it independently.
  assert.equal(await dialog.count(),0)
  await update()
  assert.match(await dialog.innerText(),/当天最低温下降 9℃/)
  await p.keyboard.press('Escape')
  f.days[1]=daily('2026-09-19',14,24,'多云','6-7')
  await update()
  assert.match(await dialog.innerText(),/风力达 7 级/)
})
test('far dates make no initial calls, expansion isolates current conditions even after a refresh',async t=>{
  const today='2026-08-01', then=today+'T09:00:00+08:00'
  const {p,f,wx,dialog,update,ready}=await fixture(t,{stamp:then,days:[daily(today,8,20)],
    current:'暴雨',temp:37,wind:8,alerts:[{...warning,issuedTime:then}]})
  assert.match(await wx.innerText(),/09\/18\s*尚未进入预报期/)
  assert.equal(f.settings+f.calls.length,0)
  assert.equal(await dialog.count(),0)
  await wx.locator('.wx-open').click()
  await ready()
  assert.equal(f.calls.length,1)
  assert.match(f.calls[0].route,/weather\/v1\/current/)
  assert.match(await wx.innerText(),/实况 · 08-01 09:00.*暴雨 37℃/)
  assert.doesNotMatch(await wx.locator('.wx-row').innerText(),/暴雨|37℃|今日|实况/)
  await update()
  assert.equal(await dialog.count(),0)
  assert.ok(!await wx.locator('.wx-risk').isVisible())
  assert.equal(f.calls.length,2)
  await wx.locator('.wx-open').click()
  assert.ok(!await wx.locator('.wx-refresh').isVisible())
  await p.reload()
  await ready()
  assert.equal(f.calls.length,2)
  assert.match(await wx.innerText(),/尚未进入预报期/)
  await p.evaluate(()=>{window.testNow=Date.parse('2026-09-21T09:00:00+08:00');document.dispatchEvent(new Event('visibilitychange'))})
  await wx.getByText('行程已结束').waitFor()
  assert.equal(f.calls.length,2)
})
test('China midnight moves the tenth-day boundary and no current value fills a missing day',async t=>{
  const {p,wx,f,ready}=await fixture(t,{stamp:'2026-09-08T23:59:59+08:00'})
  assert.match(await wx.innerText(),/尚未进入预报期/)
  await p.evaluate(()=>{window.testNow=Date.parse('2026-09-09T00:00:00+08:00');document.dispatchEvent(new Event('visibilitychange'))})
  await ready()
  assert.match(await wx.innerText(),/16～25℃/)
  assert.equal(f.calls.length,1)
  f.days=[]
  f.stamp=stamp
  await p.evaluate(()=>{window.testNow=Date.parse('2026-09-18T09:00:00+08:00');document.dispatchEvent(new Event('visibilitychange'))})
  await ready()
  assert.match(await wx.innerText(),/暂无当日预报/)
  assert.doesNotMatch(await wx.innerText(),/16～25℃|实况|21℃/)
  await wx.locator('.wx-open').click()
  assert.match(await wx.innerText(),/实况.*21℃/)
})
test('five overlapping warnings give two summaries, no visible attribution boilerplate, no false all-clear',async t=>{
  const alerts=['道路结冰黄色','道路结冰黄色','道路结冰黄色','暴雪蓝色','暴雪蓝色'].map((type,i)=>{
    const senderName=['南京市江宁区','南京市','江苏省'][i%3]+'气象台'
    return {...warning,senderName,headline:senderName+'发布'+type+'预警'}
  })
  const {wx,p,f,dialog,update}=await fixture(t,{alerts})
  assert.deepEqual(await dialog.locator('strong').allTextContents(),['道路结冰黄色预警','暴雪蓝色预警'])
  await dialog.getByText('知道了').click()
  assert.equal(await wx.locator('.wx-risk').innerText(),'道路结冰黄色预警、暴雪蓝色预警 ›')
  await wx.locator('.wx-open').click()
  assert.doesNotMatch(await wx.innerText(),/发布|气象台|核实|数据来源|等 5 项/)
  assert.match(await p.locator('#weather-credit').textContent(),/气象台/)
  f.alerts=[]
  await update()
  assert.doesNotMatch(await wx.innerText(),/预警|安全|气象台/)
  assert.equal(await dialog.count(),0)
})
test('expanding tomorrow never promotes today’s heavy rain, heat or wind to the trip forecast',async t=>{
  const {f,wx,dialog,day,ready}=await fixture(t)
  f.temp=37; f.current='暴雨'; f.wind='7-8'
  await day(2)
  await wx.locator('.wx-open').click()
  await ready()
  assert.match(await wx.innerText(),/实况.*暴雨 37℃/)
  assert.match(await wx.locator('.wx-row').innerText(),/17～24℃/)
  assert.doesNotMatch(await wx.locator('.wx-row').innerText(),/37℃|暴雨|大风/)
  assert.equal(await dialog.count(),0)
})
test('untrusted host, mirrored site, HTTP and offline sessions never forward a site credential',async t=>{
  const {f,p,wx,update}=await fixture(t,{config:{site,host:host+'.example.org',key}})
  assert.match(await wx.innerText(),/暂不可用/)
  f.config={site:'https://other.example.test/',host,key}
  await update()
  assert.equal(f.settings,2)
  f.config={site,host,key}
  await p.goto(url.replace('/routes/','/other/'))
  await wx.locator('.wx-reading').filter({hasText:/查看气象台/}).waitFor()
  assert.equal(f.settings,2)
  await p.goto(url.replace('https:','http:'))
  assert.equal(await wx.count(),0)
  assert.equal(f.calls.length,0)
})
test('rate limits pause automatic requests, allow manual retry and independent AMap fallback',async t=>{
  const {f,p,wx,ready,update}=await fixture(t)
  await wx.locator('.wx-open').click()
  await p.evaluate(()=>{
    window.AMap={
      plugin(_,ready){ready()},
      Geocoder:class {getAddress(_,done){done('complete',{regeocode:{addressComponent:{adcode:'510104'}}})}},
      Weather:class {
        getForecast(id,done){done(null,{adcode:id,reportTime:'2026-09-18 08:45:00',city:'锦江区',
          forecasts:[{date:'2026-09-18',dayWeather:'多云',nightWeather:'晴',dayTemp:'24',nightTemp:'15'}]})}
        getLive(id,done){done(null,{adcode:id,reportTime:'2026-09-18 08:45:00',city:'锦江区',weather:'晴',temperature:'20'})}
      }
    }
  })
  await update()
  assert.doesNotMatch(await wx.innerText(),/区县对照|点位与区县天气有差异|高德实况/)
  f.status=429
  await update()
  assert.match(await wx.innerText(),/锦江区.*预报/)
  assert.match(await wx.innerText(),/多云转晴/)
  assert.match(await wx.innerText(),/实况.*晴 20℃/)
  const count=f.calls.length
  await p.context().setOffline(true)
  await wx.getByText(/离线中/).waitFor()
  await wx.locator('select').selectOption('1')
  await p.context().setOffline(false)
  await wx.getByText(/多云转晴/).waitFor()
  assert.equal(f.calls.length,count)
  f.status=200;f.error=403
  await update()
  assert.match(await wx.innerText(),/多云转晴/)
  const denied=f.calls.length
  await wx.locator('select').selectOption('0')
  await ready()
  assert.equal(f.calls.length,denied)
  f.error=0
  await update()
  assert.match(await wx.innerText(),/实况.*晴 21℃/)
  assert.ok(f.calls.length>denied)
})
test('a delayed old stop cannot alert or replace the newly selected day',async t=>{
  let release
  const gate={point:'30.65/104.07',promise:new Promise(resolve=>{release=resolve})}
  const {p,f,wx,dialog,day}=await fixture(t,{gate,skip:true,alerts:[warning]})
  assert.ok(f.calls.some(c=>c.route.includes(gate.point)))
  await day(2)
  release()
  await p.waitForLoadState('networkidle')
  assert.match(await wx.innerText(),/宽窄巷子/)
  assert.equal(await dialog.count(),0)
  assert.ok(!await wx.locator('.wx-risk').isVisible())
})
test('private proxy preserves manifest matching, data freshness and alert behavior',async t=>{
  const trip=JSON.parse(proxy.split('window.tripData = ')[1].split(';\n')[0])
  const service={day:1,date:'2026-09-18',weather_id:trip.days[0].weather_id,
    today:'2026-09-18',state:'available',checkedAt:stamp,
    points:[{label:'甲地',daily:{day:'晴',min:16,max:25,at:stamp},alerts:[],alertAt:stamp},
      {label:'乙地',alerts:[warning],alertAt:stamp}]}
  const {f,wx,dialog,update,p}=await fixture(t,{page:proxy,service})
  assert.match(await dialog.innerText(),/乙地 · 大雾黄色预警/)
  await p.keyboard.press('Escape')
  f.service.weather_id='invalid'
  await update()
  assert.match(await wx.innerText(),/天气暂不可用/)
  f.service.weather_id=trip.days[0].weather_id
  f.service.checkedAt='2026-09-18T08:30:00+08:00'
  await update()
  assert.match(await wx.innerText(),/天气暂不可用/)
  assert.equal(f.settings+f.calls.length,0)
  assert.equal(await dialog.count(),0)
})
