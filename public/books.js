const booksRoom = $('booksRoom');
const booksEditor = $('booksEditor');
const booksFields = booksEditor.elements;
let trashLoad = 0, shelfConfirmSerial = 0;
let booksShelf = [], booksCurrent = null, booksSaved = '', booksBusy = false;
let novelGenerationId = null, scenePlan = null;
const booksTabs = [['booksTabWrite','booksWriting'], ['booksTabCanon','booksRecords'], ['booksTabStudio','booksStudio']];
let manualOpen = false;
let booksSaveTimer = 0, booksSaving = null, booksSaveError = '', booksLeaving = false;
let namingTimer = 0, namingSerial = 0, manualTitle = false;
const reader = () => window.tenBookReader;
const sceneState = {memory:0, impact:0, question:'', context:null, generated:false};
const ringTraces = new Map();
let ringEventCounter = 0, ringReport = '', ringReviewing = false;
function ringEvent(id,kind,message,extra={}) {
  if (!id) return;
  let previous=ringTraces.get(id);
  if (kind==='reset') {
    ringTraces.delete(id);
  } else {
    if (kind==='capture' || (kind==='preview' && !['capture','preview','previewReady'].includes(previous?.kind)) ||
        (kind==='generating' && !['capture','preview','previewReady'].includes(previous?.kind)))
      previous=null;
    const steps=previous?.steps ? [...previous.steps] : [];
    if (extra.replaceStep && previous?.kind===kind) steps.pop();
    if (message && steps.at(-1)!==message) steps.push(message);
    ringTraces.delete(id);
    ringTraces.set(id,{id,kind,message,serial:++ringEventCounter,steps:steps.slice(-7),...extra});
    if (ringTraces.size>24) ringTraces.delete(ringTraces.keys().next().value);
  }
  if (booksCurrent?.book.id===id) booksRenderRings();
}
const sceneLabels = {
  continue:'Продолжить сцену', rewrite:'Переписать фрагмент', insert:'Вставить эпизод',
  write:'Написать новую сцену', impact:'Оценить последствия правки'
};
function sceneNodes(type) {
  const prefix = type==='memory' ? 'booksScene' : 'booksImpact';
  return {button:$(prefix+'Preview'), status:$(prefix+'Status'), result:$(prefix+'Result')};
}
function sceneStatus(type, text) {
  const {status} = sceneNodes(type);
  status.textContent = text;
  status.hidden = !text;
  if (type==='memory') { booksRenderRings(); booksRenderBrain(); }
}
function sceneClear(type) {
  sceneState[type]++;
  if (type==='memory') Object.assign(sceneState,{question:'',context:null,generated:false});
  sceneStatus(type,'');
  const {result} = sceneNodes(type);
  result.hidden = true;
  result.replaceChildren();
}
function sceneSync() {
  $('booksScenePreview').disabled = booksBusy || !booksCurrent;
  const hasParts = !!booksCurrent?.parts.length;
  $('booksImpactPart').disabled = booksBusy || !hasParts;
  $('booksImpactChange').disabled = booksBusy || !hasParts;
  $('booksImpactPreview').disabled = booksBusy || !hasParts ||
    !$('booksImpactPart').value || !$('booksImpactChange').value.trim();
}
function sceneLoadParts(parts, sameBook) {
  sceneClear('impact');
  const select = $('booksImpactPart');
  const old = sameBook ? select.value : '';
  select.replaceChildren();
  for (const part of parts) {
    const option = element('option','Глава '+part.chapter+' · '+part.title);
    option.value = String(part.id);
    select.append(option);
  }
  select.value = parts.some(part=>String(part.id)===old) ? old : String(parts.at(-1)?.id ?? '');
  $('booksSceneImpact').hidden = !parts.length;
  if (!sameBook) {
    $('booksSceneImpact').open = false;
    $('booksImpactChange').value = '';
    $('booksSceneMemory').open = false;
  }
}
function sceneSource(parent, ref, type) {
  const startingBook = booksCurrent?.book.id;
  const part = booksCurrent?.parts.find(item=>item.id===ref.partId &&
    (ref.chapter==null || item.chapter===ref.chapter));
  if (!part || !reader()?.goToPart) return;
  const button = element('button','Открыть источник сцены','books-action books-quiet');
  button.type = 'button';
  button.onclick = () => booksOpenSource(startingBook,ref);
  parent.append(button);
}
function sceneRecallButton(parent,partId,unwanted) {
  const button=element('button',unwanted ? 'Не по сюжету' : 'Отменить пометку','books-action books-quiet');
  button.type='button';
  button.onclick=async ()=>{
    if (booksBusy || !booksCurrent) return;
    const id=booksCurrent.book.id, attempt=sceneState.memory;
    const {prompt,pov,text,memoryAnchor}=booksFormValue();
    button.disabled=true;
    try {
      const updated=await api('books',{action:'sceneRecallFeedback',id,partId,unwanted,prompt,pov,text,memoryAnchor});
      if (booksCurrent?.book.id===id && attempt===sceneState.memory) {
        sceneRenderMemory(updated);
        sceneStatus('memory',unwanted ? 'Пометка сохранена на ПК.' : 'Пометка снята.');
      }
    } catch (error) {
      if (booksCurrent?.book.id===id && attempt===sceneState.memory) {
        sceneStatus('memory',error.message || 'Не удалось сохранить пометку.');
      }
    } finally { button.disabled=false; }
  };
  parent.append(button);
}
function sceneReferences(parent, refs, type, feedback=null) {
  const list = element('ul');
  for (const ref of Array.isArray(refs) ? refs : []) {
    if (!ref) continue;
    const where = Number.isSafeInteger(ref.chapter) ? 'Глава '+ref.chapter : '';
    const title = [where,ref.title].filter(Boolean).join(' · ');
    const entry = element('li');
    if (title) entry.append(element('strong',title));
    if (ref.reason) entry.append(element('p',ref.reason));
    if (ref.quote) entry.append(element('blockquote',ref.quote));
    sceneSource(entry,ref,type);
    if (feedback && Number.isSafeInteger(ref.partId)) sceneRecallButton(entry,ref.partId,!feedback.marked.includes(ref.partId));
    list.append(entry);
  }
  if (list.children.length) parent.append(list);
}
function renderSceneLogic(parent, plan) {
  parent.replaceChildren();
  const proposal=plan?.mode==='proposal';
  const lines=Array.isArray(plan?.requirements) ? plan.requirements : [];
  parent.hidden=!proposal && !lines.length;
  if (proposal) parent.append(element('p','Это вариант для обсуждения, а не команда. Для черновика начни с «Напиши сцену…».','books-hint'));
  if (!lines.length) return;
  const details=element('details'), list=element('ul');
  details.append(element('summary','Условия задания · '+lines.length));
  for (const row of lines) if (row?.label) list.append(element('li',row.label));
  details.append(list);
  parent.append(details);
}
function sceneTimeLabel(scope) {
  if (!scope?.label) return '';
  const chapter=Number.isSafeInteger(scope.chapter) ? 'глава '+scope.chapter : '';
  return [scope.label,chapter,scope.title].filter(Boolean).join(' · ');
}
function sceneMoreMemory(result,context) {
  const groups=[
    ['Ранние последствия',context.olderConsequences,row=>row.text],
    ['Имена и свидетели',context.identities,row=>[row.owner,row.alias].filter(Boolean).join(' · ')+
      (Array.isArray(row.witnesses) && row.witnesses.length ? ' · знают: '+row.witnesses.join(', ') : '')],
    ['Сюжетные линии',context.storyThreads,row=>[row.title,row.text].filter(Boolean).join(' · ')],
    ['Кто видел, слышал или подозревает',context.observations,row=>[row.key,row.value].filter(Boolean).join(': ')]
  ];
  for (const [label,rows,describe] of groups) {
    if (!Array.isArray(rows) || !rows.length) continue;
    const details=element('details'), list=element('ul');
    details.append(element('summary',label));
    for (const row of rows.slice(0,12)) {
      const item=element('li',describe(row));
      sceneSource(item,row,'memory'); list.append(item);
    }
    details.append(list); result.append(details);
  }
  if (context.causalChains?.length) {
    const details=element('details'), list=element('ul');
    details.append(element('summary','Цепочки причин'));
    for (const chain of context.causalChains) {
      for (const step of chain.steps || []) {
        const item=element('li',step.cause+' → '+step.effect);
        sceneSource(item,step,'memory'); list.append(item);
      }
    }
    details.append(list); result.append(details);
  }
  if (Array.isArray(context.factHistory) && context.factHistory.length) {
    const details=element('details'), list=element('ul');
    details.append(element('summary','История фактов'));
    for (const row of context.factHistory.slice(0,12)) {
      const item=element('li');
      item.append(element('strong',row.key));
      for (const [label,versions] of [['На выбранный момент',row.current ? [row.current] : []],
        ['Прежняя запись',Array.isArray(row.previous) ? row.previous.slice(0,6) : []]]) {
        for (const version of versions) {
          const line=element('p',label+': '+version.value);
          sceneSource(line,version,'memory'); item.append(line);
        }
      }
      list.append(item);
    }
    details.append(list); result.append(details);
  }
}
function sceneRenderMemory(context, proposed = '', generated = false) {
  const {result} = sceneNodes('memory');
  sceneState.context = context || null;
  sceneState.generated = !!generated && !!context;
  result.replaceChildren();
  result.hidden = !context && !proposed;
  sceneState.question = typeof context?.question==='string' ? context.question.trim() : '';
  if (context) {
    const label = context.label || sceneLabels[context.intent] || 'Подобранный контекст';
    const chapter = Number.isSafeInteger(context.targetChapter) ? ' · глава '+context.targetChapter : '';
    result.append(element('p',label+chapter));
    const timeLabel=sceneTimeLabel(context.timeScope);
    if (timeLabel) result.append(element('p',timeLabel,'books-hint'));
    if (sceneState.question) result.append(element('p','Нужно уточнить: '+sceneState.question));
    if (context.recallFromEnding) result.append(element('p','Без нового события память подбирается по принятой концовке.'));
    if (context.recallLimited) result.append(element('p','Части длинного романа просмотрены выборочно.'));
    const explanation=element('div');
    renderSceneLogic(explanation,context.scenePlan);
    if (!explanation.hidden) result.append(explanation);
    const feedback=!generated && booksFormValue().prompt.trim() && context.recallFeedback ?
      context.recallFeedback : null;
    sceneReferences(result,context.references,'memory',feedback);
    if (feedback?.marked?.length) {
      const shown=new Set((context.references || []).map(x=>x.partId));
      for (const id of feedback.marked.filter(id=>!shown.has(id))) {
        const part=booksCurrent?.parts.find(p=>p.id===id);
        if (!part) continue;
        const row=element('p','Помечен как не по сюжету: '+part.title);
        sceneRecallButton(row,id,false);
        result.append(row);
      }
    }
    for (const [title,entries] of [
      ['Что знают герои',context.knowledge],
      ['Состояние мира',context.world],
      ['Связанные факты',context.relatedFacts]
    ]) {
      if (!Array.isArray(entries) || !entries.length) continue;
      const list = element('ul');
      for (const item of entries) {
        const state = item.state==='unknown' ? 'Не знает' : item.state==='known' ? 'Знает' : '';
        const name = item.key || [item.owner,state,item.topic].filter(Boolean).join(' · ');
        const value = typeof item.value==='string' && item.value ? item.value : item.state;
        const entry = element('li',[name,value].filter(Boolean).join(': '));
        sceneSource(entry,item,'memory');
        list.append(entry);
      }
      result.append(element('h4',title),list);
    }
    if (context.aftermath?.text) {
      const note = element('p','Последствие предыдущей сцены: '+context.aftermath.text);
      result.append(note);
      sceneSource(result,context.aftermath,'memory');
    }
    sceneMoreMemory(result,context);
    if (!context.olderConsequences?.length && !context.identities?.length && !context.factHistory?.length &&
        !context.storyThreads?.length && !context.causalChains?.length && !context.observations?.length &&
        !context.references?.length && !context.knowledge?.length &&
        !context.world?.length && !context.relatedFacts?.length && !context.aftermath?.text && !sceneState.question) {
      result.append(element('p','Для этого указания не нашлось связанных записей.'));
    }
  }
  const effect = typeof proposed==='string' ? proposed : proposed?.text;
  if (effect) result.append(element('p','Предложенное последствие · не канон: '+effect));
  if (sceneState.question) $('booksSceneMemory').open = true;
  sceneStatus('memory',generated && !result.hidden ? 'Контекст, использованный при подготовке черновика.' : '');
}
$('booksScenePreview').onclick = async () => {
  if (booksBusy || !booksCurrent) return;
  const id = booksCurrent.book.id;
  const {prompt,pov,text,memoryAnchor} = booksFormValue();
  sceneClear('memory');
  const attempt = sceneState.memory;
  const active = () => attempt===sceneState.memory && booksCurrent?.book.id===id;
  sceneStatus('memory','Подбираю память на этом компьютере…');
  try {
    const response = await api('books',{action:'sceneContext',id,prompt,pov,text,memoryAnchor});
    if (active()) { sceneRenderMemory(response.context || response); booksSyncActions(); }
  } catch (error) {
    if (active()) sceneStatus('memory',error.message || 'Не удалось проверить память сцены.');
  }
};
for (const key of ['booksImpactPart','booksImpactChange']) {
  $(key).oninput = () => { sceneClear('impact'); sceneSync(); };
}
$('booksImpactPreview').onclick = async () => {
  if (booksBusy || !booksCurrent) return;
  const part = booksCurrent.parts.find(item=>String(item.id)===$('booksImpactPart').value);
  const change = $('booksImpactChange').value.trim();
  if (!part || !change) return;
  const id = booksCurrent.book.id;
  sceneClear('impact');
  const attempt = sceneState.impact;
  const active = () => attempt===sceneState.impact && booksCurrent?.book.id===id;
  sceneStatus('impact','Ищу сцены, связанные с этой правкой…');
  try {
    const report = await api('books',{action:'sceneImpact',id,partId:part.id,change});
    if (!active()) return;
    const {result} = sceneNodes('impact');
    result.hidden=false;
    const count = Number.isSafeInteger(report.checked) ? ' Проверено сцен: '+report.checked+'.' : '';
    sceneStatus('impact',(report.truncated ? 'Показана только часть результатов.' : '')+count);
    if (report.target?.title) result.append(element('p','Правка: '+report.target.title));
    result.append(element('p',report.items?.length ? 'Эти сцены могут быть затронуты:' :
      'В проверенных сценах явных связей не найдено.'));
    sceneReferences(result,report.items,'impact');
  } catch (error) {
    if (active()) sceneStatus('impact',error.message || 'Не удалось проверить последствия.');
  }
};

