// Offline QA of locally generated guides. Each run uses an isolated browser profile.
const {readFileSync, existsSync} = require('node:fs')
const {pathToFileURL} = require('node:url')
const {resolve} = require('node:path')
// Prefer a normal local dependency. On this Mac both agents can use the existing runtime.
const runtime = resolve(require('node:os').homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node')
const {chromium} = require(require.resolve('playwright', {paths:[__dirname, runtime]}))
const [tripPath, interactive, flat] = process.argv.slice(2)

function inspect({days, retired, staticPage}) {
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
      if (staticPage && !take(targets(all('a', row)),p)) fail('第' + (j+1) + '站导航缺失或坐标不符')
    })
    const plans = [day.plan_b || []].flat()
    const shown = all(staticPage ? '.planb' : '.decision-card',card)
    if (plans.length !== shown.length || plans.some((p,k) =>
        !p.trigger || !p.alternative || !visible(shown[k]) || !contains(shown[k],p.trigger) ||
        !contains(shown[k],p.alternative) || !contains(shown[k],p.impact))) fail('Plan B 缺失或内容过期')
    const guide = card.querySelector('.zx-xhs')
    const notes = day.guide?.links || []
    const links = guide ? all('a',guide) : []
    if (notes.length !== links.length || notes.some((n,k) => !contains(links[k],n.title) ||
        links[k].getAttribute('href') !== n.url)) fail('每日原帖链接与行程不符')
    if ((day.guide?.tips || []).some(t => !contains(guide,t))) fail('每日攻略内容不符')
    if (staticPage && plans.some((p,k) => !contains(shown[k],p.route_note))) fail('展开版 Plan B 路线过期')
    if (!staticPage) {
      if (plans.some((p,k) => !contains(shown[k],p.route_note))) fail('Plan B 路线过期')
      const coords = targets(all('a.meal-nav', card))
      for (const slot of ['breakfast','lunch','dinner']) {
        const meal = day.meals?.[slot]
        if (!meal?.main) continue
        for (const m of [meal.main,meal.alt]) {
          if (Number.isFinite(m?.lng) && Number.isFinite(m.lat) && !take(coords,m)) fail(slot+' 餐厅导航缺失或坐标不符')
        }
      }
      if (coords.length) fail('残留餐厅导航')
    }
  })
  return {errors:[...new Set(errors)],lowest}
}

