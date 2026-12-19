const {test} = require('node:test');
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {existsSync} = require('node:fs');
const {resolve} = require('node:path');

const root = resolve(__dirname, '..');
const runtime = resolve(require('node:os').homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
const {chromium} = require(require.resolve('playwright', {paths: [root, runtime]}));
const {createHash} = require('node:crypto');
const integrity = body => 'sha256-' + createHash('sha256').update(body).digest('base64');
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
      // Legacy SDK can attach the marks later without another zoom or move event.
      for (const m of markers) m.content.remove();
      setTimeout(() => {
        for (const m of markers) this.el.append(m.content);
      }, 130);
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
  // Use the mock assets' own SRI hashes so the production loader also checks both in this test.
  const streets = `
    window.L = {
      map(el) {
        return {el, remove() { el.replaceChildren(); }, attributionControl:{setPrefix(){}},
          on(){}, invalidateSize(){}, fitBounds(){this.zoom=13;}, getZoom(){return this.zoom;},
          setView(point,zoom){
            if (!Number.isFinite(zoom)) throw Error('Invalid first zoom');
            this.zoom=zoom; window.streetZoom=zoom; window.streetCenter=point;
          }};
      },
      tileLayer(){return {on(){},addTo(){}};},
      divIcon(options){return options;},
      marker(point, {icon}) {
        return {addTo(map){map.el.append(icon.html);return this;},on(){return this;},setZIndexOffset(){}};
      }
    };
`;
  const css = '.leaflet-container { overflow: hidden }';
  let serveStreets = false, servedScripts = 0;
  const pageHtml = execFileSync('python3', ['-B', '-c', fixtures],
    {cwd: root, encoding: 'utf8', maxBuffer: 12_000_000})
    .replace(/(leaflet\.css',[^}]+integrity: ')[^']+/, '$1' + integrity(css))
    .replace(/(leaflet\.js',[^}]+integrity: ')[^']+/, '$1' + integrity(streets));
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
    if (url.hostname === 'unpkg.com') {
      const style = url.pathname.endsWith('.css');
      if (style && !serveStreets) return route.abort();
      if (!style) servedScripts++;
      return route.fulfill({contentType: style ? 'text/css' : 'text/javascript',
        headers:{'access-control-allow-origin':'*'}, body:style ? css : streets});
    }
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
  assert.ok(await box.locator('[data-map-switch]').isHidden());
  assert.equal(await box.locator('[data-map-stop]').count(), 4);
  assert.ok(!requested.includes('webapi.amap.com'));
  await box.locator('[data-map-stop="2"]').click();
  assert.match(await box.locator('[data-map-go]').getAttribute('href'), /position=104.05,30.65/);
  await box.locator('[data-map-jump="2"]').click();
  assert.equal(await page.evaluate(() => document.activeElement.dataset.slotId), 'd1-p2');

  // A locally supplied key can service weather comparison even with the map folded.
  await page.waitForFunction(()=>window.L?.map !== undefined);
  await page.locator('#map-section-toggle').click();
  await page.evaluate(key => localStorage.setItem('amap_web_key', key), fakeKey);
  await page.reload();
  await page.waitForFunction(() => window.fixtureMap?.weather > 0);
  assert.equal(await page.locator('#map-section-toggle').getAttribute('aria-expanded'), 'false');
  assert.equal(await box.locator('.map-dot').count(), 0);
  await page.locator('#map-section-toggle').click();
  await page.locator('#map[data-provider=amap]').waitFor();
  const marks = box.locator('.map-dot:visible');
  await marks.first().waitFor();
  assert.deepEqual(await marks.allTextContents(), ['1', '2', '住']);
  assert.equal(requested.filter(host => host === 'webapi.amap.com').length, 1);
  await page.waitForFunction(() => document.querySelectorAll('.map-shifted').length >= 2);
  const swap = box.locator('[data-map-switch]');
  assert.equal(await swap.count(), 1);
  assert.equal(await box.locator('.map-footer > [data-map-switch]').count(), 1);
  assert.equal(await box.locator('.map-provider [data-map-switch], .map-privacy').count(), 0);
  for (const width of [320, 390, 412, 1280]) {
    await page.setViewportSize({width, height: 850});
    // Wait for ResizeObserver and the scheduled marker layout, not the previous viewport's offsets.
    await page.evaluate(() => new Promise(done => requestAnimationFrame(() =>
      requestAnimationFrame(() => requestAnimationFrame(done)))));
    await page.waitForFunction(() => {
      const dots = [...document.querySelectorAll('#map .map-dot')].map(e=>e.getBoundingClientRect()).filter(r=>r.width);
      const scale = document.querySelector('#map .amap-scalecontrol').getBoundingClientRect();
      const overlap = (a,b)=>a.left<b.right && b.left<a.right && a.top<b.bottom && b.top<a.bottom;
      const swap = document.querySelector('#map [data-map-switch]');
      const button = swap.getBoundingClientRect(), link = document.querySelector('#map [data-map-go]').getBoundingClientRect();
      const style = getComputedStyle(swap), triangle = getComputedStyle(swap,'::before');
      return button.height >= 24 && button.right <= innerWidth && !overlap(button,link) &&
        style.borderTopWidth === '0px' && parseFloat(triangle.borderLeftWidth)>0 &&
        triangle.borderLeftColor === style.color && dots.length===3 && dots.every((r,i)=>!overlap(r,scale) && dots.slice(i+1).every(p=>!overlap(r,p))) &&
        document.documentElement.scrollWidth<=innerWidth+1;
    });
  }
  await box.locator('[data-map-fit]').click();
  assert.deepEqual(await marks.allTextContents(), ['1', '2', '3', '住']);
  await box.locator('[data-map-stop="3"]').click();
  assert.equal(await box.locator('[data-map-stop="3"]').getAttribute('aria-pressed'), 'true');
  assert.deepEqual(await page.evaluate(() => window.fixtureMap.centers.at(-1)), [105.05, 31.65]);

  assert.equal(await box.locator('.map-settings,[data-map-settings]').count(), 0);
  assert.equal(await swap.innerText(), '切换到 OpenStreetMap');
  const destination = await box.locator('[data-map-go]').getAttribute('href');
  // Both stylesheet sources fail while the script loads. The selected stop and a way back to AMap must survive failure.
  await swap.click();
  await box.getByRole('status').filter({hasText: /在线地图暂不可用/}).waitFor();
  assert.equal(await box.locator('[data-map-go]').getAttribute('href'), destination);
  await page.waitForFunction(()=>window.L?.map !== undefined);
  const loadedScripts = servedScripts;
  await swap.click();
  await page.locator('#map[data-provider=amap]').waitFor();
  assert.equal(await box.locator('[data-map-stop="3"]').getAttribute('aria-pressed'), 'true');
  serveStreets = true;
  await swap.press('Enter');
  await page.locator('#map[data-provider=osm]').waitFor();
  assert.equal(await swap.innerText(), '切换到高德地图');
  assert.equal(await box.locator('.map-footer > [data-map-switch]').count(), 1);
  assert.ok(requested.includes('unpkg.com'));
  assert.equal(servedScripts, loadedScripts);
  assert.ok(await swap.evaluate(button => button === document.activeElement));
  assert.equal(await box.locator('[data-map-go]').getAttribute('href'), destination);
  assert.equal(await box.locator('[data-map-stop="3"]').getAttribute('aria-pressed'), 'true');
  assert.equal(await page.evaluate(() => window.streetZoom), 15);
  const [lat, lng] = await page.evaluate(() => window.streetCenter);
  assert.ok(Math.abs(lat - 31.65) < .02 && Math.abs(lng - 105.05) < .02 && lng !== 105.05);
  await page.locator('.tab[data-day="2"]').click();
  await page.locator('#map[data-provider=osm]').waitFor();
  await swap.click();
  await page.locator('#map[data-provider=amap]').waitFor();
  await marks.first().waitFor();
  assert.ok(await box.locator('[data-map-stop="1"]').isDisabled());
  assert.ok(!(await marks.allTextContents()).includes('1'));
  assert.ok(await box.locator('[data-map-jump="1"]').isEnabled());
  await page.context().setOffline(true);
  await page.locator('#map[data-provider=offline]').waitFor();
  assert.ok(await box.getByRole('status').filter({hasText: /当前离线/}).isVisible());
  await page.goto(pageUrl + '#map-setup');
  assert.equal(await box.locator('.map-settings[open]').count(), 1);
  await page.goto(pageUrl + '#day-1');
  assert.equal(await box.locator('.map-settings').count(), 0);
  assert.deepEqual(errors, []);
});

test('hosted map and weather share a direct or proxied SDK and reject unsafe configurations', async t => {
  const html = execFileSync('python3', ['-B','-c',fixtures], {cwd:root,encoding:'utf8',maxBuffer:12_000_000})
    .replace('<!-- AMAP_SITE -->', '<meta name="travel-amap-site" content="https://guide.example.test/">');
  const chrome = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
  const browser = await chromium.launch(existsSync(chrome) ? {executablePath:chrome} : {});
  t.after(() => browser.close());
  const p = await browser.newPage({reducedMotion:'reduce'});
  p.setDefaultTimeout(10000);
  const events = [], errors = [];
  p.on('pageerror',e=>errors.push(e.name));
  await p.clock.setFixedTime(new Date('2026-09-18T09:00:00+08:00'));
  const site = new URL('../',pageUrl).href, securityJsCode = 'c'.repeat(32);
  const serviceHost = 'https://proxy.example.test/_AMapService';
  let config = {site,key:fakeKey,securityJsCode,version:'1.4.15'}, failOnce = false;
  const stored = () => p.evaluate(() => [localStorage.getItem('amap_web_key'),
    sessionStorage.getItem('travel_amap_session_js')]);
  await p.route('**/*', route => {
    const r = route.request(), u = new URL(r.url());
    if (r.isNavigationRequest()) return route.fulfill({contentType:'text/html',body:html});
    if (u.pathname === '/amap-site.json') {
      events.push(u.origin);
      return route.fulfill({json:config});
    }
    if (u.hostname === 'webapi.amap.com') {
      events.push([u.searchParams.get('key')===fakeKey,u.searchParams.get('v')]);
      if (failOnce) { failOnce = false; return route.abort(); }
      return route.fulfill({contentType:'text/javascript',
        body:'window.securityAtLoad = window._AMapSecurityConfig;' + amapFixture});
    }
    return route.abort();
  });
  await p.goto(pageUrl+'#map-setup');
  await p.locator('#map[data-provider=amap]').waitFor();
  assert.equal(await p.locator('.map-settings').count(),0);
  assert.equal(await p.locator('[data-map-switch]').innerText(),'切换到 OpenStreetMap');
  await p.waitForFunction(() => window.fixtureMap?.weather > 0);
  assert.deepEqual(await p.evaluate(() => window.securityAtLoad), {securityJsCode});
  assert.deepEqual(await stored(), [null,null]);
  const origin = new URL(site).origin;
  assert.deepEqual(events.splice(0), [origin,[true,'1.4.15']]);

  // The weather comparison can start the SDK while the map is folded.
  await p.locator('#map-section-toggle').click();
  await p.evaluate(() => {
    localStorage.setItem('amap_web_key','d'.repeat(32));
    sessionStorage.setItem('travel_amap_session_js','e'.repeat(32));
  });
  config = {site,key:fakeKey,serviceHost};
  failOnce = true;
  await p.reload();
  await p.waitForFunction(() => window.fixtureMap?.weather > 0);
  assert.equal(await p.locator('#map-section-toggle').getAttribute('aria-expanded'),'false');
  assert.deepEqual(await p.evaluate(() => window.securityAtLoad), {serviceHost});
  await p.locator('#map-section-toggle').click();
  await p.locator('#map[data-provider=amap]').waitFor();
  assert.deepEqual(events.splice(0), [origin,[true,'2.0'],[true,'2.0']]);
  assert.deepEqual(await stored(), ['d'.repeat(32),'e'.repeat(32)]);

  // A bad site file never falls back to a visitor's unrelated credentials.
  const unavailable = p.locator('#map .map-status').filter({hasText:/不可用/});
  for (config of [{site,key:fakeKey,serviceHost:'http://bad.test/_AMapService'},
                  {site,key:fakeKey,securityJsCode,serviceHost},{site,key:fakeKey},
                  {site:'https://wrong.test/',key:fakeKey,serviceHost}]) {
    await p.reload();
    await unavailable.waitFor();
    assert.ok(events.includes(origin));
    assert.ok(events.splice(0).every(event => event === origin));
  }
  for (const mirror of [site+'wrong/map/','https://copy.example.test/map/']) {
    await p.goto(mirror);
    await unavailable.waitFor();
  }
  assert.deepEqual(events,[]);
  assert.deepEqual(errors,[]);
});
