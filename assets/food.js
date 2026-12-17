// Inlined by the renderer inside the itinerary closure. Reuse the same list on every day.
updateFoodDay = (() => {
  const get = id => document.getElementById(id);
  const root = get('guide-tools'), main = get('food-trigger'), panel = get('food-panel');
  const all = get('fd-all'), day = get('fd-day'), kind = get('fd-kind'), city = get('fd-city');
  const sections = [...panel.querySelectorAll('.fd-city')];
  let along = false, back = null, selected = '', current = 1;

  function filter() {
    day.textContent = 'D' + current + ' 沿线';
    all.setAttribute('aria-pressed', String(!along));
    day.setAttribute('aria-pressed', String(along));
    if (city) city.hidden = along;
    get('fd-heading').textContent = along ? '当天沿线' : city ? '本地美食' : selected + '吃什么';
    let count = 0, searches = 0;
    const matches = el => !kind.value || el.dataset.kind === kind.value;
    for (const section of sections) {
      const here = section.dataset.city === selected;
      let visible = 0, more = 0;
      for (const row of section.querySelectorAll('.fd-row')) {
        row.hidden = !matches(row) || !(along ? row.dataset.days.split(' ').includes(String(current)) : here);
        if (!row.hidden) visible++;
      }
      for (const link of section.querySelectorAll('.fd-extra a')) {
        link.hidden = along || !here || !matches(link);
        if (!link.hidden) more++;
      }
      const extra = section.querySelector('.fd-extra');
      if (extra) extra.hidden = !more;
      section.hidden = !visible && !more;
      section.classList.toggle('fd-cross', along && !!city);
      count += visible;
      searches += more;
    }
    get('fd-count').textContent = !count && searches ? searches + ' 种口味' : count + ' 家店';
    get('fd-empty').hidden = !!(count || searches);
    get('fd-reset').hidden = !along && !kind.value;
  }

  function toggle(open, from = null) {
    panel.hidden = !open;
    main.setAttribute('aria-expanded', String(open));
    if (open) {
      back = from;
      along = !!from;
      kind.selectedIndex = 0;
      filter();
      get('fd-close').textContent = back ? '返回这餐 ↓' : '收起美食 ↑';
      if (back) {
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
  all.onclick = () => { along = false; filter(); };
  day.onclick = () => { along = true; filter(); };
  kind.onchange = filter;
  if (city) city.onchange = () => { selected = city.value; kind.selectedIndex = 0; filter(); };
  get('fd-reset').onclick = () => { kind.selectedIndex = 0; all.click(); all.focus(); };
  get('fd-close').onclick = () => toggle(false);
  root.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !panel.hidden) toggle(false);
  });

  return d => {
    current = d.day;
    const preferred = (d.city || D.city || "").trim();
    const found = sections.find(s => s.dataset.city === preferred)
      || sections.find(s => s.querySelector('.fd-row[data-days~="' + current + '"]'));
    selected = d.city ? preferred : (found || sections[0]).dataset.city;
    if (city) city.value = selected;
    if (back) {
      back = null;
      get('fd-close').textContent = '收起美食 ↑';
    }
    kind.selectedIndex = 0;
    if (!day.hidden) for (const meal of document.querySelectorAll('#day-panel .meal-leg')) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'fd-switch';
      btn.textContent = '换个口味 ↗';
      btn.setAttribute('aria-controls', 'food-panel');
      btn.onclick = () => toggle(true, btn);
      meal.appendChild(btn);
    }
    filter();
  };
})();
