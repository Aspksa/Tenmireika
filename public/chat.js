// A tilted, undulating sphere made of latitude lines.
function renderOrb() {
  const c = $('orb').getContext('2d');
  c.translate(210,210);
  c.rotate(-.43);
  c.globalCompositeOperation = 'lighter';
  for (let j=0; j<=68; j++) {
    const v = (j/68-.5)*Math.PI;
    for (let i=0; i<270; i++) {
      const u = tau*i/270;
      const w = v + (.28*Math.sin(2*u+v*3)+.14*Math.sin(3*u-v))*Math.cos(v);
      const r = 147 + 8*Math.sin(3*u+v*5)*Math.cos(v);
      const x = r*Math.cos(w)*Math.sin(u), y = r*Math.sin(w), z = r*Math.cos(w)*Math.cos(u);
      const depth = (z+150)/300;
      c.fillStyle = 'rgba(57,'+Math.round(184+depth*69)+',208,'+(.055+.59*depth*depth)+')';
      c.beginPath();
      c.arc(x,y*.95+z*.31,.58+depth*1.03,0,tau);
      c.fill();
    }
  }
}
renderOrb();
document.querySelectorAll('#suggestions button').forEach(button => {
  button.insertAdjacentHTML('beforeend',icon('diagonal'));
  button.onclick = () => send(button.textContent);
});

const dialog = $('picker');
const mobile = matchMedia('(max-width:920px)');
mobile.addEventListener('change', () => {
  delete main.dataset.panel;
  if (main.classList.contains('wide')) expand();
});
const query = $('query');
const storageKey = 'tenmireika.chats.v1';
let chats = [], current, attachment;
const serverMode = document.body.dataset.server === 'local';
let cloudModel, preferences, chunkSize, busy = false;
let persona = Object.fromEntries(new FormData($('personaForm')));
let vk = {groups:[], limit:100};
const personaKey = 'tenmireika.persona.v1';

