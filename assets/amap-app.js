// Keep the original HTTPS link on desktop. On phones the tap itself opens AMap,
// with no web trampoline, timer or extra tab. Coordinates are already GCJ-02.
(function () {
  const ua=navigator.userAgent;
  const ios=/iPhone|iPad|iPod/i.test(ua) || (/Macintosh/i.test(ua) && navigator.maxTouchPoints>1);
  if(!ios && !/Android/i.test(ua))return;

  function point(value) {
    const [lon,lat,...name]=(value||'').split(',');
    if(!lon?.trim() || !lat?.trim() || !(Math.abs(+lon)<=180 && Math.abs(+lat)<=90))return null;
    return {lon,lat,name:name.join(',')};
  }
  function appLink(url) {
    const args=url.searchParams;
    const base=ios?'iosamap://':'androidamap://';
    const query=new URLSearchParams({sourceApplication:'TravelPlanner',dev:'0'});
    let path;
    if(url.pathname==='/marker'){
      const pos=point(args.get('position'));
      if(!pos)return;
      path=base+'viewMap';
      query.set('lon',pos.lon);
      query.set('lat',pos.lat);
      query.set('poiname',args.get('name')||'目的地');
    }else if(url.pathname==='/navigation'){
      const from=point(args.get('from')),to=point(args.get('to'));
      if(!to || (args.has('from') && !from))return;
      path=ios?'iosamap://path':'amapuri://route/plan/';
      for(const [key,p] of [['s',from],['d',to]])if(p){
        query.set(key+'lon',p.lon);
        query.set(key+'lat',p.lat);
        query.set(key+'name',p.name||(key==='d'?'终点':'起点'));
      }
      const mode=['car','bus','walk','ride'].indexOf(args.get('mode'));
      query.set('t',String(Math.max(0,mode)));
    }else if(url.pathname==='/search' && args.get('keyword')){
      path=base+'poi';
      query.set(ios?'name':'keywords',[args.get('city'),args.get('keyword')].filter(Boolean).join(' '));
    }else return;
    return path+'?'+query.toString().replace(/\+/g,'%20');
  }

  const selector='a[href^="https://uri.amap.com/"]';
  function convert(link){
    const native=appLink(new URL(link.href));
    if(!native)return;
    link.removeAttribute('target');
    link.href=native;
  }
  function scan(node){
    if(node.nodeType!==1)return;
    if(node.matches(selector))convert(node);
    else if(node.localName!=='a')node.querySelectorAll(selector).forEach(convert);
  }
  scan(document.body);
  // Daily plans, station selectors and preparation cards update independently.
  new MutationObserver(changes=>{
    for(const change of changes){
      if(change.type==='attributes'){
        if(change.target.matches(selector))convert(change.target);
      }else change.addedNodes.forEach(scan);
    }
  }).observe(document.body,{subtree:true,childList:true,attributeFilter:['href']});
})();
