const prefs = $('preferences');
const keyInput = $('apiKey');
const models = $('models');
const manual = $('manualModel');
let loadId = 0, saving = false, toastTimer;

function modelId() {
  return manual.hidden ? models.value : manual.value.trim();
}

function switchModelInput() {
  manual.hidden = !!models.value;
  manual.required = !manual.hidden;
  if (!manual.hidden) manual.focus();
}

async function loadModels() {
  const request = ++loadId;
  $('reloadModels').disabled = true;
  $('catalogStatus').textContent = 'Загружаю модели Cloud.ru…';
  let catalog = [];
  try {
    catalog = (await api('models')).models;
  } catch {
    // A saved model and manual entry still work offline.
  }
  if (request !== loadId) return;
  const loaded = catalog.length > 0;
  const chosen = modelId();
  if (chosen && !catalog.includes(chosen)) catalog.unshift(chosen);
  models.replaceChildren(...catalog.map(id => new Option(id, id)), new Option('Указать вручную…', ''));
  models.value = manual.hidden ? chosen : '';
  $('catalogStatus').textContent = loaded
    ? 'Список загружен из каталога Cloud.ru.'
    : 'Каталог недоступен. Выберите «Указать вручную» или повторите загрузку.';
  $('reloadModels').disabled = false;
}

const tabs = document.querySelectorAll('#prefTabs button');
let catalogStarted = false;

function showPanel(panel) {
  if (saving) return;
  for (const tab of tabs) {
    const active = tab.dataset.panel === panel;
    tab.setAttribute('aria-pressed', String(active));
    $(tab.dataset.panel + 'Form').hidden = !active || (!serverMode && panel !== 'persona');
  }
  $('demoWarning').hidden = serverMode || panel === 'persona';
  if (panel === 'cloud' && serverMode && !catalogStarted) {
    catalogStarted = true;
    loadModels();
  }
}

function openSettings(panel = 'cloud') {
  if (serverMode && !preferences) return;
  catalogStarted = false;
  $('personaError').hidden = true;
  for (const [field, value] of Object.entries(persona)) {
    $('personaForm').elements.namedItem(field).value = value;
  }
  if (serverMode) {
    $('vkKey').value = '';
    $('vkFeedback').hidden = true;
    $('vkError').hidden = !vk.readError;
    $('vkError').textContent = vk.readError ? 'Не удалось прочитать настройки ВК. Введите ключ заново.' : '';
    renderVk();
    const {hasKey, savedKey, selectedModel, windows, readError} = preferences;
    keyInput.value = '';
    keyInput.placeholder = hasKey ? 'Ключ задан · введите новый для замены' : 'Вставьте ключ Cloud.ru';
    $('enabled').checked = !!cloudModel;
    $('forgetKey').hidden = !savedKey && !readError;
    $('storageInfo').textContent = windows
      ? 'Windows зашифрует ключ для вашей учётной записи.'
      : 'Ключ хранится в файле на сервере без шифрования. Доступ есть только у владельца файла.';
    if (hasKey && !savedKey) $('storageInfo').textContent = 'Ключ задан при запуске. Оставьте поле пустым, чтобы продолжить его использовать.';
    $('prefError').hidden = !readError;
    $('prefError').textContent = readError ? 'Не удалось прочитать настройки. Введите ключ заново.' : '';
    models.replaceChildren(new Option(selectedModel, selectedModel), new Option('Указать вручную…', ''));
    manual.hidden = true;
    manual.required = false;
    manual.value = '';
  }
  showPanel(panel);
  prefs.showModal();
  if (panel === 'cloud' && serverMode && !preferences.hasKey) keyInput.focus();
  if (panel === 'vk' && serverMode && !vk.group) $('vkKey').focus();
  if (panel === 'persona') $('aiName').focus();
}

async function saveSettings(remove) {
  if (saving) return;
  const key = remove ? '' : keyInput.value.trim();
  const enabled = !remove && $('enabled').checked;
  const model = remove ? preferences.selectedModel : modelId();
  const error = $('prefError');
  error.hidden = true;
  if (enabled && !key && !preferences.hasKey) {
    error.textContent = 'Вставьте API-ключ, чтобы включить Cloud.ru.';
    error.hidden = false;
    keyInput.focus();
    return;
  }
  saving = true;
  $('savePrefs').disabled = $('forgetKey').disabled = true;
  try {
    applySettings(await api('settings', {key, enabled, model, remove}));
    prefs.close();
    notice('');
    showToast(remove ? 'Ключ удалён' : 'Настройки сохранены');
  } catch (failure) {
    error.textContent = failure.message;
    error.hidden = false;
  } finally {
    saving = false;
    $('savePrefs').disabled = $('forgetKey').disabled = false;
  }
}

