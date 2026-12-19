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
      Object.defineProperty(navigator,'clipboard',{value:{writeText:s=>{window.copied=s}}})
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
      assert.equal(await entry.locator('.x-count').count(),0)
      assert.equal(await page.locator('[data-slot-id="d2-p1"] .poi-actions').count(),0)
      assert.equal(await page.locator('[data-slot-id="d2-p3"] .meal-leg').count(),1)
      await page.locator('[data-map-stop="1"]').click()
      assert.equal(await page.locator('[data-map-go]').getAttribute('href'),null)
      if(mobile)await entry.tap()
      else await entry.click()
      assert.deepEqual(await page.evaluate(()=>window.events),[[app,!mobile]])
      assert.equal(await page.locator('#note-reader[open] h2').textContent(),'公园散步 & 喝茶')
      await page.locator('[data-copy]').click()
      assert.equal(await page.evaluate(()=>window.copied),'公园散步 & 喝茶')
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
