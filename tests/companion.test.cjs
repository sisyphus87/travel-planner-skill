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
prep["groups"][2]["options"].append(dict(id="C", title="改期备选", detail="仅作比较", prep_only=True))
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
  assert.equal(Object.hasOwn(handoff.records.find(g=>g.id==='room'),'label'),false)
  assert.match(await p.evaluate(()=>window.TravelBook.record('room').label),/江畔一晚.*另有安排/)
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

const storageKey='travel-planner:book:v1:example-paired'
async function oldDevice(device,raw){
  const ctx=await device()
  const road=await ctx.newPage()
  await road.goto(site)
  await road.evaluate(([k,s])=>localStorage.setItem(k,s),[storageKey,raw])
  await road.goto(site+'?new#day-2')
  return road
}
const stored=p=>p.evaluate(k=>localStorage.getItem(k),storageKey)
const variant=(p,id)=>p.locator('#variant-picker [data-variant='+id+']')

test('automatic upgrade leaves the original untouched until a write and shares the selected day',async t=>{
  const {device,r,dialogs,errors}=await setup(t)
  const old=await r.evaluate(()=>window.TravelBook.state)
  old.revision='r0'
  old.records={
    former:{choice:'old',status:'selected',note:'discard'},
    route:{choice:'B',status:'selected',note:''},
    arrival:{choice:'train',status:'booked',note:'valid'},
    room:{choice:'gone',status:'booked',note:'<b>private</b>',label:'原住处'}
  }
  old.packed={'gear/coat':true,'old/coat':true}
  old.answers={choice:'keep',gone:'discard'}
  old.done={rail:true,other:true}
  old.ledger=[{id:'order-1',amount:12345,date:'2027-04-03',category:'住宿',title:'实付',payer:'',group:'room',option:'gone'}]
  const raw=JSON.stringify(old)
  const road=await oldDevice(device,raw)
  const prep=await road.context().newPage()
  await prep.goto(site+'prepare.html')
  assert.equal(await stored(road),raw)
  assert.equal(await variant(road,'B').getAttribute('aria-pressed'),'true')
  assert.equal(await prep.locator('#conflicts b').count(),0)
  assert.match(await prep.locator('#conflicts').innerText(),/原住处.*room.*gone.*private/)
  await variant(road,'A').click()
  await prep.waitForFunction(()=>window.TravelBook.chosen('route')==='A')
  assert.deepEqual(dialogs,[])
  await road.reload()
  assert.equal(await variant(road,'A').getAttribute('aria-pressed'),'true')
  const saved=JSON.parse(await stored(road))
  assert.deepEqual(saved.records,{route:{choice:'A',status:'selected',note:''},arrival:old.records.arrival})
  assert.deepEqual(saved.packed,{'gear/coat':true})
  assert.deepEqual(saved.answers,{choice:'keep'})
  assert.deepEqual(saved.done,{rail:true})
  assert.deepEqual(saved.ledger,[{...old.ledger[0],group:'',option:''}])
  assert.equal(saved.retiredBookings.length,1)
  assert.equal(await download(prep,'[data-copy=update]'),raw)
  await choose(prep,'反馈')
  assert.doesNotMatch(await download(prep,'[data-action=handoff]'),/private|retiredBookings|实付/)
  assert.match(await download(prep,'[data-action=snapshot]'),/旧预订待核.*&lt;b&gt;private/)
  await choose(prep,'玩法')
  await prep.locator('[data-opt=B]').click()
  const before=await stored(prep)
  await prep.locator('[data-restart]').click()
  const reset=JSON.parse(await stored(prep))
  assert.deepEqual(reset.records,{arrival:old.records.arrival})
  assert.deepEqual(reset.ledger,saved.ledger)
  assert.deepEqual(reset.retiredBookings,saved.retiredBookings)
  for(const key of ['done','packed','answers','checks']) assert.deepEqual(reset[key],{})
  assert.equal(await download(prep,'[data-copy=reset]'),before)
  await prep.locator('[data-reviewed]').click()
  assert.equal(await prep.locator('[data-reviewed]').count(),0)
  assert.equal(JSON.parse(await stored(prep)).retiredBookings,undefined)
  assert.deepEqual(errors,[])
})

test('unreadable local data never blocks switching, nor is it overwritten before confirmation',async t=>{
  const {device,dialogs,errors}=await setup(t)
  const raw='{bad'
  const road=await oldDevice(device,raw)
  await variant(road,'B').click()
  assert.equal(await variant(road,'B').getAttribute('aria-pressed'),'true')
  assert.match(await road.locator('#variant-picker').innerText(),/仅本页/)
  assert.equal(await stored(road),raw)
  assert.deepEqual(dialogs,[])
  await road.locator('#book-open').click()
  assert.equal(await download(road,'[data-original]'),raw)
  await road.locator('[data-restart]').click()
  assert.equal(await download(road,'[data-copy=reset]'),raw)
  await road.locator('#ledger-close').click()
  await variant(road,'B').click()
  await road.reload()
  assert.equal(await variant(road,'B').getAttribute('aria-pressed'),'true')
  assert.deepEqual(errors,[])
})

test('storage quota failure keeps a usable day and the exact previous record',async t=>{
  const {device,r,dialogs,errors}=await setup(t)
  const old=await r.evaluate(()=>window.TravelBook.state)
  old.records.former={status:'selected',choice:'gone',note:''}
  const raw=JSON.stringify(old)
  const road=await oldDevice(device,raw)
  await road.evaluate(()=>{Storage.prototype.setItem=()=>{throw new DOMException('full','QuotaExceededError')}})
  await variant(road,'B').click()
  assert.equal(await variant(road,'B').getAttribute('aria-pressed'),'true')
  assert.match(await road.locator('#variant-picker').innerText(),/仅本页/)
  assert.equal(await stored(road),raw)
  assert.deepEqual(dialogs,[])
  assert.deepEqual(errors,[])
})

test('preparation-only choices survive reload without becoming roadbook selections',async t=>{
  const {r,p,errors}=await setup(t)
  await choose(p,'玩法')
  await p.locator('[data-opt=C]').click()
  const picker=r.locator('#variant-picker')
  await picker.getByText(/仅供预览/).waitFor()
  assert.equal(await picker.locator('[data-variant=C]').count(),0)
  await r.reload()
  assert.match(await picker.innerText(),/仅供预览/)
  assert.equal(await r.evaluate(()=>window.TravelBook.chosen('route')),'C')
  assert.match(await download(r,'#book-snapshot'),/仅供预览 · 以行前准备为准/)
  assert.deepEqual(errors,[])
})
