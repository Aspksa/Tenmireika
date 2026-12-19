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
  booksCurrent = result;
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
booksEditor.oninput = () => booksSyncActions();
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
