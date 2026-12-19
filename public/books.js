const booksRoom = $('booksRoom');
const booksEditor = $('booksEditor');
const booksFields = booksEditor.elements;
let booksShelf = [], booksCurrent = null, booksSaved = '', booksBusy = false;

function booksReport(message, error = false) {
  $('booksStatus').textContent = error ? '' : message;
  $('booksError').textContent = error ? message : '';
  $('booksError').hidden = !error;
}
function booksFormValue() {
  const values = {};
  for (const name of ['chapter','title','prompt','text','facts']) {
    values[name] = booksFields.namedItem(name).value;
  }
  return values;
}
function booksDirty() {
  return !!booksCurrent && JSON.stringify(booksFormValue()) !== booksSaved;
}
function booksCanLeave() {
  return !booksBusy && (!booksDirty() || window.confirm('Несохранённые изменения пропадут. Продолжить?'));
}
function booksSyncActions() {
  const dirty = booksDirty();
  $('booksClose').disabled = booksBusy;
  booksEditor.querySelectorAll('button, input, textarea').forEach(item => item.disabled = booksBusy);
  $('booksCreate').querySelectorAll('button, input, textarea').forEach(item => item.disabled = booksBusy);
  $('booksList').querySelectorAll('button').forEach(item => item.disabled = booksBusy);
  $('booksGenerate').disabled = booksBusy || !preferences?.hasKey;
  $('booksCloudHint').textContent = preferences?.hasKey
    ? 'Ручное редактирование остаётся на ПК. В Cloud.ru данные уходят только после подтверждения генерации.'
    : 'Cloud.ru не настроен. Редактор, сохранение и канон работают без ключа.';
  const warnings = booksCurrent?.draft?.warnings || [];
  const needConfirmation = warnings.length > 0;
  $('booksConflicts').hidden = dirty || !needConfirmation;
  $('booksAccept').disabled = booksBusy || dirty || !booksCurrent?.draft?.text?.trim() ||
    (needConfirmation && !$('booksConfirm').checked);
  studioSync();
  $('booksDraftState').textContent = !booksCurrent ? '' : dirty
    ? 'Есть несохранённые изменения.'
    : booksCurrent.draft ? 'Черновик сохранён на компьютере.' : 'Новая часть. Канон пока не изменён.';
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
  }
}
function booksRenderShelf() {
  const list = $('booksList');
  list.replaceChildren();
  if (!booksShelf.length) list.append(element('p','Полка пока пуста.'));
  for (const book of booksShelf) {
    const button = element('button',book.title);
    button.type = 'button';
    if (booksCurrent?.book.id === book.id) button.setAttribute('aria-current','true');
    button.onclick = () => {
      if (booksCurrent?.book.id !== book.id && booksCanLeave()) {
        booksTask(async () => {
          booksShow(await api('books',{action:'get',id:book.id}));
          booksReport('Роман открыт.');
          $('booksTitle').focus();
        });
      }
    };
    list.append(button);
  }
}
function booksShow(result) {
  const {book,parts,draft,canon} = result;
  const wasSameBook = booksCurrent?.book.id === book.id;
  booksCurrent = result;
  if (!wasSameBook) studioReset();
  else studioClearPreview();
  $('booksWorkspace').hidden = false;
  $('booksWelcome').hidden = true;
  $('booksTitle').textContent = book.title;
  $('booksTitle').tabIndex = -1;
  $('booksPremise').textContent = book.premise || '';
  $('booksPremise').hidden = !book.premise;
  try { localStorage.setItem('tenmireika.books.last',String(book.id)); } catch {}
  const previous = parts.at(-1);
  const values = {
    chapter:draft?.chapter ?? previous?.chapter ?? 1, title:draft?.title ?? '',
    prompt:draft?.prompt ?? '', text:draft?.text ?? '',
    facts:Object.entries(draft?.facts || {}).map(([key,value]) => key+': '+value).join('\n')
  };
  Object.entries(values).forEach(([name,value]) => booksFields.namedItem(name).value = value);
  booksSaved = JSON.stringify(booksFormValue());
  const warnings = draft?.warnings || [];
  $('booksWarnings').replaceChildren(...warnings.map(text=>element('li',text)));
  $('booksConfirm').checked = false;
  $('booksFacts').open = !!(warnings.length || values.facts);
  const list = $('booksParts');
  list.replaceChildren();
  if (!parts.length) list.append(element('p','Принятых частей пока нет.'));
  for (const part of parts.slice().reverse()) {
    const item = element('details');
    item.append(element('summary','Глава '+part.chapter+' · '+part.title),
                element('div',part.text,'books-part'));
    list.append(item);
  }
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
}
function booksPayload() {
  const {chapter,title,prompt,text,facts} = booksFormValue();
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
  return {id:booksCurrent.book.id, chapter:Number(chapter), title,prompt,text,
          facts:Object.fromEntries(entries),revision:booksCurrent.draft?.revision};
}
async function openBooksRoom() {
  if (booksRoom.open) return;
  booksRoom.showModal();
  $('booksError').hidden = true;
  $('booksStatus').textContent = '';
  $('booksLayout').hidden = !serverMode;
  $('booksOffline').hidden = serverMode;
  if (!serverMode) return;
  await booksTask(async () => {
    ({books:booksShelf} = await api('books',{action:'list'}));
    if (booksCurrent) {
      // Re-read the server's copy rather than resurrecting edits the user discarded.
      if (booksShelf.some(book=>book.id === booksCurrent.book.id)) {
        booksShow(await api('books',{action:'get',id:booksCurrent.book.id}));
      } else {
        booksCurrent = null;
      }
    } else {
      let last;
      try { last = localStorage.getItem('tenmireika.books.last'); } catch {}
      const book = booksShelf.find(item=>String(item.id) === last);
      if (book) booksShow(await api('books',{action:'get',id:book.id}));
    }
    if (!booksCurrent) {
      $('booksWorkspace').hidden = true;
      $('booksWelcome').hidden = false;
    }
    booksRenderShelf();
    booksReport('');
  });
}
$('openBooks').onclick = openBooksRoom;
$('booksClose').onclick = () => { if (booksCanLeave()) booksRoom.close(); };
booksRoom.oncancel = event => { if (!booksCanLeave()) event.preventDefault(); };
$('booksCreate').onsubmit = event => {
  event.preventDefault();
  if (!booksCanLeave()) return;
  const form = event.currentTarget;
  const body = Object.fromEntries(new FormData(form));
  booksTask(async () => {
    const result = await api('books',{action:'create',...body});
    booksShelf.unshift(result.book);
    booksShow(result);
    form.reset();
    $('booksNew').open = false;
    booksReport('Роман создан. Его канон пока пуст.');
    booksFields.namedItem('prompt').focus();
  });
};
booksEditor.oninput = () => { studioClearPreview(); booksSyncActions(); };
$('booksConfirm').onchange = booksSyncActions;
booksEditor.onsubmit = event => {
  event.preventDefault();
  booksTask(async () => {
    booksShow(await api('books',{action:'save',...booksPayload()}));
    booksReport('Черновик сохранён.');
  });
};
$('booksGenerate').onclick = () => {
  if (!booksEditor.reportValidity() || booksBusy) return;
  if (!window.confirm('В выбранную модель Cloud.ru будут отправлены указание, выбранные отрывки, черновик и канон только этого романа. Запрос может быть платным. Продолжить?')) return;
  booksTask(async () => {
    booksReport('Cloud.ru готовит черновик…');
    booksShow(await api('books',{action:'generate',...booksPayload(),cloud:true}));
    booksReport('Черновик готов. Проверьте текст и факты перед принятием.');
  });
};
$('booksAccept').onclick = () => {
  const draft = booksCurrent?.draft;
  if (!draft || booksDirty()) return;
  const confirm_conflicts = $('booksConfirm').checked;
  booksTask(async () => {
    booksShow(await api('books',{action:'accept',id:booksCurrent.book.id,revision:draft.revision,confirm_conflicts}));
    booksReport('Часть принята. Канон романа обновлён.');
  });
};

