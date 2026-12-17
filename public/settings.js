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

function openSettings() {
  $('demoWarning').hidden = serverMode;
  $('cloudForm').hidden = !serverMode;
  if (serverMode) {
    if (!preferences) return;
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
    loadModels();
  }
  prefs.showModal();
  if (serverMode && !preferences.hasKey) keyInput.focus();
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
    $('toast').textContent = remove ? 'Ключ удалён' : 'Настройки сохранены';
    $('toast').hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { $('toast').hidden = true; }, 2500);
  } catch (failure) {
    error.textContent = failure.message;
    error.hidden = false;
  } finally {
    saving = false;
    $('savePrefs').disabled = $('forgetKey').disabled = false;
  }
}

$('settings').onclick = $('mode').onclick = openSettings;
$('closePrefs').onclick = () => { if (!saving) prefs.close(); };
prefs.oncancel = event => { if (saving) event.preventDefault(); };
prefs.onclose = () => {
  ++loadId;
  keyInput.value = '';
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