const bookToneLabels = new Map([
  ['restrained','Сдержанная'], ['tense','Напряжённая'], ['warm','Тёплая']
]);
const bookTone = value => bookToneLabels.has(value) ? value : 'restrained';
const bookTabKey = id=>'tenmireika.books.tab.'+id;
function lastBookTab(id) {
  try { if (localStorage.getItem(bookTabKey(id))==='booksTabCanon') return 'booksTabCanon'; } catch {}
  return 'booksTabWrite';
}
function booksSwitchTab(tab, focus = false, remember = true) {
  const prior=booksTabs.find(([button])=>$(button).getAttribute('aria-selected')==='true');
  if (prior?.[0]!==tab) reader()?.beforeNavigate?.();
  for (const [button, panel] of booksTabs) {
    const active = button===tab;
    $(button).setAttribute('aria-selected',String(active));
    $(button).tabIndex = active ? 0 : -1;
    $(panel).hidden = !active;
  }
  if (focus) $(tab).focus();
  if (remember && booksCurrent?.book.id && tab!=='booksTabStudio') {
    try { localStorage.setItem(bookTabKey(booksCurrent.book.id),tab); } catch {}
  }
  if (tab==='booksTabStudio') studioLoad();
  reader()?.restore(tab);
}
$('bookReadTools')?.addEventListener('book-contents-jump',event=>{
  const {book,chapter,partId}=event.detail || {};
  if (book!==booksCurrent?.book.id || (booksBusy && novelGenerationId!==book)) return;
  booksSwitchTab('booksTabCanon');
  reader()?.jumpTo(chapter,partId);
});
for (const [tab] of booksTabs) {
  $(tab).onclick = () => booksSwitchTab(tab);
  $(tab).onkeydown = event => {
    const index = booksTabs.findIndex(([id])=>id===tab);
    const next = ({ArrowLeft:(index+2)%3,ArrowRight:(index+1)%3,Home:0,End:2})[event.key];
    if (next===undefined || $(booksTabs[next][0]).disabled) return;
    event.preventDefault();
    booksSwitchTab(booksTabs[next][0],true);
  };
}
function booksOpenManuscript() {
  manualOpen = true;
  booksSyncActions();
  const field = booksFields.namedItem('text');
  requestAnimationFrame(() => {
    if (!booksRoom.open || $('booksWriting').hidden) return;
    field.focus({preventScroll:true});
    field.scrollIntoView({block:'nearest'});
  });
}
function booksValidate() {
  if (!booksFields.namedItem('chapter').validity.valid) $('booksOptions').open = true;
  return booksEditor.reportValidity();
}
function booksRenderBrain() {
  const ui=window.tenBookBrain;
  const book=booksCurrent;
  if (!ui || !book) return;
  const id=book.book.id;
  ui.update({
    id,title:book.book.title,busy:booksBusy,context:sceneState.context,
    parts:book.parts.map(({id,chapter,title})=>({id,chapter,title})),
    generation:book.draft?.generation_id,revision:book.draft?.revision,version:book.book.version,
    form:()=>{
      const {prompt,pov,text,memoryAnchor}=booksFormValue();
      let facts={};
      try { facts=booksPayload().facts; } catch {}
      return {prompt,pov,text,facts,...(memoryAnchor ? {memoryAnchor} : {})};
    },
    api:(action,body={})=>{
      if (booksCurrent?.book.id!==id) return Promise.reject(new Error('Роман уже сменился.'));
      return api('books',{...body,id,action,revision:booksCurrent.draft?.revision});
    },
    source:ref=>booksOpenSource(id,ref)
  });
}
function booksOpenSource(id,ref) {
  if (booksBusy || id!==booksCurrent?.book.id) return;
  const source=booksCurrent.parts.find(part=>part.id===ref.partId && (ref.chapter==null || ref.chapter===part.chapter));
  if (!source) return;
  booksSwitchTab('booksTabCanon',false,false);
  const opened=reader()?.goToSource?.(source.id,source.chapter,ref) ||
    {opened:reader()?.goToPart(source.id,source.chapter,1),exact:false};
  if (!opened.opened) notice('Не удалось открыть часть-источник.');
  else if (!opened.exact && ref.quote && ['memory','text','manuscript'].includes(ref.kind || ref.sourceType || 'memory'))
    notice('Единственный точный абзац не найден. Открыта часть-источник.');
  return opened;
}
function clearScenePlan() {
  scenePlan=null;
  $('bookSceneConsent').hidden=true;
  $('bookSceneSourceList').replaceChildren();
  $('bookScenePayload').textContent='';
  $('bookSceneInstruction').textContent='';
  $('bookSceneContinuity').hidden=true;
  $('bookSceneContinuityList').replaceChildren();
  $('bookScenePaid').checked=false;
  $('bookScenePaidRow').hidden=true;
  $('bookSceneModelRate').textContent='';
  renderSceneLogic($('bookSceneLogic'),null);
}
function scenePlanInput(plan) {
  return {...plan.input,omit:[...plan.omit].sort(),literaryProfile:plan.profile};
}
function syncSceneSend() {
  $('bookSceneSend').disabled=booksBusy || !scenePlan?.token ||
    !!(scenePlan.model?.paid && !$('bookScenePaid').checked);
}
function renderScenePreflight(checks) {
  const panel=$('bookSceneContinuity'), list=$('bookSceneContinuityList');
  panel.hidden=!checks.length;
  panel.open=false;
  list.replaceChildren();
  $('bookSceneContinuityTitle').textContent='Проверить связь с книгой · '+checks.length;
  for (const row of checks) {
    const item=element('li');
    item.append(element('strong',row.key),element('p',row.message));
    if (row.before?.value) item.append(element('small','В каноне: '+row.before.value));
    if (row.after?.value) item.append(element('small','В черновике: '+row.after.value));
    const ref=row.before?.source;
    if (ref?.partId) {
      const button=element('button','К части-источнику','books-action books-quiet');
      button.type='button';
      const id=booksCurrent?.book.id;
      button.onclick=()=>booksOpenSource(id,ref);
      item.append(button);
    }
    list.append(item);
  }
}
async function refreshScenePlan(plan,initial=false) {
  const request = ++plan.request;
  plan.token=null;
  plan.model=null;
  $('bookScenePaid').checked=false;
  $('bookScenePaidRow').hidden=true;
  $('bookSceneModelRate').textContent='Проверяю тариф в каталоге Cloud.ru…';
  syncSceneSend();
  $('bookSceneConsentStatus').textContent='Готовлю предпросмотр на ПК…';
  let response;
  try { response=await api('books',{action:'scenePreview',...scenePlanInput(plan)}); }
  catch (error) {
    if (scenePlan===plan && request===plan.request) {
      const problem=error.message || 'Не удалось подготовить предпросмотр.';
      $('bookSceneConsentStatus').textContent=problem;
      $('bookSceneModelRate').textContent='';
      ringEvent(plan.input.id,'previewError',problem);
    }
    return;
  }
  if (scenePlan!==plan || request!==plan.request) return;
  plan.token=response.token;
  plan.model=response.model;
  if (initial || !plan.initialized) {
    plan.initialized=true;
    renderScenePreflight(response.checks || []);
    const list=$('bookSceneSourceList');
    list.replaceChildren();
    for (const choice of response.choices) {
      const row=element('li'), label=element('label',null,'book-brain-choice');
      const input=element('input');
      input.type='checkbox';
      input.checked=choice.selected;
      input.onchange=()=>{
        if (input.checked) plan.omit.delete(choice.key); else plan.omit.add(choice.key);
        refreshScenePlan(plan);
      };
      const caption=element('span');
      caption.append(element('strong',choice.label),element('small',choice.value));
      label.append(input,caption);
      row.append(label);
      list.append(row);
    }
    $('bookSceneChoices').hidden=!response.choices.length;
  }
  $('bookScenePayload').textContent=response.body;
  $('bookSceneInstruction').textContent=response.instruction;
  const notice=response.continuation ? 'Новые абзацы добавятся после текущего текста. ' :
    plan.input.text.trim() ? 'Будет заменён только черновик. ' : '';
  const extra=(response.protected ? ' Защищённые строки включены.' : '')+
    (response.activeLessons ? ' Принятые стилистические уроки включены.' : '');
  const timeLabel=sceneTimeLabel(response.timeScope);
  const model=response.model, proposal=response.scenePlan?.mode==='proposal';
  renderSceneLogic($('bookSceneLogic'),response.scenePlan);
  $('bookSceneModelRate').textContent=proposal ? '' : (model?.message || 'Тариф не подтверждён.');
  $('bookScenePaidRow').hidden=proposal || !model?.allowed || !model.paid;
  $('bookSceneSend').textContent=model?.paid ? 'Отправить платный запрос' : 'Отправить и написать';
  $('bookSceneConsentStatus').textContent=proposal ? 'Запрос не отправлен.' :
    model?.allowed ? (notice+extra+(timeLabel ? ' Время сцены: '+timeLabel+'.' : '')).trim() :
    'Генерация остановлена: выбери доступную модель. Автоматической замены нет.';
  syncSceneSend();
  const count=response.choices.filter(row=>row.selected).length;
  ringEvent(plan.input.id,model?.allowed && !proposal ? 'previewReady' : 'previewError',
    proposal ? 'Это обсуждение, а не запрос.' :
    model?.allowed ? 'Подборка готова · материалов: '+count+'.' : 'Тариф модели не подтверждён.',{replaceStep:true});
}
$('bookSceneProfile').onchange=()=>{
  if (!scenePlan || booksBusy) return;
  scenePlan.profile=$('bookSceneProfile').value;
  refreshScenePlan(scenePlan);
};
$('bookScenePaid').onchange=syncSceneSend;
function booksRenderRings() {
  const ring = window.tenBookRings;
  if (!ring || !booksCurrent) return;
  const {book,draft,parts}=booksCurrent;
  const {prompt,pov,text}=booksFormValue();
  const warnings=draft?.warnings || [];
  const signal=ringTraces.get(book.id);
  const event=signal?.kind;
  const phase=ringReviewing ? 'studio' : event==='generating' ? 'engine' :
    event==='preview' || event==='previewReady' || event==='previewError' ? 'draft' :
    event==='error' ? signal.at || 'engine' : event==='accepted' ? 'book' : warnings.length ? 'check' :
    text.trim() ? 'reader' : prompt.trim() ? 'draft' : 'idle';
  const stageLabel=({
    preview:'Подбирает память…',previewReady:'Контекст готов',previewError:'Подбор остановлен',
    generating:'Ждёт ответа Cloud.ru…',error:'Действие не завершено',accepted:'Часть принята'
  })[event] || (phase==='idle' && parts.length ? 'Роман открыт' : '');
  const sent=draft?.context?.selection || [];
  const structured=draft?.conflict_rows || [];
  const draftWarnings=draft?.review_notes || (structured.length ? [] : warnings);
  const sourcePart=partId=>parts.find(p=>p.id===partId);
  const comparisons=structured.map(row=>({...row,chapter:sourcePart(row.before.partId)?.chapter,
    title:sourcePart(row.before.partId)?.title || '',draftTitle:draft?.title || 'Текущий черновик'}));
  const chapters=new Map();
  for (const part of parts) chapters.set(part.chapter,(chapters.get(part.chapter)||0)+1);
  ring.render({
    id:book.id,title:book.title,premise:book.premise,chapters,phase,signal,stageLabel,busy:booksBusy,dirty:booksDirty(),
    failed:event==='error' || event==='previewError',sent,sentMemory:draft?.context,comparisons,draftWarnings,
    prompt,pov,hasParts:!!parts.length,hasProse:!!text.trim(),warnings,report:ringReport,
    capture:draft?.captured_note && prompt.includes(draft.captured_note) ? draft.captured_note : '',
    generated:sceneState.generated,memory:sceneState.context,memoryStatus:$('booksSceneStatus').textContent,
    characters:sceneState.context?.characters || [],
    hasSource:id=>parts.some(part=>part.id===id),
    preview:()=>$('booksScenePreview').onclick(),
    source:booksOpenSource,
    character:label=>window.tenBookBrain?.openCharacter?.(label),
    go:booksGoFromRing
  });
}
function booksGoFromRing(node,chapter) {
  if (!booksCurrent || booksBusy) return;
  if (node==='studio') {
    booksSwitchTab('booksTabStudio');
    const target=ringReport ? $('studioReport') : $('studioMode');
    target.scrollIntoView({block:'start'});
    target.tabIndex=0;
    target.focus({preventScroll:true});
  } else if (node==='book') {
    booksSwitchTab('booksTabCanon');
    const part=booksCurrent.parts.find(p=>p.chapter===chapter);
    if (part && !reader()?.readChapter?.(chapter)) reader()?.goToPart(part.id,part.chapter,1);
  } else if (node==='reader') {
    booksSwitchTab('booksTabWrite');
    manualOpen=false;
    const {text,title}=booksFormValue();
    reader()?.draft(text,title);
    booksSyncActions();
    const page=$('booksDraftPage');
    page.tabIndex=-1;
    if (!reader()?.readDraft?.()) page.scrollIntoView({block:'start'});
    page.focus({preventScroll:true});
  } else if (node==='check' && !$('booksConflicts').hidden) {
    booksSwitchTab('booksTabWrite');
    $('booksConflicts').scrollIntoView({block:'center'});
    $('booksConfirm').focus({preventScroll:true});
  } else {
    if (node==='engine' && preferences?.hasKey && $('booksGenerate').hidden) {
      manualOpen=true;
      booksSyncActions();
    }
    focusNovelNode(node==='check' ? 'canon' : node);
  }
}
function novelRoute(kind,result,message,extra={}) {
  if (!result?.book?.id) return;
  if (kind!=='select') ringEvent(result.book.id,kind,message,extra);
  document.dispatchEvent(new CustomEvent('novel-route',{detail:{
    kind,id:result.book.id,title:result.book.title,message,...extra
  }}));
}