function notice(text) {
  $('notice').textContent = text;
  $('notice').hidden = !text;
}
function setBusy(value) {
  busy = value;
  for (const id of ['settings','mode','new','history','send','discuss','configureSection','query','attach','remove','readWithAI']) {
    $(id).disabled = value;
  }
  if ($('novelCapture')) $('novelCapture').disabled = value || !serverMode;
  document.querySelectorAll('#suggestions button').forEach(button => button.disabled = value);
}
async function api(path, body) {
  let response;
  try {
    response = await fetch('/api/' + path, body ? {
      method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)
    } : {});
  } catch {
    throw new Error('Нет связи с Tenmireika. Проверьте, запущен ли сервер.');
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Ошибка сервера.');
  return result;
}
function applySettings({model, selectedModel, hasKey, savedKey, windows, readError}) {
  preferences = {selectedModel, hasKey, savedKey, windows, readError};
  cloudModel = model;
  $('readWithAI').checked = false;
  updateAttachment();
  $('mode').hidden = false;
  $('mode').textContent = model ? 'Cloud.ru' : 'Локально';
  $('mode').title = model ? model + ' · Настройки проекта' : 'Настройки проекта';
}
async function initializeChat() {
  if (serverMode) {
    setBusy(true);
    try {
      const state = await api('state');
      chunkSize = state.chunkSize;
      applyTopics(state.topics);
      chats = state.chats;
      persona = state.persona;
      vk = state.vk;
      renderGroups();
      applySettings(state);
    } catch (error) {
      notice(error.message + ' Обновите страницу.');
      $('groupHint').textContent = error.message;
      return;
    }
    setBusy(false);
  } else {
    renderGroups();
    try {
      persona = JSON.parse(localStorage.getItem(personaKey)) || persona;
      chats = JSON.parse(localStorage.getItem(storageKey) || '[]');
      applyTopics(JSON.parse(localStorage.getItem(topicStorage) || '[]'));
    } catch { /* The static demo also works without persistent storage. */ }
  }
  current = chats[0];
  if (current) choose(sections[current.scope] || null);
  displayChat();
}
function save() {
  chats = [current, ...chats.filter(chat => chat !== current)];
  if (serverMode) return;
  chats = chats.slice(0,30);
  try {
    localStorage.setItem(storageKey, JSON.stringify(chats));
  } catch {
    $('history').title = 'История доступна только до перезагрузки страницы';
  }
}
function showSidebar(id) {
  if (main.classList.contains('wide')) expand();
  if (mobile.matches) main.dataset.panel = id;
}
function showChat() {
  showSidebar('chatPanel');
  $('feed').scrollTop = $('feed').scrollHeight;
  if (!mobile.matches) query.focus();
}
$('showChat').onclick = $('chatTab').onclick = showChat;
$('backGroups').onclick = $('back').onclick = () => { delete main.dataset.panel; };
$('discuss').onclick = () => {
  showChat();
  send('Какие темы есть в разделе «'+selected.name+'»?');
};
const normalize = str => str.toLowerCase().replaceAll('ё','е');
function buttonFor(text, action, section) {
  const button = document.createElement('button');
  if (section) {
    const dot = document.createElement('span');
    dot.className = 'node-color';
    dot.style.background = section.color;
    dot.style.boxShadow = 'none';
    button.append(dot);
  }
  button.append(text);
  button.onclick = action;
  return button;
}
function openList(title, placeholder, fill, emptyText = 'Ничего не найдено') {
  $('pickerTitle').textContent = title;
  $('exportChat').hidden = true;
  const filter = $('filter');
  const results = $('results');
  filter.placeholder = placeholder;
  filter.value = '';
  filter.oninput = () => {
    const term = normalize(filter.value.trim());
    results.replaceChildren();
    fill(term);
    if (!results.childElementCount) {
      results.append(element('p', term ? 'Ничего не найдено' : emptyText));
    }
    results.scrollTop = 0;
  };
  filter.oninput();
  dialog.showModal();
  filter.focus();
}
function selectResult(section, openBook = false) {
  home();
  choose(section);
  dialog.close();
  if (openBook && section === booksSection) openBooksRoom();
}
function browse(search) {
  openList(search ? 'Поиск по карте' : 'Контекст чата', 'Найти раздел или тему', term => {
    if (!term) $('results').append(buttonFor('Вся карта', () => selectResult(null)));
    const matches = [];
    for (const section of sections) {
      for (const name of [section.name, ...allTopics(section)]) {
        const value = normalize(name);
        if (!term && name !== section.name) continue;
        if (!value.includes(term)) continue;
        const rank = value === term ? 0 : value.startsWith(term) ? 1 : 2;
        matches.push({section, name, rank});
      }
    }
    for (const {section, name} of matches.sort((a,b) => a.rank - b.rank)) {
      const title = name === section.name ? name : name + ' · ' + section.name;
      $('results').append(buttonFor(title, () => selectResult(section, search), section));
    }
  });
}
$('sectionInfo').onclick = () => {
  $('sectionName').textContent = selected.name;
  $('details').style.setProperty('--accent', selected.color);
  drawTopics();
  $('sectionIdea').textContent = selected.idea;
  $('relatedSections').replaceChildren(...selected.related.map(index => {
    const section = sections[index];
    return buttonFor(section.name, () => {
      $('details').close();
      home();
      choose(section);
    }, section);
  }));
  $('details').showModal();
};
$('closeDetails').onclick = () => $('details').close();
$('search').onclick = () => browse(true);
$('scope').onclick = () => browse(false);
$('close').onclick = () => dialog.close();
for (const modal of [dialog, $('details')]) {
  modal.onclick = e => {
    if (e.target !== modal) return;
    const box = modal.getBoundingClientRect();
    if (e.clientX < box.left || e.clientX > box.right ||
        e.clientY < box.top || e.clientY > box.bottom) modal.close();
  };
}
$('filter').onkeydown = e => {
  if (e.key === 'Enter') {
    e.preventDefault();
    $('results').querySelector('button')?.click();
  }
};
document.addEventListener('keydown', e => {
  if (document.querySelector('dialog[open]')) return;
  if (e.key === 'Escape') {
    if (main.classList.contains('wide')) expand();
    else if (main.dataset.panel) $('back').click();
    else choose(null);
  }
  if ((e.ctrlKey || e.metaKey) && (e.code === 'KeyK' || e.key.toLowerCase() === 'k')) {
    e.preventDefault();
    browse(true);
  }
});