let studioId = null, studioState = null, studioPreviewData = null, studioReplacement = null;
const studioDetails = $('booksStudio'), studioSelect = $('studioMode'), studioText = booksFields.namedItem('text');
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
  studioDetails.open = false;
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
  $('studioDescription').textContent = mode?.description || '';
  $('studioSelection').textContent = protection ? '' : blind
    ? 'Читатель увидит только принятые части. Черновик, замысел и канон не передаются.'
    : (chosen ? 'Выделено в рукописи: '+chosen.length+' симв.' : 'Можно выделить отрывок в поле «Рукопись».');
  for (const id of studioButtonIds) $(id).disabled = booksBusy || !studioState;
  $('studioPreview').disabled ||= !mode || !preferences?.hasKey;
  $('studioRun').disabled ||= !studioPreviewData || !preferences?.hasKey;
  $('studioLock').disabled ||= !chosen.trim();
  $('studioHistory').querySelectorAll('button').forEach(button=>button.disabled=booksBusy);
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
          focus:blind ? '' : $('studioFocus').value};
}
function studioShowReport(report) {
  const target = $('studioReport');
  target.replaceChildren();
  if (!report) return;
  target.append(element('h4',report.title || 'Редакторский разбор'));
  if (report.created_at) target.append(element('p',report.created_at,'studio-note'));
  if (report.unverifiedCount) target.append(element('p','Часть цитат редактора не совпала с текстом и скрыта. Советы без точной цитаты не считаются доказательством.','studio-note'));
  for (const finding of report.findings || []) {
    const item = element('section',null,'studio-finding');
    if (finding.quote) item.append(element('blockquote',finding.quote));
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
    studioText.setSelectionRange(start,start+proposal.value.length);
    studioReplacement = null;
    studioClearPreview();
    $('studioApply')?.remove();
    studioStatus('Фрагмент заменён только в редакторе. Сохрани черновик, чтобы оставить эту правку.');
  });
}
studioDetails.addEventListener('toggle',()=>{
  if (!studioDetails.open || !booksCurrent || studioId===booksCurrent.book.id) return;
  studioTask(async id=>{
    studioRender(await api('books',{action:'editor',id}));
    studioId = id;
  });
});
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
  $('studioPreviewInfo').textContent = 'Будет отправлено: '+(result.characterCount ?? result.text.length)+' символов.';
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
    const result = await api('books',{action:'editorRun',...preview.input,cloud:true,token:preview.token});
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