function booksReport(message, error = false) {
  $('booksStatus').textContent = error ? '' : message;
  $('booksError').textContent = error ? message : '';
  $('booksError').hidden = !error;
}
function booksFormValue() {
  const values = {};
  for (const name of ['chapter','title','prompt','text','facts','tone','pov','memoryAnchor']) {
    values[name] = booksFields.namedItem(name)?.value ?? '';
  }
  values.tone = bookTone(values.tone);
  return values;
}
function booksDirty() {
  return !!booksCurrent && JSON.stringify(booksFormValue()) !== booksSaved;
}
function stopBookSaveTimer() {
  if (booksSaveTimer) clearTimeout(booksSaveTimer);
  booksSaveTimer = 0;
}
function queueBookAutosave() {
  stopBookSaveTimer();
  if (!booksRoom.open || booksBusy || booksLeaving || !booksDirty()) return;
  booksSaveTimer = setTimeout(()=>saveBookDraft(),750);
}
function displayBookWarnings(draft) {
  const warnings = draft?.warnings || [];
  $('booksWarnings').replaceChildren(...warnings.map(text=>element('li',text)));
  $('booksConfirm').checked = false;
}
function displayLogicReview(draft) {
  const panel=$('booksLogicReview'), list=$('booksLogicReviewList');
  const rows=Array.isArray(draft?.logic_review) ? draft.logic_review : [];
  const labels={supported:'Есть опора',attention:'Проверить',uncertain:'Неясно'};
  list.replaceChildren(...rows.map(row=>{
    const item=element('li');
    item.append(element('span',labels[row.status] || 'Проверить','books-hint'),element('p',row.message));
    if (row.quote) item.append(element('blockquote',row.quote));
    if (row.priorQuote) item.append(element('blockquote','Было: '+row.priorQuote));
    return item;
  }));
  panel.hidden=!rows.length;
  panel.open=false;
}
function displayBookCraft(draft) {
  const panel = $('booksCraftNotes');
  const notes = $('booksStyleNotes'), ideas = $('booksPlotSuggestions');
  const repeated = (Array.isArray(draft?.style_notes) ? draft.style_notes : [])
    .filter(note=>typeof note?.phrase==='string' && note.phrase.trim())
    .map(note=>{
      const refs = (Array.isArray(note.parts) ? note.parts : [])
        .filter(part=>Number.isInteger(part?.chapter) && part.chapter>0)
        .map(part=>'гл. '+part.chapter);
      const here = Number.isInteger(note.occurrences) && note.occurrences > 1 ?
        ' · в черновике: '+note.occurrences : '';
      return element('li','«'+note.phrase+'»'+here+(refs.length ? ' · '+[...new Set(refs)].join(', ') : ''));
    });
  const suggestions = (Array.isArray(draft?.plot_suggestions) ? draft.plot_suggestions : [])
    .filter(text=>typeof text==='string' && text.trim()).map(text=>element('li',text));
  notes.replaceChildren(...repeated);
  ideas.replaceChildren(...suggestions);
  $('booksStyleNotesSection').hidden = !repeated.length;
  $('booksPlotSuggestionsSection').hidden = !suggestions.length;
  panel.hidden = !repeated.length && !suggestions.length;
  panel.open = false;
}
function saveBookDraft() {
  stopBookSaveTimer();
  if (booksSaving) return booksSaving;
  if (!booksDirty() || !booksCurrent) return Promise.resolve(true);
  let payload;
  try {
    if (!booksFields.namedItem('chapter').validity.valid) throw new Error('Проверь номер главы.');
    payload = booksPayload();
  } catch (error) {
    booksSaveError = error.message;
    booksSyncActions();
    return Promise.resolve(false);
  }
  const snapshot = JSON.stringify(booksFormValue());
  booksSaveError = '';
  let completed = false;
  booksSaving = Promise.resolve().then(async () => {
    try {
      const result = await api('books',{action:'save',...payload});
      if (booksCurrent?.book.id===payload.id) {
        // The server revision advances, but never repaint typing with an older response.
        booksCurrent = result;
        booksSaved = snapshot;
        displayBookWarnings(result.draft);
        displayBookCraft(result.draft);
      }
      completed = true;
      return true;
    } catch (error) {
      booksSaveError = error.message;
      return false;
    }
  }).finally(()=>{
    booksSaving = null;
    booksSyncActions();
    if (completed) queueBookAutosave();
  });
  booksSyncActions();
  return booksSaving;
}
async function booksCanLeave() {
  if (booksBusy || booksLeaving) return false;
  booksLeaving = true;
  stopBookSaveTimer();
  try {
    if (booksSaving) await booksSaving;
    if (booksDirty()) await saveBookDraft();
    return !booksDirty() || window.confirm('Черновик не сохранился. Выйти без сохранения последних изменений?');
  } finally { booksLeaving = false; }
}
async function settleBookAutosave() {
  stopBookSaveTimer();
  if (booksSaving) await booksSaving;
}
window.addEventListener('beforeunload',event=>{
  if (booksRoom.open && booksDirty()) { event.preventDefault(); event.returnValue = true; }
});
function booksSyncActions() {
  const dirty = booksDirty();
  $('booksClose').disabled = booksBusy;
  if ($('booksShowMap')) $('booksShowMap').disabled = booksBusy && !novelGenerationId;
  booksEditor.querySelectorAll('button, input, textarea, select').forEach(item => item.disabled = booksBusy);
  $('booksCreate').querySelectorAll('button, input, textarea').forEach(item => item.disabled = booksBusy);
  $('booksCreateSubmit').disabled=booksBusy || (!String($('booksCreatePremise').value || '').trim() && !String($('booksCreateTitle').value || '').trim());
  $('booksList').querySelectorAll('button').forEach(item => item.disabled = booksBusy);
  $('booksShelfManage').querySelectorAll('button').forEach(item => item.disabled = booksBusy);
  $('booksTrashStart').hidden = !booksCurrent || !$('booksTrashConfirm').hidden;
  $('booksShelfSearch').disabled = booksBusy;
  for (const [tab] of booksTabs) $(tab).disabled = booksBusy && !(novelGenerationId && tab==='booksTabCanon');
  const hasCloud = !!preferences?.hasKey;
  const draft = booksCurrent?.draft;
  const prose = !!booksFields.namedItem('text').value.trim();
  const premise = !!booksCurrent?.book.premise?.trim();
  const first = !booksCurrent?.parts.length;
  const hasPrompt = !!booksFields.namedItem('prompt').value.trim();
  sceneSync();
  $('booksGenerate').disabled = booksBusy || !hasCloud || !!sceneState.question;
  $('booksGenerate').hidden = !hasCloud || (prose && !manualOpen);
  const continuesDraft = prose && /^(?:дальше|продолжи|продолжай|следующая сцена|следующая часть)(?:\s|[.!?,…:]|$)/i.test(
    booksFields.namedItem('prompt').value.trim());
  $('booksGenerate').textContent = prose ? (continuesDraft ? 'Дополнить черновик' : 'Переписать часть') :
    first ? 'Написать часть' : 'Продолжить';
  $('booksGenerate').classList.toggle('books-primary',!prose && !manualOpen);
  $('booksManual').hidden = manualOpen || prose;
  $('booksManual').classList.toggle('books-primary',!hasCloud);
  $('booksManuscript').hidden = !manualOpen;
  $('booksDraftPage').hidden = !prose || manualOpen;
  $('booksEditText').hidden = !prose && !manualOpen;
  $('booksEditText').textContent = manualOpen ? 'Читать' : 'Редактировать';
  $('booksEditText').disabled = booksBusy;
  $('booksDraftActions').hidden = !(manualOpen || prose || booksSaveError);
  $('booksSave').hidden = !booksSaveError;
  $('booksSave').textContent = 'Повторить сохранение';
  $('booksSave').disabled = booksBusy || !dirty || !!booksSaving;
  $('booksCloudHint').textContent = !hasCloud && !prose && !manualOpen
    ? 'Можно писать вручную. Для генерации настройте Cloud.ru.'
    : first && premise && !hasPrompt && !prose && !manualOpen
      ? 'Можно оставить пустым: начнём по сохранённой задумке.'
      : !first && !hasPrompt && !prose && !manualOpen ? 'Можно оставить пустым: продолжим с принятой части.' : '';
  $('booksCloudHint').hidden = !$('booksCloudHint').textContent;
  const warnings = draft?.warnings || [];
  const needConfirmation = warnings.length > 0;
  $('booksConflicts').hidden = !needConfirmation;
  $('booksConfirm').disabled = booksBusy || dirty;
  if (dirty) $('booksConfirm').checked = false;
  const historical=!!booksFields.namedItem('memoryAnchor')?.value;
  const anchorConflict=historical && !!booksFields.namedItem('facts').value.trim();
  $('booksAnchorHint').hidden=!historical;
  $('booksAnchorConflict').hidden=!anchorConflict;
  $('booksAccept').disabled = booksBusy || !prose || anchorConflict ||
    (!dirty && needConfirmation && !$('booksConfirm').checked);
  $('booksAccept').hidden = !prose;
  studioSync();
  $('booksDraftState').textContent = !booksCurrent ? '' : booksSaveError
    ? 'Не сохранилось: '+booksSaveError
    : booksSaving ? 'Сохраняю на ПК…'
    : dirty ? 'Изменения ещё не сохранены.'
    : draft ? 'Сохранено на ПК.' : '';
  $('booksDraftState').classList.toggle('books-save-error',!!booksSaveError);
  $('booksDraftState').setAttribute('data-state',booksSaveError ? 'error' : booksSaving ? 'saving' :
    dirty ? 'dirty' : draft ? 'saved' : '');
  booksRenderRings();
  booksRenderBrain();
  syncSceneSend();
}
async function booksTask(work) {
  if (booksBusy) return;
  booksBusy = true;
  booksReport('Загрузка…');
  booksSyncActions();
  try {
    await work();
  } catch (error) {
    booksReport(error.message, true);
  } finally {
    booksBusy = false;
    booksSyncActions();
    queueBookAutosave();
  }
}
function booksRenderShelf() {
  const list = $('booksList');
  const previousLeft=list.scrollLeft, previousTop=list.scrollTop;
  list.replaceChildren();
  const search=$('booksShelfSearch');
  $('booksShelfSearchLabel').hidden=booksShelf.length<5 && !search.value;
  const norm=text=>String(text).normalize('NFC').toLocaleLowerCase('ru').replace(/ё/g,'е').trim();
  const tokens=norm(search.value).split(/\s+/u).filter(Boolean);
  const books=booksShelf.filter(book=>tokens.every(token=>norm(book.title).includes(token)));
  $('booksShelfCount').textContent=tokens.length ? 'Найдено: '+books.length+' из '+booksShelf.length :
    booksShelf.length ? 'Романов: '+booksShelf.length : '';
  if (!books.length) list.append(element('p',booksShelf.length ? 'На полке ничего не найдено.' :
    'Полка пока пуста.','books-shelf-empty'));
  let active=null;
  for (const book of books) {
    const button = element('button',null,'books-shelf-book');
    const words=book.title.match(/[\p{L}\p{N}]+/gu) || [];
    const cover=element('span',null,'books-cover');
    cover.dataset.mark=words.slice(0,2).map(word=>Array.from(word)[0].toLocaleUpperCase('ru')).join('') || '·';
    cover.dataset.ink=String((words[0]?.codePointAt(0) || 0)%4);
    cover.setAttribute('aria-hidden','true');
    button.append(cover,element('span',book.title,'books-shelf-name'));
    button.type = 'button';
    button.disabled=booksBusy;
    if (booksCurrent?.book.id === book.id) {
      button.setAttribute('aria-current','true');
      active=button;
    }
    button.onclick = async () => {
      if (booksCurrent?.book.id !== book.id && await booksCanLeave() && booksRoom.open) {
        booksTask(async () => {
          booksShow(await api('books',{action:'get',id:book.id}));
          booksSwitchTab(lastBookTab(book.id),false,false);
          booksReport('Роман открыт.');
          $('booksTitle').focus();
        });
      }
    };
    list.append(button);
  }
  list.scrollLeft=previousLeft;
  list.scrollTop=previousTop;
  if (active && list.getClientRects().length) {
    // Scroll the shelf only, not the dialog or the writing position.
    const box=list.getBoundingClientRect(), selected=active.getBoundingClientRect();
    if (selected.left<box.left) list.scrollLeft+=selected.left-box.left-3;
    else if (selected.right>box.right) list.scrollLeft+=selected.right-box.right+3;
    if (selected.top<box.top) list.scrollTop+=selected.top-box.top-3;
    else if (selected.bottom>box.bottom) list.scrollTop+=selected.bottom-box.bottom+3;
  }
}
$('booksShelfSearch').oninput=booksRenderShelf;
function clearShelfConfirm() {
  shelfConfirmSerial++;
  $('booksTrashConfirm').hidden=true;
  $('booksTrashStart').hidden=!booksCurrent;
}
function renderTrash(rows) {
  trashLoad++;
  const list=$('booksTrashList');
  list.replaceChildren();
  if (!rows.length) list.append(element('p','Корзина пуста.','books-hint'));
  for (const book of rows) {
    const row=element('div',null,'books-trash-row');
    const action=element('button','Восстановить','books-action books-quiet');
    action.type='button';
    action.setAttribute('aria-label','Восстановить «'+book.title+'»');
    action.onclick=()=>booksTask(async ()=>{
      const result=await api('books',{action:'restore',id:book.id,book_version:book.version});
      booksShelf=result.books;
      $('booksShelfSearch').value='';
      renderTrash(result.trash);
      if (!booksCurrent) {
        const restored=await api('books',{action:'get',id:book.id});
        booksShow(restored);
        $('booksNew').open=false;
      }
      booksRenderShelf();
      booksReport('Роман «'+book.title+'» восстановлен.');
      $('booksTrash')?.querySelector('summary')?.focus({preventScroll:true});
    });
    row.append(element('strong',book.title),action);
    list.append(row);
  }
}
$('booksShelfManage').ontoggle=()=>{
  if (!$('booksShelfManage').open) {
    clearShelfConfirm();
    $('booksTrash').open=false;
  }
};
$('booksTrash').ontoggle=async ()=>{
  if (!$('booksTrash').open) return;
  const panel=$('booksTrashList'), token=++trashLoad;
  panel.replaceChildren(element('p','Загружаю корзину…','books-hint'));
  try {
    const result=await api('books',{action:'trashList'});
    if (token===trashLoad && $('booksTrash').open) renderTrash(result.trash);
  } catch (error) {
    if (token===trashLoad && $('booksTrash').open) panel.replaceChildren(element('p',error.message,'books-hint'));
  }
};
$('booksTrashStart').onclick=()=>{
  if (!booksCurrent || booksBusy) return;
  shelfConfirmSerial++;
  $('booksTrashConfirmTitle').textContent='Убрать «'+booksCurrent.book.title+'»?';
  $('booksTrashConfirm').hidden=false;
  $('booksTrashStart').hidden=true;
  $('booksTrashCancel').focus();
};
$('booksTrashCancel').onclick=()=>{
  clearShelfConfirm();
  $('booksTrashStart').focus();
};
$('booksTrashApply').onclick=async ()=>{
  if (!booksCurrent || booksBusy || booksLeaving || $('booksTrashConfirm').hidden) return;
  const id=booksCurrent.book.id, confirmation=shelfConfirmSerial;
  await settleBookAutosave();
  if (booksDirty() && !await saveBookDraft()) {
    booksReport('Сначала сохрани черновик. Роман остался на полке.',true);
    return;
  }
  if (!booksRoom.open || booksCurrent?.book.id!==id || booksDirty() || booksBusy ||
      confirmation!==shelfConfirmSerial || !$('booksShelfManage').open) return;
  await booksTask(async ()=>{
    const book=booksCurrent.book;
    const result=await api('books',{action:'trash',id,book_version:book.version});
    reader()?.beforeNavigate?.();
    ringEvent(id,'reset');
    document.dispatchEvent(new CustomEvent('novel-route',{detail:{kind:'trash',id}}));
    booksCurrent=null;
    booksSaved='';
    booksShelf=result.books;
    $('booksShelfSearch').value='';
    clearShelfConfirm();
    $('booksShelfManage').open=false;
    renderTrash(result.trash);
    $('booksWorkspace').hidden=true;
    $('booksWelcome').hidden=false;
    clearScenePlan();
    try { localStorage.removeItem('tenmireika.books.last'); } catch {}
    booksRenderShelf();
    if (booksShelf.length) booksShow(await api('books',{action:'get',id:booksShelf[0].id}));
    else $('booksNew').open=true;
    booksReport('Роман «'+book.title+'» в корзине. Его можно восстановить.');
    $('booksShelfManage').querySelector('summary')?.focus({preventScroll:true});
  });
};
function booksShow(result) {
  clearScenePlan();
  const {book,parts,draft,canon} = result;
  const wasSameBook = booksCurrent?.book.id === book.id;
  reader()?.beforeNavigate?.();
  booksCurrent = result;
  sceneLoadParts(parts,wasSameBook);
  sceneClear('memory');
  if (!wasSameBook) {
    clearShelfConfirm();
    studioReset();
    ringReport = '';
    booksSwitchTab('booksTabWrite',false,false);
    $('booksPremiseDetails').open = false;
    $('booksOptions').open = false;
    novelRoute('select',result,draft ? 'Черновик сохранён на ПК.' : 'Роман открыт.');
  }
  else studioClearPreview();
  $('booksWorkspace').hidden = false;
  $('booksWelcome').hidden = true;
  $('booksTitle').textContent = book.title;
  $('booksTitle').tabIndex = -1;
  $('booksPremise').textContent = book.premise || '';
  $('booksPremiseDetails').hidden = !book.premise;
  const partCount = parts.length;
  $('booksProgress').textContent = 'Глава '+(draft?.chapter ?? parts.at(-1)?.chapter ?? 1)
    +' · принято частей: '+partCount;
  try { localStorage.setItem('tenmireika.books.last',String(book.id)); } catch {}
  const previous = parts.at(-1);
  const anchorField=booksFields.namedItem('memoryAnchor');
  anchorField.replaceChildren();
  const defaultAnchor=element('option','По ходу романа');
  defaultAnchor.value=''; anchorField.append(defaultAnchor);
  const anchorOptions=new Set(['']);
  for (const part of parts) {
    if (part.memory_anchor || !Number.isSafeInteger(part.id) || part.id<1) continue;
    for (const [side,label] of [['before','До'],['after','После']]) {
      const option=element('option',label+' · гл. '+part.chapter+' · '+(part.title || 'часть'));
      option.value=side+':'+part.id; anchorOptions.add(option.value);
      anchorField.append(option);
    }
  }
  const memoryAnchor=draft?.memory_anchor || draft?.memoryAnchor || '';
  if (!anchorOptions.has(memoryAnchor)) {
    const missing=element('option','Сохранённая точка недоступна · выберите другую');
    missing.value=memoryAnchor;
    anchorField.append(missing);
  }
  const values = {
    chapter:draft?.chapter ?? previous?.chapter ?? 1, title:draft?.title ?? '',
    prompt:draft?.prompt ?? '', text:draft?.text ?? '',
    tone:bookTone(draft?.tone ?? previous?.tone), pov:draft?.pov ?? '', memoryAnchor,
    facts:Object.entries(draft?.facts || {}).map(([key,value]) => key+': '+value).join('\n')
  };
  Object.entries(values).forEach(([name,value]) => booksFields.namedItem(name).value = value);
  booksSaved = JSON.stringify(booksFormValue());
  booksSaveError = '';
  displayBookWarnings(draft);
  displayBookCraft(draft);
  displayLogicReview(draft);
  sceneRenderMemory(draft?.context ?? result.context,draft?.aftermath ?? result.aftermath,true);
  manualOpen = false;
  reader()?.render(result);
  reader()?.draft(values.text,values.title);
  $('booksFactCount').textContent = values.facts ? '('+Object.keys(draft.facts).length+')' : '';
  if (!wasSameBook || !draft) $('booksFacts').open = false;
  const memory = $('booksCanon');
  memory.replaceChildren();
  if (!Object.keys(canon).length) memory.append(element('dd','Канон пока пуст.'));
  for (const [key,fact] of Object.entries(canon)) {
    const value = element('dd',fact.value);
    const source = parts.find(p=>p.id === fact.part_id);
    if (source) value.append(element('small','Источник: глава '+source.chapter+' · '+source.title));
    memory.append(element('dt',key),value);
  }
  booksRenderShelf();
  booksSyncActions();
  const activeTab = booksTabs.find(([button])=>$(button).getAttribute('aria-selected')==='true');
  if (activeTab) reader()?.restore(activeTab[0]);
}
function booksPayload() {
  const {chapter,title,prompt,text,facts,tone,pov,memoryAnchor} = booksFormValue();
  const entries = new Map();
  for (const line of facts.split('\n')) {
    if (!line.trim()) continue;
    const colon = line.indexOf(':');
    if (colon < 1 || !line.slice(0,colon).trim() || !line.slice(colon+1).trim()) {
      throw new Error('В фактах пишите одну строку в формате «что: значение».');
    }
    const key = line.slice(0,colon).trim();
    if (entries.has(key)) throw new Error('Факт «'+key+'» указан дважды.');
    entries.set(key,line.slice(colon+1).trim());
  }
  return {id:booksCurrent.book.id, chapter:Number(chapter), title,prompt,text,tone,pov:pov.trim(),
          facts:Object.fromEntries(entries),memoryAnchor,revision:booksCurrent.draft?.revision};
}
function focusNovelNode(node) {
  booksSwitchTab(node==='canon' ? 'booksTabCanon' : 'booksTabWrite');
  const panel = node==='canon' ? $('booksCanonTitle') :
    node==='engine' && preferences?.hasKey ? $('booksGenerate') : booksFields.namedItem('prompt');
  if (node==='canon') panel.tabIndex = -1;
  panel.scrollIntoView({block:'center'});
  panel.focus({preventScroll:true});
}
async function openBooksRoom(preferredId=null,node=null) {
  // Existing keyboard/button handlers pass an Event; only our route passes an ID.
  if (typeof preferredId !== 'string') preferredId = null;
  if (booksBusy && preferredId && booksCurrent?.book.id !== preferredId) return;
  if (booksRoom.open) {
    if (node && preferredId===booksCurrent?.book.id) focusNovelNode(node);
    return;
  }
  clearScenePlan();
  $('booksShelfManage').open=false;
  $('booksShelfSearch').value='';
  booksRoom.showModal();
  $('booksError').hidden = true;
  $('booksStatus').textContent = '';
  $('booksLayout').hidden = !serverMode;
  $('booksOffline').hidden = serverMode;
  if (!serverMode) return;
  if (booksBusy) {
    if (novelGenerationId && preferredId===booksCurrent?.book.id && node==='canon') focusNovelNode('canon');
    return;
  }
  booksSwitchTab('booksTabWrite',false,false);
  await booksTask(async () => {
    ({books:booksShelf} = await api('books',{action:'list'}));
    if (!booksShelf.length) $('booksNew').open=true;
    let last = preferredId || booksCurrent?.book.id;
    if (!last) { try { last = localStorage.getItem('tenmireika.books.last'); } catch {} }
    const selectedBook = booksShelf.find(item=>item.id===last);
    if (selectedBook) {
      booksShow(await api('books',{action:'get',id:selectedBook.id}));
      if (!node) booksSwitchTab(lastBookTab(selectedBook.id),false,false);
    } else {
      booksCurrent = null;
      $('booksWorkspace').hidden = true;
      $('booksWelcome').hidden = false;
    }
    booksRenderShelf();
    booksReport('');
  });
  if (node && booksCurrent?.book.id===preferredId) focusNovelNode(node);
}
$('openBooks').onclick = openBooksRoom;
$('booksClose').onclick = async () => { if (await booksCanLeave()) { reader()?.beforeNavigate?.(); booksRoom.close(); } };
if ($('booksShowMap')) $('booksShowMap').onclick = async () => {
  if (novelGenerationId || await booksCanLeave()) {
    reader()?.beforeNavigate?.();
    booksRoom.close();
    if (mobile.matches) delete main.dataset.panel;
  }
};
booksRoom.oncancel = event => { event.preventDefault(); $('booksClose').onclick(); };
document.addEventListener('novel-route-open',event=>openBooksRoom(event.detail.id,event.detail.node));
function syncNewBookButton() {
  $('booksCreateSubmit').disabled=booksBusy ||
    (!$('booksCreatePremise').value.trim() && !$('booksCreateTitle').value.trim());
}
function queueWorkingTitle() {
  clearTimeout(namingTimer);
  const stamp=++namingSerial;
  const premise=$('booksCreatePremise').value.trim(), title=$('booksCreateTitle');
  if (manualTitle) { syncNewBookButton(); return; }
  title.value='';
  title.removeAttribute('data-autoname');
  syncNewBookButton();
  $('booksNameHint').textContent=premise ? 'Подбираю по задумке…' : 'Можно вписать своё или оставить выбор движку.';
  if (!premise) return;
  namingTimer=setTimeout(async ()=>{
    try {
      const proposed=await api('books',{action:'titlePreview',premise});
      if (stamp!==namingSerial || manualTitle || $('booksCreatePremise').value.trim()!==premise) return;
      title.value=proposed.title;
      title.setAttribute('data-autoname','true');
      $('booksNameHint').textContent='Предложено по задумке. Можно изменить.';
    } catch {
      if (stamp!==namingSerial || manualTitle) return;
      $('booksNameHint').textContent='Название можно вписать или подобрать при создании.';
    }
    syncNewBookButton();
  },220);
}
$('booksCreatePremise').oninput=queueWorkingTitle;
$('booksCreateTitle').oninput=()=>{
  manualTitle=!!$('booksCreateTitle').value.trim();
  $('booksCreateTitle').removeAttribute('data-autoname');
  $('booksNameHint').textContent=manualTitle ? 'Используем твоё название.' : '';
  queueWorkingTitle();
};
$('booksCreate').onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const body = Object.fromEntries(new FormData(form));
  if (!manualTitle && $('booksCreateTitle').getAttribute('data-autoname')==='true') body.title='';
  if (!await booksCanLeave() || !booksRoom.open) return;
  booksTask(async () => {
    const result = await api('books',{action:'create',...body});
    booksShelf.unshift(result.book);
    booksShow(result);
    form.reset();
    manualTitle=false;
    queueWorkingTitle();
    $('booksNew').open = false;
    booksReport('Роман создан. Его канон пока пуст.');
    booksFields.namedItem('prompt').focus();
  });
};
$('booksManual').onclick = booksOpenManuscript;
$('booksEditText').onclick = () => {
  if (!manualOpen) return booksOpenManuscript();
  manualOpen = false;
  reader()?.draft(booksFields.namedItem('text').value,booksFields.namedItem('title').value);
  booksSyncActions();
  reader()?.restore('booksTabWrite');
};
booksEditor.oninput = event => {
  if (event?.target?.closest?.('#bookSceneConsent')) return;
  if (event && !['chapter','title','prompt','text','facts','tone','pov','memoryAnchor'].includes(event.target?.name)) return;
  clearScenePlan();
  ringEvent(booksCurrent?.book.id,'reset');
  if (!event || ['chapter','text','prompt','pov','memoryAnchor','facts'].includes(event.target?.name)) {
    sceneClear('memory');
    displayLogicReview(null);
  }
  studioClearPreview();
  booksSaveError = '';
  booksSyncActions();
  queueBookAutosave();
};
$('booksConfirm').onchange = booksSyncActions;
booksEditor.onsubmit = event => {
  event.preventDefault();
  if (!booksBusy) saveBookDraft();
};
$('booksGenerate').onclick = () => {
  if (booksBusy || sceneState.question || !booksValidate()) return;
  booksTask(async () => {
    await settleBookAutosave();
    const input=booksPayload();
    const plan={input,omit:new Set(),request:0,token:null,profile:'free',model:null};
    scenePlan=plan;
    $('bookSceneProfile').value=plan.profile;
    $('bookSceneChoices').open=false;
    $('bookSceneExact').open=false;
    $('bookSceneConsent').hidden=false;
    booksReport('');
    ringEvent(input.id,'preview','Подбираю материалы на ПК.');
    await refreshScenePlan(plan,true);
    // Initial controls were painted while booksTask owns the form.
    $('bookSceneConsentTitle').tabIndex=-1;
    $('bookSceneConsentTitle').focus({preventScroll:true});
  });
};
$('bookSceneCancel').onclick = () => {
  clearScenePlan();
  ringEvent(booksCurrent?.book.id,'cancel','Отправка отменена. Запроса в Cloud.ru не было.');
  $('booksGenerate').focus();
};
$('bookSceneSend').onclick = () => {
  const plan=scenePlan;
  if (booksBusy || !plan?.token || (plan.model?.paid && !$('bookScenePaid').checked) || !booksValidate()) return;
  booksTask(async () => {
    await settleBookAutosave();
    if (scenePlan!==plan || JSON.stringify(plan.input)!==JSON.stringify(booksPayload())) {
      clearScenePlan();
      throw new Error('Черновик изменился. Открой предпросмотр заново.');
    }
    const payload={...scenePlanInput(plan),token:plan.token,confirmPaid:$('bookScenePaid').checked};
    clearScenePlan();
    const starting = booksCurrent;
    novelGenerationId = starting.book.id;
    booksSyncActions();
    booksReport('Cloud.ru готовит черновик…');
    novelRoute('generating',starting,'Запрос передан серверу. Ждём черновик.');
    try {
      const result = await api('books',{action:'generate',...payload,cloud:true});
      booksShow(result);
      const notes = result.draft.warnings || [];
      if (notes.length) novelRoute('conflict',result,'Движок вернул черновик с предупреждениями · '+notes.length+'. Канон не изменён.');
      else novelRoute('draft',result,'Движок вернул черновик. Канон не изменён.');
      booksReport('Черновик готов'+(result.draft.literary_model?.label ? ' · '+result.draft.literary_model.label : '')+'. Прочитайте его перед принятием.');
      if (booksRoom.open && !$('booksWriting').hidden) reader()?.restore('booksTabWrite');
    } catch (error) {
      novelRoute('error',starting,'Черновик не обновлён. '+error.message);
      throw error;
    } finally {
      novelGenerationId = null;
    }
  });
};
$('booksAccept').onclick = () => {
  if (booksBusy || (booksFields.namedItem('memoryAnchor')?.value && booksFields.namedItem('facts').value.trim()) ||
      !booksFields.namedItem('text').value.trim() || !booksValidate()) return;
  const confirmedInitially = !booksDirty() && $('booksConfirm').checked;
  booksTask(async () => {
    await settleBookAutosave();
    const dirty = booksDirty();
    const confirmed = confirmedInitially && $('booksConfirm').checked;
    const starting = booksCurrent;
    if (!dirty && starting.draft?.warnings?.length && !confirmed) {
      $('booksConflicts').scrollIntoView({block:'nearest'});
      booksReport('Проверьте предупреждения перед принятием.');
      return;
    }
    const before = starting.canon;
    try {
      const result = dirty
        ? await api('books',{action:'acceptEdited',...booksPayload(),book_version:starting.book.version,confirm_conflicts:false})
        : await api('books',{action:'accept',id:starting.book.id,revision:starting.draft.revision,confirm_conflicts:confirmed});
      booksShow(result);
      if (result.needs_confirmation) {
        novelRoute('conflict',result,'Перед принятием проверьте изменения. Канон не изменён.',{from:'reader'});
        booksReport('Черновик сохранён. Проверьте предупреждения перед принятием.');
        $('booksConflicts').scrollIntoView({block:'nearest'});
        requestAnimationFrame(()=>$('booksConfirm').focus({preventScroll:true}));
        return;
      }
      const old = new Map(Object.entries(before).map(([k,v])=>[k.toLocaleLowerCase('ru').replaceAll('ё','е'),v.value]));
      const count = Object.entries(result.canon).filter(([k,v])=>old.get(k.toLocaleLowerCase('ru').replaceAll('ё','е'))!==v.value).length;
      novelRoute('accepted',result,'Часть принята · новых или изменённых фактов: '+count+'.',{factCount:count,from:confirmed ? 'check' : 'reader'});
      booksReport('Часть принята. Канон романа обновлён.');
      booksFields.namedItem('prompt').focus();
    } catch (error) {
      novelRoute('error',starting,'Часть не принята. '+error.message,{at:'check'});
      throw error;
    }
  });
};