function overview(section) {
  if (!section) return {
    text:'На карте '+sections.length+' разделов и '+$('total').textContent+'. Выберите раздел, чтобы увидеть его темы и связи.',
    links:sections
  };
  return {
    text:'Раздел «'+section.name+'» включает следующие темы.\n\n'+allTopics(section).map(t => '•  '+t).join('\n')+'\n\nСвязанные разделы',
    links:section.related.map(i=>sections[i])
  };
}
function findSections(text) {
  const words = normalize(text).match(/[a-zа-я0-9]{2,}/g) || [];
  const matches = term => normalize(term).split(' ').some(word =>
    words.some(w => w === word || (word.length >= 5 && w.startsWith(word.slice(0, Math.max(5,word.length-2))))));
  return sections.filter(s => matches(s.name) || allTopics(s).some(matches));
}
function reply(question, file) {
  const q = normalize(question);
  const hits = findSections(question);
  if (file) {
    const found = findSections(file.content).filter(s=>!selected || selected===s);
    return {
      text:found.length ? 'В файле «'+file.name+'» найдены темы из этих разделов карты.' :
        'Совпадений с названиями тем '+(selected ? 'раздела «'+selected.name+'»' : 'карты')+' в файле нет.',
      links:found
    };
  }
  if (/как тебя зовут|кто ты/.test(q)) {
    return {text:'Я ' + persona.name + ', помощник по карте знаний.', links:[personalitySection]};
  }
  if (/иде[юяий]|предложи|придумай/.test(q) && !q.includes('раздел')) {
    const section = selected || hits.find(s=>s.index!==0 && s.index!==9) || sections[9];
    return {text: section.idea, links:[section,...section.related.map(i=>sections[i])]};
  }
  if (/связ|связан/.test(q)) {
    const base = selected || hits[0] || sections[0];
    const others = base.related.map(i=>sections[i]);
    return {
      text:'«'+base.name+'» связан с разделами «'+others[0].name+'» и «'+others[1].name+'». Нажмите на раздел, чтобы подсветить его связи на карте.',
      links:[base,...others]
    };
  }
  if (/карт[аеыу]|все раздел|обзор/.test(q) && !hits.length) return overview(selected);
  if (selected) return overview(selected);
  if (hits.length === 1) return overview(hits[0]);
  if (hits.length > 1) return {text:'Нашёл несколько подходящих разделов.',links:hits};
  return {
    text:'Я ищу по темам карты. Напишите название раздела или темы, например «Дизайн» или «Python». Также могу показать связи и предложить идею для проекта.',
    links:sections.slice(0,3)
  };
}
function appendMessage(message) {
  const block = document.createElement('div');
  block.className = 'message '+message.role;
  if (message.role === 'answer') {
    const sender = document.createElement('div');
    sender.className = 'sender';
    sender.innerHTML = '<img src="logo.svg" alt="" width="24" height="24">';
    sender.append(message.sender || 'Tenmireika');
    block.append(sender);
  }
  block.append(message.text);
  if (message.links?.length) {
    const links = document.createElement('div');
    links.className = 'links';
    message.links.forEach(i => {
      const section = sections[i];
      links.append(buttonFor(section.name, () => {
        choose(section);
        home();
        if (mobile.matches) $('back').click();
        else query.focus();
      }, section));
    });
    block.append(links);
  }
  $('messages').append(block);
}
function displayChat() {
  $('messages').replaceChildren();
  $('welcome').hidden = !!current;
  current?.messages.forEach(appendMessage);
  $('feed').scrollTop = $('feed').scrollHeight;
}
function clearDraft() {
  query.value = '';
  query.style.height = '';
  removeAttachment();
}
function mapContext() {
  const relevant = selected ? [selected,...selected.related.map(i=>sections[i])] : sections;
  return ['Выбранный раздел — ' + (selected?.name || 'Вся карта'), ...relevant.map(section =>
    section.name + ' — ' + section.topics.join(', ') +
    '. Связи — ' + section.related.map(i => sections[i].name).join(', ')
  )].join('\n');
}
function previewSource(file, question, turn) {
  const isVk = file.kind === 'vk';
  const size = Array.from(file.content).length;
  const parts = isVk ? 1 : Math.ceil(size/chunkSize);
  $('reviewName').textContent = file.name;
  $('reviewInfo').textContent = isVk ?
    'Из отчёта передаются только даты и числовые показатели. Название и ID группы остаются на компьютере.' :
    'Модель получит имя и весь текст файла. Проверьте, нет ли в нём секретных данных.';
  const preview = $('preview');
  preview.classList.toggle('report',isVk);
  if (isVk) {
    const [head,...rows] = file.grid;
    preview.replaceChildren(element('div',question.text), element('p',file.explanation), table(head,rows));
  } else {
    preview.textContent = question.text+'\n\n'+file.content;
  }
  $('reviewCost').textContent = cloudModel+' · '+(parts === 1 ? '1 запрос' :
    'Запросов — '+(parts+1)+'. Файл разбивается на части, итоговый ответ строится по выжимкам.')+
    '. Cloud.ru может взимать плату.';
  const review = $('review');
  $('reviewCancel').onclick = $('reviewClose').onclick = () => review.close();
  $('reviewSend').onclick = () => {
    review.close();
    turn.source = {kind:file.kind,content:file.content,approved:true};
    submitTurn(turn, question, true);
  };
  review.onclose = () => {
    $('preview').textContent = '';
    $('reviewName').textContent = '';
    $('reviewSend').onclick = null;
  };
  review.showModal();
  $('preview').scrollTop = 0;
}
function send(text, fromComposer = false) {
  if (busy) return;
  // Quick questions never consume the pending draft or its file.
  const file = fromComposer ? attachment : null;
  if (fromComposer && !$('attachment').hidden && !file) {
    notice('Удалите неподходящий файл или выберите другой.');
    return;
  }
  if (!text && !file) return query.focus();
  const report = file?.kind === 'vk';
  if (report && !cloudModel) return notice('Включите Cloud.ru в настройках для обсуждения отчёта.');
  const cloud = !!cloudModel && (!file || report || $('readWithAI').checked);
  if (!text && cloud && file) text = report ? 'Проанализируй динамику показателей ВК.' : 'Кратко изложи содержание файла.';
  const question = {role:'question',text:[text,report ? file.label : file?.name].filter(Boolean).join('\n')};
  const scope = selected?.index;
  const turn = {id:current?.id, question:question.text, scope, cloud};
  if (cloud) {
    turn.context = mapContext();
    if (file) return previewSource(file, question, turn);
  } else {
    const local = reply(text, file);
    turn.answer = local.text;
    turn.links = local.links.map(section => section.index);
  }
  return submitTurn(turn, question, fromComposer);
}
async function submitTurn(turn, question, fromComposer) {
  const {scope,cloud} = turn;
  const learn = fromComposer && !attachment;
  let result = turn;
  const focused = document.activeElement === query;
  notice('');
  if (serverMode) {
    setBusy(true);
    $('welcome').hidden = true;
    appendMessage(question);
    $('feed').scrollTop = $('feed').scrollHeight;
    notice(cloud ? 'Cloud.ru готовит ответ…' : 'Сохраняю…');
    try {
      result = await api('turn', turn);
      notice('');
    } catch (error) {
      displayChat();
      notice(error.message);
      if (!fromComposer && !query.value && $('attachment').hidden) {
        query.value = question.text;
        query.oninput();
      }
      setBusy(false);
      if (focused) query.focus();
      return;
    }
  }
  if (!current) current = {id:result.id, title:question.text.slice(0,70),messages:[]};
  current.messages.push(question, {role:'answer', text:result.answer, links:result.links, sender:result.sender || persona.name});
  current.scope = scope;
  save();
  if (fromComposer) clearDraft();
  displayChat();
  try {
    if (learn) await learnTopics(scope,question.text,cloud ? result.answer : '');
  } catch {
    notice('Ответ сохранён. Не удалось обновить карту.');
  } finally {
    setBusy(false);
    if (focused) query.focus();
  }
}
$('composer').onsubmit = e => {
  e.preventDefault();
  send(query.value.trim(), true);
};
query.oninput = () => {
  query.style.height = 'auto';
  query.style.height = Math.max(30,query.scrollHeight)+'px';
};
query.onkeydown = e => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !mobile.matches) {
    e.preventDefault();
    $('composer').requestSubmit();
  }
};
$('new').onclick = () => {
  notice('');
  current = null;
  choose(null);
  clearDraft();
  displayChat();
  query.focus();
};
function openHistoryChat(chat, index) {
  if (current !== chat) {
    current = chat;
    clearDraft();
    notice('');
    choose(sections[chat.scope] || null);
  }
  displayChat();
  dialog.close();
  if (index >= 0) {
    const match = $('messages').children[index];
    match.classList.add('found');
    match.scrollIntoView({block:'center'});
  }
}
function historyRow(chat, term) {
  const index = term ? chat.messages.findIndex(m => normalize(m.text).includes(term)) : -1;
  if (term && index < 0) return;
  const button = buttonFor('', () => openHistoryChat(chat, index));
  button.className = 'history-row';
  if (chat === current) button.setAttribute('aria-current', 'true');
  button.append(element('strong', chat.title));
  if (term) {
    const text = chat.messages[index].text;
    const start = normalize(text).indexOf(term);
    const end = start + term.length;
    const before = text.slice(0, start);
    const after = text.slice(end);
    const snippet = element('span');
    snippet.append(before.length > 35 ? '… ' + before.slice(-35).replace(/^\S+\s/, '') : before,
      element('mark', text.slice(start, end)),
      after.length > 55 ? after.slice(0, 55).replace(/\s\S+$/, '') + '…' : after);
    button.append(snippet);
  }
  const scope = sections[chat.scope]?.name || 'Вся карта';
  button.append(element('small', (chat === current ? 'Текущий · ' : '') + scope));
  $('results').append(button);
}
$('history').onclick = () => {
  openList('История чатов', 'Поиск по вопросам и ответам', term => {
    chats.forEach(chat => historyRow(chat, term));
  }, 'Здесь появятся ваши диалоги');
  $('exportChat').hidden = !current;
};
$('exportChat').onclick = () => {
  const transcript = current.messages.map(message => {
    const author = message.role === 'question' ? 'Вы' : message.sender || 'Tenmireika';
    const links = message.links?.map(i => sections[i].name).join(', ');
    return author + '\n' + message.text + (links ? '\nРазделы: ' + links : '');
  }).join('\n\n');
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob(['\uFEFF', transcript], {type:'text/plain;charset=utf-8'}));
  link.download = 'Tenmireika-' + new Date().toISOString().slice(0,10) + '.txt';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
