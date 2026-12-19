      let amapSdk, leafletStyle, leafletScript, mapGeneration = 0;
      let disposeMap = () => {};

      function loadMapAsset(url, { style = false, integrity, timeout = 8000 } = {}) {
        return new Promise((resolve, reject) => {
          const node = document.createElement(style ? 'link' : 'script');
          const fail = () => {
            clearTimeout(timer);
            node.remove();
            reject(new Error('地图资源暂不可用'));
          };
          const timer = setTimeout(fail, timeout);
          node.onload = () => {
            clearTimeout(timer);
            // Keep the stylesheet, but the evaluated script need not stay in the DOM.
            if (!style) node.remove();
            resolve();
          };
          node.onerror = fail;
          if (integrity) {
            node.integrity = integrity;
            node.crossOrigin = 'anonymous';
          }
          if (style) {
            node.rel = 'stylesheet';
            node.href = url;
          } else {
            node.async = true;
            node.src = url;
          }
          document.head.append(node);
        });
      }

      // A published route opts in only at its own HTTPS project root. A copied
      // page must never mix site credentials with a visitor's own settings.
      const amapSite = document.querySelector('meta[name="travel-amap-site"]')?.content;
      let siteRequest, siteSecurity, amapVersion = '2.0';
      async function setupAmapSite() {
        if (!amapSite || siteSecurity || !navigator.onLine || window.top !== window.self ||
            location.protocol !== 'https:' || amapSite !== new URL('../', location.href).href ||
            !amapSite.startsWith(location.origin + '/')) return;
        if (!siteRequest) {
          siteRequest = wxFetch(amapSite + 'amap-site.json',
            { mode: 'same-origin', referrerPolicy: 'no-referrer' }, 7500)
            .then(({ data: c }) => {
              if (c?.site !== amapSite || typeof c.key !== 'string' || !/^[a-f0-9]{32}$/i.test(c.key)) return;
              // Public test mode must be explicitly provisioned outside the renderer.
              if (typeof c.securityJsCode === 'string' && /^[a-f0-9]{32}$/i.test(c.securityJsCode) &&
                  c.securityJsCode !== c.key && !('serviceHost' in c)) {
                siteSecurity = { securityJsCode: c.securityJsCode };
              } else if (!('securityJsCode' in c) && typeof c.serviceHost === 'string' &&
                         /^https:\/\/[a-z0-9.-]+(?:\/[a-z0-9_-]+)*\/_AMapService$/i.test(c.serviceHost)) {
                siteSecurity = { serviceHost: c.serviceHost };
              } else return;
              // Some networks load 2.0's markers but block the vector basemap.
              if (c.version === '1.4.15') amapVersion = c.version;
              window.AMAP_KEY = c.key;
            }).catch(() => {}).finally(() => { siteRequest = null; });
        }
        await siteRequest;
      }

      // Shared with the weather comparison, including when the map is collapsed.
      function loadAmapSdk() {
        const key = String(window.AMAP_KEY || '').trim();
        if (!key || !navigator.onLine) return Promise.reject(new Error('高德未配置或当前离线'));
        if (window.AMap?.Map) return Promise.resolve(window.AMap);
        if (!amapSdk) {
          if (siteSecurity) window._AMapSecurityConfig = siteSecurity;
          else try {
            const code = sessionStorage.getItem('travel_amap_session_js');
            if (code) window._AMapSecurityConfig = { securityJsCode: code };
          } catch {}
          const url = new URL('https://webapi.amap.com/maps');
          url.search = new URLSearchParams({ v: amapVersion, key, plugin: 'AMap.Scale,AMap.ToolBar' });
          const started = Date.now();
          amapSdk = loadMapAsset(url.href, { timeout: 14000 }).catch(error => {
            // Retry a fast transport failure once. Never duplicate a slow script.
            if (!amapSite || !navigator.onLine || window.AMap || Date.now() - started >= 5000) throw error;
            return loadMapAsset(url.href, { timeout: 9000 });
          }).then(() => {
            if (!window.AMap?.Map) throw new Error('高德未返回地图组件');
            return window.AMap;
          }).catch(error => {
            amapSdk = null;
            throw error;
          });
        }
        return amapSdk;
      }

      // Keep each verified asset across retries if only its counterpart failed.
      function leafletAsset(name, options) {
        const path = 'leaflet@1.9.4/dist/' + name;
        return loadMapAsset('https://cdn.jsdelivr.net/npm/' + path, options).catch(error => {
          if (!navigator.onLine) throw error;
          return loadMapAsset('https://unpkg.com/' + path, options);
        });
      }
      async function loadStreetSdk() {
        if (!leafletStyle) {
          leafletStyle = leafletAsset('leaflet.css', {
            style: true, integrity: 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY='
          }).catch(error => { leafletStyle = null; throw error; });
        }
        if (!leafletScript) {
          leafletScript = leafletAsset('leaflet.js', {
            integrity: 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo='
          }).then(() => {
            if (!window.L?.map) throw new Error('街图未返回地图组件');
            return window.L;
          }).catch(error => { leafletScript = null; throw error; });
        }
        const [, sdk] = await Promise.all([leafletStyle, leafletScript]);
        return sdk;
      }

      // GCJ-02 to approximate WGS 84 for display on OpenStreetMap. AMap and
      // navigation continue to use the original coordinates.
      function streetCoords([lng, lat]) {
        if (lng < 72.004 || lng > 137.8347 || lat < 0.8293 || lat > 55.8271) return [lat, lng];
        const x = lng - 105, y = lat - 35, rad = Math.PI / 180;
        const sin = value => Math.sin(value * Math.PI);
        const wave = (20 * sin(6 * x) + 20 * sin(2 * x)) * 2 / 3;
        const dx = 300 + x + 2 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x)) + wave +
          (20 * sin(x) + 40 * sin(x / 3) + 150 * sin(x / 12) + 300 * sin(x / 30)) * 2 / 3;
        const dy = -100 + 2 * x + 3 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x)) + wave +
          (20 * sin(y) + 40 * sin(y / 3) + 160 * sin(y / 12) + 320 * sin(y / 30)) * 2 / 3;
        const eccentricity = 6.693421622965943e-3, radius = 6378245;
        const phi = lat * rad, scale = 1 - eccentricity * Math.sin(phi) ** 2, root = Math.sqrt(scale);
        return [
          lat - dy * scale * root / (radius * (1 - eccentricity) * rad),
          lng - dx * root / (radius * Math.cos(phi) * rad)
        ];
      }

      function mapCoords(stop) {
        const p = poiCoords(stop);
        if (!p || !Number.isFinite(p.lng) || !Number.isFinite(p.lat) ||
            Math.abs(p.lng) > 180 || Math.abs(p.lat) > 90 || (!p.lng && !p.lat)) return null;
        return [p.lng, p.lat];
      }

      function mapDistance([lng1, lat1], [lng2, lat2]) {
        const lngScale = Math.cos((lat1 + lat2) * Math.PI / 360);
        return Math.hypot((lng1 - lng2) * lngScale, lat1 - lat2) * 111;
      }

      function nearbyMapStops(stops) {
        const all = stops.filter(stop => stop.coords);
        const visits = all.filter(stop => !stop.hotel);
        if (visits.length < 3) return all;
        const nearby = visits.map(stop => visits.filter(other => mapDistance(stop.coords, other.coords) < 14))
          .sort((a, b) => b.length - a.length)[0];
        if (nearby.length < 2 || nearby.length === visits.length ||
            !visits.some(stop => mapDistance(stop.coords, nearby[0].coords) > 40)) return all;
        return [
          ...nearby,
          ...all.filter(stop => stop.hotel && mapDistance(stop.coords, nearby[0].coords) < 14)
        ];
      }

      // Move crowded markers on the screen without changing their stored coordinates.
      function spreadMapMarkers(canvas, icons, selected) {
        const frame = canvas.getBoundingClientRect(), placed = [], leaders = [];
        const obstacles = [...canvas.querySelectorAll(
          '.amap-logo,.amap-copyright,.amap-scalecontrol,.amap-toolbar,.amap-toolbar-box,' +
          '.leaflet-control-attribution,.leaflet-control-zoom'
        )].map(control => control.getBoundingClientRect()).filter(r => r.width && r.height);
        icons.forEach(icon => {
          icon.style.translate = '';
          icon.classList.remove('map-shifted');
        });
        const ordered = [...icons].sort((a, b) => Number(b.dataset.mapIndex === selected) -
          Number(a.dataset.mapIndex === selected));
        for (const icon of ordered) {
          const bounds = icon.getBoundingClientRect();
          const x = (bounds.left + bounds.right) / 2, y = (bounds.top + bounds.bottom) / 2;
          if (!bounds.width || x < frame.left || y < frame.top || x > frame.right || y > frame.bottom) continue;
          let position;
          for (let radius = 0; radius <= 108 && !position; radius += 6) {
            for (let step = 0; step < (radius ? 24 : 1); step++) {
              const angle = (step * 5 % 24) * Math.PI / 12;
              const left = x + Math.round(radius * Math.cos(angle));
              const top = y + Math.round(radius * Math.sin(angle));
              if (left < frame.left + 18 || left > frame.right - 18 ||
                  top < frame.top + 18 || top > frame.bottom - 18) continue;
              if (obstacles.some(r => left >= r.left - 17 && left <= r.right + 17 &&
                                      top >= r.top - 17 && top <= r.bottom + 17)) continue;
              // Reserve the 30px hit box plus the selected outline, including diagonal neighbours.
              if (placed.some(p => Math.abs(left - p.left) < 35 && Math.abs(top - p.top) < 35)) continue;
              position = { left, top };
              break;
            }
          }
          if (!position) continue;
          placed.push(position);
          const dx = position.left - x, dy = position.top - y;
          if (!dx && !dy) continue;
          icon.style.translate = `${dx}px ${dy}px`;
          icon.style.setProperty('--map-angle', Math.atan2(-dy, -dx) + 'rad');
          icon.classList.add('map-shifted');
          leaders.push({ icon, position, dx, dy });
        }
        for (const { icon, position, dx, dy } of leaders) {
          const length = Math.hypot(dx, dy);
          const ux = -dx / length, uy = -dy / length;
          let end = length;
          for (const p of placed) {
            const x = p.left - position.left, y = p.top - position.top;
            const along = x * ux + y * uy, offset = Math.abs(x * uy - y * ux);
            if (along > 0 && offset < 17) end = Math.min(end, along - Math.sqrt(289 - offset ** 2));
          }
          icon.style.setProperty('--map-lead', Math.max(0, end - 14) + 'px');
        }
      }

      function mapIsOpen() {
        return document.getElementById('map-section-toggle')?.getAttribute('aria-expanded') === 'true';
      }

      function setMapCollapsed(collapsed) {
        const section = document.getElementById('map-section');
        const toggle = document.getElementById('map-section-toggle');
        section.classList.toggle('is-collapsed', collapsed);
        toggle.setAttribute('aria-expanded', String(!collapsed));
        document.getElementById('map-panel').inert = collapsed;
        try { localStorage.setItem(`${tripSlug()}_map_collapsed`, collapsed ? '1' : '0'); } catch {}
      }

      function initMapCollapse() {
        const button = document.getElementById('map-section-toggle');
        let collapsed = false;
        try { collapsed = localStorage.getItem(`${tripSlug()}_map_collapsed`) === '1'; } catch {}
        setMapCollapsed(collapsed);
        button.addEventListener('click', () => {
          setMapCollapsed(mapIsOpen());
          if (mapIsOpen()) updateMap(currentDay);
          else {
            mapGeneration++;
            disposeMap();
            document.getElementById('map').replaceChildren();
          }
        });
      }

      function initMap() {
        window.addEventListener('hashchange', e => {
          if ([e.oldURL, e.newURL].some(url => new URL(url).hash === '#map-setup') && mapIsOpen())
            updateMap(currentDay);
        });
        for (const event of ['online', 'offline']) {
          window.addEventListener(event, () => { if (mapIsOpen()) updateMap(currentDay); });
        }
      }

      function mapStation(point, index, hotel = false) {
        const idx = hotel ? null : Number.isSafeInteger(point.idx) ? point.idx : index + 1;
        const name = String(point.name || (hotel ? '酒店' : '行程站点'));
        return {
          idx, hotel, name, siteOnly: point.site_only === true, key: hotel ? 'hotel' : String(idx),
          time: String(point.time || '时间待定'), coords: mapCoords(point),
          navi: String(naviPlaceName(point) || name),
          color: CAT_COLORS[hotel ? 'hotel' : point.cat] || '#384d56'
        };
      }

      // Keep the choice for this trip in this tab. A failed load never changes the preference.
      const choiceKey = tripSlug() + '_basemap';
      let preferStreets = false;
      try { preferStreets = sessionStorage.getItem(choiceKey) === 'osm'; } catch {}
      function updateMap(dayIdx, restore = null) {
        const day = D.days[dayIdx - 1];
        if (!day) return;
        const box = document.getElementById('map'), generation = ++mapGeneration;
        const valid = () => generation === mapGeneration && mapIsOpen();
        disposeMap();
        disposeMap = () => {};
        const stops = (day.pois || []).flatMap((p,i) => {
          const stop = mapStation(p,i);
          if (p.nav_name && p.waypoints?.length) stop.name=p.nav_name;
          return [stop,...(p.waypoints||[]).map((v,j)=>{
            const key=stop.idx+'.'+(j+1);
            return {...mapStation({...v,time:p.time,cat:p.cat},i),key,idx:key,parent:stop.idx};
          })];
        });
        document.querySelector('.map-section-hint').textContent = `D${day.day} · ${stops.length} 站`;
        box.replaceChildren();
        box.dataset.provider = 'offline';
        if (!mapIsOpen()) return;

        if (mapCoords(D.hotel)) stops.push(mapStation(D.hotel, 0, true));
        const all = stops.filter(stop => stop.coords), nearby = nearbyMapStops(stops);
        let view, selected = null, visible = restore?.all ? all : nearby;
        const allowSetup = !amapSite && (location.protocol === 'file:' || location.hash === '#map-setup');
        box.innerHTML = `<div class="map-layout">
          <div><div class="map-provider"><strong data-map-brand>行程站点</strong><div>
            <button type="button" class="map-action" data-map-switch hidden>切换到 OpenStreetMap</button>
            <button type="button" class="map-action" data-map-fit hidden>看全程</button>
            <button type="button" class="map-action" data-map-retry hidden>重试</button>
          </div></div><div class="map-canvas" role="region" aria-label="当天行程地图" hidden></div>
          <p class="map-status" role="status"></p></div>
          <ol class="map-stations">${stops.map(stop => `<li class="map-station">
            <button type="button" class="map-station-name" data-map-stop="${stop.key}" aria-pressed="false"
              ${stop.coords ? '' : 'disabled'}><strong>${stop.hotel ? '住' : stop.idx}</strong><span>${esc(stop.name)}</span></button>
            ${stop.hotel ? '' : `<button type="button" class="map-station-time" data-map-jump="${stop.parent || stop.idx}"
              aria-label="${esc(`查看 ${stop.time} 第 ${stop.idx} 站 ${stop.name} 的行程`)}">${esc(stop.time)} ↓</button>`}
          </li>`).join('')}</ol></div>
          <div class="map-footer"><a data-map-go target="_blank" rel="noopener noreferrer" hidden></a>
          <details class="map-privacy"><summary>高德服务与隐私</summary>
            <p>地图和区县天气使用高德软件有限公司的高德地图 JavaScript API。加载时会向高德发送网络地址、浏览器信息和行程站点坐标或区县代码，用于显示底图和查询天气。路书不申请设备定位。<a href="https://lbs.amap.com/pages/privacy/" target="_blank" rel="noopener noreferrer">高德地图开放平台隐私权政策 ↗</a></p>
          </details>
          ${allowSetup ? `<details class="map-settings"><summary>本机高德凭据</summary>
            <form class="map-key-form">
              <p>使用高德 Web 端 JS API Key，保存在当前浏览器。安全密钥如需填写，仅保存在此标签页会话。</p>
              <label>高德 Web Key <input id="map-key-input" type="password" autocomplete="off" spellcheck="false" maxlength="64"></label>
              <label>JS 安全密钥（可选）<input data-map-security type="password" autocomplete="off" spellcheck="false" maxlength="64"></label>
              <div class="map-key-actions"><button type="submit" class="map-action">应用地图设置</button>
              <button type="button" class="map-action" data-map-forget ${window.AMAP_KEY ? '' : 'hidden'}>清除本机设置</button></div>
              <p role="status" data-map-notice></p>
            </form></details>` : ''}</div>`;

        const get = selector => box.querySelector(selector);
        const canvas = get('.map-canvas'), status = get('.map-status'), brand = get('[data-map-brand]');
        const fit = get('[data-map-fit]'), retry = get('[data-map-retry]'), link = get('[data-map-go]');
        const swap = get('[data-map-switch]');
        const buttons = [...box.querySelectorAll('[data-map-stop]')];
        function setNavigation(stop) {
          if (!stop?.coords || stop.siteOnly) { link.hidden = true; link.removeAttribute('href'); return; }
          const [lng, lat] = stop.coords;
          link.href = `https://uri.amap.com/marker?position=${lng},${lat}&name=${encodeURIComponent(stop.navi)}&coordinate=gaode&callnative=1`;
          link.textContent = `高德打开 ${stop.hotel ? '' : stop.idx + ' · '}${stop.name} ↗`;
          link.hidden = false;
        }

        function mapStatus() {
          const visits = visible.filter(stop => !stop.hotel).length;
          const distant = visible.length < all.length
            ? `先看附近 ${visits} 站，点「看全程」可查看较远的位置。` : '';
          status.textContent = distant;
        }

        function select(stop, center) {
          selected = stop;
          buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.mapStop === stop?.key)));
          setNavigation(stop || visible[0]);
          if (stop && view) {
            view.select(stop, center);
          }
        }

        buttons.forEach(button => {
          button.onclick = () => select(stops.find(stop => stop.key === button.dataset.mapStop), true);
        });
        for (const button of box.querySelectorAll('[data-map-jump]')) {
          button.onclick = () => {
            const target = document.querySelector(
              `#day-panel .time-block[data-slot-id="d${day.day}-p${button.dataset.mapJump}"]`);
            if (!target) return;
            target.tabIndex = -1;
            target.focus({ preventScroll: true });
            target.scrollIntoView({ block: 'start' });
          };
        }
        fit.onclick = () => {
          visible = all;
          select(null);
          view?.fit(visible);
          mapStatus();
        };
        const restoreView = event => ({key: selected?.key, all: visible === all, focus: event.detail === 0});
        function restoreFocus() {
          if (restore?.focus && document.activeElement === document.body)
            (swap.hidden ? retry : swap).focus({preventScroll:true});
        }
        retry.onclick = event => updateMap(dayIdx, restoreView(event));
        swap.onclick = event => {
          preferStreets = box.dataset.provider === 'amap';
          try { sessionStorage.setItem(choiceKey, preferStreets ? 'osm' : 'amap'); } catch {}
          updateMap(dayIdx, restoreView(event));
        };
        if (allowSetup) {
          const note = get('[data-map-notice]'), input = get('#map-key-input');
          input.placeholder = window.AMAP_KEY ? '本机已配置' : '粘贴高德 Web Key';
          get('.map-key-form').onsubmit = event => {
            event.preventDefault();
            const entered = input.value.trim(), key = entered || window.AMAP_KEY;
            const code = get('[data-map-security]').value.trim();
            if (!/^[a-f0-9]{32}$/i.test(key) || (code && !/^[a-f0-9]{32}$/i.test(code))) {
              note.textContent = '请核对高德 Web Key 和 JS 安全密钥。';
              return;
            }
            try {
              if (entered) localStorage.setItem('amap_web_key', entered);
              if (code) sessionStorage.setItem('travel_amap_session_js', code);
              else if (entered) sessionStorage.removeItem('travel_amap_session_js');
              sessionStorage.removeItem(choiceKey);
              location.reload();
            } catch { note.textContent = '浏览器无法保存配置，请检查存储权限。'; }
          };
          get('[data-map-forget]').onclick = () => {
            try {
              localStorage.removeItem('amap_web_key');
              sessionStorage.removeItem('travel_amap_session_js');
              sessionStorage.removeItem(choiceKey);
              location.reload();
            } catch { note.textContent = '浏览器无法清除地图配置。'; }
          };
          if (location.hash === '#map-setup') get('.map-settings').open = true;
        }
        select(stops.find(stop => stop.key === restore?.key) || null, false);

        function listOnly(text) {
          if (!valid()) return;
          disposeMap();
          view = null;
          box.dataset.provider = 'offline';
          canvas.hidden = true;
          canvas.removeAttribute('aria-busy');
          canvas.replaceChildren();
          brand.textContent = '行程站点';
          status.textContent = text;
          fit.hidden = true;
          retry.hidden = !all.length || !navigator.onLine;
          swap.hidden = !all.length || !navigator.onLine || !window.AMAP_KEY || !preferStreets;
          swap.textContent = '切换到高德地图';
          restoreFocus();
        }

        const icons = new Map();
        for (const stop of all) {
          const dot = document.createElement('span');
          dot.className = 'map-dot';
          dot.textContent = stop.hotel ? '住' : String(stop.idx);
          dot.dataset.mapIndex = stop.key;
          dot.title = `${dot.textContent} · ${stop.name}`;
          dot.style.setProperty('--map-color', stop.color);
          icons.set(stop, dot);
        }
        let animation = 0;
        function layout() {
          cancelAnimationFrame(animation);
          animation = requestAnimationFrame(() => {
            if (valid()) spreadMapMarkers(canvas, [...icons.values()], selected?.key);
          });
        }

        function track(destroy) {
          let active = true;
          const teardown = () => {
            if (!active) return;
            active = false;
            cancelAnimationFrame(animation);
            try { destroy(); } catch (_) { /* The provider may already have released its view. */ }
          };
          disposeMap = teardown;
          return teardown;
        }

        function mount(adapter, provider) {
          view = adapter;
          box.dataset.provider = provider;
          canvas.removeAttribute('aria-busy');
          brand.textContent = provider === 'amap' ? '高德地图' : 'OpenStreetMap';
          swap.hidden = !window.AMAP_KEY;
          swap.textContent = provider === 'amap' ? '切换到 OpenStreetMap' : '切换到高德地图';
          fit.hidden = all.length < 2;
          if (selected) view.select(selected, true);
          else view.fit(visible);
          mapStatus();
          restoreFocus();
        }

        function paintSelection(stop) {
          for (const [pin, icon] of icons) icon.classList.toggle('map-selected', pin === stop);
        }

        async function mountAmap() {
          const A = await loadAmapSdk();
          if (!valid()) return;
          const container = document.createElement('div');
          container.className = 'map-amap';
          canvas.replaceChildren(container);
          const amap = new A.Map(container, {
            zoom: 13, center: visible[0].coords, viewMode: '2D',
            scrollWheel: false, resizeEnable: true, animateEnable: false
          });
          const teardown = track(() => amap.destroy());
          try {
            await new Promise((resolve, reject) => {
              const finish = callback => () => { clearTimeout(timer); callback(); };
              const timer = setTimeout(reject, 8500);
              amap.on('complete', finish(resolve));
              amap.on('error', finish(reject));
            });
            if (!valid()) { teardown(); return; }
            const marks = new Map(all.map(stop => {
              const marker = new A.Marker({ position: stop.coords, content: icons.get(stop), title: stop.name,
                anchor: 'top-left', offset: new A.Pixel(-15, -15) });
              marker.on('click', () => select(stop, false));
              return [stop, marker];
            }));
            amap.add([...marks.values()]);
            if (A.Scale) amap.addControl(new A.Scale());
            if (A.ToolBar) amap.addControl(new A.ToolBar({ position: 'LT', liteStyle: true, locate: false }));
            const resize = new ResizeObserver(layout);
            resize.observe(canvas);
            // AMap can insert and position its markers after the first fit, without a moveend.
            // Ignore our own dot offsets so the layout cannot trigger itself.
            const positions = new MutationObserver(records => {
              if (records.some(r => r.type === 'childList' || r.target.matches('.amap-marker,.amap-marker-content')))
                layout();
            });
            positions.observe(container, {childList:true, subtree:true, attributes:true, attributeFilter:['style']});
            track(() => { positions.disconnect(); resize.disconnect(); teardown(); });
            amap.on('moveend', layout);
            amap.on('zoomend', layout);
            mount({
              fit(items) {
                paintSelection(null);
                if (items.length === 1) {
                  amap.setZoomAndCenter(15, items[0].coords, true);
                } else {
                  amap.setFitView(items.map(stop => marks.get(stop)), true, [45, 45, 45, 45], 16);
                }
                layout();
              },
              select(stop, center) {
                paintSelection(stop);
                for (const [pin, marker] of marks) marker.setzIndex?.(pin === stop ? 300 : 100);
                if (center) amap.setZoomAndCenter(Math.max(15, amap.getZoom()), stop.coords, true);
                layout();
              }
            }, 'amap');
          } catch (error) {
            teardown();
            throw error;
          }
        }

        async function mountStreets() {
          const L = await loadStreetSdk();
          if (!valid()) return;
          canvas.replaceChildren();
          const leaflet = L.map(canvas, { scrollWheelZoom: false, minZoom: 2, maxZoom: 18,
            fadeAnimation: false, zoomAnimation: false, markerZoomAnimation: false });
          track(() => leaflet.remove());
          leaflet.attributionControl.setPrefix(false);
          const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
            maxZoom: 18,
            attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors'
          });
          let receivedTiles = false;
          tiles.on('tileload', () => { receivedTiles = true; });
          tiles.on('load', () => {
            // Leaflet still touches its map in the same tile callback.
            if (!receivedTiles) queueMicrotask(() => {
              if (valid() && !receivedTiles) listOnly('OpenStreetMap 底图暂不可用。');
            });
          });
          tiles.addTo(leaflet);
          const points = new Map(all.map(stop => [stop, streetCoords(stop.coords)]));
          const marks = new Map(all.map(stop => [
            stop, L.marker(points.get(stop), {
              title: stop.name,
              icon: L.divIcon({ className: 'map-street-marker', html: icons.get(stop),
                iconSize: [30, 30], iconAnchor: [15, 15] })
            }).addTo(leaflet).on('click', () => select(stop, false))
          ]));
          leaflet.on('moveend zoomend resize', layout);
          const resize = new ResizeObserver(() => { leaflet.invalidateSize({ pan: false }); layout(); });
          resize.observe(canvas);
          track(() => { resize.disconnect(); leaflet.remove(); });
          mount({
            fit(items) {
              paintSelection(null);
              leaflet.fitBounds(items.map(stop => points.get(stop)), { padding: [42, 42], maxZoom: 15, animate: false });
              layout();
            },
            select(stop, center) {
              paintSelection(stop);
              for (const [pin, marker] of marks) marker.setZIndexOffset(pin === stop ? 1000 : 0);
              // When switching with a selected stop, Leaflet has not fitted bounds yet.
              if (center) leaflet.setView(points.get(stop), Math.max(15, leaflet.getZoom() ?? 15), { animate: false });
              layout();
            }
          }, 'osm');
        }

        async function loadMap() {
          if (!all.length) { listOnly('当天暂无可定位的坐标。点时间可查看行程。'); return; }
          if (!navigator.onLine) { listOnly('当前离线。点时间可查看行程，联网后可查看地图。'); return; }
          status.textContent = '地图加载中…';
          canvas.hidden = false;
          canvas.setAttribute('aria-busy', 'true');
          await setupAmapSite();
          if (!valid()) return;
          if (window.AMAP_KEY && !preferStreets) {
            try { await mountAmap(); return; }
            catch {
              if (!valid()) return;
              disposeMap();
              canvas.replaceChildren();
              status.textContent = '正在加载 OpenStreetMap…';
            }
          }
          try { await mountStreets(); }
          catch { listOnly('在线地图暂不可用。'); }
        }
        loadMap();
      }
