// Offline QA of locally generated guides. Each run uses an isolated browser profile.
const {readFileSync, existsSync} = require('node:fs')
const {pathToFileURL} = require('node:url')
const {resolve} = require('node:path')
// Prefer a normal local dependency. On this Mac both agents can use the existing runtime.
const runtime = resolve(require('node:os').homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node')
const {chromium} = require(require.resolve('playwright', {paths:[__dirname, runtime]}))
const [tripPath, interactive, flat] = process.argv.slice(2)

function inspect({days, retired, staticPage, nonStores}) {
  const errors = []
  const all = (selector, parent = document) => Array.from(parent.querySelectorAll(selector))
  const visible = el => el && el.getClientRects().length && getComputedStyle(el).visibility === 'visible'
  const clean = value => String(value || '').replace(/\s|\*\*/g, '')
  const contains = (el, text) => clean(el?.textContent).includes(clean(text))
  const color = css => css.match(/[\d.]+/g).map(Number)
  const lum = rgb => rgb.slice(0,3).map(v => v / 255)
    .map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)
    .reduce((n,c,i) => n + c * [.2126,.7152,.0722][i], 0)
  let lowest = null
  for (const e of all(':is(.decision-card,.safety-card,.planb) :is(p,strong,b,a)')) {
    if (!visible(e)) { errors.push('提示文字不可见'); continue }
    let parent = e, bg
    do {
      bg = color(getComputedStyle(parent).backgroundColor)
      parent = parent.parentElement
    } while (bg[3] === 0 && parent)
    const style = getComputedStyle(e)
    const fg = color(style.color)
    if ((bg[3] ?? 1) !== 1 || (fg[3] ?? 1) !== 1 || Number(style.opacity) !== 1)
      errors.push('半透明提示需复核实际底色')
    const a = lum(fg), b = lum(bg)
    const ratio = (Math.max(a,b)+.05) / (Math.min(a,b)+.05)
    lowest = Math.min(lowest ?? Infinity, ratio)
    if (ratio < 4.5 || parseFloat(style.fontSize) < 17.5)
      errors.push('Plan B 或安全提醒对比度/字号不足')
  }
  if (document.documentElement.scrollWidth > innerWidth + 1) errors.push('手机页面横向溢出')
  if (all('.drawer-toggle,header.hero .summary').some(visible)) errors.push('浮球或封面摘要仍可见')
  if (staticPage && document.querySelector('script,details,input[type=checkbox]')) errors.push('展开版含脚本或折叠组件')
  if (document.querySelector('a[href*="offline_flat.html"],a[href$=".offline.html"],.zx-xhs,.day-references,template[id^="sources-"]'))
    errors.push('仍有展开版入口或日末攻略模块')
  if (staticPage && (document.querySelector('a:not([href^="#"]),iframe,form,button') ||
      all('a').some(a => !document.getElementById(a.hash.slice(1))))) errors.push('离线版含外链、在线组件或无效跳转')
  const cards = staticPage ? all('.card.day') : all('#day-panel .day-card')
  if (cards.length !== days.length) errors.push('每日卡片数量不符')
  if (retired.some(s => s && contains(document.querySelector('.zx-wrap'), s))) errors.push('清单残留撤销项')
  days.forEach((day, i) => {
    const card = cards[i]
    if (!card) return
    if (staticPage && clean(card.querySelector('.bdg')?.textContent) !== 'D'+day.day)
      errors.push('展开版日序错误')
    const fail = msg => errors.push('D' + day.day + ' ' + msg)
    if (retired.some(s => s && contains(card, s))) fail('正文残留撤销项')
    const rows = all(staticPage ? '.tl' : '.time-block:not(.hotel-leg-block)', card)
    if (rows.length !== day.pois.length) return fail('时间线节点数量不符')
    const targets = links => links.map(a => new URL(a.href)).filter(url =>
      url.origin === 'https://uri.amap.com' && url.pathname === '/navigation')
      .map(url => (url.searchParams.get('to') || '').split(',').slice(0,2).map(Number))
    function take(coords, p) {
      const [x,y] = p.location || [p.lng ?? p.lon,p.lat]
      const n = coords.findIndex(([a,b]) => Math.abs(x-a)<1e-5 && Math.abs(y-b)<1e-5)
      if (n === -1) return false
      coords.splice(n,1)
      return true
    }
    day.pois.forEach((p,j) => {
      const row = rows[j]
      if (!visible(row) || !contains(row.querySelector(staticPage ? '.b b' : 'h4'),p.name) ||
          clean(row.querySelector(staticPage ? '.t' : 'time')?.textContent) !== clean(p.time))
        return fail('第' + (j+1) + '站名称、顺序或时刻不符')
      if (p.service_no && (!contains(row,p.service_no) || !contains(row,p.depart_time || p.time)))
        fail('时间线漏班次或发车时刻')
      if (p.visit_tip && !contains(row,p.visit_tip)) fail('第'+(j+1)+'站游玩提示遗漏')
      const hike = row.querySelector('figure.hike')
      const route = p.ride || p.hike
      if (Boolean(hike) !== Boolean(route)) fail('户外图与当前站点或方案不符')
      if (hike && route) {
        const {title, mode, stops, basis, track} = route
        const ref = route.reference || route.bulu
        const platform = ref?.url.includes('imxingzhe.com/') ? '行者' : ref?.url.includes('foooooot.com/') ? '六只脚' : '两步路'
        const labels = all('ol li', hike)
        const refs = all('a', hike)
        const drawing = hike.querySelector('svg')
        const pins = all('svg g',hike)
        const expected = p.expectedDrawing
        if (!contains(hike,p.ride ? "骑行路线" : "徒步路线") || !contains(hike,title) || !contains(hike,mode) || !contains(hike,basis) ||
            labels.length !== stops.length || stops.some((s,i) => !contains(labels[i],s)) ||
            (drawing ? (!visible(drawing) || !contains(hike,'北向上') || pins.length !== stops.length ||
              pins.some((pin,i) => clean(pin.textContent) !== String(i+1)) ||
              (track && !contains(hike,'轨迹简图')) ||
              (expected && (!contains(drawing,expected.source) || !contains(hike,expected.caption) ||
                !contains(hike,expected.legend) || !contains(hike,expected.ret)))) :
              (track || expected || !contains(hike,'路线图待核'))))
          fail('户外路线、依据或节点顺序错误')
        if (refs.length !== Number(Boolean(ref && !staticPage)) || (ref &&
            (!contains(hike,platform+' · '+ref.title) || !contains(hike,ref.reason) ||
            (!staticPage && refs[0]?.getAttribute('href') !== ref.url)))) fail('推荐与当前户外路线不符')
      }
      const reading = p.reading
      const entry = row.querySelector(staticPage ? '.book-tip' : 'a[data-reading]')
      if (Boolean(entry) !== Boolean(reading)) fail('精选笔记与站点不符')
      if (reading && (!visible(entry) || !contains(entry,reading.label) || (staticPage
        ? (!contains(entry,reading.title) || !contains(entry,reading.reason))
        : (entry.getAttribute('href') !== 'xhsdiscover://item/'+reading.note_id ||
           entry.dataset.reading !== String(p.idx) ||
           Boolean(entry.querySelector('.x-count')) !== (reading.likes != null))))) fail('精选笔记内容不符')
      if (p.site_only && row.querySelector('.poi-actions a[href^="https://uri.amap.com/"]'))
        fail('现场站点不应提供地图定位')
      if (!staticPage && !p.site_only) {
        const url = row.querySelector('a[href^="https://uri.amap.com/marker?"]')?.href
        const [x,y] = (url ? new URL(url).searchParams.get('position') : '').split(',').map(Number)
        if (!take([[x,y]],p)) fail('第'+(j+1)+'站定位缺失或坐标不符')
      }
    })
    const plans = [day.plan_b || []].flat()
    const shown = all(staticPage ? '.planb' : '.decision-card',card)
    if (plans.length !== shown.length || plans.some((p,k) =>
        !p.trigger || !p.alternative || !visible(shown[k]) || !contains(shown[k],p.trigger) ||
        !contains(shown[k],p.alternative) || !contains(shown[k],p.impact))) fail('Plan B 缺失或内容过期')
    for (const item of day.guide?.links || []) {
      if (!contains(card,item.title) || (!staticPage && !all('a',card).some(a =>
        a.getAttribute('href') === item.url && contains(a,item.title)))) fail('原帖链接与行程不符')
    }
    if ((day.guide?.tips || []).some(t => !contains(card,t))) fail('每日攻略内容不符')
    const tasks=[...(day.reservations||[]),...(day.carry||[])]
    if (staticPage && tasks.some(t=>!contains(card.querySelector('.flat-tasks'),t))) fail('离线清单不符')
    if (staticPage && day.variant_label && !contains(card.querySelector('.chip'),day.variant_label)) fail('离线方案标识缺失')
    if (!staticPage && day.variant_id && document.querySelector('#variant-picker [aria-pressed=true]')?.dataset.variant!==day.variant_id)
      fail('日方案按钮未联动')
    if (!staticPage && tasks.length){
      const active=document.querySelector('.zx-card[data-day="'+day.day+'"]:not([hidden])')
      if (!active || tasks.some(t=>!contains(active,t)))fail('当日清单未联动')
    }
    if (staticPage && plans.some((p,k) => !contains(shown[k],p.route_note))) fail('展开版 Plan B 路线过期')
    if (!staticPage) {
      if (plans.some((p,k) => !contains(shown[k],p.route_note))) fail('Plan B 路线过期')
      const coords = targets(all('a.meal-nav', card))
      for (const slot of ['breakfast','lunch','dinner']) {
        const meal = day.meals?.[slot]
        if (!meal?.main) continue
        for (const m of [meal.main,meal.alt]) {
          if (m?.name?.trim() && !m.area_only && !nonStores.includes(m.name.trim()) &&
              Number.isFinite(m.lng) && Number.isFinite(m.lat) && !take(coords,m)) fail(slot+' 餐厅导航缺失或坐标不符')
        }
      }
      if (coords.length) fail('残留餐厅导航')
    }
  })
  return {errors:[...new Set(errors)],lowest}
}