function updateAttachment() {
  $('fileOptions').hidden = !cloudModel || attachment?.kind !== 'file';
  if (!attachment) return;
  const remote = attachment.kind === 'vk' || $('readWithAI').checked;
  $('attachment').querySelector('span').textContent = attachment.name + (remote ? ' · Cloud.ru' : ' · Локальный поиск');
}
$('readWithAI').onchange = updateAttachment;
$('attach').onclick = () => $('file').click();
function removeAttachment() {
  if (!attachment && !$('attachment').hidden) notice('');
  attachment = null;
  $('file').value = '';
  $('readWithAI').checked = false;
  $('fileOptions').hidden = $('attachment').hidden = true;
  $('attachment').querySelector('span').textContent = '';
}
$('remove').onclick = removeAttachment;
$('file').onchange = async () => {
  const file = $('file').files[0];
  if (!file) return;
  notice('');
  attachment = null;
  $('readWithAI').checked = false;
  $('fileOptions').hidden = true;
  $('attachment').hidden = false;
  const label = $('attachment').querySelector('span');
  if (file.size > 200000 || !/\.(md|txt|csv|json)$/i.test(file.name)) {
    label.textContent = 'Нужен TXT, MD, CSV или JSON до 200 КБ';
    return;
  }
  setBusy(true);
  try {
    const content = new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    if ($('file').files[0] !== file) return;
    if (!content.trim() || content.includes('\0')) {
      label.textContent = 'Нужен непустой текстовый файл';
      return;
    }
    attachment = {kind:'file',name:file.name,content};
    updateAttachment();
  } catch {
    label.textContent = 'Не удалось прочитать файл. Используйте UTF-8.';
  } finally {
    setBusy(false);
  }
};