$('settings').onclick = $('mode').onclick = () => openSettings();
$('configureSection').onclick = () => openSettings(selected === vkSection ? 'vk' : 'persona');
for (const tab of tabs) tab.onclick = () => showPanel(tab.dataset.panel);
$('closePrefs').onclick = () => { if (!saving) prefs.close(); };
prefs.oncancel = event => { if (saving) event.preventDefault(); };
prefs.onclose = () => {
  ++loadId;
  keyInput.value = '';
  $('vkKey').value = '';
};
keyInput.oninput = () => {
  if (keyInput.value.trim()) $('enabled').checked = true;
  else if (!preferences.hasKey) $('enabled').checked = false;
};
models.onchange = switchModelInput;
$('reloadModels').onclick = loadModels;
$('cloudForm').onsubmit = event => {
  event.preventDefault();
  saveSettings(false);
};
$('forgetKey').onclick = () => {
  if (confirm('Удалить сохранённый ключ и перейти в локальный режим?')) saveSettings(true);
};

function showToast(message) {
  $('toast').textContent = message;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 2500);
}

$('personaForm').onsubmit = async event => {
  event.preventDefault();
  if (saving) return;
  const form = event.target;
  const profile = Object.fromEntries(new FormData(form));
  for (const field of Object.keys(profile)) profile[field] = profile[field].trim();
  const error = $('personaError');
  error.hidden = true;
  if (!profile.name || !profile.character || !profile.style) {
    error.hidden = false;
    error.textContent = 'Заполните имя, характер и стиль общения.';
    return;
  }
  saving = true;
  const submit = form.querySelector('[type=submit]');
  submit.disabled = true;
  try {
    if (serverMode) {
      persona = await api('persona', profile);
    } else {
      localStorage.setItem(personaKey, JSON.stringify(profile));
      persona = profile;
    }
    prefs.close();
    showToast('Личность сохранена');
  } catch (failure) {
    error.textContent = failure.message;
    error.hidden = false;
  } finally {
    saving = false;
    submit.disabled = false;
  }
};

function editToken(editing) {
  $('vkCredentials').hidden = $('vkConnect').hidden = !editing;
  $('vkKey').disabled = !editing;
  $('vkReplace').hidden = !vk.group;
  $('vkReplace').textContent = editing ? 'Отменить замену' : 'Заменить ключ';
  if (!editing) $('vkKey').value = '';
}
$('vkReplace').onclick = () => {
  editToken($('vkCredentials').hidden);
  if (!$('vkCredentials').hidden) $('vkKey').focus();
};

function renderVk() {
  const group = vk.group;
  editToken(!group);
  $('vkName').textContent = group?.name || 'Сообщество ВК';
  $('vkStatus').textContent = group ? 'Подключено · ID ' + group.id : 'Не подключено';
  $('vkGroup').hidden = !group;
  $('memberCount').textContent = group?.members?.toLocaleString('ru-RU') ?? '—';
  $('unreadCount').textContent = '—';
  $('vkKey').placeholder = group ? 'Новый ключ для замены' : 'Вставьте ключ сообщества';
  $('vkConnect').textContent = group ? 'Заменить ключ' : 'Подключить';
  $('vkDisconnect').hidden = !group && !vk.readError;
  $('vkStorage').textContent = preferences.windows
    ? 'Windows зашифрует ключ для вашей учётной записи.'
    : 'Ключ хранится в локальном файле без шифрования с доступом только для владельца.';
}

async function vkAction(action) {
  if (saving || (action === 'connect' && $('vkCredentials').hidden)) return;
  const error = $('vkError');
  const feedback = $('vkFeedback');
  const data = {action};
  if (action === 'connect') data.key = $('vkKey').value.trim();
  saving = true;
  error.hidden = true;
  feedback.textContent = 'Выполняю запрос…';
  feedback.hidden = false;
  const controls = $('vkForm').querySelectorAll('button, input');
  controls.forEach(control => control.disabled = true);
  try {
    const result = await api('vk', data);
    if (action === 'unread') {
      $('unreadCount').textContent = result.unread.toLocaleString('ru-RU');
      feedback.textContent = 'Счётчик обновлён';
    } else {
      vk = result;
      $('vkKey').value = '';
      renderVk();
      feedback.textContent = {
        connect: 'Сообщество подключено',
        refresh: 'Данные обновлены',
        disconnect: 'Локальный ключ удалён'
      }[action];
    }
  } catch (failure) {
    feedback.hidden = true;
    error.hidden = false;
    error.textContent = failure.message;
  } finally {
    saving = false;
    controls.forEach(control => control.disabled = false);
    $('vkKey').disabled = $('vkCredentials').hidden;
  }
}
$('vkForm').onsubmit = event => {
  event.preventDefault();
  vkAction('connect');
};
$('vkRefresh').onclick = () => vkAction('refresh');
$('vkUnread').onclick = () => vkAction('unread');
$('vkDisconnect').onclick = () => {
  if (confirm('Отключить сообщество и удалить сохранённый ключ ВК?')) vkAction('disconnect');
};