// Use the public data as the reference, including cities that share branch names.
function inspectFood({trip, staticPage, retired, nonStores}) {
  const errors = []
  const groups = [...document.querySelectorAll('.fd-city')]
  const toggle = document.getElementById('food-trigger')
  const panel = document.getElementById('food-panel')
  if (!groups.length) return trip.food_guide?.length ? ['缺本地美食'] : []
  if (!staticPage) {
    if (!toggle || !panel || !panel.hidden || toggle.getAttribute('aria-expanded') !== 'false')
      return ['本地美食未默认收起']
    toggle.click()
    if (panel.hidden || !panel.getClientRects().length) errors.push('无法展开本地美食')
    if (document.documentElement.scrollWidth > innerWidth + 1) errors.push('美食列表横向溢出')
  }
  function byText(root, selector, text) {
    return [...(root?.querySelectorAll(selector) || [])].find(el => el.textContent === text.trim())
  }
  const cityGroup = city => groups.find(g => g.dataset.city === city.trim())
  const select = document.getElementById('fd-city')
  const kind = document.getElementById('fd-kind')
  for (const group of groups) {
    if (retired.some(s => s && group.textContent.includes(s))) errors.push('美食合集残留撤销项')
    if (staticPage) continue
    if (select) {
      select.value = group.dataset.city
      select.dispatchEvent(new Event('change'))
    }
    const cards = [...group.querySelectorAll('.fd-row')]
    if (!group.getClientRects().length || cards.some(c => c.hidden) ||
        groups.some(other => other !== group && !other.hidden)) errors.push('全城美食展示不完整或串城')
    if (document.documentElement.scrollWidth > innerWidth + 1) errors.push('美食合集横向溢出')
    for (const category of new Set(cards.map(c => c.dataset.kind))) {
      kind.value = category
      kind.dispatchEvent(new Event('change'))
      if (cards.some(c => c.hidden === (c.dataset.kind === category))) errors.push('美食类别筛选不符')
    }
    kind.value = ''
    kind.dispatchEvent(new Event('change'))
    for (const a of group.querySelectorAll('a')) {
      if (a.hasAttribute('data-food-note')) {
        const item = trip.food_readings?.[Number(a.dataset.foodNote)]
        if (item?.city.trim() !== group.dataset.city ||
            a.getAttribute('href') !== 'xhsdiscover://item/'+item.reading.note_id)
          errors.push('城市美食选读不符')
        continue
      }
      const url = new URL(a.href)
      const name = a.closest('.fd-store')?.querySelector('.fd-name')?.textContent
      if (!name || url.origin !== 'https://uri.amap.com' || url.pathname !== '/navigation' ||
          url.searchParams.get('callnative') !== '1' || url.searchParams.get('coordinate') !== 'gaode' ||
          url.searchParams.get('to')?.split(',').slice(2).join(',') !== name)
        errors.push('美食仅允许导航到对应分店')
    }
  }
  const meals = []
  for (const day of trip.days) for (const slot of ['breakfast','lunch','dinner']) {
    const m = day.meals?.[slot]
    for (const p of [m?.main,m?.alt || m?.alt1]) {
      if (p?.name?.trim() && !p.area_only && !nonStores.includes(p.name.trim())) meals.push({...p,city:p.city || day.city || trip.city})
    }
  }
  function coords(item) {
    const xy = item.location || [item.lng ?? item.lon,item.lat]
    return xy.length === 2 && xy.every(Number.isFinite) ? xy : null
  }
  const entries = trip.food_guide?.length ? trip.food_guide : meals.filter(coords).map(m => ({...m,dish:m.name}))
  for (const item of entries) {
    const city = cityGroup(item.city)
    const card = item.dish ? byText(city,'.fd-title b',item.dish)?.closest('.fd-row') : city
    if (!card || (item.category && card.dataset.kind !== item.category.trim()) ||
        [item.intro,item.tip].some(s => s && !card.textContent.includes(s.trim())))
      errors.push('缺少城市风味、分类或吃法')
    if (!item.name) continue
    const store = byText(card,'.fd-name',item.name)?.closest('.fd-store')
    if (!store || (item.why && !store.textContent.includes(item.why.trim()))) {
      errors.push('缺少分店或选择理由')
      continue
    }
    const xy = coords(item) || coords(meals.find(m => m.name.trim() === item.name.trim() &&
      m.city.trim() === item.city.trim() && coords(m)) || {})
    const link = store.querySelector('.fd-link')
    if (staticPage || !xy) {
      if (link) errors.push('离线或缺坐标分店不应导航')
    } else if (!link) errors.push('缺分店导航')
    else {
      const [x,y] = new URL(link.href).searchParams.get('to').split(',')
      if (!(Math.abs(Number(x)-xy[0]) <= 1e-5 && Math.abs(Number(y)-xy[1]) <= 1e-5))
        errors.push('分店导航坐标错误')
    }
  }
  for (const [i,{city,reading:r}] of (trip.food_readings || []).entries()) {
    const group = cityGroup(city)
    const a = group?.querySelector('[data-food-note="'+i+'"]')
    if (staticPage ? !group?.textContent.includes(r.title) || !group.textContent.includes(r.reason)
                   : !a?.textContent.includes(r.label) || a.title !== r.title) errors.push('缺城市美食攻略')
  }
  if (!staticPage) {
    toggle.click()
    const more = document.querySelector('.meal-leg .fd-switch')
    if (more) {
      more.click()
      const current = cityGroup(more.closest('.meal-leg').dataset.city)
      if (panel.hidden || !current || current.hidden || current.querySelector('.fd-row[hidden]'))
        errors.push('餐卡未打开全城合集')
      document.getElementById('fd-close').click()
      if (!panel.hidden || document.activeElement !== more) errors.push('收起美食未返回原餐次')
    }
  }
  return [...new Set(errors)]
}