// Use the public data as the reference, including cities that share branch names.
function inspectFood({trip, staticPage, retired}) {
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
  const cityGroup = city => groups.find(g => g.dataset.city === city)
  for (const group of groups) {
    if (retired.some(s => s && group.textContent.includes(s))) errors.push('美食索引残留撤销项')
    for (const a of group.querySelectorAll('a')) {
      const url = new URL(a.href)
      if (url.origin !== 'https://uri.amap.com' || !['/navigation','/search'].includes(url.pathname) ||
          url.searchParams.get('callnative') !== '1') errors.push('美食外链不是高德导航或搜索')
      if (url.pathname === '/search' && (url.searchParams.get('city') !== group.dataset.city ||
          !url.searchParams.get('keyword'))) errors.push('美食搜索城市或关键词错误')
    }
  }
  function checkStore(entry, city, tag, day) {
    const row = [...(cityGroup(city)?.querySelectorAll('.fd-row') || [])].find(el =>
      (el.querySelector('.fd-name') || el.querySelector('b')).textContent === entry.name.trim())
    if (!row) return errors.push('美食索引缺少对应分店')
    if (tag && ![...row.querySelectorAll('.when')].some(el => el.textContent === tag)) errors.push('美食餐次不符')
    if (day && !row.dataset.days.split(' ').includes(String(day))) errors.push('美食沿线日序缺失')
    const link = row.querySelector('a.fd-link')
    if (!link) return errors.push('缺分店导航或搜索')
    if (Number.isFinite(entry.lng) && Number.isFinite(entry.lat)) {
      const url = new URL(link.href)
      const [x,y,...name] = (url.searchParams.get('to') || '').split(',')
      if (url.pathname !== '/navigation' || !(Math.abs(Number(x)-entry.lng) <= 1e-5) ||
          !(Math.abs(Number(y)-entry.lat) <= 1e-5) || name.join(',') !== entry.name.trim())
        errors.push('美食导航坐标或分店名不符')
    }
  }
  for (const item of trip.food_guide || []) {
    if (item.name) checkStore(item, item.city.trim())
    else if (![...(cityGroup(item.city.trim())?.querySelectorAll('.fd-extra a') || [])]
      .some(a => new URL(a.href).searchParams.get('keyword') === item.dish.trim())) errors.push('缺按菜名搜店链接')
  }
  for (const d of trip.days) {
    for (const [slot, label] of Object.entries({breakfast:'早餐',lunch:'午餐',dinner:'晚餐'})) {
      const m = d.meals?.[slot]?.main
      if (m?.name && Number.isFinite(m.lng) && Number.isFinite(m.lat))
        checkStore(m, (m.city || d.city || trip.city).trim(), 'D'+d.day+' '+label, d.day)
    }
  }
  if (!staticPage) {
    document.getElementById('fd-day').click()
    const expected = document.querySelector('#tabs .tab.active').dataset.day
    for (const row of panel.querySelectorAll('.fd-row')) {
      if (row.hidden === row.dataset.days.split(' ').includes(expected)) errors.push('当天沿线筛选不符')
    }
    toggle.click()
    const more = document.querySelector('.meal-leg .fd-switch')
    if (more) {
      more.click()
      if (panel.hidden || document.getElementById('fd-day').getAttribute('aria-pressed') !== 'true')
        errors.push('换个口味未打开当天沿线')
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
  const plan = tripPath.replace(/\.json$/,'.plan.json')
  const retired = existsSync(plan) ? JSON.parse(readFileSync(plan,'utf8')).retired_names || [] : []
  const browser = await chromium.launch({executablePath,headless:true})
  let lowest = Infinity
  const errors = new Set()
  try {
    for (const file of [interactive,flat].filter(Boolean)) {
      const staticPage = file === flat
      const page = await browser.newPage({offline:true,viewport:{width:390,height:844},colorScheme:'light'})
      page.on('pageerror', () => errors.add('页面脚本报错'))
      await page.goto(pathToFileURL(resolve(file)).href)
      if (flat || await page.locator('#food-trigger').count()) {
        const issues = await page.evaluate(inspectFood, {trip, staticPage, retired})
        for (const msg of issues) errors.add((staticPage ? '展开版 ' : '交互版 ') + msg)
      }
      if (!staticPage && flat) {
        if (await page.locator('.zx-card').count() < trip.days.length+1) errors.add('缺行前或每日行动清单')
        const cards = page.locator('.zx-card')
        for (const [i, entries] of [trip.checklist, ...trip.days.map(d=>d.checklist)].entries()) {
          if (entries?.length && await cards.count() > i) {
            const content = await cards.nth(i).textContent()
            if (entries.some(s => !content.includes(s.trim()))) errors.add('清单缺少本次行动项')
          }
        }
        const toggle = page.locator('.zx-master')
        const box = page.locator('.zx-wrap input[type=checkbox]').first()
        if (!await toggle.count() || !await box.count()) errors.add('交互成品缺可折叠行动清单')
        else {
          if (await toggle.getAttribute('aria-expanded') !== 'false') errors.add('清单未默认收起')
          await toggle.press('Enter')
          const head = page.locator('.zx-card .zx-head').first()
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
      for (const colorScheme of ['light','dark']) {
        await page.emulateMedia({colorScheme})
        for (const days of staticPage ? [trip.days] : trip.days.map(d => [d])) {
          if (!staticPage) {
            const tab = page.locator('.tab[data-day="'+days[0].day+'"]')
            await tab.scrollIntoViewIfNeeded({timeout:3000})
            await tab.click({timeout:3000})
            const guide = page.locator('#day-panel .zx-xhs summary')
            if (await guide.count()) {
              await guide.first().click({timeout:3000})
              if (!await page.locator('#day-panel .zx-xhs-body').first().isVisible()) errors.add('每日攻略无法展开')
            }
          }
          const report = await page.evaluate(inspect,{days,retired,staticPage})
          for (const msg of report.errors) errors.add((staticPage?'展开版 ':'交互版 ')+colorScheme+' '+msg)
          lowest = Math.min(lowest,report.lowest ?? Infinity)
        }
      }
      await page.close()
    }
  } finally { await browser.close() }
  if (errors.size) throw Error([...errors].join('\n'))
  console.log(trip.days.length+' 天，'+trip.days.reduce((n,d)=>n+d.pois.length,0)+' 站，'+
    (flat?'双版本':'交互预览')+'，系统亮色与深色通过'+(isFinite(lowest)?'，提示文字最低对比度 '+lowest.toFixed(2)+':1':''))
}
run().catch(e=>{console.error(e.message);process.exitCode=1})
