(() => {
  'use strict';
  const ns = 'http://www.w3.org/2000/svg';
  let characterRequest = null, characterNotice = '';
  const modes = new Map([['graph','Связи'],['memory','Память'],['growth','Развитие']]);
  const kindLabels = {
    person:'Герой', character:'Герой', place:'Место', location:'Место', object:'Предмет',
    part:'Принятая часть', event:'Событие', topic:'Тема', knowledge:'Знание', fact:'Факт канона', alias:'Имя или псевдоним'
  };
  const matchLabels = {lexical:'По словам', semantic:'По локальному словарю', hybrid:'По словам и смыслу', graph:'По связи в каноне'};
  const ratingLabels = {did_not_fit:'Не подошло', better:'Стало лучше'};
  const stageLabels = {todo:'На проверке', active:'Применяется', dismissed:'Отклонён', undone:'Отменён'};
  const actionLabels = {activate:'Принять урок', dismiss:'Отклонить', undo:'Отменить урок'};
  let view, anchor, body, bar, content, status, tabs, roving;
  let mode = 'graph', graph, memory, growthState, full = false, picked = null, pending = false, error = '', serial = 0;

  function el(tag, value = '', css = '') {
    const node = document.createElement(tag);
    if (value) node.textContent = value;
    if (css) node.className = css;
    return node;
  }
  function svg(tag, attrs, value = '') {
    const node = document.createElementNS(ns,tag);
    for (const [k,v] of Object.entries(attrs)) node.setAttribute(k,String(v));
    if (value) node.textContent = value;
    return node;
  }
  function button(label, fn, disabled = false) {
    const btn = el('button',label,'books-action books-quiet');
    btn.type = 'button'; btn.disabled = disabled; btn.onclick = fn;
    return btn;
  }
  const arr = value => Array.isArray(value) ? value.filter(Boolean) : [];
  const visible = (s,max=42) => Array.from(String(s || '')).slice(0,max).join('');
  const shortened = (s, max=26) => Array.from(String(s || '')).length>max ? visible(s,max-1)+'…' : String(s || '');

  function init() {
    if (anchor) return true;
    anchor = document.getElementById('bookBrain');
    body = document.getElementById('bookBrainBody');
    if (!anchor || !body) { anchor = null; return false; }
    bar = el('div','','brain-switch');
    bar.setAttribute('role','tablist');
    bar.setAttribute('aria-label','Разделы мозга романа');
    status = el('p','','brain-status');
    status.setAttribute('role','status');
    content = el('section','','brain-content');
    content.id = 'bookBrainModePanel';
    content.setAttribute('role','tabpanel');
    tabs = new Map();
    for (const [key,label] of modes) {
      const btn = button(label,()=>setMode(key));
      btn.id = 'bookBrainMode-'+key;
      btn.setAttribute('role','tab');
      btn.setAttribute('aria-controls',content.id);
      btn.onkeydown = event => {
        const keys = [...modes.keys()], index = keys.indexOf(key);
        const next = {ArrowRight:keys[(index+1)%3],ArrowLeft:keys[(index+2)%3],Home:keys[0],End:keys[2]}[event.key];
        if (!next) return;
        event.preventDefault();
        setMode(next);
        tabs.get(next).focus();
      };
      tabs.set(key,btn); bar.append(btn);
    }
    body.replaceChildren(bar,status,content);
    anchor.addEventListener('toggle',()=>{ if (anchor.open) render(); });
    if (typeof ResizeObserver==='function') {
      let narrow;
      new ResizeObserver(()=>{
        const next=body.clientWidth<450;
        if (next!==narrow) { narrow=next; if (mode==='graph' && graph) render(false); }
      }).observe(body);
    }
    return true;
  }
  function setMode(next) {
    mode = next;
    characterRequest=null; characterNotice='';
    error = '';
    render();
  }
  function form() {
    const data = view?.form?.() || {};
    return {prompt:data.prompt || '',pov:data.pov || '',text:data.text || ''};
  }
  async function run(action, args, apply) {
    if (pending || view?.busy || !view?.api) return;
    const token = ++serial, id=view.id;
    pending=true; error=''; render(false);
    try {
      const data = await view.api(action,{id,...args});
      if (token===serial && id===view?.id) apply(data || {});
    } catch (reason) {
      if (token===serial && id===view?.id) error=reason?.message || 'Не удалось прочитать данные романа.';
    } finally {
      if (token===serial && id===view?.id) { pending=false; render(); }
    }
  }
  const expanded = new Set();
  function expandable(key) {
    const details=el('details');
    details.open=expanded.has(key);
    details.ontoggle=()=>{ if (details.isConnected) { if (details.open) expanded.add(key); else expanded.delete(key); } };
    return details;
  }
  function loadGraph() {
    const input=form(), scope=full ? 'book' : 'scene';
    return run('bookGraph',{...input,full},data=>{
      graph={data:data.graph || data,scope,input:JSON.stringify(input)};
      picked=null;
    });
  }
  const normalizeCharacter = value => String(value ?? '').normalize('NFC')
    .toLocaleLowerCase('ru').replace(/ё/g,'е').trim().replace(/\s+/gu,' ');
  function resolveCharacter() {
    if (!characterRequest || pending || view.busy || !view.api) return;
    if (error) {
      characterRequest=null;
      return;
    }
    const input=JSON.stringify(form());
    if (!graph || (graph.scope==='scene' && graph.input!==input)) {
      loadGraph();
      return;
    }
    const evidence = new Set(arr(graph.data.edges)
      .filter(edge=>edge.confirmed===true && Number.isSafeInteger(edge.partId) && edge.partId>0 &&
        Number.isSafeInteger(edge.chapter) && edge.chapter>0 && typeof edge.quote==='string' && edge.quote.trim())
      .flatMap(edge=>[edge.from,edge.to]));
    const hits = new Set(arr(graph.data.nodes)
      .filter(node=>node.kind==='character' && evidence.has(node.id) &&
        normalizeCharacter(node.label)===characterRequest.key)
      .map(node=>node.id));
    if (hits.size===1) {
      picked=hits.values().next().value;
      roving=picked;
      characterRequest=null;
      return;
    }
    if (!hits.size && graph.scope!=='book' && !characterRequest.triedFull) {
      characterRequest.triedFull=true;
      full=true; graph=null; picked=null;
      loadGraph();
      return;
    }
    picked=null; roving=null;
    characterNotice=hits.size>1 ? 'Нашлось несколько героев с таким именем. Показаны связи романа без выбора героя.' :
      'Не нашла подтверждённых связей для этого героя. Можно добавить факт в канон.';
    characterRequest=null;
  }
  function loadMemory() {
    const input=form();
    return run('sceneContext',input,data=>{ memory={data:data.context || data,input:JSON.stringify(input)}; });
  }
  function loadGrowth() {
    return run('bookGrowth',{},data=>{ growthState=data.growth || data; });
  }
  function openSource(ref, text = '') {
    if (!ref || ref.partId==null || !view?.source) return null;
    return button(text || (Number.isSafeInteger(ref.paragraph) ? 'К абзацу' : 'К части-источнику'),
      ()=>view.source(ref),!!view.busy);
  }
  function refList(parent, refs, empty) {
    const list=el('ul','','brain-records');
    for (const ref of arr(refs)) {
      const where=Number.isSafeInteger(ref.chapter) ? 'Глава '+ref.chapter : '';
      const li=el('li');
      const heading=[ref.title || ref.key || (ref.fromLabel && ref.toLabel ? ref.fromLabel+' → '+ref.toLabel+' · '+ref.label : ref.label),where].filter(Boolean).join(' · ');
      if (heading) li.append(el('strong',heading));
      if (ref.match && matchLabels[ref.match]) li.append(el('p',matchLabels[ref.match],'brain-hint'));
      if (ref.reason) li.append(el('p',ref.reason));
      if (ref.quote) {
        const labels={fact:'Запись канона',aftermath:'Записанное последствие',draft_fact:'Черновой факт',draft_text:'Из черновика'};
        const source=labels[ref.sourceType || ref.kind];
        if (source) li.append(el('small',source));
        li.append(el('blockquote',ref.quote));
      }
      if (ref.value) li.append(el('p',ref.value));
      if (typeof ref.current==='boolean') li.append(el('small',ref.current ? 'Действующий факт' : 'Прошлая версия'));
      const link=openSource(ref);
      if (link) li.append(link);
      list.append(li);
    }
    parent.append(list.children.length ? list : el('p',empty,'brain-hint'));
  }
  function mapGraph(data) {
    const all=arr(data.nodes), ids=new Set();
    const unique=all.filter(node=>node.id!=null && !ids.has(node.id) && ids.add(node.id));
    const active=picked ?? (characterNotice ? null : unique[0]?.id);
    const related=arr(data.edges);
    const near=new Set(related.filter(e=>e.from===active || e.to===active).flatMap(e=>[e.from,e.to]));
    const cap=full ? 12 : 8;
    const nodes=[...unique].sort((a,b)=>(b.id===active)-(a.id===active) ||
      Number(near.has(b.id))-Number(near.has(a.id))).slice(0,cap);
    if (unique.length>cap) {
      const field=el('label','Узел карты ','brain-pick');
      const select=el('select');
      const placeholder=el('option','Выберите узел');
      placeholder.value=''; placeholder.disabled=true; select.append(placeholder);
      for (const [i,node] of unique.entries()) {
        const option=el('option',node.label);
        option.value=String(i); select.append(option);
      }
      const index=unique.findIndex(node=>node.id===active);
      select.value=index>=0 ? String(index) : '';
      select.onchange=()=>{
        characterRequest=null; characterNotice='';
        picked=unique[Number(select.value)]?.id;
        render(false);
        content.querySelector('.brain-pick select')?.focus();
      };
      field.append(select); content.append(field);
    }
    const mobile=body.clientWidth<450, cols=mobile ? 2 : 3, width=mobile ? 306 : 510;
    const xy=new Map();
    const rows=Math.ceil(nodes.length/cols) || 1, height=rows*66+12;
    nodes.forEach((node,i)=>{
      const row=Math.floor(i/cols), items=Math.min(nodes.length-row*cols,cols), col=i%cols;
      xy.set(node.id,{x:width/2+(col-(items-1)/2)*(mobile ? 145 : 150),y:40+row*66});
    });
    const edges=related.filter(e=>xy.has(e.from)&&xy.has(e.to)&&e.from!==e.to);
    const map=svg('svg',{viewBox:'0 0 '+width+' '+height,role:'group','aria-label':'Связи персонажей, мест и фактов. Выберите узел для источников.'});
    map.classList.add('brain-map');
    const adjacency=new Set(edges.filter(e=>e.from===active || e.to===active).flatMap(e=>[e.from,e.to]));
    for (const e of edges.slice(0,32)) {
      const a=xy.get(e.from), b=xy.get(e.to);
      const target=svg('line',{x1:a.x,y1:a.y,x2:b.x,y2:b.y,
        class:e.from===active||e.to===active ? 'brain-edge is-active' : 'brain-edge'});
      target.append(svg('title',{},e.label || 'Связь'));
      map.append(target);
    }
    for (const n of nodes) {
      const {x,y}=xy.get(n.id), selected=n.id===active;
      const link=svg('g',{transform:'translate('+x+' '+y+')',tabindex:'0',role:'button',
        'aria-label':n.label,'aria-pressed':String(selected),class:'brain-node'+(selected ? ' is-active' : adjacency.has(n.id) ? ' is-near' : '')});
      link.append(
        svg('title',{},n.label),
        svg('rect',{x:-57,y:-22,width:114,height:44,rx:11}),
        svg('text',{'text-anchor':'middle',y:'-2'},shortened(n.label,20)),
        svg('text',{'text-anchor':'middle',y:'13',class:'brain-node-kind'},shortened(kindLabels[n.kind] || 'Связь',22))
      );
      const select = ()=>{
        characterRequest=null; characterNotice='';
        picked=n.id;
        roving=n.id;
        render(false);
      };
      link.onclick=select;
      link.onkeydown=event=>{
        if (!['Enter',' '].includes(event.key)) return;
        event.preventDefault(); select();
      };
      if (roving===n.id) requestAnimationFrame(()=>{ if (link.isConnected) link.focus(); });
      map.append(link);
    }
    roving=null;
    if (!nodes.length) {
      content.append(el('p','Связей пока нет. Пример факта: «Родство · Королева-мать · Дочь: мать».','brain-hint'));
    } else {
      content.append(map);
      if (all.length>nodes.length || data.truncated) {
        content.append(el('p','Показана часть карты, чтобы подписи оставались читаемыми.','brain-hint'));
      }
      const node=nodes.find(n=>n.id===active);
      if (node) {
        const relations=related.filter(e=>e.from===active || e.to===active);
        content.append(el('h4',node.label));
        refList(content,relations.slice(0,12),'Для этого узла пока нет источников связей.');
        const needle=node.label.toLocaleLowerCase('ru');
        const history=arr(data.history).filter(version=>String(version.key || '').toLocaleLowerCase('ru').includes(needle));
        if (history.length) {
          const details=expandable('node-history:'+active);
          details.append(el('summary','История фактов этого узла'));
          refList(details,history.slice(0,12),'');
          content.append(details);
        }
      }
    }
    const hypotheses=arr(data.hypotheses);
    if (hypotheses.length) {
      const details=expandable('hypotheses');
      details.append(el('summary','Гипотезы · не канон'));
      refList(details,hypotheses.slice(0,8),'');
      content.append(details);
    }
  }
  function renderGraph(autoload) {
    const controls=el('div','','brain-controls');
    const scoped=button(full ? 'Только текущая сцена' : 'Весь роман',()=>{
      characterRequest=null; characterNotice='';
      full=!full; graph=null; picked=null; error=''; render();
    },pending || !!view.busy);
    scoped.setAttribute('aria-pressed',String(full));
    controls.append(scoped);
    const stale=graph && graph.scope==='scene' && graph.input!==JSON.stringify(form());
    if (stale) controls.append(button('Обновить по сцене',loadGraph,pending || !!view.busy));
    else if (!graph && error) controls.append(button('Повторить',loadGraph,pending || !!view.busy));
    content.append(controls);
    if (stale) content.append(el('p','Указание изменилось; показана предыдущая карта.','brain-hint'));
    if (graph) mapGraph(graph.data);
    else if (autoload && !pending && !error && !characterRequest) loadGraph();
  }
  function renderMemory() {
    const data=memory?.data || view.context;
    const stale=memory && memory.input!==JSON.stringify(form());
    content.append(el('h4','Что найдено для сцены'));
    if (stale) content.append(el('p','Указание изменилось; показана предыдущая подборка.','brain-hint'));
    if (data) {
      const refs=arr(data.references);
      const count=data.ragCount ?? data.rag?.count ?? refs.length;
      if (Number.isSafeInteger(count)) content.append(el('p','Найдено фрагментов: '+count+'.','brain-hint'));
      refList(content,refs,'Для текущего указания пока нет найденных фрагментов.');
    } else content.append(el('p','Локальный поиск покажет, какие сцены и источники найдены по указанию.','brain-hint'));
    content.append(button(data ? 'Обновить память сцены' : 'Показать память сцены',loadMemory,pending || !!view.busy));
    const details=expandable('history');
    details.append(el('summary','Как менялся канон'));
    const history=arr((graph?.data || view.graph)?.history);
    if (history.length) refList(details,history.slice(0,30),'');
    else if (graph) details.append(el('p','Подтверждённых изменений канона пока нет.','brain-hint'));
    else details.append(button('Загрузить историю',loadGraph,pending || !!view.busy));
    content.append(details);
  }
  function renderGrowth(autoload) {
    const growth=growthState || view.growth || {};
    const generation=view.generation ?? view.draft?.generation_id, revision=view.revision ?? view.draft?.revision;
    const canRate=Number.isSafeInteger(generation) && Number.isSafeInteger(revision) &&
      (view.draft?.feedback_allowed ?? generation===revision);
    const feedback=arr(growth.feedback).find(row=>row.generation===generation);
    content.append(el('p','Уроки хранятся на компьютере. Только принятые уроки влияют на будущие черновики.','brain-hint'));
    if (!growthState && !view.growth && !pending && autoload && !error) { loadGrowth(); return; }
    if (!growthState && !view.growth && error) content.append(button('Повторить',loadGrowth,pending || !!view.busy));
    if (canRate) {
      if (feedback && !Array.isArray(feedback.rating)) {
        content.append(el('p','Отзыв к этому черновику: '+(ratingLabels[feedback.rating] || 'сохранён')+'.','brain-hint'));
      } else {
        const actions=el('div','','brain-controls');
        for (const [rating,label] of Object.entries(ratingLabels)) {
          actions.append(button(label,()=>run('growthFeedback',{generation,rating},
            data=>{ growthState=data.growth || data; }),pending || !!view.busy));
        }
        content.append(actions);
      }
    }
    const lessons=arr(growth.lessons);
    if (!lessons.length) content.append(el('p','Уроков пока нет.','brain-hint'));
    for (const lesson of lessons.slice(0,35)) {
      const detail=expandable('lesson:'+lesson.id);
      detail.className='brain-lesson';
      detail.append(el('summary',[stageLabels[lesson.status],lesson.rule || lesson.phrase].filter(Boolean).join(' · ')));
      if (lesson.phrase && lesson.phrase!==lesson.rule) detail.append(el('p',lesson.phrase));
      const sources=arr(lesson.sources), applications=arr(lesson.applications);
      if (sources.length) detail.append(el('p','Источники: '+sources.map(x=>'черновик №'+x.generation).join(', ')+'.','brain-hint'));
      const outcomes=arr(lesson.outcome_sources);
      if (outcomes.length) detail.append(el('p','Возможная связь с оценками: '+outcomes.map(x=>
        '№'+x.generation+' · '+(x.rating==='better'?'лучше':'не подошло')).join(', ')+'.','brain-hint'));
      if (applications.length) detail.append(el('p','После применения оборот остался в '+applications.filter(x=>x.phrase_found).length+
        ' из '+applications.length+' показанных генераций. Это не оценка всей сцены.','brain-hint'));
      if (applications.length) detail.append(el('p','Применяли в черновиках: '+applications.map(x=>x.generation).join(', ')+'.','brain-hint'));
      if (lesson.comparison) {
        const {baseline,with_lesson,check}=lesson.comparison;
        if (typeof baseline==='string' && baseline) detail.append(el('p','До урока: '+baseline));
        if (typeof with_lesson==='string' && with_lesson) detail.append(el('p','С уроком: '+with_lesson));
        if (typeof check==='string' && check) detail.append(el('p','Как проверить: '+check));
      }
      const actions=lesson.status==='todo' || lesson.status==='undone' ? ['activate','dismiss'] :
        ['active','dismissed'].includes(lesson.status) ? ['undo'] : [];
      if (actions.length) {
        const controls=el('div','','brain-controls');
        for (const action of actions) {
          controls.append(button(actionLabels[action],()=>run('growthLesson',{lessonId:lesson.id,lessonStatus:action},
            data=>{ growthState=data.growth || data; }),pending || !!view.busy));
        }
        detail.append(controls);
      }
      content.append(detail);
    }
  }
  function render(autoload = true) {
    if (!view?.id || !anchor?.open) return;
    if (mode==='graph' && autoload) resolveCharacter();
    for (const [key,btn] of tabs) {
      const selected=key===mode;
      btn.setAttribute('aria-selected',String(selected)); btn.tabIndex=selected ? 0 : -1;
    }
    content.setAttribute('aria-labelledby',tabs.get(mode).id);
    status.textContent=error || (pending || characterRequest ? 'Загрузка локальных данных…' : characterNotice);
    status.hidden=!status.textContent;
    content.replaceChildren();
    if (mode==='graph') renderGraph(autoload);
    else if (mode==='memory') renderMemory();
    else renderGrowth(autoload);
  }
  window.tenBookBrain = {
    update(next) {
      if (!init()) return;
      const moved=next?.id!==view?.id;
      const revisionChanged=next?.revision!==view?.revision || next?.version!==view?.version;
      if (moved) {
        characterRequest=null; characterNotice='';
        serial++; pending=false; full=false; mode='graph'; picked=null; graph=null; memory=null; growthState=null; error=''; expanded.clear();
        anchor.open=false;
        content.replaceChildren();
      }
      if (!moved && next && revisionChanged) {
        serial++; pending=false; graph=null; growthState=null; memory=null; error='';
      }
      if (!moved && next && view?.context!==next.context) memory=null;
      view=next;
      anchor.hidden=!view?.id;
      render();
    },
    open() { if (anchor && !anchor.hidden) { anchor.open=true; render(); anchor.querySelector('summary')?.focus(); } },
    openCharacter(label) {
      const key=normalizeCharacter(label);
      if (!key || !anchor || anchor.hidden || !view?.id) return false;
      characterRequest={key,triedFull:false};
      characterNotice=''; error=''; mode='graph'; anchor.open=true;
      anchor.querySelector('summary')?.focus();
      render();
      return true;
    }
  };
})();
