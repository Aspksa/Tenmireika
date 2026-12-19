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

function showPanel(panel, adding = false) {
  if (saving) return;
  if (panel !== 'vk') {
    $('wallKey').value = $('vkStatsKey').value = '';
    setFullReport(false);
  }
  prefs.classList.toggle('vk-wide', panel === 'vk' && serverMode);
  if (panel === 'vk' && serverMode) renderVk(adding);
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

function openSettings(panel = 'cloud', adding = false) {
  if (serverMode && !preferences) return;
  catalogStarted = false;
  $('vkSearch').value = '';
  $('personaError').hidden = true;
  for (const [field, value] of Object.entries(persona)) {
    $('personaForm').elements.namedItem(field).value = value;
  }
  if (serverMode) {
    $('vkKey').value = '';
    $('vkFeedback').hidden = true;
    $('vkError').hidden = !vk.readError;
    $('vkError').textContent = vk.readError ? 'Не удалось прочитать настройки ВК. Введите ключ заново.' : '';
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
  showPanel(panel, adding);
  prefs.showModal();
  if (panel === 'cloud' && serverMode && !preferences.hasKey) keyInput.focus();
  if (panel === 'vk' && serverMode && !currentGroup()) $('vkKey').focus();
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
$('configureSection').onclick = () => selected === booksSection ? openBooksRoom() : openSettings(selected === vkSection ? 'vk' : 'persona');
for (const tab of tabs) tab.onclick = () => showPanel(tab.dataset.panel);
$('closePrefs').onclick = () => { if (!saving) prefs.close(); };
prefs.oncancel = event => { if (saving) event.preventDefault(); };
prefs.onclose = () => {
  ++loadId;
  keyInput.value = '';
  $('vkKey').value = '';
  $('vkStatsKey').value = '';
  $('wallKey').value = '';
  setFullReport(false);
  prefs.classList.remove('vk-wide');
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
