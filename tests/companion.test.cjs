// Real browser, two same-origin tabs. Every request is fulfilled from checked-in anonymous data.
const {test} = require('node:test')
const assert = require('node:assert/strict')
const {execFileSync} = require('node:child_process')
const {existsSync,readFileSync} = require('node:fs')
const {resolve} = require('node:path')
const root=resolve(__dirname,'..')
const runtime=resolve(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node')
const {chromium}=require(require.resolve('playwright',{paths:[root,runtime]}))
const site='https://guide.example.test/trip/'
const data=JSON.parse(execFileSync('python3',['-c',`import json, sys
from pathlib import Path
sys.path.insert(0,"scripts")
from build_guide import render
from trip_bundle import render_preparation
trip, prep = [json.loads(Path("examples/paired",name).read_text()) for name in ("trip.json","trip.prep.json")]
_, road, _ = render(trip,prep=prep,markdown=False)
print(json.dumps({"":road, "prepare.html":render_preparation(trip,prep)[0]}))
`],{cwd:root,encoding:'utf8',maxBuffer:5*1024*1024}))

async function setup(t){
  const chrome='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||(existsSync(chrome)?chrome:undefined)})
  t.after(()=>browser.close())
  const errors=[],dialogs=[]
  async function device(){
    const context=await browser.newContext({viewport:{width:360,height:820},offline:true})
    await context.route('**/*',route=>{
      const href=route.request().url().split(/[?#]/)[0], name=href.slice(site.length)
      return href.startsWith(site)&&Object.hasOwn(data,name)?route.fulfill({body:data[name], contentType:'text/html; charset=utf-8'}):route.abort()
    })
    context.on('page',p=>{
      p.setDefaultTimeout(9000)
      p.on('pageerror',err=>errors.push(err.name))
      p.on('dialog',d=>{dialogs.push(d.message());d.accept()})
    })
    return context
  }
  const c=await device(),r=await c.newPage(),p=await c.newPage()
  await r.goto(site+'#day-2')
  await p.goto(site+'prepare.html')
  return {device,r,p,errors,dialogs}
}
async function download(p,selector){
  const [file]=await Promise.all([p.waitForEvent('download'),p.locator(selector).click()])
  return readFileSync(await file.path(),'utf8')
}
const choose=(p,tab)=>p.locator('.rail [data-tab="'+tab+'"]').click()
const upload=(p,content)=>p.locator('[data-restore]').setInputFiles({
  name:'backup.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(content))
})

test('paired branches, conditions, local feedback, packing, calendar and automatic tasks',async t=>{
  const {r,p,errors}=await setup(t)
  assert.match(await p.locator('#stats').innerText(),/¥780/)
  await choose(p,'住宿')
  await p.locator('[data-opt=flat]').click()
  assert.match(await p.locator('#stats').innerText(),/¥750–¥760/)
  await p.locator('[data-other=room]').click()
  await p.locator('[data-note=room]').fill('另选双卧室')
  await p.locator('[data-status=room]').selectOption('booked')
  assert.match(await p.locator('#stats').innerText(),/¥360/)
  assert.match(await p.locator('#cost-note').innerText(),/另订安排未计入/)
  await choose(p,'预约')
  await p.locator('[data-opt=morning]').click()
  await p.locator('[data-status=entry]').selectOption('booked')
  await r.waitForFunction(()=>document.querySelector('[data-booking=entry]').checked)
  await r.locator('#variant-picker [data-variant=B]').click()
  await p.locator('#conflicts .notice').waitFor()
  await choose(p,'日历')
  assert.equal(await p.locator('#event-hall').count(),0)
  await p.locator('#all-routes').check()
  assert(await p.locator('#event-hall input').isDisabled())
  const ics=await download(p,'[data-action=calendar]')
  assert.match(ics,/DTSTART:20270320T020000Z/)
  assert.match(ics,/DTSTART:20270403T010000Z/)
  assert(!ics.includes('展馆预约'))
  assert(ics.split('\r\n').every(s=>Buffer.byteLength(s)<=75))
  await choose(p,'行李')
  await p.locator('[data-pack]').check()
  await choose(p,'反馈')
  await p.locator('#feedback').fill('<script>alert("x")</script>')
  const handoff=JSON.parse(await download(p,'[data-action=handoff]'))
  assert.equal(handoff.records.find(g=>g.id==='room').selected_title,'另有安排')
  assert.equal(handoff.records.find(g=>g.id==='room').note,'另选双卧室')
  assert.equal(handoff.records.find(g=>g.id==='entry').active,false)
  assert.equal(handoff.records.find(g=>g.id==='entry').status,'booked')
  assert(!('ledger' in handoff || 'packed' in handoff))
  const snapshot=await download(p,'[data-action=snapshot]')
  assert.match(snapshot,/&lt;script&gt;/)
  assert.match(snapshot,/✓ 防风外套/)
  assert.doesNotMatch(snapshot,/<(?:script|form|iframe|input|button)\b/)
  await choose(p,'玩法')
  await p.locator('[data-opt=A]').click()
  await r.locator('#variant-picker [data-variant=A][aria-pressed=true]').waitFor()
  assert.doesNotMatch(await download(p,'[data-action=snapshot]'),/徒步装备/)
  assert.deepEqual(errors,[])
})

test('ledger cents, refund, edit, undo, safe CSV, device transfer and changed revisions',async t=>{
  const {r,p,device,errors,dialogs}=await setup(t)
  await r.locator('#book-open').click()
  const pay=async(title,amount,kind='pay')=>{
    await r.locator('[name=amount]').fill(amount)
    await r.locator('[name=title]').fill(title)
    await r.locator('[name=kind]').selectOption(kind)
    await r.locator('#ledger-save').click()
  }
  const total=()=>r.locator('#book-total').textContent()
  await pay('=1+2','10.65')
  await pay('退订金','0.54','refund')
  assert.equal(await total(),'¥10.11')
  await r.locator('[data-edit]').first().click()
  await r.locator('[name=amount]').fill('0.65')
  await r.locator('#ledger-save').click()
  assert.equal(await total(),'¥10')
  await r.locator('[data-remove]').first().click()
  assert.equal(await total(),'¥10.65')
  await r.locator('#ledger-undo').click()
  assert.equal(await total(),'¥10')
  await pay('金额格式','0.123')
  assert.equal(await total(),'¥10')
  const csv=await download(r,'#ledger-csv')
  assert(csv.includes('"'+"'=1+2") && csv.includes('-0.65'))
  const saved=JSON.parse(await download(r,'[data-export]'))
  assert.equal(saved.ledger.length,2)
  await choose(p,'反馈')
  assert.doesNotMatch(await download(p,'[data-action=handoff]'),/退订金|=1\+2|ledger/)
  const other=await (await device()).newPage()
  await other.goto(site+'prepare.html')
  await upload(other,saved)
  await other.waitForFunction(()=>window.TravelBook.state.ledger.length===2)
  await other.goto(site)
  assert.equal(await other.locator('#book-total').innerText(),'¥10')
  // Old choices that disappeared cannot turn into a paid replacement. Unlink only the entry.
  const old=structuredClone(saved)
  old.revision='r0'
  old.records.obsolete={choice:'former',status:'booked',note:'private'}
  old.ledger[0].group='obsolete'
  old.ledger[0].option='former'
  old.ledger[0].amount=3000
  await upload(other,old)
  await other.waitForFunction(()=>document.querySelector('#book-total').textContent==='¥29.35')
  assert(dialogs.some(s=>s.includes('曾订')))
  await other.locator('#book-open').click()
  const before=JSON.parse(await download(other,'[data-prior]'))
  assert.deepEqual(before.ledger,saved.ledger)
  const after=JSON.parse(await download(other,'[data-export]'))
  assert.equal(after.ledger[0].group,'')
  assert(!Object.hasOwn(after.records,'obsolete'))
  const wrong={...saved,trip_id:'unrelated'}
  const message=other.waitForEvent('dialog')
  await upload(other,wrong)
  assert.match((await message).message(),/另一趟行程/)
  assert.equal(await other.locator('#book-total').innerText(),'¥29.35')
  assert.deepEqual(errors,[])
})