let studioId = null, studioState = null, studioPreviewData = null, studioReplacement = null;
const studioSelect = $('studioMode'), studioText = booksFields.namedItem('text');
const studioButtonIds = ['studioPreview','studioRun','studioCancel','studioLock','studioCheck'];
const studioMode = () => studioState?.modes?.find(mode=>Number(mode.id)===Number(studioSelect.value));
const studioSelection = () => studioText.value.slice(studioText.selectionStart,studioText.selectionEnd);
function studioStatus(message, failed=false) {
  $('studioStatus').textContent = failed ? '' : message;
  $('studioError').textContent = failed ? message : '';
  $('studioError').hidden = !failed;
}
function studioClearPreview() {
  studioPreviewData = null;
  $('studioPreviewText').textContent = '';
  $('studioSend').hidden = true;
}
function studioReset() {
  studioId = null;
  studioState = null;
  studioReplacement = null;
  studioClearPreview();
  studioStatus('');
  studioSelect.replaceChildren();
  $('studioReport').replaceChildren();
  $('studioLocks').replaceChildren();
  $('studioMissing').replaceChildren();
  $('studioHistory').replaceChildren();
  $('studioArchive').hidden = true;
  $('studioFocus').value = '';
}
function studioSync() {
  const mode = studioMode();
  const blind = Number(mode?.id) === 14;
  const protection = Number(mode?.id) === 16;
  const chosen = studioSelection();
  studioSelect.disabled = booksBusy || !studioState;
  $('studioFocus').disabled = booksBusy || !studioState;
  $('studioFocusRow').hidden = blind || protection;
  $('studioProtection').hidden = !protection;
  $('studioPreview').hidden = protection;
  $('studioGoWrite').hidden = blind;
  $('studioGoWrite').disabled = booksBusy;
  $('studioDescription').textContent = mode?.description || '';
  $('studioSelection').textContent = protection ? '' : blind
    ? 'Читатель увидит только принятые части. Черновик, замысел и канон не передаются.'
    : (chosen ? 'Выделено в рукописи: '+chosen.length+' симв.' : 'Можно выделить отрывок в поле «Рукопись».');
  for (const id of studioButtonIds) $(id).disabled = booksBusy || !studioState;
  $('studioPreview').disabled ||= !mode || !preferences?.hasKey;
  $('studioRun').disabled ||= !studioPreviewData || !preferences?.hasKey;
  $('studioLock').disabled ||= !chosen.trim();
  $('studioHistory').querySelectorAll('button').forEach(button=>button.disabled=booksBusy);
  $('studioReport').querySelectorAll('.studio-citation').forEach(button=>button.disabled=booksBusy);
  $('studioLocks').querySelectorAll('button').forEach(button=>button.disabled=booksBusy);
  const apply = $('studioApply');
  if (apply) apply.disabled = booksBusy || !studioReplacement || studioText.value!==studioReplacement.text;
}
async function studioTask(work) {
  if (booksBusy || !booksCurrent) return;
  await booksTask(async () => {
    booksReport('');
    studioStatus('');
    try { await work(booksCurrent.book.id); }
    catch (error) { studioStatus(error.message,true); }
  });
}
function studioRender(state) {
  const previous = studioSelect.value;
  studioState = state;
  studioSelect.replaceChildren();
  const groups = new Map();
  for (const mode of state.modes || []) {
    const group = mode.group || 'Редактура';
    if (!groups.has(group)) {
      const node = element('optgroup');
      node.label = group;
      groups.set(group,node);
      studioSelect.append(node);
    }
    const option = element('option',mode.id+'. '+mode.title);
    option.value = mode.id;
    groups.get(group).append(option);
  }
  if ((state.modes||[]).some(mode=>String(mode.id)===previous)) studioSelect.value=previous;
  const locks = $('studioLocks');
  locks.replaceChildren();
  for (const line of state.locks || []) {
    const item = element('li',line);
    const remove = element('button','Снять защиту','books-action');
    remove.type = 'button';
    remove.onclick = () => studioTask(async id=>{
      const result = await api('books',{action:'editorLock',id,line,remove:true});
      studioRender({...studioState,...result});
      studioClearPreview();
      studioStatus('Защита снята.');
    });
    item.append(remove);
    locks.append(item);
  }
  if (!locks.childElementCount) locks.append(element('li','Защищённых строк пока нет.'));
  const history = $('studioHistory');
  history.replaceChildren();
  for (const report of state.history || []) {
    const button = element('button',report.title || 'Разбор №'+report.id,'books-action');
    button.type = 'button';
    button.onclick = () => { studioReplacement = null; studioShowReport(report); };
    history.append(button);
  }
  $('studioArchive').hidden = !history.childElementCount;
  studioSync();
}
function studioInput(id) {
  const mode = Number(studioSelect.value);
  const blind = mode === 14;
  return {id,mode,text:blind ? '' : studioText.value,selection:blind ? '' : studioSelection(),
          focus:blind ? '' : $('studioFocus').value,
          ...(blind ? {} : {chapter:Number(booksFields.namedItem('chapter').value)})};
}
const studioKindLabels = new Map([
  ['fact','Наблюдение по тексту'], ['conflict','Возможная несостыковка'],
  ['suggestion','Совет редактора'], ['hypothesis','Предположение']
]);
function studioCitationAddress(ref) {
  const formatChapter = Number.isInteger(ref.chapter) && ref.chapter>0 ? 'Глава '+ref.chapter+' · ' : '';
  if (ref.origin==='draft') return formatChapter+'Черновик · абзац '+ref.paragraph;
  const number=booksCurrent?.parts?.filter(part=>part.chapter===ref.chapter).findIndex(
    part=>part.id===ref.partId);
  return formatChapter+(number>=0 ? 'часть '+(number+1) : 'принятая часть')+' · абзац '+ref.paragraph;
}
function studioOpenCitation(ref, quote, bookId) {
  if (booksBusy || !bookId || booksCurrent?.book.id!==bookId) return;
  const part = ref.origin==='accepted'
    ? booksCurrent.parts.find(item=>item.id===ref.partId && item.chapter===ref.chapter)
    : null;
  const text = ref.origin==='draft' ? studioText.value : part?.text;
  if (typeof text!=='string' || typeof quote!=='string' || !quote ||
      !Number.isSafeInteger(ref.offset) || ref.offset<0 ||
      !Number.isSafeInteger(ref.paragraph) || ref.paragraph<1) {
    studioStatus('Не удалось найти точный источник цитаты.',true);
    return;
  }
  // The backend counts Unicode code points and normalizes newlines.
  // Map that offset back to the original textarea's UTF-16 indices.
  const units=text.match(/\r\n|[\s\S]/gu) || [];
  const needle=quote.replace(/\r\n?/g,'\n');
  const matched=units.slice(ref.offset,ref.offset+Array.from(needle).length).join('');
  const start=units.slice(0,ref.offset).join('').length;
  if (ref.offset>=units.length || matched.replace(/\r\n?/g,'\n')!==needle ||
      (ref.origin==='draft' && Number.isInteger(ref.chapter) &&
        ref.chapter!==Number(booksFields.namedItem('chapter').value))) {
    studioStatus('Цитата больше не совпадает с указанным местом. Запустите разбор заново.',true);
    return;
  }
  if (ref.origin==='draft') {
    booksSwitchTab('booksTabWrite');
    booksOpenManuscript();
    studioText.setSelectionRange(start,start+matched.length);
    return;
  }
  if (!reader()?.goToPart) {
    studioStatus('Не удалось открыть читалку для этой цитаты.',true);
    return;
  }
  booksSwitchTab('booksTabCanon');
  if (!reader().goToPart(part.id,part.chapter,ref.paragraph)) {
    booksSwitchTab('booksTabStudio');
    studioStatus('Точный абзац не найден. Не стала открывать другое совпадение.',true);
  }
}
function studioQuote(parent, quote, refs, count, label='') {
  if (!quote) return;
  if (label) parent.append(element('p',label,'studio-note'));
  parent.append(element('blockquote',quote));
  const citations=Array.isArray(refs) ? refs.filter(ref=>ref &&
    ['draft','accepted'].includes(ref.origin) && Number.isSafeInteger(ref.paragraph) &&
    ref.paragraph>0 && Number.isSafeInteger(ref.offset) && ref.offset>=0) : [];
  if (!citations.length) return;
  const total=Number.isSafeInteger(count) ? Math.max(count,citations.length) : citations.length;
  if (total>1) {
    const extra=total>citations.length ? ' Показано мест: '+citations.length+'.' : '';
    parent.append(element('p','Совпадений: '+total+'. Выберите место.'+extra,'studio-note studio-ambiguity'));
  }
  const sources=element('div',null,'studio-citations');
  const bookId=booksCurrent?.book.id;
  citations.forEach((ref,i)=>{
    const address=studioCitationAddress(ref)+(total>1 ? ' · совпадение '+(i+1) : '');
    const button=element('button',address,'studio-citation');
    button.type='button';
    button.onclick=()=>studioOpenCitation(ref,quote,bookId);
    sources.append(button);
  });
  parent.append(sources);
}
function studioShowReport(report) {
  const target = $('studioReport');
  target.replaceChildren();
  ringReport = report ? report.title || 'Редакторский разбор' : '';
  booksRenderRings();
  if (!report) return;
  target.append(element('h4',report.title || 'Редакторский разбор'));
  if (report.created_at) target.append(element('p',report.created_at,'studio-note'));
  if (report.contextLabel) target.append(element('p',report.contextLabel,'studio-note'));
  if (report.status==='no_findings') target.append(
    element('p','Проблем не найдено в просмотренном отрывке.','studio-conclusion'));
  if (report.status==='insufficient') target.append(
    element('p','Недостаточно текста для уверенного вывода.','studio-conclusion studio-caution'));
  if (report.summary) target.append(element('p',report.summary,'studio-note'));
  if (report.unverifiedCount) target.append(element('p','Часть цитат редактора не совпала с текстом и скрыта. Советы без точной цитаты не считаются доказательством.','studio-note'));
  for (const finding of report.findings || []) {
    const item = element('section',null,'studio-finding');
    const label=studioKindLabels.get(finding.kind);
    item.append(element('span',label || 'Замечание редактора',
      'studio-kind'+(finding.kind==='conflict' ? ' studio-kind-conflict' : '')));
    studioQuote(item,finding.quote,finding.citations,finding.citationCount);
    studioQuote(item,finding.counterquote,finding.counterCitations,finding.counterCitationCount,'С чем сравнили');
    item.append(element('p',finding.issue));
    if (finding.options?.length) {
      const list = element('ol');
      for (const option of finding.options) list.append(element('li',option));
      item.append(list);
    }
    target.append(item);
  }
  for (const option of report.alternatives || []) {
    const row = element('section',null,'studio-finding');
    row.append(element('h5',option.title));
    if (option.benefit) row.append(element('p','Даёт: '+option.benefit));
    if (option.cost) row.append(element('p','Цена или риск: '+option.cost));
    target.append(row);
  }
  if (report.replacement) {
    target.append(element('h5','Предложенная замена'),element('pre',report.replacement,'studio-replacement'));
    if (studioReplacement) {
      const button = element('button','Заменить выделенный фрагмент','books-action');
      button.type='button';
      button.id='studioApply';
      button.onclick = studioApply;
      target.append(button);
    } else {
      target.append(element('p','Замена не применяется автоматически. Её можно перенести вручную.','studio-note'));
    }
  }
  studioSync();
}
function studioApply() {
  const proposal = studioReplacement;
  if (!proposal || booksBusy || proposal.text!==studioText.value || proposal.id!==booksCurrent?.book.id) return;
  if (!window.confirm('Заменить только этот фрагмент в черновике? Остальной текст и канон не изменятся.')) return;
  studioTask(async id=>{
    const start = proposal.text.indexOf(proposal.source);
    if (start<0 || proposal.text.indexOf(proposal.source,start+1)!==-1) {
      throw new Error('В рукописи нет единственного совпадения. Выдели более точный фрагмент.');
    }
    const next = proposal.text.slice(0,start)+proposal.value+proposal.text.slice(start+proposal.source.length);
    if (next.length>studioText.maxLength && studioText.maxLength>0) throw new Error('После замены черновик слишком длинный.');
    const {missing} = await api('books',{action:'editorCheck',id,before:proposal.text,text:next});
    if (missing?.length) throw new Error('Правка задевает защищённые строки. Черновик не изменён.');
    if (studioText.value!==proposal.text) throw new Error('Черновик изменился. Запусти разбор снова.');
    studioText.value = next;
    queueBookAutosave();
    booksSwitchTab('booksTabWrite');
    booksOpenManuscript();
    studioText.setSelectionRange(start,start+proposal.value.length);
    studioReplacement = null;
    studioClearPreview();
    $('studioApply')?.remove();
    booksReport('Заменён только выбранный фрагмент. Сохраните черновик или примите часть.');
  });
}
function studioLoad() {
  if (!booksCurrent || studioId===booksCurrent.book.id) return;
  studioTask(async id=>{
    studioRender(await api('books',{action:'editor',id}));
    studioId = id;
  });
}
$('studioGoWrite').onclick = () => {
  booksSwitchTab('booksTabWrite');
  booksOpenManuscript();
};
studioSelect.onchange = () => { studioClearPreview(); studioSync(); };
$('studioFocus').oninput = () => { studioClearPreview(); studioSync(); };
studioText.addEventListener('select',studioSync);
studioText.addEventListener('pointerup',studioSync);
studioText.addEventListener('keyup',studioSync);
$('studioPreview').onclick = () => studioTask(async id=>{
  const input = studioInput(id);
  const result = await api('books',{action:'editorPreview',...input});
  studioPreviewData = {input,token:result.token};
  $('studioPreviewText').textContent = result.text;
  $('studioPreviewInfo').textContent = (result.contextLabel ? result.contextLabel+' ' : '')+
    'Будет отправлено: '+(result.characterCount ?? result.text.length)+' символов.';
  $('studioSend').hidden = false;
  $('studioRun').focus();
});
$('studioCancel').onclick = () => { studioClearPreview(); studioSync(); $('studioPreview').focus(); };
$('studioRun').onclick = () => {
  const preview = studioPreviewData;
  if (!preview || !preferences?.hasKey || !booksCurrent || booksBusy) return;
  if (JSON.stringify(preview.input)!==JSON.stringify(studioInput(booksCurrent.book.id))) {
    studioClearPreview();
    studioSync();
    return studioStatus('Черновик или выделение изменились. Открой предпросмотр заново.',true);
  }
  studioTask(async id=>{
    studioClearPreview();
    studioStatus('Cloud.ru готовит разбор…');
    ringReviewing=true;
    booksRenderRings();
    let result;
    try {
      result = await api('books',{action:'editorRun',...preview.input,cloud:true,token:preview.token});
    } finally {
      ringReviewing=false;
      booksRenderRings();
    }
    const report = result.report || result;
    studioRender({...studioState,...result,history:result.history || [report,...(studioState.history||[])]});
    const {selection,text,mode} = preview.input;
    const start = selection ? text.indexOf(selection) : -1;
    studioReplacement = mode===15 && report.source===selection && report.replacement && start>=0 &&
      text.indexOf(selection,start+1)===-1 ? {id,text,source:selection,value:report.replacement} : null;
    studioShowReport(report);
    studioStatus('Разбор готов. Рукопись и канон не изменены.');
  });
};
$('studioLock').onclick = () => studioTask(async id=>{
  const line = studioSelection().trim();
  if (!line) throw new Error('Сначала выдели фрагмент в рукописи.');
  const result = await api('books',{action:'editorLock',id,line});
  studioRender({...studioState,...result});
  studioClearPreview();
  studioStatus('Строка закреплена.');
});
$('studioCheck').onclick = () => studioTask(async id=>{
  const {missing} = await api('books',{action:'editorCheck',id,text:studioText.value});
  $('studioMissing').replaceChildren(...(missing||[]).map(line=>element('li',line)));
  studioStatus(missing?.length ? 'Этих защищённых строк нет в черновике:' : 'Защищённые строки из сохранённого черновика не изменены. Запроса в облако не было.');
});


