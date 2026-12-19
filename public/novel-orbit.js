/* A separate DOM layer: never paints onto, resizes or transforms the knowledge canvas. */
(() => {
  const panel = document.getElementById('novelOrbit');
  const toggle = document.getElementById('novelOrbitToggle');
  const body = document.getElementById('novelOrbitBody');
  const title = document.getElementById('novelOrbitTitle');
  const status = document.getElementById('novelOrbitStatus');
  const nodes = Object.fromEntries([...panel.querySelectorAll('[data-novel-node]')]
    .map(button => [button.dataset.novelNode,button]));
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const events = new Map();
  const routes = {
    capture: ['chat','draft'], generating: ['draft','engine'],
    draft: ['engine','draft'], conflict: ['engine','draft'], accepted: ['draft','canon']
  };
  const labels = {
    capture:'Задумка сохранена локально. Канон не изменён.',
    generating:'Запрос отправлен. Ждём черновик.',
    draft:'Черновик сцены готов. Канон не изменён.',
    conflict:'Черновик требует проверки. Канон не изменён.',
    accepted:'Часть принята.',
    error:'Действие не завершено. Проверьте сообщение в мастерской.'
  };
  const nodeByKind = {
    capture:'draft', draft:'draft', conflict:'draft',
    generating:'engine', accepted:'canon'
  };
  let active = null, expanded = true, motion = null;
  let rayFrame = 0, pendingMobile = null;
  function setOpen(open) {
    expanded = open;
    body.hidden = !open;
    panel.dataset.open = String(open);
    toggle.setAttribute('aria-expanded',String(open));
    if (!open) { pendingMobile=null; clearRay(); }
  }
  function cardCenter(el) {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    return {x:r.left+r.width/2,y:r.top+r.height/2};
  }
  function clearRay() {
    if (rayFrame) cancelAnimationFrame(rayFrame);
    rayFrame = 0;
    motion?.remove();
    motion = null;
  }
  const svgNode = (tag,attrs) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg',tag);
    for (const [k,v] of Object.entries(attrs)) node.setAttribute(k,String(v));
    return node;
  };
  function animateRay(from,to,kind) {
    clearRay();
    if (!expanded || reduced.matches || document.hidden) return;
    const start = cardCenter(from === 'chat' ? document.getElementById('novelCapture') : nodes[from]);
    const end = cardCenter(nodes[to]);
    if (!end) return;
    // On mobile the composer can already be hidden when the map opens.
    const a = start || (from === 'chat' ? {x:Math.min(innerWidth-14,end.x+120),y:end.y-60} : null);
    if (!a) return;
    const dx = end.x-a.x,dy=end.y-a.y;
    const lift = from === 'chat' ? Math.min(115,Math.max(28,Math.abs(dx)*.16)) : 25;
    const d = `M${a.x},${a.y} C${a.x+dx*.32},${a.y+dy*.2-lift} ${a.x+dx*.73},${end.y-lift} ${end.x},${end.y}`;
    const svg = svgNode('svg',{'class':kind==='conflict' ? 'novel-orbit-ray novel-orbit-ray-alert' : 'novel-orbit-ray','aria-hidden':'true',viewBox:`0 0 ${innerWidth} ${innerHeight}`});
    const glow = svgNode('path',{d,'class':'novel-orbit-glow'});
    const path = svgNode('path',{d});
    const dot = svgNode('circle',{r:3.2,cx:a.x,cy:a.y});
    svg.append(glow,path,dot);
    document.body.append(svg);
    motion = svg;
    const length = path.getTotalLength(), travel = 640, fade = 230;
    path.style.strokeDasharray = `28 ${length+28}`;
    let started;
    function frame(ms) {
      started ??= ms;
      const elapsed = ms-started;
      const progress = Math.min(1,elapsed/travel);
      const point = path.getPointAtLength(length*progress);
      dot.setAttribute('cx',point.x);
      dot.setAttribute('cy',point.y);
      path.style.strokeDashoffset = String(28-length*progress);
      if (elapsed>travel) svg.style.opacity = String(Math.max(0,1-(elapsed-travel)/fade));
      if (elapsed < travel+fade) rayFrame=requestAnimationFrame(frame);
      else clearRay();
    }
    rayFrame = requestAnimationFrame(frame);
  }
  function render(row) {
    panel.hidden = !active;
    if (!active) return;
    const kind = row.kind;
    title.textContent = row.title || 'Активный роман';
    panel.dataset.kind = kind;
    panel.classList.toggle('novel-orbit-alert',kind==='error'||kind==='conflict');
    const chosen = nodeByKind[kind] || row.node || (kind==='error' ? 'engine' : '');
    for (const [name,button] of Object.entries(nodes)) {
      button.dataset.current = String(chosen===name);
      if (chosen===name) button.setAttribute('aria-current','step');
      else button.removeAttribute('aria-current');
    }
    let message = row.message || labels[kind] || 'Работа с романом.';
    if (kind==='accepted' && !row.message && Number.isInteger(row.factCount)) {
      message += ' Фактов обновлено: '+row.factCount+'.';
    }
    status.textContent = message;
  }
  toggle.onclick = () => setOpen(!expanded);
  for (const [node,button] of Object.entries(nodes)) {
    button.onclick = () => {
      if (active) document.dispatchEvent(new CustomEvent('novel-route-open',{detail:{id:active,node}}));
    };
  }
  setOpen(true);
  document.addEventListener('novel-route',event => {
    const next = event.detail;
    if (!next || typeof next.id !== 'string' || !next.id) return;
    if (next.kind==='trash') {
      events.delete(next.id);
      if (active===next.id) {
        active=null; pendingMobile=null; clearRay(); panel.hidden=true;
      }
      return;
    }
    if (next.kind!=='select' && !Object.hasOwn(labels,next.kind)) return;
    if (next.kind==='select') {
      if (active !== next.id) { clearRay(); pendingMobile = null; }
      active = next.id;
      const prior = events.get(active);
      render(prior ? {...prior,title:next.title || prior.title} : next);
      return;
    }
    // A background response must not replace the status of a newly selected novel.
    events.delete(next.id);
    events.set(next.id,next);
    if (events.size>30) events.delete(events.keys().next().value);
    if (!active || next.kind==='capture') {
      if (active!==next.id) clearRay();
      active=next.id;
    }
    if (active!==next.id) return;
    pendingMobile = null;
    render(next);
    if (!Object.hasOwn(routes,next.kind)) {
      if (next.kind==='error') clearRay();
      return;
    }
    const route = routes[next.kind];
    if (panel.getBoundingClientRect().width) animateRay(...route,next.kind);
    else if (expanded && !reduced.matches) pendingMobile = {id:active,route,kind:next.kind,expires:Date.now()+3200};
  });
  const watch = new ResizeObserver(() => {
    if (!pendingMobile || !panel.getBoundingClientRect().width) return;
    const pending = pendingMobile;
    pendingMobile = null;
    if (pending.id===active && Date.now()<pending.expires) animateRay(...pending.route,pending.kind);
  });
  watch.observe(panel);
  const interrupt = () => { pendingMobile=null; clearRay(); };
  window.addEventListener('resize',interrupt);
  reduced.addEventListener('change',interrupt);
  document.addEventListener('visibilitychange',() => { if (document.hidden) interrupt(); });
})();
