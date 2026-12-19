// No app or network access. Observe the link before a mobile browser hands it off.
const {test}=require('node:test')
const assert=require('node:assert/strict')
const {execFileSync}=require('node:child_process')
const {existsSync}=require('node:fs')
const {resolve}=require('node:path')
const root=resolve(__dirname,'..')
const runtime=resolve(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node')
const {chromium}=require(require.resolve('playwright',{paths:[root,runtime]}))

const fixture=`
from pathlib import Path
import sys,json
sys.path.insert(0,"scripts")
from build_guide import render
from publish_pages import reading_codes
trip=json.loads(Path('examples/chengdu-2026-09-18.json').read_text())
trip['comparison_url']='../20260918-compare/index.html'
d=trip['days'][1]
d['references']=[dict(title='旧稿公告',url='https://example.org/old-notice')]
d['pois'][2].update(visit_tip='在湖边休息。',reading=dict(note_id='abc123abc123abc123abc123',
  label='看湖选座', title='公园散步 & 喝茶',date='2026-05-12',reason='留意临水的座位。'))
d['pois'][0]['site_only']=True
d['meals']['lunch']['main']['anchor_idx']=3
d['transports'][0]['on_site']=True
_,page,flat=render(trip)
print(reading_codes(page,trip,'https://guide.example.test/river/'))
`

test('reviewed reading on mobile, desktop and script-free pages',async t=>{
  const html=execFileSync('python3',['-B','-c',fixture],{cwd:root,encoding:'utf8',maxBuffer:2_000_000})
  const chrome=process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
  const browser=await chromium.launch(existsSync(chrome)?{executablePath:chrome}:{})
  t.after(()=>browser.close())
  const url='https://guide.example.test/river/'
  const app='xhsdiscover://item/abc123abc123abc123abc123'
  for(const device of ['Android','iPhone','desktop','noscript']){
    const mobile=['Android','iPhone'].includes(device)
    const page=await browser.newPage({userAgent:device,viewport:{width:mobile?320:1080,height:840},
      hasTouch:mobile,javaScriptEnabled:device!=='noscript',reducedMotion:'reduce'})
    page.setDefaultTimeout(4500)
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.route('**/*',route=>route.request().isNavigationRequest()?
      route.fulfill({contentType:'text/html',body:html}):route.abort())
    await page.addInitScript(()=>{
      window.events=[]
      document.addEventListener('click',e=>{
        const a=e.target.closest('a[href^="xhsdiscover:"]')
        if(a){window.events.push([a.getAttribute('href'),e.defaultPrevented]);e.preventDefault()}
      })
    })
    const start=Date.now()
    await page.goto(url+'#day-2',{timeout:15000}).catch(e=>{
      throw Error(device+' 选读页面导航失败，耗时 '+(Date.now()-start)+' ms',{cause:e})
    })
    assert.equal(await page.locator('.day-references,template[id^="sources-"],a[href="https://example.org/old-notice"]').count(),0)
    if(device==='noscript'){
      assert.equal(await page.locator('.card.day:visible').count(),3)
      assert.match(await page.locator('#day-2 .book-tip').textContent(),/公园散步 & 喝茶/)
      assert.equal(await page.locator('.comparison-back:visible').getAttribute('href'),'../20260918-compare/index.html')
    }else{
      assert.deepEqual(await page.locator('.day-switch a').evaluateAll(links=>links.map(a=>a.hash)),['#day-1','#day-3'])
      const entry=page.locator('#day-panel [data-reading]')
      assert.equal(await entry.count(),1)
      assert.equal(await entry.getAttribute('target'),'_blank')
      assert.equal(await page.locator('.comparison-back:visible').getAttribute('target'),'_blank')
      assert.equal(await page.locator('.day-switch [rel=next]').getAttribute('target'),null)
      assert.equal(await entry.locator('.x-count').count(),0)
      assert.equal(await page.locator('[data-slot-id="d2-p1"] .poi-actions').count(),0)
      assert.equal(await page.locator('[data-slot-id="d2-p3"] .meal-leg').count(),1)
      const point=page.locator('#day-panel .poi-actions a:not([data-reading])').first()
      const marker=device==='iPhone'?'iosamap://viewMap':device==='Android'?'androidamap://viewMap':'https://uri.amap.com/marker'
      assert.ok((await point.getAttribute('href')).startsWith(marker+'?'))
      assert.equal(await point.getAttribute('target'),mobile?null:'_blank')
      await page.locator('[data-map-stop="2"]').click()
      assert.ok((await page.locator('[data-map-go]').getAttribute('href')).startsWith(marker+'?'))
      if(mobile){
        const uri=device==='iPhone'?'iosamap://path':'amapuri://route/plan/'
        const links=await page.evaluate(async()=>{
          const routes=['car','bus','walk','ride'].map(mode=>{
            const a=document.createElement('a')
            a.target='_blank'
            a.href='https://uri.amap.com/navigation?from=100.15,26.71,入口&to=100.30,26.82,湖畔%2C北门%26A&mode='+mode
            document.body.append(a)
            return a
          })
          await Promise.resolve()
          return routes.map(a=>[a.getAttribute('href'),a.target])
        })
        for(const [i,[href,target]] of links.entries()){
          assert.ok(href.startsWith(uri+'?'))
          assert.equal(target,'')
          const params=new URL(href).searchParams
          assert.deepEqual(['slon','slat','dlon','dlat','dname','dev','t'].map(k=>params.get(k)),
            ['100.15','26.71','100.30','26.82','湖畔,北门&A','0',String(i)])
        }
      }
      await page.locator('[data-map-stop="1"]').click()
      assert.equal(await page.locator('[data-map-go]').getAttribute('href'),null)
      if(mobile)await entry.tap()
      else await entry.click()
      assert.deepEqual(await page.evaluate(()=>window.events),[[app,!mobile]])
      assert.equal(await page.locator('#note-reader[open] h2').textContent(),'公园散步 & 喝茶')
      assert.equal(await page.locator('#note-reader [data-copy],#note-reader [role=status]').count(),0)
      assert.doesNotMatch(await page.locator('#note-reader').innerText(),/复制/)
      await page.locator('[data-dismiss]').click()
      await page.locator('.day-switch [rel=next]').click()
      await page.locator('.tab.active[data-day="3"]').waitFor()
      await page.goto(url+'?note=3#day-2')
      assert.equal(await page.locator('#note-reader[open] [data-app]').getAttribute('href'),app)
      assert.deepEqual(await page.evaluate(()=>window.events),[])
      assert.equal(page.url(),url+'#day-2')
      if(html.includes('id="qr-d2-p3"'))assert.equal(await page.locator('.note-code svg').isVisible(),!mobile)
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
    }
    assert.deepEqual(errors,[])
    await page.close()
  }
})

test('city food is independent of the day, with or without a station reading',async t=>{
  const sample=fixture.slice(0,fixture.indexOf("d=trip["))+`
trip['food_guide'] += [dict(city='海城',dish='椰子',category='鲜果',intro='椰水清甜',tip='喝完刮嫩肉')]
trip['food_readings']=[dict(city='海城',reading=dict(note_id='1234567890abcdef12345678',
  label='早市挑鲜果',title='海城 & 早市',date='2026-05-12',reason='比较两种椰子的口感。'))]
trip['days'][0]['meals']['dinner']['main']['city']='海城'
print(render(trip)[1])
`
  const html=execFileSync('python3',['-B','-c',sample],{cwd:root,encoding:'utf8',maxBuffer:2_000_000})
  const chrome=process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
  const browser=await chromium.launch(existsSync(chrome)?{executablePath:chrome}:{})
  t.after(()=>browser.close())
  for(const device of ['desktop','iPhone','noscript']){
    const page=await browser.newPage({userAgent:device,viewport:{width:device==='desktop'?1100:320,height:810},
      offline:true,javaScriptEnabled:device!=='noscript',reducedMotion:'reduce'})
    page.setDefaultTimeout(5000)
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.setContent(html)
    if(device==='noscript'){
      assert.match(await page.locator('.fd-offline:visible').textContent(),/海城 & 早市/)
      assert.equal(await page.locator('.fd-offline a').count(),0)
      await page.close()
      continue
    }
    await page.evaluate(()=>document.addEventListener('click',e=>{
      const a=e.target.closest('a[data-food-note]')
      if(a){window.jump=[a.getAttribute('href'),e.defaultPrevented];e.preventDefault()}
    }))
    await page.locator('#food-trigger').click()
    await page.locator('#fd-kind').selectOption('正餐')
    const pot=page.locator('.fd-row:visible').filter({hasText:'川味火锅'})
    assert.equal(await pot.count(),1)
    assert.equal(await pot.locator('.fd-store').count(),2)
    assert.equal(await page.locator('[data-food-note]:visible').count(),0)
    await page.locator('#fd-city').selectOption('海城')
    assert.equal(await page.locator('#fd-kind').isVisible(),false)
    assert.equal(await page.locator('#fd-count').textContent(),'1 种风味')
    assert.equal(await page.locator('.fd-row:visible a').count(),0)
    assert.match(await page.locator('.fd-row:visible').textContent(),/喝完刮嫩肉/)
    assert.equal(await page.locator('[data-food-note]').getAttribute('target'),'_blank')
    await page.locator('[data-food-note]').click()
    assert.deepEqual(await page.evaluate(()=>window.jump),['xhsdiscover://item/1234567890abcdef12345678',device==='desktop'])
    assert.equal(await page.locator('#note-reader[open] h2').textContent(),'海城 & 早市')
    assert.equal(await page.locator('#note-reader .note-actions > *').count(),1)
    assert.equal(await page.locator('.note-scan').isVisible(),false)
    await page.locator('[data-dismiss]').click()
    await page.locator('#fd-city').selectOption('成都')
    await page.locator('#fd-close').click()
    const btn=page.locator('.meal-leg[data-city="海城"] .fd-switch').first()
    await btn.click()
    assert.equal(await page.locator('#fd-city').inputValue(),'海城')
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
    await page.locator('#fd-close').click()
    assert.ok(await btn.evaluate(el=>el===document.activeElement))
    assert.deepEqual(errors,[])
    await page.close()
  }
})
