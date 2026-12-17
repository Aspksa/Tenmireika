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

const dialog = document.querySelector('dialog');
const mobile = matchMedia('(max-width:780px)');
mobile.addEventListener('change', () => {
  main.classList.remove('talking');
  if (main.classList.contains('wide')) expand();
});
const query = $('query');
const storageKey = 'tenmireika.chats.v1';
let chats = [], current, attachment;
const serverMode = document.body.dataset.server === 'local';
let cloudModel, preferences, busy = false;
let persona = Object.fromEntries(new FormData($('personaForm')));
let vk = {groups:[], limit:100};
const personaKey = 'tenmireika.persona.v1';

function notice(text) {
  $('notice').textContent = text;
  $('notice').hidden = !text;
}
function setBusy(value) {
  busy = value;
  for (const id of ['settings','mode','new','history','send','discuss','configureSection','query','attach','remove']) {
    $(id).disabled = value;
  }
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
  $('mode').hidden = false;
  $('mode').textContent = model ? 'Cloud.ru' : 'Локально';
  $('mode').title = model ? model + ' · Настройки проекта' : 'Настройки проекта';
}
async function initializeChat() {
  if (serverMode) {
    setBusy(true);
    try {
      const state = await api('state');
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
function showSidebar(chat) {
  if (main.classList.contains('wide')) expand();
  if (mobile.matches) main.classList.add('talking');
  $('chat').hidden = $('chatTools').hidden = !chat;
  $('groupCapacity').hidden = $('communities').hidden = chat;
  $('groupTab').setAttribute('aria-pressed',String(!chat));
  $('chatTab').setAttribute('aria-pressed',String(chat));
}
function showChat() {
  showSidebar(true);
  $('feed').scrollTop = $('feed').scrollHeight;
  if (!mobile.matches) query.focus();
}
$('showChat').onclick = $('chatTab').onclick = showChat;
$('back').onclick = () => main.classList.remove('talking');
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
function openList(title, searchable, fill) {
  dialog.querySelector('h2').textContent = title;
  const filter = $('filter');
  filter.hidden = !searchable;
  filter.value = '';
  filter.oninput = () => {
    $('results').replaceChildren();
    fill(normalize(filter.value.trim()));
    if (!$('results').childElementCount) {
      const empty = document.createElement('p');
      empty.textContent = searchable ? 'Ничего не найдено' : 'Здесь появятся ваши диалоги';
      $('results').append(empty);
    }
    $('results').scrollTop = 0;
  };
  filter.oninput();
  dialog.showModal();
  if (searchable) filter.focus();
}
function browse(search) {
  openList(search ? 'Поиск по карте' : 'Контекст чата', true, term => {
    if (!term) $('results').append(buttonFor('Вся карта', () => {
      choose(null);
      home();
      dialog.close();
    }));
    sections.forEach(section => {
      const topic = section.topics.find(t => normalize(t).includes(term));
      const byName = normalize(section.name).includes(term);
      if (!topic && !byName) return;
      const title = byName ? section.name : topic+' · '+section.name;
      $('results').append(buttonFor(title, () => {
        home();
        choose(section);
        dialog.close();
      }, section));
    });
  });
}
$('search').onclick = () => browse(true);
$('scope').onclick = () => browse(false);
$('close').onclick = () => dialog.close();
dialog.onclick = e => {
  const box = dialog.getBoundingClientRect();
  if (e.target === dialog && (e.clientX < box.left || e.clientX > box.right ||
      e.clientY < box.top || e.clientY > box.bottom)) dialog.close();
};
$('filter').onkeydown = e => {
  if (e.key === 'Enter') {
    e.preventDefault();
    $('results').querySelector('button')?.click();
  }
};
document.addEventListener('keydown', e => {
  if (dialog.open || $('preferences').open) return;
  if (e.key === 'Escape') {
    if (main.classList.contains('wide')) expand();
    else if (mobile.matches && main.classList.contains('talking')) $('back').click();
    else choose(null);
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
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
    text:'Раздел «'+section.name+'» включает следующие темы.\n\n'+section.topics.map(t => '•  '+t).join('\n')+'\n\nСвязанные разделы',
    links:section.related.map(i=>sections[i])
  };
}
function findSections(text) {
  const words = normalize(text).match(/[a-zа-я0-9]{2,}/g) || [];
  const matches = term => normalize(term).split(' ').some(word =>
    words.some(w => w === word || (word.length >= 5 && w.startsWith(word.slice(0, Math.max(5,word.length-2))))));
  return sections.filter(s => matches(s.name) || s.topics.some(matches));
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
  $('remove').click();
}
function mapContext() {
  const relevant = selected ? [selected,...selected.related.map(i=>sections[i])] : sections;
  return ['Выбранный раздел — ' + (selected?.name || 'Вся карта'), ...relevant.map(section =>
    section.name + ' — ' + section.topics.join(', ') +
    '. Связи — ' + section.related.map(i => sections[i].name).join(', ')
  )].join('\n');
}
async function send(text) {
  if (busy) return;
  if (!text && !attachment) return query.focus();
  const question = {role:'question',text:[text,attachment?.name].filter(Boolean).join('\n')};
  const scope = selected?.index;
  const cloud = !!cloudModel && !attachment;
  const turn = {id:current?.id, question:question.text, scope, cloud};
  if (cloud) {
    turn.context = mapContext();
  } else {
    const local = reply(text, attachment);
    turn.answer = local.text;
    turn.links = local.links.map(section => section.index);
  }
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
      if (!query.value) query.value = text;
      return;
    } finally {
      setBusy(false);
      if (focused) query.focus();
    }
  }
  if (!current) current = {id:result.id, title:question.text.slice(0,70),messages:[]};
  current.messages.push(question, {role:'answer', text:result.answer, links:result.links, sender:result.sender || persona.name});
  current.scope = scope;
  save();
  clearDraft();
  displayChat();
}
$('composer').onsubmit = e => {
  e.preventDefault();
  send(query.value.trim());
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
$('history').onclick = () => openList('История чатов', false, () => {
  chats.forEach(chat => $('results').append(buttonFor(chat.title, () => {
    current = chat;
    clearDraft();
    choose(sections[current.scope] || null);
    displayChat();
    dialog.close();
  })));
});
$('attach').onclick = () => $('file').click();
$('remove').onclick = () => {
  attachment = null;
  $('file').value = '';
  $('attachment').hidden = true;
};
$('file').onchange = async () => {
  const file = $('file').files[0];
  if (!file) return;
  attachment = null;
  $('attachment').hidden = false;
  const label = $('attachment').querySelector('span');
  if (file.size > 200000 || !/\.(md|txt|csv|json)$/i.test(file.name)) {
    label.textContent = 'Нужен TXT, MD, CSV или JSON до 200 КБ';
    return;
  }
  setBusy(true);
  try {
    const content = await file.text();
    if ($('file').files[0] !== file) return;
    attachment = {name:file.name,content};
    label.textContent = file.name + ' · Локальный поиск';
  } catch {
    label.textContent = 'Не удалось прочитать файл';
  } finally {
    setBusy(false);
  }
};
