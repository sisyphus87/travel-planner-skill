const {test} = require('node:test');
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {existsSync} = require('node:fs');
const {resolve} = require('node:path');

const root = resolve(__dirname, '..');
const runtime = resolve(require('node:os').homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
const {chromium} = require(require.resolve('playwright', {paths: [root, runtime]}));
const pageUrl = 'https://guide.example.test/map/';
const fakeKey = 'a123456789abcdef'.repeat(2);

const fixtures = `
import json
from pathlib import Path
import sys
sys.path.insert(0, "scripts")
from render_html import inject_trip_data
trip=json.loads(Path("examples/chengdu-2026-09-18.json").read_text())
trip["days"][0]["center"]=[104.05,30.65]
trip["days"][0]["pois"][0].update(lng=104.05,lat=30.65)
p=trip["days"][0]["pois"][1]
p.pop("lng",None)
p.pop("lat",None)
p["location"]=[104.05,30.65]
trip["days"][0]["pois"][2].update(lng=105.05,lat=31.65)
trip["days"][1]["pois"][0].update(lng=1000,lat=1000)
trip["hotel"].update(lng=104.05,lat=30.65)
print(inject_trip_data(Path("assets/template.html").read_text(),trip))
`;

const amapFixture = `
(() => {
  const stats = window.fixtureMap = {fit:[], centers:[], weather:0};
  class MapView {
    constructor(el) {
      this.el=el; this.events={}; this.markers=[];
      setTimeout(()=>this.events.complete?.(),0);
    }
    on(event,fn) { this.events[event]=fn; }
    add(markers) {
      this.markers=markers;
      for (const m of markers) this.el.append(m.content);
      this.place([]);
    }
    addControl(control) {
      if (!control.kind) return;
      const number = document.createElement('span');
      number.className = 'amap-scalecontrol';
      Object.assign(number.style,{position:'absolute',left:'6px',bottom:'6px',width:'90px',height:'25px'});
      number.textContent = '100 m';
      this.el.append(number);
    }
    place(visible) {
      for (const m of this.markers) {
        const distant=m.coords[0]>105;
        Object.assign(m.content.style,{position:'absolute',left:distant?'75%':'23%',top:distant?'25%':'87%',
          display:distant&&!visible.includes(m)?'none':'grid'});
      }
    }
    setFitView(markers) {
      stats.fit.push(markers.map(m=>m.coords));
      this.place(markers);
    }
    setZoomAndCenter(zoom,center) {
      stats.centers.push(center);
      this.place(this.markers);
    }
    getZoom() { return 15; }
    destroy() { this.el.replaceChildren(); }
  }
  window.AMap = {
    Map:MapView, Pixel:class {},
    Marker:class {
      constructor(init) {this.coords=init.position;this.content=init.content;}
      on(event,fn) {this.content.addEventListener(event,fn);}
      setzIndex() {}
    },
    Scale:class {constructor(){this.kind='scale';}},
    ToolBar:class {},
    plugin(name,fn) { fn(); },
    Geocoder:class {
      getAddress(pt,cb) {cb('complete',{regeocode:{addressComponent:{adcode:'510104'}}});}
    },
    Weather:class {
      getForecast(id,cb){stats.weather++;cb(null,{adcode:id,city:'成都',forecasts:[{
        date:'2026-09-18',dayWeather:'晴',nightWeather:'晴',dayTemp:'25',nightTemp:'17'
      }]});}
      getLive(id,cb){stats.weather++;cb(null,{adcode:id,city:'成都',weather:'晴',temperature:'21',
        reportTime:'2026-09-18 09:00:00'});}
    }
  };
})();
`;

test('street map fallback and AMap numbered stops work through generated itinerary', async t => {
  const pageHtml = execFileSync('python3', ['-B', '-c', fixtures],
    {cwd: root, encoding: 'utf8', maxBuffer: 12_000_000});
  const chrome = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
  const browser = await chromium.launch(existsSync(chrome) ? {executablePath: chrome} : {});
  t.after(() => browser.close());

  const page = await browser.newPage({viewport: {width: 360, height: 850}, reducedMotion: 'reduce'});
  page.setDefaultTimeout(6500);
  const errors = [], requested = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('request', req => requested.push(new URL(req.url()).hostname));
  await page.clock.setFixedTime(new Date('2026-09-18T09:00:00+08:00'));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.hostname === 'guide.example.test')
      return route.fulfill({contentType: 'text/html', body: pageHtml});
    if (url.hostname === 'webapi.amap.com') {
      assert.equal(url.searchParams.get('v'), '2.0');
      assert.equal(url.searchParams.get('key'), fakeKey);
      return route.fulfill({contentType: 'text/javascript', body: amapFixture});
    }
    return route.abort();
  });
  await page.goto(pageUrl);
  const box = page.locator('#map');
  await box.getByRole('status').filter({hasText: /在线地图暂不可用/}).waitFor();
  assert.equal(await box.getAttribute('data-provider'), 'offline');
  assert.equal(await box.locator('[data-map-stop]').count(), 4);
  assert.ok(!requested.includes('webapi.amap.com'));
  await box.locator('[data-map-stop="2"]').click();
  assert.match(await box.locator('[data-map-go]').getAttribute('href'), /position=104.05,30.65/);
  await box.locator('[data-map-jump="2"]').click();
  assert.equal(await page.evaluate(() => document.activeElement.dataset.slotId), 'd1-p2');

  // A locally supplied key can service weather comparison even with the map folded.
  await page.locator('#map-section-toggle').click();
  await page.evaluate(key => localStorage.setItem('amap_web_key', key), fakeKey);
  await page.reload();
  await page.waitForFunction(() => window.fixtureMap?.weather > 0);
  assert.equal(await page.locator('#map-section-toggle').getAttribute('aria-expanded'), 'false');
  assert.equal(await box.locator('.map-dot').count(), 0);
  await page.locator('#map-section-toggle').click();
  await page.locator('#map[data-provider=amap]').waitFor();
  const marks = box.locator('.map-dot:visible');
  assert.deepEqual(await marks.allTextContents(), ['1', '2', '住']);
  assert.equal(requested.filter(host => host === 'webapi.amap.com').length, 1);
  await page.waitForFunction(() => document.querySelectorAll('.map-shifted').length >= 2);
  for (const width of [320, 390, 412, 1280]) {
    await page.setViewportSize({width, height: 850});
    // Wait for ResizeObserver and the scheduled marker layout, not the previous viewport's offsets.
    await page.evaluate(() => new Promise(done => requestAnimationFrame(() =>
      requestAnimationFrame(() => requestAnimationFrame(done)))));
    await page.waitForFunction(() => {
      const dots = [...document.querySelectorAll('#map .map-dot')].map(e=>e.getBoundingClientRect()).filter(r=>r.width);
      const scale = document.querySelector('#map .amap-scalecontrol').getBoundingClientRect();
      const overlap = (a,b)=>a.left<b.right && b.left<a.right && a.top<b.bottom && b.top<a.bottom;
      return dots.length===3 && dots.every((r,i)=>!overlap(r,scale) && dots.slice(i+1).every(p=>!overlap(r,p))) &&
        document.documentElement.scrollWidth<=innerWidth+1;
    });
  }
  await box.locator('[data-map-fit]').click();
  assert.deepEqual(await marks.allTextContents(), ['1', '2', '3', '住']);
  await box.locator('[data-map-stop="3"]').click();
  assert.equal(await box.locator('[data-map-stop="3"]').getAttribute('aria-pressed'), 'true');
  assert.deepEqual(await page.evaluate(() => window.fixtureMap.centers.at(-1)), [105.05, 31.65]);

  await page.locator('.tab[data-day="2"]').click();
  await page.locator('#map[data-provider=amap]').waitFor();
  assert.ok(await box.locator('[data-map-stop="1"]').isDisabled());
  assert.ok(!(await marks.allTextContents()).includes('1'));
  assert.ok(await box.locator('[data-map-jump="1"]').isEnabled());
  await page.context().setOffline(true);
  await page.locator('#map[data-provider=offline]').waitFor();
  assert.ok(await box.getByRole('status').filter({hasText: /当前离线/}).isVisible());
  assert.deepEqual(errors, []);
});
