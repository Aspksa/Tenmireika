/* Local visual index for Books. No writes or provider calls from the rings. */
(() => {
  const panel = document.getElementById('bookRings');
  const sky = document.getElementById('bookRingsSky');
  const center = document.getElementById('bookRingsTitle');
  const stage = document.getElementById('bookRingsStage');
  const detail = document.getElementById('bookRingsDetails');
  const buttons = new Map([...sky.querySelectorAll('button[data-node]')].map(btn=>[btn.dataset.node,btn]));
  const labels = new Map([...buttons].map(([key,button])=>[key,button.textContent.trim()]));
  const memoryNodes = new Set(['heroes','canon','past']);
  const stages = {draft:'Черновик', engine:'Пишет сцену…', studio:'Идёт разбор…',
    check:'Проверь предупреждения', reader:'Черновик готов к чтению', book:'Часть принята',
    error:'Действие не завершено', idle:'Ожидает замысел'};
  const routes = {generating:['draft','engine'],draft:['engine','reader'],
    conflict:['engine','check'],accepted:['reader','book']};
  let view, selected, book, frame = 0, seen = null, rendered, queue=[];
  const ray = document.getElementById('bookRingsRay');
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const make = (tag,text) => {const node=document.createElement(tag); if (text) node.textContent=text; return node;};
  const line = text => detail.append(make('p',text));
  function link(text,handler,disabled = false) {
    const button = make('button',text);
    button.type = 'button';
    button.className = 'books-action books-quiet';
    button.disabled = disabled;
    button.onclick = handler;
    return button;
  }
  function sourceList(rows) {
    const list = make('ul');
    for (const row of rows) {
      const item = make('li');
      if (row.title) item.append(make('strong',row.title));
      if (row.description) item.append(make('p',row.description));
      if (row.status) item.append(make('small',row.status));
      if (row.quote) item.append(make('blockquote',row.quote));
      if (row.ref?.partId && view.hasSource(row.ref.partId)) {
        const {id} = view;
        item.append(link('Открыть источник',()=>view.source(id,row.ref),view.busy));
      }
      if (row.hero && view.character) item.append(link('К связям героя',()=>view.character(row.hero),view.busy));
      list.append(item);
    }
    if (rows.length) detail.append(list);
  }
  function canonRows(memory) {
    return [...(memory?.knowledge || []).map(x=>({
      title:x.owner+' · '+(x.state==='unknown' ? 'не знает' : 'знает')+' · '+x.topic,description:x.value,ref:x
    })),...[...(memory?.world||[]),...(memory?.relatedFacts||[])].map(x=>({title:x.key,description:x.value,ref:x}))];
  }
  function showTrace() {
    if (view.capture && !view.signal?.steps.some(step=>step.startsWith('Задумка из чата')))
      line('Исходник: заметка из чата, сохранённая в черновике.');
    else if (!view.signal?.steps.length && view.hasProse) line('Исходник: сохранённый черновик.');
    if (view.signal?.steps.length) {
      const flow=make('ol');
      for (const step of view.signal.steps) flow.append(make('li',step));
      detail.append(flow);
    } else if (!view.hasProse && !view.capture) line('Для текущей сцены пока нет новых действий.');
    if (view.sent.length && !view.failed) {
      const chosen=view.sent.filter(x=>x.selected);
      line('Последняя завершённая генерация: в запрос включено '+chosen.length+' материалов из предпросмотра.');
    }
  }
  function showComparisons() {
    const list=make('ul');
    for (const row of view.comparisons) {
      const item=make('li');
      item.append(make('strong',row.kind==='knowledge' ? 'Знание героя' : row.key));
      item.append(make('p','В каноне: '+(row.kind==='knowledge' ? row.before.key+' · ' : '')+row.before.value));
      item.append(make('p','В черновике: '+(row.kind==='knowledge' ? row.after.key+' · ' : '')+row.after.value));
      if (row.chapter) {
        item.append(make('small','Источник канона: глава '+row.chapter+(row.title ? ' · '+row.title : '')));
        const id=view.id;
        item.append(link('Открыть источник',()=>view.source(id,{partId:row.before.partId,chapter:row.chapter,kind:'fact'}),view.busy));
      }
      item.append(make('small','Предложение: '+row.draftTitle+' · ещё не канон.'));
      list.append(item);
    }
    if (list.children.length) detail.append(list);
    if (view.draftWarnings.length) {
      line('Другие предупреждения · не подтверждённые расхождения:');
      sourceList(view.draftWarnings.map(description=>({description})));
    }
    if (!view.warnings.length) line(view.dirty ? 'Проверка обновится после сохранения.' :
      'Сохранённых предупреждений нет. Это не проверка всей рукописи.');
  }
  function renderDetails() {
    const memory = view.memory;
    const signature = selected ? JSON.stringify([selected,view.id,view.busy,view.dirty,view.memory,
      view.generated,view.memoryStatus,view.characters,view.warnings,view.capture,view.prompt,view.pov,
      view.premise,view.hasParts,view.hasProse,[...view.chapters],view.phase,view.report,view.stageLabel,
      view.failed,view.signal,view.sent,view.sentMemory,view.comparisons,view.draftWarnings]) : '';
    if (signature===rendered) return;
    rendered=signature;
    detail.hidden = !selected;
    detail.replaceChildren();
    if (!selected) return;
    detail.append(make('h4',selected==='trace' ? 'След работы' : labels.get(selected)));
    if (memoryNodes.has(selected)) {
      if (!memory && !(selected==='canon' && view.sent.length)) {
        line(view.memoryStatus || 'Контекст ещё не подобран.');
        if (!view.busy && !view.memoryStatus.startsWith('Подбираю'))
          detail.append(link('Подобрать на ПК',view.preview));
        return;
      }
      if (selected!=='canon') line(view.generated ? 'Контекст, отправленный при подготовке этого черновика.' :
        'Локальная подборка. Сам поиск ничего не отправляет в Cloud.ru.');
      if (memory?.question) line(memory.question);
    }
    switch (selected) {
      case 'trace':
        showTrace();
        break;
      case 'draft':
        if (view.capture) {
          line('Последняя заметка из чата');
          detail.append(make('blockquote',view.capture));
        } else line(view.prompt || 'В черновике пока нет авторской заметки.');
        detail.append(link('Открыть поле «Что дальше?»',()=>view.go('draft'),view.busy));
        break;
      case 'heroes':
        if (view.pov) line('Точка зрения: '+view.pov);
        sourceList(view.characters.map(x=>({title:x.owner,description:x.text,ref:x,hero:x.owner})));
        if (!view.characters.length) line('В задании не распознаны имена из подтверждённых записей. Это не полный список участников.');
        break;
      case 'canon': {
        const used=canonRows(view.sentMemory);
        const exact=new Set(used.map(x=>JSON.stringify([x.title,x.description,x.ref.partId])));
        const rows=canonRows(memory);
        for (const row of used) {
          if (!rows.some(x=>x.title===row.title && x.description===row.description && x.ref.partId===row.ref.partId))
            rows.push(row);
        }
        line(view.sent.length ? 'Сравнение с последней завершённой генерацией этого черновика.' :
          view.generated ? 'Это сохранённый контекст старой версии. Отдельный список включений не записан.' :
          'Локальная подборка · ещё не отправлялась из этого предпросмотра.');
        for (const row of rows) {
          if (view.sent.length) row.status=exact.has(JSON.stringify([row.title,row.description,row.ref.partId])) ?
            'Включено в последний запрос' : 'Найдено локально · не включено';
        }
        if (rows.length) sourceList(rows);
        else line('Связанных фактов для этой сцены пока нет.');
        const excluded=view.sent.filter(x=>!x.selected && /^(fact|knowledge|world)-/.test(x.key));
        if (excluded.length) {
          const omitted=make('details');
          omitted.append(make('summary','Исключено автором · '+excluded.length));
          const list=make('ul');
          for (const item of excluded) list.append(make('li',item.label));
          omitted.append(list);
          detail.append(omitted);
        }
        break;
      }
      case 'past':
        if (memory.references?.length) sourceList(memory.references.map(x=>({
          title:'Глава '+x.chapter+' · '+x.title,description:x.reason,quote:x.quote,ref:x
        })));
        else line('Ранние отрывки по этому замыслу не подобраны.');
        break;
      case 'plan':
        line(view.prompt || (view.hasParts ? 'Продолжить с последней принятой части.' : view.premise || 'Сначала добавь замысел.'));
        if (view.pov) line('Чьими глазами: '+view.pov);
        detail.append(link('Уточнить замысел',()=>view.go('draft'),view.busy));
        break;
      case 'engine':
        line(view.failed ? view.signal.message : view.phase==='engine' ? (view.stageLabel || stages.engine) :
          'Движок запускается только после явного подтверждения в «Пишем».');
        detail.append(link('К подготовке сцены',()=>view.go('engine'),view.busy));
        break;
      case 'studio':
        line(view.phase==='studio' ? stages.studio : view.report ?
          'Последний открытый разбор: '+view.report : 'Разбор запускается отдельно и не меняет рукопись.');
        detail.append(link(view.report ? 'К замечаниям и цитатам' : 'Открыть редакторскую',()=>view.go('studio'),view.busy));
        break;
      case 'check':
        showComparisons();
        detail.append(link('К проверке перед принятием',()=>view.go('check'),view.busy));
        break;
      case 'reader':
        line(view.hasProse ? 'Черновик ещё не стал частью книги.' : 'Текста в черновике пока нет.');
        detail.append(link('Читать черновик',()=>view.go('reader'),view.busy || !view.hasProse));
        break;
      case 'book':
        if (!view.hasParts) line('В книге пока нет принятых частей.');
        for (const [chapter,count] of view.chapters) {
          detail.append(link('Глава '+chapter+' · частей: '+count,()=>view.go('book',chapter),view.busy));
        }
        break;
    }
  }
  function select(name) {
    if (!view) return;
    selected=selected===name ? null : name;
    renderDetails();
    for (const [key,node] of buttons) node.setAttribute('aria-expanded',String(key===selected));
    stage.setAttribute('aria-expanded',String(selected==='trace'));
    if (selected && memoryNodes.has(name) && !view.memory && !view.busy &&
        !view.memoryStatus.startsWith('Подбираю')) view.preview();
  }
  for (const [name,button] of buttons) button.onclick=()=>select(name);
  stage.onclick=()=>select('trace');
  function stop() {
    if (frame) cancelAnimationFrame(frame);
    frame=0; queue=[];
    ray.hidden=true;
  }
  function render(next) {
    view = next;
    if (!view) { stop(); return; }
    const switched=book!==view.id;
    const signal=view.signal;
    if (switched) {
      stop();
      book=view.id; selected=null; seen=signal?.serial;
    }
    const {phase}=view;
    if (center.textContent!==view.title) center.textContent=view.title;
    const status=view.stageLabel || stages[phase] || stages.idle;
    if (stage.textContent!==status) stage.textContent=status;
    stage.setAttribute('aria-label',status+' Показать след работы.');
    stage.setAttribute('aria-expanded',String(selected==='trace'));
    for (const [name,button] of buttons) {
      button.classList.toggle('ring-current',name===phase);
      button.classList.toggle('ring-alert',name===phase && (view.failed || (name==='check' && view.warnings.length>0)));
      button.setAttribute('aria-expanded',String(name===selected));
      if (name===phase) button.setAttribute('aria-current','step');
      else button.removeAttribute('aria-current');
    }
    if (!switched && seen!==signal?.serial) {
      if (!signal || view.failed || signal.kind==='cancel') stop();
      else if (routes[signal.kind] && panel.open && panel.closest('dialog')?.open && !motion.matches && !document.hidden) {
        const [from,to]=routes[signal.kind];
        queue.push([signal.from || from,to]);
        if (!frame) nextPulse();
      }
      seen=signal?.serial;
    }
    if (panel.open) renderDetails();
  }
  function nextPulse() {
    const leg=queue.shift();
    if (leg) pulse(...leg);
  }
  function pulse(from,to) {
    const a=buttons.get(from), b=buttons.get(to);
    if (!a || !b || motion.matches || document.hidden) { stop(); return; }
    const dot=ray;
    const start=performance.now(), x=Number(a.dataset.x), y=Number(a.dataset.y);
    const dx=Number(b.dataset.x)-x, dy=Number(b.dataset.y)-y;
    dot.classList.toggle('ring-amber',to==='check');
    dot.hidden=false;
    const move=now=>{
      if (!panel.open || document.hidden || motion.matches || !panel.closest('dialog')?.open) {
        stop(); return;
      }
      const t=Math.min(1,(now-start)/650);
      dot.style.left=(x+dx*t)+'%';
      dot.style.top=(y+dy*t-Math.sin(t*Math.PI)*8)+'%';
      dot.style.opacity=String(Math.min(1,(1-t)*5));
      if (t<1) frame=requestAnimationFrame(move);
      else { dot.hidden=true; frame=0; nextPulse(); }
    };
    frame=requestAnimationFrame(move);
  }
  panel.addEventListener('toggle',()=>{ if (panel.open && view) renderDetails(); else stop(); });
  panel.closest('dialog')?.addEventListener('close',stop);
  document.addEventListener('visibilitychange',()=>{ if (document.hidden) stop(); });
  window.tenBookRings = {render};
})();
