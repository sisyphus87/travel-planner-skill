// One collection for the whole trip. Days only suggest a starting city.
updateFoodDay = (() => {
  const get = id => document.getElementById(id);
  const root = get('guide-tools'), main = get('food-trigger'), panel = get('food-panel');
  const kind = get('fd-kind'), city = get('fd-city');
  const sections = [...panel.querySelectorAll('.fd-city')];
  let back = null, active;

  function filter() {
    let count = 0, stores = 0;
    for (const row of active.querySelectorAll('.fd-row')) {
      row.hidden = !!kind.value && row.dataset.kind !== kind.value;
      if (!row.hidden) {
        count++;
        stores += row.querySelectorAll('.fd-store').length;
      }
    }
    get('fd-count').textContent = count + ' 种风味' + (stores ? ' · ' + stores + ' 家店' : '');
  }

  function choose(name) {
    active = sections.find(s => s.dataset.city === name) || sections[0];
    for (const s of sections) s.hidden = s !== active;
    if (city) city.value = active.dataset.city;
    else get('fd-heading').textContent = active.dataset.city + '吃什么';
    const categories = new Set([...active.querySelectorAll('.fd-row')].map(row => row.dataset.kind));
    kind.replaceChildren(new Option('全部类别',''), ...[...categories].map(k => new Option(k,k)));
    kind.hidden = categories.size < 2;
    filter();
  }

  function toggle(open, from = null) {
    panel.hidden = !open;
    main.setAttribute('aria-expanded', String(open));
    if (open) {
      back = from;
      get('fd-close').textContent = back ? '返回这餐 ↓' : '收起美食 ↑';
      if (back) {
        choose(back.closest('.meal-leg').dataset.city);
        main.focus({preventScroll:true});
        root.scrollIntoView({block:'start'});
      }
    } else {
      const target = back?.isConnected ? back : main;
      target.focus({preventScroll:true});
      if (target !== main) target.closest('.meal-leg').scrollIntoView({block:'center'});
      else if (main.getBoundingClientRect().top < 0) root.scrollIntoView({block:'start'});
      back = null;
    }
  }
  main.onclick = () => toggle(panel.hidden);
  kind.onchange = filter;
  if (city) city.onchange = () => choose(city.value);
  get('fd-close').onclick = () => toggle(false);
  root.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !panel.hidden) toggle(false);
  });

  return d => {
    back = null;
    get('fd-close').textContent = '收起美食 ↑';
    const preferred = (d.city || D.city || '').trim();
    if (!active || panel.hidden) choose(preferred);
    for (const meal of document.querySelectorAll('#day-panel .meal-leg')) {
      const name = (meal.dataset.city || preferred).trim();
      if (!sections.some(s => s.dataset.city === name)) continue;
      meal.dataset.city = name;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'fd-switch';
      btn.textContent = '看全城美食 ↗';
      btn.setAttribute('aria-controls', 'food-panel');
      btn.onclick = () => toggle(true, btn);
      meal.appendChild(btn);
    }
  };
})();