// A deliberate, local-only alternative to the normal chat Send action.
const novelCaptureButton = $('novelCapture');
if (novelCaptureButton) {
  novelCaptureButton.hidden = !serverMode;
  novelCaptureButton.disabled = !serverMode;
  novelCaptureButton.onclick = async () => {
    if (busy || booksBusy) return;
    const original = query.value;
    const text = original.trim();
    if (!text) { notice('Напиши задумку в поле чата.'); query.focus(); return; }
    if (text.length>4000) { notice('В черновик можно перенести до 4000 символов за раз.'); return; }
    if (document.querySelector('dialog[open]')) return;

    const dialog = element('dialog',null,'novel-capture-dialog');
    dialog.setAttribute('aria-label','Перенести текст в черновик романа');
    const heading = element('h3','В черновик романа');
    const info = element('p','Только текст поля чата. Он добавится к задумке выбранного романа и не уйдёт в Cloud.ru.');
    const select = element('select');
    select.setAttribute('aria-label','Роман для черновика');
    const status = element('p','Загружаю полку…');
    status.setAttribute('role','status');
    const submit = element('button','Добавить в черновик','books-action books-primary');
    const cancel = element('button','Отмена','books-action');
    submit.type = cancel.type = 'button';
    submit.disabled = true;
    select.disabled = true;
    const actions = element('div',null,'books-actions');
    actions.append(submit,cancel);
    dialog.append(heading,info,select,status,actions);
    document.body.append(dialog);
    let sending = false;
    const dismiss = () => { if (!sending) dialog.close(); };
    cancel.onclick = dismiss;
    dialog.addEventListener('cancel',e=>{ if (sending) e.preventDefault(); });
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    dialog.showModal();
    try {
      const {books} = await api('books',{action:'list'});
      if (!dialog.open) return;
      if (!books.length) {
        status.textContent = 'Сначала создай роман в «Книгах». Текст останется в чате.';
        submit.textContent = 'Открыть Книги';
        submit.disabled = false;
        submit.onclick = () => { dialog.close(); openBooksRoom(); };
        return;
      }
      for (const book of books) {
        const option = element('option',book.title);
        option.value = book.id;
        select.append(option);
      }
      let last;
      try { last = localStorage.getItem('tenmireika.books.last'); } catch {}
      if (books.some(book=>book.id===last)) select.value = last;
      select.disabled = false;
      submit.disabled = false;
      status.textContent = 'Куда добавить задумку?';
      submit.onclick = async () => {
        if (sending) return;
        const id = select.value;
        sending = true;
        select.disabled = submit.disabled = cancel.disabled = true;
        status.textContent = 'Сохраняю на компьютере…';
        try {
          const novel = await api('books',{action:'get',id});
          const saved = await api('books',{action:'capture',id,note:text,revision:novel.draft?.revision});
          try { localStorage.setItem('tenmireika.books.last',String(id)); } catch {}
          booksCurrent = null;
          if (query.value===original) { query.value = ''; query.oninput(); }
          sending = false;
          dialog.close();
          notice('Задумка добавлена в «'+saved.book.title+'».');
          if (mobile.matches) delete main.dataset.panel;
          novelRoute('capture',saved,'Задумка из чата сохранена на ПК. Модель не вызывалась.');
        } catch (error) {
          sending = false;
          select.disabled = submit.disabled = cancel.disabled = false;
          status.textContent = error.message;
        }
      };
    } catch (error) {
      if (dialog.open) status.textContent = error.message;
    }
  };
}