async function run() {
  const mac = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
  const executablePath = process.env.CHROME_PATH || (existsSync(mac) ? mac : undefined)
  if (tripPath === '--probe') {
    const browser = await chromium.launch({executablePath,headless:true})
    await browser.close()
    return
  }
  if (!interactive) throw Error('用法 node scripts/check_guide.cjs trip.json trip.html [offline_flat.html]')
  const trip = JSON.parse(readFileSync(tripPath,'utf8'))
  const booked=(trip.prebook||[]).filter(b=>b.status==='booked'&&b.group)
  const options=trip.days.flatMap(d=>[d,...(d.variants||[])]).map(d=>({...d,
    reservations:(d.reservations||[]).filter((_,i)=>{
      const ids=d.reservation_groups?.[i]||[]
      return !ids.length || ids.some(id=>!booked.some(b=>b.group===id &&
        (id!==d.choice_id || b.choice===d.variant_id) && (!b.variant_id || b.variant_id===d.variant_id)))
    })
  }))
  const plan = tripPath.replace(/\.json$/,'.plan.json')
  const work = existsSync(plan) ? JSON.parse(readFileSync(plan,'utf8')) : {}
  const retired = work.retired_names || []
  const nonStores = ['自理','酒店早餐','酒店含早','打包','自带干粮','景区内解决']
  const maps = work.hike_evidence?.terrain?.maps || {}
  for (const day of options) for (const poi of day.pois) {
    const route = poi.ride || poi.hike
    if (!route || route.track) continue
    const title = route.title
    const m = maps[title] || maps[title.split(' · ').at(-1)]
    if (m) poi.expectedDrawing = {source:m.source, legend:m.legend, ret:m.ret,
      caption:!m.lines.length ? '景点方位' : m.lines.some(([kind])=>kind.endsWith('plan'))
        ? (poi.ride ? '骑行规划' : '步行规划') : (poi.ride ? '实骑图概绘' : '实走图概绘')}
  }
  const browser = await chromium.launch({executablePath,headless:true})
  let lowest = Infinity
  const errors = new Set()
  try {
    for (const file of [interactive,flat].filter(Boolean)) {
      const staticPage = file === flat
      const page = await browser.newPage({offline:true,viewport:{width:390,height:844},colorScheme:'light'})
      if (staticPage) page.on('request', r => {if (/^https?:/.test(r.url())) errors.add('离线版请求外部资源')})
      page.on('pageerror', () => errors.add('页面脚本报错'))
      await page.goto(pathToFileURL(resolve(file)).href)
      if (flat || await page.locator('#food-trigger').count()) {
        const issues = await page.evaluate(inspectFood, {trip, staticPage, retired, nonStores})
        for (const msg of issues) errors.add((staticPage ? '展开版 ' : '交互版 ') + msg)
      }
      if (!staticPage && flat) {
        const expected=options.filter(d=>d.carry?.length||d.reservations?.length)
        if(await page.locator('.zx-card').count()<expected.length)errors.add('缺每日预约或特别携带项')
        if (await page.locator('.zx-card:not([hidden])').count()) {
        const toggle = page.locator('.zx-master')
        const box = page.locator('.zx-card:not([hidden]) input[type=checkbox]').first()
        if (!await toggle.count() || !await box.count()) errors.add('交互成品缺可折叠行动清单')
        else {
          if (await toggle.getAttribute('aria-expanded') !== 'false') errors.add('清单未默认收起')
          await toggle.press('Enter')
          const head = page.locator('.zx-card:not([hidden]) .zx-head').first()
          if (!await head.isVisible()) errors.add('清单无法展开')
          else {
            if (!await box.isVisible()) await head.click({timeout:3000})
            const progress = page.locator('.zx-mprog').first()
            const initial = await progress.textContent()
            await box.check({timeout:3000})
            if (initial === await progress.textContent()) errors.add('清单进度没有更新')
            await page.reload()
            if (!await head.isVisible() || !await box.isChecked()) errors.add('清单未记住勾选或展开状态')
          }
        }
        }
      }
      for (const colorScheme of ['light','dark']) {
        await page.emulateMedia({colorScheme})
        for (const days of staticPage ? [options] : options.map(d => [d])) {
          if (!staticPage) {
            const tab = page.locator('.tab[data-day="'+days[0].day+'"]')
            await tab.scrollIntoViewIfNeeded({timeout:3000})
            await tab.click({timeout:3000})
            if (new URL(page.url()).hash !== '#day-'+days[0].day) errors.add('换日深链未更新')
            if (days[0].variant_id) {
              const button=page.locator('#variant-picker [data-variant="'+days[0].variant_id+'"]')
              await button.click({timeout:3000})
            }
            if (colorScheme === 'light') {
              for (const poi of days[0].pois.filter(p => p.reading)) {
                const trigger = page.locator('#day-panel [data-reading="'+poi.idx+'"]')
                await trigger.click({timeout:3000})
                const card = page.locator('#note-reader')
                if (!await card.isVisible() || await card.locator('h2').textContent() !== poi.reading.title ||
                    await card.locator('.note-reason').textContent() !== poi.reading.reason ||
                    await card.locator('[data-app]').getAttribute('href') !== 'xhsdiscover://item/'+poi.reading.note_id)
                  errors.add('原帖卡片无法打开或内容有误')
                await card.locator('[data-dismiss]').click({timeout:3000})
              }
            }
          }
          const report = await page.evaluate(inspect,{days,retired,staticPage,nonStores})
          for (const msg of report.errors) errors.add((staticPage?'展开版 ':'交互版 ')+colorScheme+' '+msg)
          lowest = Math.min(lowest,report.lowest ?? Infinity)
        }
      }
      if (!staticPage && flat) {
        const sample = trip.days.find(d => d.pois.some(p => p.reading)) || trip.days.at(-1)
        const poi = sample.pois.find(p => p.reading)
        const base = pathToFileURL(resolve(file)).href
        await page.goto('about:blank')
        await page.goto(base+(poi?'?note='+poi.idx+(sample.variant_id?'&variant='+sample.variant_id:''):'')+'#day-'+sample.day)
        if (await page.locator('#tabs .tab.active').getAttribute('data-day') !== String(sample.day) ||
            (poi && await page.locator('#note-reader[open] h2').textContent({timeout:3000}) !== poi.reading.title))
          errors.add('日期或笔记深链无法打开')
        const simple = await browser.newPage({javaScriptEnabled:false,offline:true,viewport:{width:320,height:720}})
        simple.on('request', r => {if (/^https?:/.test(r.url())) errors.add('禁用脚本后请求外部资源')})
        await simple.goto(base+'#day-'+sample.day)
        if (await simple.locator('.wrap').isVisible() || await simple.locator('.card.day:visible').count() !== options.length ||
            await simple.locator('.tl:visible').count() !== options.reduce((n,d)=>n+d.pois.length,0) ||
            !await simple.locator('#day-'+sample.day).isVisible() ||
            await simple.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1))
          errors.add('禁用脚本时日程缺失或手机宽度溢出')
        await simple.close()
        if(trip.edition){
          const name=await page.locator('#book-prep').getAttribute('data-local')
          const prepPath=resolve(file,'..',name)
          const test=require('./check_preparation.cjs')
          await test(browser,prepPath,trip)
        }
      }
      await page.close()
    }
  } finally { await browser.close() }
  if (errors.size) throw Error([...errors].join('\n'))
  console.log(trip.days.length+' 天，'+trip.days.reduce((n,d)=>n+d.pois.length,0)+' 站，'+
    (flat?(trip.edition?'路书与准备四份页面':'双版本'):'交互预览')+'，系统亮色与深色通过'+(isFinite(lowest)?'，提示文字最低对比度 '+lowest.toFixed(2)+':1':''))
}
run().catch(e=>{console.error(e.message);process.exitCode=1})
