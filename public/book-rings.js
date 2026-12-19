/* Local visual index for Books. No writes or provider calls from the rings. */
(() => {
  const panel = document.getElementById('bookRings');
  const sky = document.getElementById('bookRingsSky');
  const center = document.getElementById('bookRingsTitle');
  const stage = document.getElementById('bookRingsStage');
  const detail = document.getElementById('bookRingsDetails');
  const buttons = new Map([...sky.querySelectorAll('button')].map(btn=>[btn.dataset.node,btn]));
  const labels = new Map([...buttons].map(([key,button])=>[key,button.textContent.trim()]));
  const memoryNodes = new Set(['heroes','canon','past']);
  const stages = {draft:'Черновик', engine:'Пишет сцену…', studio:'Идёт разбор…',
    check:'Проверь предупреждения', reader:'Черновик готов к чтению', book:'Часть принята',
    error:'Действие не завершено', idle:'Ожидает замысел'};
  const routeNodes = {capture:'draft',generating:'engine',draft:'reader',conflict:'check',accepted:'book'};
  let view, selected, book, frame = 0, lastPhase, lastSignal, rendered;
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
      if (row.quote) item.append(make('blockquote',row.quote));
      if (row.ref?.partId && view.hasSource(row.ref.partId)) {
        const {id} = view;
        item.append(link('Открыть источник',()=>view.source(id,row.ref),view.busy));
      }
      list.append(item);
    }
    if (rows.length) detail.append(list);
  }
  function renderDetails() {
    const memory = view.memory;
    const signature = selected ? JSON.stringify([selected,view.id,view.busy,view.dirty,view.memory,
      view.generated,view.memoryStatus,view.characters,view.warnings,view.capture,view.prompt,view.pov,
      view.premise,view.hasParts,view.hasProse,[...view.chapters],view.phase,view.report]) : '';
    if (signature===rendered) return;
    rendered=signature;
    detail.hidden = !selected;
    detail.replaceChildren();
    if (!selected) return;
    detail.append(make('h4',labels.get(selected)));
    if (memoryNodes.has(selected)) {
      if (!memory) {
        line(view.memoryStatus || 'Контекст ещё не подобран.');
        if (!view.busy && !view.memoryStatus.startsWith('Подбираю'))
          detail.append(link('Подобрать на ПК',view.preview));
        return;
      }
      line(view.generated ? 'Контекст, отправленный при подготовке этого черновика.' :
        'Предпросмотр местной памяти. Запроса в Cloud.ru не было.');
      if (memory.question) line(memory.question);
    }
    switch (selected) {
      case 'draft':
        if (view.capture) {
          line('Последняя заметка из чата');
          detail.append(make('blockquote',view.capture));
        } else line(view.prompt || 'В черновике пока нет авторской заметки.');
        detail.append(link('Открыть поле «Что дальше?»',()=>view.go('draft'),view.busy));
        break;
      case 'heroes':
        if (view.pov) line('Точка зрения: '+view.pov);
        sourceList(view.characters.map(x=>({title:x.owner,description:x.text,ref:x})));
        if (!view.characters.length) line('В задании не распознаны имена из подтверждённых записей. Это не полный список участников.');
        break;
      case 'canon': {
        const rows = [...(memory.knowledge || []).map(x=>({
          title:x.owner+' · '+(x.state==='unknown' ? 'не знает' : 'знает')+' · '+x.topic,description:x.value,ref:x
        })),...[...(memory.world||[]),...(memory.relatedFacts||[])].map(x=>({title:x.key,description:x.value,ref:x}))];
        if (rows.length) sourceList(rows);
        else line('Связанных фактов для этой сцены пока нет.');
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
        line(view.phase==='engine' ? stages.engine : view.phase==='error' ? stages.error :
          'Движок запускается только после явного подтверждения в «Пишем».');
        detail.append(link('К подготовке сцены',()=>view.go('engine'),view.busy));
        break;
      case 'studio':
        line(view.phase==='studio' ? stages.studio : view.report ?
          'Последний открытый разбор: '+view.report : 'Разбор запускается отдельно и не меняет рукопись.');
        detail.append(link(view.report ? 'К замечаниям и цитатам' : 'Открыть редакторскую',()=>view.go('studio'),view.busy));
        break;
      case 'check':
        if (view.warnings.length) sourceList(view.warnings.map(x=>({description:x})));
        else line(view.dirty ? 'Есть несохранённые изменения. Проверка обновится после сохранения.' :
          'Сохранённых предупреждений нет. Это не проверка всей рукописи.');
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
  for (const [name,button] of buttons) {
    button.onclick = () => {
      if (!view) return;
      selected = selected===name ? null : name;
      renderDetails();
      for (const [key,node] of buttons) node.setAttribute('aria-expanded',String(key===selected));
      if (selected && memoryNodes.has(name) && !view.memory && !view.busy &&
          !view.memoryStatus.startsWith('Подбираю')) view.preview();
    };
  }
  function render(next) {
    view = next;
    if (!view) return;
    if (book!==view.id) {
      book=view.id; selected=null; lastPhase=null; lastSignal=null;
    }
    const phase = view.phase;
    const signal = view.signal;
    if (center.textContent!==view.title) center.textContent=view.title;
    if (stage.textContent!==stages[phase]) stage.textContent=stages[phase];
    for (const [name,button] of buttons) {
      button.classList.toggle('ring-current',name===phase);
      button.classList.toggle('ring-alert',name==='check' && view.warnings.length>0);
      button.setAttribute('aria-expanded',String(name===selected));
      if (name===phase) button.setAttribute('aria-current','step');
      else button.removeAttribute('aria-current');
    }
    if (panel.open && ((phase!==lastPhase && ['engine','studio'].includes(phase)) ||
        (signal && (signal!==lastSignal || phase!==lastPhase) && routeNodes[signal.kind]===phase))) {
      const from = phase==='engine' ? 'draft' : phase==='studio' ? 'reader' :
        phase==='draft' ? 'plan' : phase==='reader' || phase==='check' ? 'engine' : 'reader';
      pulse(from,phase);
    }
    lastPhase=phase;
    lastSignal=signal;
    if (panel.open) renderDetails();
  }
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  function pulse(from,to) {
    const a=buttons.get(from), b=buttons.get(to);
    if (!a || !b || motion.matches || document.hidden) return;
    const dot=document.getElementById('bookRingsRay');
    cancelAnimationFrame(frame);
    const start=performance.now(), x=Number(a.dataset.x), y=Number(a.dataset.y);
    const dx=Number(b.dataset.x)-x, dy=Number(b.dataset.y)-y;
    dot.classList.toggle('ring-amber',to==='check');
    dot.hidden=false;
    const move=now=>{
      if (!panel.open || document.hidden || motion.matches || !panel.closest('dialog')?.open) {
        dot.hidden=true; return;
      }
      const t=Math.min(1,(now-start)/650);
      dot.style.left=(x+dx*t)+'%';
      dot.style.top=(y+dy*t-Math.sin(t*Math.PI)*8)+'%';
      dot.style.opacity=String(Math.min(1,(1-t)*5));
      if (t<1) frame=requestAnimationFrame(move);
      else dot.hidden=true;
    };
    frame=requestAnimationFrame(move);
  }
  panel.addEventListener('toggle',()=>{ if (panel.open && view) renderDetails(); });
  window.tenBookRings = {render};
})();
