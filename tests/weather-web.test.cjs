const {test}=require('node:test')
const assert=require('node:assert/strict')
const {resolve}=require('node:path')
const {execFileSync}=require('node:child_process')
const {existsSync}=require('node:fs')
const root=resolve(__dirname,'..')
const runtime=resolve(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node')
const {chromium}=require(require.resolve('playwright',{paths:[root,runtime]}))
test('hosted weather: browser-only credential, point selection, alerts, limits, stale dates and offline fallback',async t=>{
  const html=execFileSync('python3',['-B','-c',[
    'from pathlib import Path','import sys,json','sys.path.insert(0,"scripts")',
    'from build_guide import render','from publish_pages import check_pair',
    'trip=json.loads(Path("examples/chengdu-2026-09-18.json").read_text())',
    'trip["days"][0]["center"]=[104.07,30.65]',  // exercise two distinct forecast cells
    '_,web,flat=render(trip)','check_pair(web,flat)','assert "X-QW-Api-Key" not in flat','print(web)'
  ].join('\n')],{cwd:root,encoding:'utf8',maxBuffer:12000000})
  const chrome='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
  const browser=await chromium.launch(existsSync(chrome)?{executablePath:chrome}:{})
  t.after(()=>browser.close())
  const p=await browser.newPage({viewport:{width:360,height:850},reducedMotion:'reduce'})
  p.setDefaultTimeout(4500)
  const errors=[]
  p.on('pageerror',e=>errors.push(e.message))
  await p.clock.setFixedTime(new Date('2026-09-18T09:00:00+08:00'))
  const key='TEST_ONLY_NOT_A_CREDENTIAL', host='unit.test.qweatherapi.com'
  const url='https://guide.example.test/trip/', calls=[]
  let status=200, bodyError=0
  const stamp='2026-09-18T09:00:00+08:00',condition={text:'晴'}
  await p.route('**/*',r=>{
    const req=r.request(),u=new URL(req.url())
    if(req.isNavigationRequest()&&u.hostname==='guide.example.test')return r.fulfill({contentType:'text/html',body:html})
    if(u.hostname!==host)return r.abort()
    const h=req.headers()
    calls.push({valid:h['x-qw-api-key']===key&&!req.url().includes(key)&&!h.authorization,route:u.pathname})
    let json
    if(u.pathname.includes('/daily/'))json={days:[{forecastStartTime:stamp,daytime:{condition},temperatureMin:{value:16},temperatureMax:{value:25}}]}
    if(u.pathname.includes('/hourly/'))json={hours:[{forecastTime:'2026-09-18T11:00:00+08:00',condition,temperature:{value:22}}]}
    if(u.pathname.includes('/weatheralert/'))json={metadata:{attributions:['气象台']},alerts:[{headline:'大雾预警',senderName:'气象台',issuedTime:stamp,description:'注意能见度'}]}
    if(u.pathname.includes('/minutely/'))json={code:'200',summary:'短时无雨',updateTime:stamp}
    if(u.pathname.includes('/weather/v1/current/'))json={validTime:stamp,temperature:{value:21},condition}
    if(bodyError)json={code:String(bodyError)}
    return r.fulfill({status,json,headers:{'access-control-allow-origin':'*'}})
  })
  await p.goto(url)
  const wx=p.locator('.wx-web'),settings=wx.locator('.wx-settings'), open=()=>settings.locator('summary').click()
  const fill=async server=>{
    await wx.locator('[data-host]').fill(server)
    await wx.locator('[data-key]').fill(key)
    await wx.locator('[data-apply]').click()
  }
  await open()
  await fill(host+'.example.org')
  assert.equal(calls.length,0)
  await settings.locator('input[type=checkbox]').check()
  await fill(host)
  await wx.locator('.wx-alert').waitFor()
  assert.equal(calls.length,5)
  assert.ok(calls.every(v=>v.valid))
  assert.ok(!await p.content().then(s=>s.includes(key)))
  assert.equal(await p.evaluate(()=>JSON.stringify(localStorage).includes('TEST_ONLY')),false)
  for(const item of ['大雾预警','和风预报','和风实况','逐小时预报','短时无雨'])assert.ok((await wx.innerText()).includes(item),item)
  for(const width of [320,390,1280]){
    await p.setViewportSize({width,height:850})
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
    if(process.env.WEATHER_QA_DIR)await wx.screenshot({path:resolve(process.env.WEATHER_QA_DIR,width+'.png')})
  }
  await p.context().setOffline(true)
  await wx.locator('select').selectOption('1')
  await wx.getByText(/离线中/).waitFor()
  assert.equal(calls.length,5)
  await p.context().setOffline(false)
  await wx.locator('.wx-alert').waitFor()
  assert.equal(calls.length,10)
  await wx.locator('select').selectOption('0')
  await wx.locator('.wx-alert').waitFor()
  assert.equal(calls.length,10)
  // AMap is an independent comparison source; exercise both its failure and success paths.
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
  await wx.locator('.wx-top button').click()
  await wx.getByText('高德区县对照').waitFor()
  assert.ok((await wx.innerText()).includes('点位与区县天气有差异'))
  status=429
  await wx.locator('.wx-top button').click()
  await wx.getByText(/和风请求受限/).waitFor()
  assert.match(await wx.innerText(),/高德实况 锦江区/)
  const limited=calls.length
  await p.context().setOffline(true)
  await wx.locator('select').selectOption('1')
  await wx.getByText(/离线中/).waitFor()
  await p.context().setOffline(false)
  await wx.getByText(/和风请求受限/).waitFor()
  assert.equal(calls.length,limited)
  status=200; bodyError=403
  await wx.locator('.wx-top button').click()
  await wx.getByText(/请核对和风凭据/).waitFor()
  const rejected=calls.length
  await wx.locator('select').selectOption('0')
  await wx.getByText(/和风自动查询已暂停/).waitFor()
  assert.equal(calls.length,rejected)
  bodyError=0
  await wx.locator('.wx-top button').click()
  await wx.locator('.wx-alert').waitFor()
  const count=calls.length
  assert.ok(count>rejected)
  await open()
  await wx.locator('[data-clear]').click()
  assert.equal(await p.evaluate(()=>sessionStorage.getItem('travel-weather:web:v1')),null)
  assert.equal(await wx.locator('.wx-body').innerText(),'')
  await p.clock.setFixedTime(new Date('2026-08-01T09:00:00+08:00'))
  await p.reload()
  await wx.getByText(/今日参考/).waitFor()
  await p.goto(url.replace('https:','http:'))
  assert.equal(await wx.count(),0)
  assert.equal(calls.length,count)
  assert.deepEqual(errors,[])
})
